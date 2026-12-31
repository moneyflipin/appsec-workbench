"""Portable saved-run reading and a self-contained, searchable HTML report."""

from html import escape
from itertools import chain
import json
from pathlib import Path

from .sarif import SarifError, findings, load_sarif, write_text


def read_saved(path):
    path = path / "summary.json" if path.is_dir() else path
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not isinstance(summary.get("scanners"), dict):
            raise ValueError("expected a scan summary with scanners")
        if not isinstance(summary.get("policies", {}), dict) or any(not isinstance(p, dict) for p in summary.get("policies", {}).values()):
            raise ValueError("policies must contain objects")
        if summary.get("exit_code") is not None and type(summary["exit_code"]) is not int:
            raise ValueError("exit_code must be an integer or null")
        # Resolve archived reports beside the summary even if their original absolute
        # paths referred to a container or a different checkout.
        items = []
        for name, state in summary["scanners"].items():
            if not isinstance(state, dict):
                raise ValueError("scanner state must be an object")
            if state.get("status") == "success" and name == "cppcheck":
                report = path.parent / name / "report.sarif"
                if not report.exists():
                    report = Path(state["report"])
                items = findings(load_sarif(report), Path(summary.get("work_dir", ".")))
        summary["summary_path"] = str(path.resolve())
        summary.setdefault("duration_seconds", round(sum(state.get("duration_seconds", 0) for state in summary["scanners"].values()), 3))
        html = path.parent / "report.html"
        if html.exists():
            summary["html_report"] = str(html.resolve())
        return summary, items
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise SarifError(f"Cannot read saved run {path}: {exc}") from exc


def html_report(path, summary, active, suppressed=()):
    e = lambda value: escape(str(value), quote=True)
    total = len(active)
    scanners = "".join(f'<tr><td>{e(name)}</td><td>{e(s["status"])}</td><td>{e(s.get("findings", "—"))}</td><td>{e(s.get("duration_seconds", 0))}s</td></tr>'
                       for name, s in summary.get("scanners", {}).items())
    rows = []
    for item, status in chain(((i, "active") for i in active), ((i, "suppressed") for i in suppressed)):
        search = " ".join(str(item.get(k, "")) for k in ("rule", "file", "message")).lower()
        rows.append(f'<tr class="finding" data-level="{e(item["level"])}" data-search="{e(search)}" data-status="{status}"><td><span class="level {e(item["level"])}">{e(item["level"])}</span></td><td>{e(item["rule"])}</td><td>{e(item["file"])}:{e(item["line"] or "—")}</td><td>{e(item["message"])}</td><td>{status}</td></tr>')
    policies = []
    for name, policy in summary.get("policies", {}).items():
        if name == "comparison" and policy.get("status") == "success":
            detail = f'+{policy["new"]} new / −{policy["resolved"]} resolved / {policy["unchanged"]} unchanged'
        elif name == "suppression" and policy.get("status") == "success":
            detail = f'{policy["active"]} active / {policy["suppressed"]} suppressed'
        elif name == "thresholds" and "passed" in policy:
            detail = "PASS" if policy["passed"] else "; ".join(x["reason"] for x in policy["exceeded"])
        else:
            detail = policy.get("error", policy.get("reason", policy.get("status", "")))
        policies.append(f'<article><h3>{e(name)}</h3><p>{e(detail)}</p></article>')
    errors = "".join(f'<p class="issue">{e(name)}: {e(s["error"])}</p>' for name, s in summary.get("scanners", {}).items() if s.get("error"))
    code = summary.get("exit_code", 0)
    state = {0: "Complete", 1: "Gate failed", 2: "Analysis error", 130: "Interrupted"}.get(code, "In progress")
    document = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SAST Sentinel · Scan report</title><style>
:root{color-scheme:dark;font-family:ui-sans-serif,system-ui,sans-serif;background:#0a111b;color:#d7e5ed}*{box-sizing:border-box}body{margin:0}main{max-width:1380px;margin:auto;padding:48px 28px}header{display:flex;justify-content:space-between;gap:24px;align-items:start;border-bottom:1px solid #263544;padding-bottom:32px}.eyebrow{letter-spacing:.22em;font-size:12px;color:#67d9e9}h1{font-size:clamp(32px,5vw,58px);letter-spacing:-.05em;margin:12px 0}p{color:#9ab1c2;line-height:1.6;overflow-wrap:anywhere}.badge{padding:10px 16px;border:1px solid #3d6972;border-radius:24px;color:#7ce0cc;white-space:nowrap}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:28px 0}article{background:#111d2a;border:1px solid #253849;border-radius:12px;padding:18px}article h3{margin:0;text-transform:uppercase;font-size:11px;letter-spacing:.15em;color:#84a4b8}article p{margin-bottom:0}strong{font-size:36px;color:#f2f7fa}h2{font-size:20px;margin:36px 0 18px}.table-wrap{overflow:auto;border:1px solid #263847;border-radius:10px}table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}th{color:#84a4b8;font-size:11px;text-transform:uppercase;letter-spacing:.08em;background:#101c29}td,th{padding:14px 16px;border-bottom:1px solid #1b2b3a;vertical-align:top}td{overflow-wrap:anywhere}tr:last-child td{border-bottom:0}.level{padding:3px 8px;border-radius:5px;background:#203345;display:inline-block}.error{color:#ffa1aa;background:#38222f}.warning{color:#ffd088;background:#372f22}.note{color:#82daef}.filters{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:16px}input,select{font:inherit;padding:12px;border:1px solid #344b60;border-radius:8px;background:#101c29;color:#d7e5ed}input{flex:1;min-width:220px}.issue{color:#ffa1aa}footer{margin-top:28px;color:#6e879b;font-size:12px}tr[hidden]{display:none}@media print{.filters{display:none}body{background:white;color:black}.table-wrap{overflow:visible}td,th{color:black}header{break-inside:avoid}}
</style><main><header><div><div class="eyebrow">SAST // SENTINEL</div><h1>Scan intelligence.</h1><p>__WORK__</p></div><span class="badge">__STATE__ · exit __CODE__</span></header>
<section class="cards"><article><h3>Active findings</h3><p><strong>__TOTAL__</strong></p></article><article><h3>Suppressed</h3><p><strong>__SUPPRESSED__</strong></p></article><article><h3>Wall time</h3><p><strong>__TIME__s</strong></p></article>__POLICIES__</section>
<h2>Analyzer runs</h2><div class="table-wrap"><table><thead><tr><th>Scanner</th><th>Status</th><th>Findings</th><th>Time</th></tr></thead><tbody>__SCANNERS__</tbody></table></div>__ERRORS__
<h2>Cppcheck findings <span id="count"></span></h2><div class="filters"><input id="search" type="search" aria-label="Search findings" placeholder="Search rule, path or message…"><select id="level" aria-label="Severity"><option value="">All severities</option><option>error</option><option>warning</option><option>note</option><option>none</option></select><select id="status" aria-label="Suppression"><option value="">All findings</option><option>active</option><option>suppressed</option></select></div>
<div class="table-wrap"><table><thead><tr><th>Level</th><th>Rule</th><th>Location</th><th>Message</th><th>Status</th></tr></thead><tbody>__ROWS__</tbody></table></div><footer>Generated locally by SAST Sentinel. Self-contained report · no external resources. __DATE__</footer></main>
<script>const rows=[...document.querySelectorAll('.finding')],search=document.getElementById('search'),level=document.getElementById('level'),status=document.getElementById('status');function filter(){let count=0;const q=search.value.toLowerCase();for(const r of rows){r.hidden=!(r.dataset.search.includes(q)&&(!level.value||r.dataset.level===level.value)&&(!status.value||r.dataset.status===status.value));if(!r.hidden)count++}document.getElementById('count').textContent='('+count+')'}for(const control of [search,level,status])control.addEventListener('input',filter);filter();</script></html>'''
    values = {"WORK": e(summary.get("work_dir", "")), "STATE": e(state), "CODE": e(code), "TOTAL": str(total),
              "SUPPRESSED": str(len(suppressed)), "TIME": str(summary.get("duration_seconds", 0)),
              "POLICIES": "".join(policies), "SCANNERS": scanners, "ERRORS": errors, "ROWS": "".join(rows),
              "DATE": e(summary.get("finished_at", ""))}
    # One-pass substitution avoids interpreting marker-like text inside source messages.
    document = document.replace('.level{', '.level{white-space:nowrap;')
    import re
    document = re.sub(r"__([A-Z]+)__", lambda match: values[match[1]], document)
    write_text(path, document)
