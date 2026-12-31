"""Small terminal renderer: no dependencies, escape-safe text, TTY-aware animation."""

import os
import re
import shutil
import sys
import time

from . import __version__


ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
THEMES = {"ocean": "38;5;81", "ember": "38;5;214", "mono": "0"}
ART = {
    "sentinel": (r"       /\    ", r"      /::\   ", r"     /:><:\  ", r"    /______\ "),
    "robot": ("    .------. ", "    | o  o | ", "    |  /\\  | ", "   /|______|\\"),
    "shield": ("    /------\\ ", "    |  /\\  | ", "    | /__\\ | ", "    \\______/ "),
}


def clean(value):
    text = ANSI.sub("", str(value))
    return "".join(c if c >= " " and c != "\x7f" else " " for c in text)


class Console:
    def __init__(self, settings=None, *, plain=False, quiet=False, json_mode=False,
                 verbose=False, force_banner=False, stream=None):
        self.stream = stream or sys.stdout
        self.settings = {"theme": "ocean", "art": "sentinel", "color": "auto", "unicode": True,
                         "banner": True, "progress": True, "max_findings": 8, **(settings or {})}
        self.tty = self.stream.isatty() and os.environ.get("TERM") != "dumb"
        self.quiet = quiet or json_mode
        self.verbose = verbose
        self.plain = plain
        encoding = getattr(self.stream, "encoding", None) or "utf-8"
        try:
            "╭─✓⠋".encode(encoding)
            supported = True
        except (UnicodeEncodeError, LookupError):
            supported = False
        self.unicode = self.settings["unicode"] and supported and not plain and self.tty
        color = self.settings["color"]
        self.colors = not plain and self.settings["theme"] != "mono" and color != "never" and (color == "always" or (self.tty and "NO_COLOR" not in os.environ))
        self.banner_on = self.settings["banner"] and not plain and (self.tty or force_banner)
        self.live = self.settings["progress"] and self.tty and not plain and not self.quiet
        self.previous_width = 0
        self.frame = 0
        self.started = time.monotonic()

    def style(self, text, kind="accent"):
        codes = {"accent": THEMES[self.settings["theme"]], "good": "32", "bad": "31", "muted": "2", "warm": "33", "bold": "1"}
        return f"\x1b[{codes[kind]}m{text}\x1b[0m" if self.colors else text

    def line(self, value="", kind=None):
        if self.quiet:
            return
        self.clear()
        text = clean(value)
        print(self.style(text, kind) if kind else text, file=self.stream, flush=True)

    def clear(self):
        if self.previous_width:
            self.stream.write("\r" + " " * self.previous_width + "\r")
            self.stream.flush()
            self.previous_width = 0

    def banner(self):
        if self.banner_on:
            target = "  |  AMD64" if os.environ.get("SAST_TARGET") == "linux-amd64" else ""
            labels = ("S A S T  //  S E N T I N E L", "STATIC ANALYSIS CONTROL ROOM",
                      "Cppcheck + Clang SA", f"SARIF 2.1.0  |  v{__version__}{target}")
            if shutil.get_terminal_size((96, 24)).columns < 60:
                self.line(f"  SAST // SENTINEL  v{__version__}", "accent")
            else:
                for art, label in zip(ART[self.settings["art"]], labels):
                    self.line(art + "   " + label, "accent")
            self.line()

    def heading(self, label):
        width = min(shutil.get_terminal_size((96, 24)).columns, 100)
        rule = "─" if self.unicode else "-"
        self.line(f"{label}  " + rule * max(0, width - len(label) - 3), "accent")

    def event(self, name, state=None):
        if state is None:
            self.line(f"  {'◌' if self.unicode else '>'} {name:<10} queued")
            return
        ok = state["status"] == "success"
        icon = ("✓" if ok else "✗") if self.unicode else ("OK" if ok else "!!")
        duration = state.get("duration_seconds", 0)
        count = f"  {state['findings']} findings" if "findings" in state else ""
        self.line(f"  {icon} {name:<10} {state['status']:<16} {duration:>7.2f}s{count}", "good" if ok else "bad")
        if state.get("error"):
            self.error(state["error"])
        if self.verbose:
            if "command_display" in state:
                self.line("     $ " + state["command_display"], "muted")
            for line in state.get("stderr_tail", []):
                self.line("     " + line, "muted")

    def tick(self, active, completed, total):
        if not self.live:
            return
        frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" if self.unicode else "|/-\\"
        spinner = frames[self.frame % len(frames)]
        self.frame += 1
        width = max(20, shutil.get_terminal_size((96, 24)).columns - 2)
        elapsed = time.monotonic() - self.started
        text = f"  {spinner} {completed}/{total} complete | {', '.join(active)} | {elapsed:.1f}s"
        text = clean(text)[:width]
        self.stream.write("\r" + self.style(text, "accent") + " " * max(0, self.previous_width - len(text)))
        self.stream.flush()
        self.previous_width = len(text)

    def table(self, headers, rows):
        rows = [[clean(x) for x in row] for row in rows]
        widths = [max([len(str(head)), *(len(row[i]) for row in rows)]) for i, head in enumerate(headers)]
        available = max(36, shutil.get_terminal_size((96, 24)).columns - 1)
        while sum(widths) + 3 * len(widths) + 1 > available and max(widths) > 3:
            index = widths.index(max(widths))
            widths[index] -= 1
        clipped = lambda value, width: value if len(value) <= width else value[:width - 1] + ("…" if self.unicode else "~")
        top, sep, bottom, vertical, horizontal = (("╭┬╮", "├┼┤", "╰┴╯", "│", "─") if self.unicode else ("+++", "+++", "+++", "|", "-"))

        def border(chars):
            return chars[0] + chars[1].join(horizontal * (width + 2) for width in widths) + chars[2]

        self.line(border(top), "muted")
        self.line(vertical + vertical.join(f" {clipped(str(head), width):<{width}} " for head, width in zip(headers, widths)) + vertical)
        self.line(border(sep), "muted")
        for row in rows:
            self.line(vertical + vertical.join(f" {clipped(cell, width):<{width}} " for cell, width in zip(row, widths)) + vertical)
        self.line(border(bottom), "muted")

    def error(self, message):
        self.clear()
        if not self.quiet:
            print(self.style("  ! " + clean(message), "bad"), file=self.stream, flush=True)

    def summary(self, summary, items=None):
        self.clear()
        self.heading("RESULTS")
        rows = [[name, state["status"], state.get("findings", "-"), f"{state.get('duration_seconds', 0):.2f}s"]
                for name, state in summary.get("scanners", {}).items()]
        if rows:
            self.table(["SCANNER", "STATUS", "FINDINGS", "TIME"], rows)
        policies = summary.get("policies", {})
        comparison = policies.get("comparison", {})
        if comparison.get("status") == "success":
            self.line(f"  DIFF    +{comparison['new']} new  -{comparison['resolved']} resolved  ={comparison['unchanged']} unchanged", "accent")
        suppression = policies.get("suppression", {})
        if suppression.get("status") == "success":
            self.line(f"  FILTER  {suppression['active']} active / {suppression['suppressed']} suppressed")
        thresholds = policies.get("thresholds", {})
        if "passed" in thresholds:
            self.line(f"  GATE    {'PASS' if thresholds['passed'] else 'FAIL'}", "good" if thresholds["passed"] else "bad")
            for level, limit in thresholds["limits"].items():
                count = thresholds["counts"][level]
                ratio = 1 if limit == 0 and count else min(1, count / max(1, limit))
                fill = round(ratio * 16)
                bar = ("█" if self.unicode else "#") * fill + ("░" if self.unicode else ".") * (16 - fill)
                self.line(f"          {level:<7} [{bar}] {count}/{limit}", "bad" if count > limit else "good")
        for name, policy in policies.items():
            if policy.get("status") == "failed":
                self.error(f"{name}: {policy.get('error', 'failed')}")
        if items and self.settings["max_findings"]:
            self.heading("FINDINGS / CPPCHECK")
            for item in items[:self.settings["max_findings"]]:
                self.line(f"  {item['level'].upper():<7} {item['file']}:{item['line'] or '-'} [{item['rule']}]")
                width = max(30, min(shutil.get_terminal_size((96, 24)).columns - 6, 120))
                self.line("     " + clean(item["message"])[:width], "muted")
            if len(items) > self.settings["max_findings"]:
                self.line(f"  ... {len(items) - self.settings['max_findings']} more in the reports", "muted")
        self.line()
        code = summary.get("exit_code", 0)
        label = {0: "SCAN COMPLETE", 1: "QUALITY GATE FAILED", 2: "SCAN HAS ERRORS", 130: "INTERRUPTED"}.get(code, "FINISHED")
        self.line(f"  {label}  |  exit {code}  |  {summary.get('duration_seconds', 0):.2f}s", "good" if code == 0 else "bad")
        self.line(f"  JSON  {summary.get('summary_path', 'summary.json')}", "muted")
        if summary.get("html_report"):
            self.line(f"  HTML  {summary['html_report']}", "muted")
