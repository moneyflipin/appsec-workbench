"""Human-friendly terminal commands and clean JSON interfaces for CI."""

import argparse
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import uuid

from . import __version__
from .config import ConfigError, cpu_budget, load_config, path_patterns
from .engine import scan
from .reporting import html_report, read_saved
from .sarif import SarifError, compare, findings, load_sarif, matches, write_json
from .ui import Console


def _ui_options(parser):
    hidden = argparse.SUPPRESS
    parser.add_argument("--plain", action="store_true", default=hidden, help="Plain ASCII output without animation or colors")
    parser.add_argument("--ascii", action="store_true", default=hidden, help="Use ASCII borders and symbols")
    parser.add_argument("--color", choices=("auto", "always", "never"), default=hidden, help="ANSI color policy (respects NO_COLOR)")
    parser.add_argument("--no-color", dest="color", action="store_const", const="never", default=hidden, help="Disable colors")
    parser.add_argument("--theme", choices=("ocean", "ember", "mono"), default=hidden, help="Terminal color theme")
    parser.add_argument("--art", choices=("sentinel", "robot", "shield"), default=hidden, help="ASCII banner drawing")
    banner = parser.add_mutually_exclusive_group()
    banner.add_argument("--banner", action="store_true", default=hidden, help="Show the ASCII banner even when piped")
    banner.add_argument("--no-banner", action="store_true", default=hidden, help="Hide the banner")
    parser.add_argument("--no-progress", action="store_true", default=hidden, help="Disable the live spinner")
    parser.add_argument("--quiet", "-q", action="store_true", default=hidden, help="Suppress human-readable output")
    parser.add_argument("--json", action="store_true", default=hidden, help="Write one JSON document to stdout, without decoration")
    parser.add_argument("--verbose", "-v", action="store_true", default=hidden, help="Show exact commands and failure log tails")


def _console(args, settings=None):
    settings = dict(settings or {})
    for key in ("color", "theme", "art"):
        if hasattr(args, key):
            settings[key] = getattr(args, key)
    if getattr(args, "ascii", False):
        settings["unicode"] = False
    if getattr(args, "no_banner", False):
        settings["banner"] = False
    if getattr(args, "no_progress", False):
        settings["progress"] = False
    return Console(settings, plain=getattr(args, "plain", False), quiet=getattr(args, "quiet", False),
                   json_mode=getattr(args, "json", False), verbose=getattr(args, "verbose", False),
                   force_banner=getattr(args, "banner", False))


def _emit(args, value):
    if getattr(args, "json", False):
        print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _positive(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def _timeout(value):
    import math
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a finite positive number")
    return number


def _threshold(value):
    try:
        level, limit = value.split("=", 1)
        limit = int(limit)
        if level not in ("error", "warning", "note", "none") or limit < 0:
            raise ValueError
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected LEVEL=N, e.g. error=0, with N >= 0") from exc
    return level, limit


def _scan_config(args):
    config = load_config(args.config)
    options = deepcopy(config.options)
    if args.jobs is not None:
        options["cppcheck"]["jobs"] = cpu_budget() if args.jobs == "auto" else args.jobs
    if args.timeout is not None:
        for opt in options.values():
            opt["timeout"] = args.timeout
    output = args.output.resolve() if args.output else config.output_dir
    if args.new_run:
        output /= datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    thresholds = dict(config.thresholds or {}) if args.threshold else config.thresholds
    if args.threshold:
        thresholds.update(dict(args.threshold))
    scanners = args.scanner or config.scanners
    if len(set(scanners)) != len(scanners):
        raise ConfigError("--scanner values must be unique")
    previous = args.baseline.resolve() if args.baseline else config.previous_sarif
    excludes = config.exclude_paths + path_patterns(args.exclude or [])
    if "cppcheck" not in scanners and (previous or excludes or thresholds is not None):
        raise ConfigError("Cppcheck policies require --scanner cppcheck")
    if "clangsa" in scanners and not config.build_command.strip():
        raise ConfigError("clangsa requires build_command in the configuration")
    return replace(config, options=options, output_dir=output, scanners=scanners,
                   parallel=args.parallel if args.parallel is not None else config.parallel,
                   previous_sarif=previous, previous_work_dir=args.baseline_root.resolve() if args.baseline_root else config.previous_work_dir,
                   thresholds=thresholds, exclude_paths=excludes,
                   reporting={"html": False} if args.no_html else config.reporting)


def _probe(name, executable, *, feature=None, env=None):
    environment = {**os.environ, **(env or {})}
    found = shutil.which(executable, path=environment.get("PATH"))
    if not found:
        return {"name": name, "status": "missing", "detail": f"Not found: {executable}"}
    try:
        help_result = subprocess.run([found, "--help"], capture_output=True, text=True,
                                     timeout=10, env=environment)
        help_text = help_result.stdout + help_result.stderr
        if feature and feature not in help_text:
            return {"name": name, "status": "unsupported", "detail": f"{found}: missing {feature}"}
        detail = str(Path(found).resolve())
        if name != "scan-build":
            version = subprocess.run([found, "--version"], capture_output=True, text=True,
                                     timeout=10, env=environment)
            lines = (version.stdout + version.stderr).splitlines()
            if lines:
                detail = lines[0]
        return {"name": name, "status": "ready", "detail": detail}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": name, "status": "error", "detail": str(exc)}


def _doctor(args, console):
    config = load_config(args.config) if args.config else None
    options = config.options if config else {"cppcheck": {"executable": "cppcheck"}, "clangsa": {"executable": "scan-build"}}
    scanners = config.scanners if config else ["cppcheck", "clangsa"]
    checks = [{"name": "Python", "status": "ready", "detail": sys.version.split()[0]},
              {"name": "CPU budget", "status": "ready", "detail": f"{cpu_budget()} worker(s)"}]
    for name in scanners:
        opt = options[name]
        checks.append(_probe("cppcheck" if name == "cppcheck" else "scan-build", opt["executable"],
                             feature="--output-format" if name == "cppcheck" else "-sarif", env=opt.get("env")))
    if "clangsa" in scanners:
        checks.extend(_probe(name, name) for name in ("clang", "make"))
    ok = all(check["status"] == "ready" for check in checks)
    console.banner()
    console.heading("ENVIRONMENT DOCTOR")
    console.table(["CHECK", "STATUS", "DETAIL"], [[c["name"], c["status"], c["detail"]] for c in checks])
    console.line("  Ready to scan." if ok else "  Install/configure the missing tools before scanning.", "good" if ok else "bad")
    result = {"passed": ok, "checks": checks}
    _emit(args, result)
    return 0 if ok else 2


def _init(args, console):
    path = args.output.resolve()
    work = os.path.relpath(args.work_dir.resolve(), path.parent)
    scanners = '["cppcheck", "clangsa"]' if args.both else '["cppcheck"]'
    text = f'''# SAST Sentinel — edit paths and build steps for your project.
language = "C"
work_dir = {json.dumps(work)}
output_dir = "./reports"
'''
    if args.both:
        text += '''build_command = """
# Add ./configure or cmake preparation here if needed.
make clean
make -j2
"""
'''
    text += f'\n[sast]\nscanners = {scanners}\n\n[sast.scanner_options.cppcheck]\ntimeout = 120\npaths = ["."]\nenable = ["warning", "performance"]\njobs = "auto"\n'
    if args.profile != "minimal":
        text += '''# Paths below are relative to this config (cache) or work_dir (includes).
cache_dir = "./.sast-cache"
include_dirs = []
defines = []
undefines = []
inconclusive = false
force = false
# standard = "c11"
# platform = "unix64"
# extra_args = ["--check-level=exhaustive"]
# project = "compile_commands.json" # Remove paths when using project.

[sast.suppression]
exclude_paths = ["vendor/", "**/generated_*.c"]

[sast.thresholds]
error = 0
warning = 5

# Enable comparison once you have a baseline report:
# [sast.comparison]
# previous_sarif = "reports/BASELINE/cppcheck/report.sarif"

[execution]
parallel = false

[ui]
theme = "ocean"
art = "sentinel"
color = "auto"
unicode = true
banner = true
progress = true
max_findings = 8

[reporting]
html = true
'''
    if args.both:
        text += '\n[sast.scanner_options.clangsa]\ntimeout = 600\n# extra_args = ["-enable-checker", "security.insecureAPI.strcpy"]\n'
    if args.profile == "ci":
        text = text.replace('color = "auto"', 'color = "never"').replace("banner = true", "banner = false").replace("progress = true", "progress = false")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(text)
    except FileExistsError as exc:
        raise ConfigError(f"Refusing to overwrite {path}; choose a new --output") from exc
    console.banner()
    console.line(f"  Created {path}", "good")
    console.line(f"  Next: python3 -m sast_project doctor {path}")
    console.line(f"        python3 -m sast_project scan {path} --new-run")
    _emit(args, {"config": str(path), "profile": args.profile})
    return 0


def _report(args, console):
    summary, items = read_saved(args.path)
    suppressed = []
    suppression = Path(summary["summary_path"]).parent / "suppression.json"
    if suppression.exists():
        try:
            filtered = json.loads(suppression.read_text())
            items, suppressed = filtered["active"], filtered["suppressed"]
            if not isinstance(items, list) or not isinstance(suppressed, list) or any(not isinstance(item, dict) or not {"rule", "file", "line", "message", "level"} <= item.keys() for item in [*items, *suppressed]):
                raise ValueError("expected active/suppressed finding arrays")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SarifError(f"Invalid suppression report: {exc}") from exc
    def selected(item):
        return ((not args.level or item["level"] == args.level)
                and (not args.rule or matches(item["rule"], args.rule))
                and (not args.path_glob or matches(item["file"], args.path_glob)))

    items = list(filter(selected, items))
    suppressed = list(filter(selected, suppressed))
    if args.limit is not None:
        console.settings["max_findings"] = args.limit
    console.banner()
    console.summary(summary, items)
    if args.html:
        if args.html.suffix.lower() != ".html":
            raise ConfigError("--html output must use the .html extension")
        html_report(args.html.resolve(), summary, items, suppressed)
        console.line(f"  Exported {args.html.resolve()}", "good")
    _emit(args, {"summary": summary, "findings": items, "suppressed": suppressed})
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="SAST // SENTINEL — static analysis control room",
                                     epilog="Quick start: init → doctor → scan --new-run → report",
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    target = f" ({os.environ['SAST_TARGET']})" if os.environ.get("SAST_TARGET") else ""
    parser.add_argument("--version", action="version", version=f"sast-project {__version__}{target}")
    _ui_options(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("scan", help="Run analyzers and all configured SARIF policies")
    run.add_argument("config", type=Path)
    run.add_argument("--output", "-o", type=Path, help="Override output directory (relative to the terminal cwd)")
    run.add_argument("--new-run", action="store_true", help="Create a unique timestamped subdirectory without overwriting evidence")
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--parallel", dest="parallel", action="store_true", default=None, help="Run independent analyzers concurrently")
    mode.add_argument("--sequential", dest="parallel", action="store_false", help="Run analyzers one at a time")
    run.add_argument("--jobs", type=lambda value: value if value == "auto" else _positive(value), metavar="N|auto", help="Override Cppcheck worker count")
    run.add_argument("--timeout", type=_timeout, help="Override timeout for each analyzer, in seconds")
    run.add_argument("--scanner", action="append", choices=("cppcheck", "clangsa"), help="Select scanners; repeat to select both")
    run.add_argument("--baseline", type=Path, help="Previous Cppcheck SARIF (relative to cwd)")
    run.add_argument("--baseline-root", type=Path, help="Source root for absolute paths in the previous report")
    run.add_argument("--exclude", action="append", metavar="GLOB", help="Append a post-analysis path suppression")
    run.add_argument("--threshold", action="append", type=_threshold, metavar="LEVEL=N", help="Override a severity threshold; repeatable")
    run.add_argument("--no-html", action="store_true", help="Skip HTML report generation")
    init = sub.add_parser("init", help="Generate an annotated configuration without overwriting files")
    init.add_argument("--output", "-o", type=Path, default=Path("sast.toml"))
    init.add_argument("--work-dir", type=Path, default=Path("."))
    init.add_argument("--profile", choices=("minimal", "full", "ci"), default="full")
    init.add_argument("--both", action="store_true", help="Include Clang SA and a build script template")
    doctor = sub.add_parser("doctor", help="Check executable availability and SARIF support")
    doctor.add_argument("config", type=Path, nargs="?")
    validate = sub.add_parser("validate", help="Validate TOML and show effective settings without running tools")
    validate.add_argument("config", type=Path)
    report = sub.add_parser("report", help="Inspect a saved run; optionally export portable HTML")
    report.add_argument("path", type=Path, help="Run directory or summary.json")
    report.add_argument("--html", type=Path, help="Export a self-contained searchable report")
    report.add_argument("--level", choices=("error", "warning", "note", "none"))
    report.add_argument("--rule", help="Filter rule IDs by glob")
    report.add_argument("--path", dest="path_glob", help="Filter paths by glob")
    report.add_argument("--limit", type=_positive, help="Number of findings to print")
    diff = sub.add_parser("compare", help="Compare two SARIF files without rerunning an analyzer")
    diff.add_argument("previous", type=Path)
    diff.add_argument("current", type=Path)
    diff.add_argument("--root", type=Path, default=Path.cwd(), help="Current source root for absolute SARIF paths")
    diff.add_argument("--previous-root", type=Path, help="Previous source root (defaults to --root)")
    diff.add_argument("--output", "-o", type=Path, help="Save comparison JSON")
    for command in (run, init, doctor, validate, report, diff):
        _ui_options(command)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    console = _console(args)
    previous_sigterm = None
    if threading.current_thread() is threading.main_thread():
        previous_sigterm = signal.getsignal(signal.SIGTERM)

        def terminate(signum, frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, terminate)
    try:
        if args.command == "scan":
            config = _scan_config(args)
            console = _console(args, config.ui)
            config = replace(config, ui=console.settings)
            result = scan(config, console)
            _emit(args, result)
            return result["exit_code"]
        if args.command == "init":
            return _init(args, console)
        if args.command == "doctor":
            return _doctor(args, console)
        if args.command == "validate":
            config = load_config(args.config)
            console.banner()
            console.line(f"  Configuration valid: {config.source}", "good")
            console.table(["SETTING", "VALUE"], [["Work directory", config.work_dir], ["Output directory", config.output_dir],
                                                    ["Scanners", ", ".join(config.scanners)], ["Execution", "parallel" if config.parallel else "sequential"],
                                                    ["Cppcheck workers", config.options["cppcheck"]["jobs"]]])
            _emit(args, asdict(config))
            return 0
        if args.command == "report":
            return _report(args, console)
        if args.command == "compare":
            previous = load_sarif(args.previous, for_comparison=True)
            current = load_sarif(args.current, for_comparison=True)
            if previous["runs"] and not current["runs"]:
                raise SarifError("Empty current run list cannot establish resolution")
            old = findings(previous, (args.previous_root or args.root).resolve())
            new = findings(current, args.root.resolve())
            result = compare(old, new)
            if args.output:
                if args.output.exists():
                    raise ConfigError(f"Refusing to overwrite {args.output}")
                write_json(args.output.resolve(), result)
            console.banner()
            console.heading("BASELINE COMPARISON")
            console.table(["NEW", "RESOLVED", "UNCHANGED"], [[len(result[k]) for k in ("new", "resolved", "unchanged")]])
            _emit(args, result)
            return 0
    except (ConfigError, SarifError, OSError) as exc:
        console.clear()
        if getattr(args, "json", False):
            _emit(args, {"error": str(exc), "exit_code": 2})
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        console.clear()
        if getattr(args, "json", False):
            _emit(args, {"error": "Interrupted", "exit_code": 130})
        else:
            print("Interrupted", file=sys.stderr)
        return 130
    finally:
        if previous_sigterm is not None:
            signal.signal(signal.SIGTERM, previous_sigterm)
