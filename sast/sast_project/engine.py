"""Run lifecycle independent of terminal rendering and machine-readable output."""

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time

from . import __version__
from .config import ConfigError
from .reporting import html_report
from .runner import ScanResult, run_scanner
from .sarif import SarifError, check_thresholds, compare, findings, load_sarif, suppress, write_json


def _now():
    return datetime.now(timezone.utc).isoformat()


def scan(config, console):
    started = time.monotonic()
    output = config.output_dir
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ConfigError(f"output_dir must be new or empty: {output}. Use --new-run or --output DIR.")
    output.mkdir(parents=True, exist_ok=True)
    marker = output / ".run.lock"
    try:
        with marker.open("x"):
            pass
    except FileExistsError as exc:
        raise ConfigError(f"Another scan already claimed {output}") from exc
    summary = {"schema_version": 1, "version": __version__, "config": str(config.source),
               "work_dir": str(config.work_dir), "started_at": _now(),
               "execution": "parallel" if config.parallel else "sequential",
               "scanners": {name: {"status": "pending"} for name in config.scanners},
               "policies": {}, "exit_code": None, "summary_path": str(output / "summary.json")}
    (output / "config.toml").write_bytes(config.source.read_bytes())
    write_json(output / "effective.json", json.loads(json.dumps(asdict(config), default=str)))
    write_json(output / "summary.json", summary)
    console.banner()
    console.heading("MISSION")
    console.line(f"  Project   {config.work_dir}")
    console.line(f"  Mode      {summary['execution']} / {len(config.scanners)} scanner(s)")
    console.line(f"  Output    {output}")
    console.line()
    console.heading("ANALYZERS")
    for name in config.scanners:
        console.event(name)
    cancel = threading.Event()
    results = {}
    executor = ThreadPoolExecutor(max_workers=len(config.scanners) if config.parallel else 1,
                                  thread_name_prefix="sast")
    futures = {executor.submit(run_scanner, config, name, cancel): name for name in config.scanners}
    pending = set(futures)
    interrupted = False
    try:
        while pending:
            done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            for future in done:
                name = futures[future]
                try:
                    result = future.result()
                except (OSError, ValueError) as exc:
                    result = ScanResult({"status": "failed", "error": str(exc)}, [])
                results[name] = result
                summary["scanners"][name] = result.state
                console.event(name, result.state)
                write_json(output / "summary.json", summary)
            console.tick([futures[f] for f in futures if f in pending and f.running()],
                         len(results), len(config.scanners))
    except KeyboardInterrupt:
        interrupted = True
        cancel.set()
        console.clear()
        console.line("  Stopping analyzer process groups...", "warm")
    except BaseException:
        cancel.set()
        raise
    finally:
        executor.shutdown(wait=True)
        # Collect all cancelled/completed workers before persisting the final summary.
        for future, name in futures.items():
            if name not in results:
                try:
                    results[name] = future.result()
                except (OSError, ValueError) as exc:
                    results[name] = ScanResult({"status": "failed", "error": str(exc)}, [])
        summary["scanners"] = {name: results[name].state for name in config.scanners}
        console.clear()
    summary["exit_code"] = 130 if interrupted else (2 if any(r.state["status"] != "success" for r in results.values()) else 0)
    cppcheck = results.get("cppcheck")
    active, suppressed = [], []
    if cppcheck and cppcheck.state["status"] == "success" and not interrupted:
        items = cppcheck.items  # Parsed once in the worker, reused by every policy and renderer.
        filtered = suppress(items, config.exclude_paths)
        active, suppressed = filtered["active"], filtered["suppressed"]
        destination = output / "suppression.json"
        write_json(destination, filtered)
        summary["policies"]["suppression"] = {"status": "success", "report": str(destination),
                                                "active": len(active), "suppressed": len(suppressed)}
        if config.previous_sarif:
            try:
                previous = load_sarif(config.previous_sarif, for_comparison=True)
                old = findings(previous, config.previous_work_dir or config.work_dir)
                compared = compare(old, items)
                destination = output / "comparison.json"
                write_json(destination, compared)
                summary["policies"]["comparison"] = {"status": "success", "report": str(destination),
                                                       **{key: len(value) for key, value in compared.items()}}
            except SarifError as exc:
                summary["policies"]["comparison"] = {"status": "failed", "error": str(exc)}
                summary["exit_code"] = 2
        if config.thresholds is not None:
            result = check_thresholds(active, config.thresholds)
            destination = output / "thresholds.json"
            write_json(destination, result)
            summary["policies"]["thresholds"] = {"status": "passed" if result["passed"] else "exceeded", "report": str(destination), **result}
            if not result["passed"] and summary["exit_code"] == 0:
                summary["exit_code"] = 1
    else:
        for name, enabled in (("comparison", config.previous_sarif is not None),
                              ("suppression", "cppcheck" in config.scanners),
                              ("thresholds", config.thresholds is not None)):
            if enabled:
                summary["policies"][name] = {"status": "skipped", "reason": "Interrupted" if interrupted else "Cppcheck did not produce a successful report"}
    summary["finished_at"] = _now()
    summary["duration_seconds"] = round(time.monotonic() - started, 3)
    if config.reporting["html"]:
        destination = output / "report.html"
        summary["html_report"] = str(destination)
        html_report(destination, summary, active, suppressed)
    write_json(output / "summary.json", summary)
    marker.unlink(missing_ok=True)
    console.summary(summary, active)
    return summary
