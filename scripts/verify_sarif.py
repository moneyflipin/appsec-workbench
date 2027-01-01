"""Offline cross-check against a local, pinned DefectDojo fixture directory."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sast"))
from sast_project.sarif import findings, load_sarif


def verify(folder):
    manifest = json.loads((ROOT / "docs/defectdojo.json").read_text())
    complete, incomplete, total = [], [], Counter()
    for relative, digest in manifest["files"].items():
        path = folder / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Fixture differs from pinned input: {relative}")
        doc = load_sarif(path)
        rows = findings(doc, folder)
        failed = any(call.get("executionSuccessful") is False
                     for run in doc["runs"] for call in run.get("invocations", []))
        (incomplete if failed else complete).append(str(path))
        total.update(item["level"] for item in rows)
        # Compare ordered fields without exporting snippets, URIs or messages.
        js = """
import {parse} from './src/readers.ts';
import {readFileSync} from 'node:fs';
const r=parse(readFileSync(0,'utf8'));
console.log(JSON.stringify([r.incomplete,r.rows.map(x=>[x.rule,x.level,x.message])]));
"""
        output = subprocess.check_output(["node", "--input-type=module", "-e", js],
                                         cwd=ROOT / "frontend", input=path.read_bytes())
        expected = [[r["rule"], r["level"], r["message"]] for r in rows]
        if json.loads(output) != [failed, expected]:
            raise ValueError(f"Reader disagreement: {relative}")
    if total != Counter(error=63, warning=72, note=108) or len(incomplete) != 1:
        raise ValueError("Unexpected record counts")
    command = ["node", str(ROOT / "frontend/sarif-summary.mjs")]
    summary = json.loads(subprocess.check_output([*command, *complete]))
    if summary != dict(reports=21, results=187, error=63, warning=72, note=52, none=0):
        raise ValueError("Unexpected complete report totals")
    for inputs, code in [(complete, 1), (complete + incomplete, 2)]:
        check = subprocess.run([*command, "--fail-on-error", *inputs], capture_output=True)
        if check.returncode != code or (code == 2 and check.stdout):
            raise ValueError("Unexpected gate behavior")
    print("Both readers agree on", sum(total.values()), "records from", len(manifest["files"]), "files")
    print("Accepted for CI", summary)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass the local path of the pinned DefectDojo checkout")
    verify(Path(sys.argv[1]).resolve())
