"""Integration checks for summaries produced by scripts/check_examples.sh."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from backend.app import create_app


def main():
    sast = Path("sast/artifacts/demo-before")
    dast, = Path("dast/artifacts/compare").glob("*/summary.json")
    sentinel = json.loads((sast / "summary.json").read_text())
    workbench = json.loads(dast.read_text())
    assert (sast / "preview.html").stat().st_size > 0
    findings = json.loads((sast / "suppression.json").read_text())["active"]
    assert any(item["rule"] == "arrayIndexOutOfBounds" for item in findings), findings
    assert workbench["status"] == "ok" and workbench["input_used"] == 3
    assert int(workbench["fuzzer_stats"]["execs_done"]) > 0
    raw = (dast.parent / "out/default/fuzzer_stats").read_text().splitlines()
    counters = {line.partition(":")[0].strip(): line.partition(":")[2].strip() for line in raw}
    for key in ("execs_done", "edges_found"):
        assert workbench["fuzzer_stats"][key] == counters[key], key
    for stage in ("build", "fuzzing"):
        assert (dast.parent / "screenshots" / f"{stage}.png").read_bytes().startswith(b"\x89PNG")
    after = Path("sast/artifacts/demo-exceeded")
    changed = json.loads((after / "summary.json").read_text())
    new_items = json.loads((after / "suppression.json").read_text())
    diff = changed["policies"]["comparison"]
    assert diff["resolved"] >= 1 and diff["new"] >= 1
    assert diff["unchanged"] + diff["resolved"] == len(findings)
    assert diff["unchanged"] + diff["new"] == len(new_items["active"]) + len(new_items["suppressed"])
    assert len(new_items["suppressed"]) == 1
    levels = Counter(item["level"] for item in new_items["active"])
    threshold = changed["policies"]["thresholds"]
    assert Counter(threshold["counts"]) == levels
    assert levels["error"] > threshold["limits"]["error"]
    print("SAST delta", {k: diff[k] for k in ("new", "resolved", "unchanged")}, "active", dict(levels))
    assert changed["exit_code"] == 1 and changed["policies"]["thresholds"]["passed"] is False
    with TemporaryDirectory() as tmp, TestClient(
        create_app(Path(tmp) / "check.db"), base_url="http://localhost"
    ) as client:
        for report in (sentinel, workbench):
            path = "/api/v1/runs?project=examples"
            result = client.post(path, json=report)
            assert result.status_code == 201, result.text
            assert client.post(path, json=report).status_code == 200
        records = client.get("/api/v1/runs?project=examples").json()["items"]
        assert [row["kind"] for row in records] == ["dast", "sast"]
        assert records[0]["summary"]["fuzzer_stats"]["execs_done"] == int(workbench["fuzzer_stats"]["execs_done"])
        assert records[1]["summary"]["policies"]["suppression"]["active"] == len(findings)
        print("Verified", len(findings), "Cppcheck findings and", workbench["fuzzer_stats"]["execs_done"],
              "local classifier executions")


if __name__ == "__main__":
    main()
