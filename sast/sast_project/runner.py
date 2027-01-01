"""Analyzer processes, bounded concurrency, cancellation and incremental cache locking."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import shlex
import signal
import subprocess
import tempfile
import time

from .sarif import SarifError, findings, load_sarif, merge_sarif, write_json


@dataclass
class ScanResult:
    state: dict
    items: list


def _kill(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def execute(command, cwd, timeout, stdout: Path, stderr: Path, cancel=None, env=None):
    start = time.monotonic()
    state = {"command": command, "command_display": shlex.join(command),
             "cwd": str(cwd), "timeout": timeout,
             "started_at": datetime.now(timezone.utc).isoformat(),
             "stdout": str(stdout), "stderr": str(stderr), "returncode": None}
    with stdout.open("wb") as out, stderr.open("wb") as err:
        try:
            process = subprocess.Popen(command, cwd=cwd, stdout=out, stderr=err,
                                       env={**os.environ, **(env or {})}, start_new_session=True)
            try:
                while process.poll() is None:
                    if cancel is not None and cancel.is_set():
                        _kill(process)
                        state.update(status="cancelled", error="Interrupted by user")
                        break
                    remaining = timeout - (time.monotonic() - start)
                    if remaining <= 0:
                        _kill(process)
                        state.update(status="timeout", error=f"Timeout exceeded: {timeout}s")
                        break
                    try:
                        process.wait(timeout=min(0.15, remaining))
                    except subprocess.TimeoutExpired:
                        pass
                state["returncode"] = process.returncode
                if "status" not in state:
                    state["status"] = "success" if process.returncode == 0 else "failed"
                    if process.returncode:
                        state["error"] = f"Command exited with code {process.returncode}"
            except BaseException:
                _kill(process)
                raise
        except FileNotFoundError as exc:
            state.update(status="missing_program", error=str(exc))
            err.write(str(exc).encode())
        except OSError as exc:
            state.update(status="failed", error=str(exc))
            err.write(str(exc).encode())
    state["duration_seconds"] = round(time.monotonic() - start, 3)
    if state["status"] != "success":
        with stderr.open("rb") as log:
            log.seek(max(0, stderr.stat().st_size - 8192))
            state["stderr_tail"] = log.read().decode("utf-8", errors="replace").splitlines()[-8:]
    return state


@contextmanager
def cache_lock(directory):
    if directory is None:
        yield
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    with (path / ".sast.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"Cppcheck cache is busy: {path}. Choose a separate cache_dir.") from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def cppcheck_command(config, report):
    opt = config.options["cppcheck"]
    command = [opt["executable"], "--output-format=sarif", f"--output-file={report}",
               f"--language={'c' if config.language == 'C' else 'c++'}", f"-j{opt['jobs']}"]
    if opt["enable"]:
        command.append("--enable=" + ",".join(opt["enable"]))
    for key, flag in (("standard", "--std"), ("platform", "--platform"),
                      ("max_configs", "--max-configs"), ("cache_dir", "--cppcheck-build-dir"),
                      ("project", "--project")):
        if key in opt:
            command.append(f"{flag}={opt[key]}")
    for key in ("inconclusive", "force"):
        if opt[key]:
            command.append(f"--{key}")
    for key, flag in (("include_dirs", "-I"), ("defines", "-D"), ("undefines", "-U")):
        command.extend(flag + value for value in opt[key])
    command.extend(opt["extra_args"])
    command.extend("./" + path for path in opt["paths"])
    return command


def run_scanner(config, name, cancel=None):
    directory = config.output_dir / name
    directory.mkdir()
    options = config.options[name]
    stdout, stderr = directory / "stdout.log", directory / "stderr.log"
    report = directory / "report.sarif"
    if cancel is not None and cancel.is_set():
        state = {"status": "cancelled", "error": "Interrupted before starting"}
        write_json(directory / "command.json", state)
        return ScanResult(state, [])
    if name == "cppcheck":
        command = cppcheck_command(config, report)
        with cache_lock(options.get("cache_dir")):
            state = execute(command, config.work_dir, options["timeout"], stdout, stderr, cancel, options["env"])
        state["incremental"] = "cache_dir" in options
    else:
        script = directory / "build.sh"
        script.write_text("#!/bin/sh\nset -eu\n" + config.build_command + "\n", encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="sast-clangsa-") as temporary:
            command = [options["executable"], "-sarif", "-o", temporary,
                       *options["extra_args"], "/bin/sh", str(script)]
            state = execute(command, config.work_dir, options["timeout"], stdout, stderr, cancel, options["env"])
            state["build_script"] = str(script)
            if state["status"] == "failed":
                state["error"] = "scan-build/build failed; see stdout.log and stderr.log"
            if state["status"] == "success":
                try:
                    reports = list(Path(temporary).rglob("*.sarif"))
                    state["source_report_count"] = len(reports)
                    merge_sarif(reports, report)
                except (SarifError, OSError) as exc:
                    state.update(status="invalid_report", error=str(exc))
    items = []
    if state["status"] == "success":
        try:
            comparing = name == "cppcheck" and bool(config.previous_sarif)
            document = load_sarif(report, for_comparison=comparing)
            if comparing and not document["runs"]:
                raise SarifError("Empty current run list cannot establish resolution")
            items = findings(document, config.work_dir)
            state["findings"] = len(items)
            state["report"] = str(report)
        except (SarifError, OSError) as exc:
            state.update(status="invalid_report", error=str(exc))
    write_json(directory / "command.json", state)
    return ScanResult(state, items)
