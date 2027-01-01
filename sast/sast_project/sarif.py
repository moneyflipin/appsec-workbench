"""Read SARIF 2.1.0, resolve locations, and apply Cppcheck policies."""

from collections import Counter
import fnmatch
from functools import lru_cache
import json
import os
from pathlib import Path
import posixpath
import re
import tempfile
from urllib.parse import unquote, urljoin, urlsplit


class SarifError(ValueError):
    pass


def write_json(path: Path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_text(path: Path, content: str):
    """Replace atomically so interrupted writes never leave a truncated report."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_sarif(path: Path, *, for_comparison=False):
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(document, dict) or document.get("version") != "2.1.0":
            raise ValueError("expected SARIF version 2.1.0")
        runs = document.get("runs")
        if not isinstance(runs, list):
            raise ValueError("runs must be an array")
        for run in runs:
            if not isinstance(run, dict) or not isinstance(run.get("tool", {}).get("driver"), dict):
                raise ValueError("each run must contain tool.driver")
            if not isinstance(run.get("results", []), list):
                raise ValueError("results must be an array")
            if for_comparison:
                calls = run.get("invocations", [])
                if ("results" not in run or not isinstance(calls, list) or
                        any(not isinstance(call, dict) or call.get("executionSuccessful", True) is not True
                            for call in calls)):
                    raise ValueError("Incomplete run cannot be compared")
        return document
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise SarifError(f"Invalid SARIF {path}: {exc}") from exc


def merge_sarif(paths: list[Path], output: Path):
    # Preserve whole runs: ruleIndex and artifact indexes remain scoped to their run.
    runs = []
    for path in sorted(paths):
        runs.extend(load_sarif(path)["runs"])
    write_json(output, {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0", "runs": runs,
    })


def _artifact_uri(location, run, seen=None):
    seen = set() if seen is None else seen
    uri = location.get("uri", "")
    if not uri and "index" in location:
        index = location["index"]
        if type(index) is not int or index < 0 or index in seen:
            raise ValueError("invalid/cyclic artifact index")
        seen.add(index)
        artifact = run.get("artifacts", [])[index]
        return _artifact_uri(artifact["location"], run, seen)
    base_id = location.get("uriBaseId")
    if base_id:
        if base_id in seen:
            raise ValueError("cyclic uriBaseId")
        seen.add(base_id)
        base = run.get("originalUriBaseIds", {}).get(base_id)
        if base:
            uri = urljoin(_artifact_uri(base, run, seen), uri)
    return uri


def _relative_uri(uri, root: Path):
    parts = urlsplit(uri.replace("\\", "/"))
    if parts.scheme and parts.scheme != "file":
        return uri
    path = unquote(parts.path)
    if parts.netloc and parts.netloc != "localhost":
        path = "//" + parts.netloc + path
    if path.startswith("/"):
        path = os.path.relpath(path, root)
    return posixpath.normpath(path) if path else ""


_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{([0-9]+)\}")


def _message(message, rule, driver, remaining):
    literal = message.get("text", message.get("markdown"))
    key = message.get("id", "")
    pattern = literal
    if pattern is None and isinstance(key, str):
        entry = rule.get("messageStrings", {}).get(key)
        if entry is None:
            entry = driver.get("globalMessageStrings", {}).get(key, {})
        pattern = entry.get("text", entry.get("markdown"))
    if pattern is None:
        return key, remaining
    args = message.get("arguments", [])
    if not isinstance(pattern, str) or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ValueError("Invalid SARIF message")
    if not args and literal is not None:
        return literal, remaining

    def charge(length):
        nonlocal remaining
        remaining -= length
        if remaining < 0:
            raise ValueError("Message expansion limit exceeded")

    def insert(match):
        index = match.group(1)
        if index is None:
            return match.group()[0]
        if len(index) > 10 or int(index) >= len(args):
            return match.group()
        value = args[int(index)]
        charge(len(value))
        return value

    charge(len(pattern))
    return _PLACEHOLDER.sub(insert, pattern), remaining


def findings(document, root: Path):
    remaining = 10 * 1024 * 1024
    found = []
    try:
        for run in document["runs"]:
            driver = run["tool"]["driver"]
            rules = driver.get("rules", [])
            rules_by_id = {r.get("id"): r for r in rules}
            for result in run.get("results", []):
                rule = None
                if "ruleIndex" in result and result["ruleIndex"] != -1:
                    index = result["ruleIndex"]
                    if type(index) is not int or index < 0:
                        raise ValueError("invalid ruleIndex")
                    rule = rules[index]
                rule_id = result.get("ruleId", (rule or {}).get("id", ""))
                if rule is None:
                    rule = rules_by_id.get(rule_id, {})
                level = result.get("level", rule.get("defaultConfiguration", {}).get("level", "warning"))
                if level not in {"error", "warning", "note", "none"}:
                    raise ValueError(f"invalid result level: {level}")
                locations = result.get("locations", [])
                physical = locations[0].get("physicalLocation", {}) if locations else {}
                uri = _artifact_uri(physical.get("artifactLocation", {}), run)
                line = physical.get("region", {}).get("startLine")
                if line is not None and (type(line) is not int or line < 1):
                    raise ValueError("startLine must be positive")
                message = result.get("message", {})
                if rule.get("id", rule_id) != rule_id:
                    raise ValueError("conflicting rule id and index")
                text, remaining = _message(message, rule, driver, remaining)
                if not isinstance(rule_id, str) or not isinstance(text, str):
                    raise ValueError("ruleId and message must be strings")
                found.append({"rule": rule_id, "file": _relative_uri(uri, root),
                              "line": line, "message": text, "level": level})
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise SarifError(f"Invalid SARIF result: {exc}") from exc
    return found


def identity(item):
    return item["rule"], item["file"], item["line"]


def compare(previous, current):
    # Multiset comparison preserves duplicate findings with identical keys.
    old_counts = Counter(map(identity, previous))
    remaining = Counter(map(identity, current))
    new, unchanged, resolved = [], [], []
    for item in current:
        key = identity(item)
        if old_counts[key]:
            unchanged.append(item)
            old_counts[key] -= 1
        else:
            new.append(item)
    for item in previous:
        key = identity(item)
        if remaining[key]:
            remaining[key] -= 1
        else:
            resolved.append(item)
    return {"new": new, "resolved": resolved, "unchanged": unchanged}


@lru_cache(maxsize=1024)
def _pattern(pattern):
    pattern = pattern.replace("\\", "/")
    if pattern.startswith("./"):
        pattern = pattern[2:]
    # Compile once; optional directory prefixes avoid recursive glob expansion.
    parts = [fnmatch.translate(part).removesuffix("\\Z").removesuffix("\\z")
             for part in pattern.split("**/")]
    return pattern, re.compile("(?:.*/)?".join(parts) + "\\Z")


def matches(path, pattern):
    normalized, compiled = _pattern(pattern)
    return path.startswith(normalized) if normalized.endswith("/") else compiled.fullmatch(path) is not None


def suppress(items, patterns):
    active, suppressed = [], []
    for item in items:
        matched = [p for p in patterns if matches(item["file"], p)]
        if matched:
            suppressed.append({**item, "matched_patterns": matched})
        else:
            active.append(item)
    return {"active": active, "suppressed": suppressed}


def check_thresholds(items, limits):
    counts = {level: 0 for level in ("error", "warning", "note", "none")}
    counts.update(Counter(item["level"] for item in items))
    exceeded = [{"level": level, "count": counts[level], "limit": limit,
                 "reason": f"{level}: {counts[level]} > {limit}"}
                for level, limit in limits.items() if counts[level] > limit]
    return {"passed": not exceeded, "counts": counts, "limits": limits, "exceeded": exceeded}
