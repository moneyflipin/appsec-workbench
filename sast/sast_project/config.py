"""Validate TOML before starting any external processes."""

from dataclasses import dataclass
import math
import os
from pathlib import Path
import tomllib


class ConfigError(ValueError):
    pass


def table(value, name, allowed):
    if not isinstance(value, dict):
        raise ConfigError(f"{name}: expected a table")
    unknown = value.keys() - allowed
    if unknown:
        raise ConfigError(f"{name}: unknown keys: {', '.join(sorted(unknown))}")
    return value


def string(value, name):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ConfigError(f"{name}: expected a nonempty string without NUL")
    return value


def strings(value, name, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        raise ConfigError(f"{name}: expected {'a nonempty' if nonempty else 'a'} string array")
    return [string(item, name) for item in value]


def path_patterns(value, name="exclude_paths"):
    patterns = strings(value, name)
    for pattern in patterns:
        if pattern.startswith(("/", "\\")) or ".." in pattern.replace("\\", "/").split("/"):
            raise ConfigError(f"{name} must be project-relative patterns without ..")
    return patterns


@dataclass(frozen=True)
class Config:
    source: Path
    work_dir: Path
    output_dir: Path
    language: str
    build_command: str
    scanners: list[str]
    options: dict
    previous_sarif: Path | None
    previous_work_dir: Path | None
    exclude_paths: list[str]
    thresholds: dict[str, int] | None
    parallel: bool
    ui: dict
    reporting: dict


def cpu_budget():
    """Respect CPU affinity and container quota instead of blindly using host CPUs."""
    count = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            count = min(count, max(1, int(quota) // int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return max(1, count)


def boolean(value, name):
    if type(value) is not bool:
        raise ConfigError(f"{name} must be true or false")
    return value


def load_config(path: Path) -> Config:
    path = path.resolve()
    try:
        with path.open("rb") as stream:
            raw = tomllib.load(stream)
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Cannot read TOML {path}: {exc}") from exc
    table(raw, "config", {"language", "work_dir", "output_dir", "build_command", "sast", "execution", "ui", "reporting"})
    base = path.parent

    def resolve(value, name):
        return (base / string(value, name)).resolve()

    work = resolve(raw.get("work_dir"), "work_dir")
    output = resolve(raw.get("output_dir"), "output_dir")
    if not work.is_dir():
        raise ConfigError(f"work_dir does not exist: {work}")
    language = raw.get("language", "C")
    if language not in ("C", "C++"):
        raise ConfigError("language must be C or C++")
    sast = table(raw.get("sast", {}), "sast", {
        "scanners", "scanner_options", "comparison", "suppression", "thresholds",
    })
    scanners = strings(sast.get("scanners", ["cppcheck", "clangsa"]), "sast.scanners", True)
    if set(scanners) - {"cppcheck", "clangsa"} or len(set(scanners)) != len(scanners):
        raise ConfigError("sast.scanners must contain unique cppcheck/clangsa names")
    build = raw.get("build_command", "")
    if not isinstance(build, str) or "\0" in build:
        raise ConfigError("build_command must be a string without NUL")
    if "clangsa" in scanners and not build.strip():
        raise ConfigError("clangsa requires a nonempty build_command")
    options = table(sast.get("scanner_options", {}), "scanner_options", {"cppcheck", "clangsa"})
    validated = {}
    for name in ("cppcheck", "clangsa"):
        allowed = {"executable", "timeout", "extra_args", "env"}
        if name == "cppcheck":
            allowed |= {"paths", "enable", "jobs", "include_dirs", "defines", "undefines", "standard",
                        "platform", "inconclusive", "force", "max_configs", "project", "cache_dir"}
        opt = dict(table(options.get(name, {}), name, allowed))
        executable = string(opt.get("executable", "cppcheck" if name == "cppcheck" else "scan-build"), f"{name}.executable")
        if "/" in executable:
            executable = str((base / executable).resolve())
        opt["executable"] = executable
        timeout = opt.get("timeout", 600)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ConfigError(f"{name}.timeout must be a finite positive number")
        opt["timeout"] = timeout
        opt["extra_args"] = strings(opt.get("extra_args", []), f"{name}.extra_args")
        protected = ("--output", "--xml", "--template", "--error-exitcode", "--sarif") if name == "cppcheck" else ("-o", "-sarif", "-plist", "-html", "--status-bugs")
        if any(arg.startswith(protected) for arg in opt["extra_args"]):
            raise ConfigError(f"{name}.extra_args cannot override managed output or exit-code options")
        environment = opt.get("env", {})
        if not isinstance(environment, dict) or any(not isinstance(v, str) or "\0" in v or "=" in k or "\0" in k or not k for k, v in environment.items()):
            raise ConfigError(f"{name}.env must map environment variable names to strings")
        opt["env"] = environment
        if name == "cppcheck":
            if "project" in opt and "paths" in opt:
                raise ConfigError("cppcheck.project and cppcheck.paths are mutually exclusive")
            if "project" in opt:
                project = (work / string(opt["project"], "cppcheck.project")).resolve()
                if not project.is_file():
                    raise ConfigError(f"Compilation database/project does not exist: {project}")
                opt["project"] = str(project)
            paths = strings(opt.get("paths", [] if "project" in opt else ["."]), "cppcheck.paths", "project" not in opt)
            for item in paths:
                candidate = (work / item).resolve()
                if Path(item).is_absolute() or not candidate.is_relative_to(work) or not candidate.exists():
                    raise ConfigError(f"cppcheck.paths must exist inside work_dir: {item}")
            opt["paths"] = paths
            opt["enable"] = strings(opt.get("enable", ["warning", "performance"]), "cppcheck.enable")
            choices = {"all", "warning", "style", "performance", "portability", "information", "unusedFunction", "missingInclude"}
            if set(opt["enable"]) - choices:
                raise ConfigError("cppcheck.enable contains an unknown check category")
            jobs = opt.get("jobs", 1)
            if jobs == "auto":
                jobs = cpu_budget()
            if type(jobs) is not int or jobs < 1:
                raise ConfigError('cppcheck.jobs must be a positive integer or "auto"')
            opt["jobs"] = jobs
            for key in ("include_dirs", "defines", "undefines"):
                opt[key] = strings(opt.get(key, []), f"cppcheck.{key}")
            opt["include_dirs"] = [str((work / item).resolve()) for item in opt["include_dirs"]]
            for key in ("standard", "platform"):
                if key in opt:
                    string(opt[key], f"cppcheck.{key}")
            for key in ("inconclusive", "force"):
                opt[key] = boolean(opt.get(key, False), f"cppcheck.{key}")
            if "max_configs" in opt and (type(opt["max_configs"]) is not int or opt["max_configs"] < 1):
                raise ConfigError("cppcheck.max_configs must be a positive integer")
            if "cache_dir" in opt:
                opt["cache_dir"] = str(resolve(opt["cache_dir"], "cppcheck.cache_dir"))
        validated[name] = opt
    comparison = table(sast.get("comparison", {}), "comparison", {"previous_sarif", "previous_work_dir"})
    previous = resolve(comparison["previous_sarif"], "previous_sarif") if "previous_sarif" in comparison else None
    previous_work = resolve(comparison["previous_work_dir"], "previous_work_dir") if "previous_work_dir" in comparison else None
    if previous_work and not previous:
        raise ConfigError("previous_work_dir requires previous_sarif")
    suppression = table(sast.get("suppression", {}), "suppression", {"exclude_paths"})
    excludes = path_patterns(suppression.get("exclude_paths", []))
    thresholds = None
    if "thresholds" in sast:
        thresholds = table(sast["thresholds"], "thresholds", {"error", "warning", "note", "none"})
        if any(type(v) is not int or v < 0 for v in thresholds.values()):
            raise ConfigError("thresholds must be nonnegative integers")
    if "cppcheck" not in scanners and (previous or excludes or thresholds is not None):
        raise ConfigError("comparison, suppression and thresholds require cppcheck")
    execution = table(raw.get("execution", {}), "execution", {"parallel"})
    parallel = boolean(execution.get("parallel", False), "execution.parallel")
    ui = dict(table(raw.get("ui", {}), "ui", {"theme", "art", "color", "unicode", "banner", "progress", "max_findings"}))
    ui.setdefault("theme", "ocean")
    ui.setdefault("art", "sentinel")
    ui.setdefault("color", "auto")
    if ui["theme"] not in ("ocean", "ember", "mono") or ui["color"] not in ("auto", "always", "never"):
        raise ConfigError("ui.theme: ocean/ember/mono; ui.color: auto/always/never")
    if ui["art"] not in ("sentinel", "robot", "shield"):
        raise ConfigError("ui.art: sentinel/robot/shield")
    for key in ("unicode", "banner", "progress"):
        ui[key] = boolean(ui.get(key, True), f"ui.{key}")
    ui.setdefault("max_findings", 8)
    if type(ui["max_findings"]) is not int or ui["max_findings"] < 0:
        raise ConfigError("ui.max_findings must be a nonnegative integer")
    reporting = dict(table(raw.get("reporting", {}), "reporting", {"html"}))
    reporting["html"] = boolean(reporting.get("html", True), "reporting.html")
    return Config(path, work, output, language, build, scanners, validated,
                  previous, previous_work, excludes, thresholds, parallel, ui, reporting)
