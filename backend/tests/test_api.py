from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend.app import MAX_BYTES, create_app

ROOT = Path(__file__).resolve().parents[2]
SAST = json.loads((ROOT / "sast/examples/saved/summary.json").read_text())
DAST = json.loads((ROOT / "backend/examples/dast.json").read_text())
RUNS = "/api/v1/runs"
URL = RUNS + "?project=demo"


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data/history.db"
        self.client = self.enterContext(self.open_client())

    def open_client(self):
        return TestClient(create_app(self.path), base_url="http://127.0.0.1:8000")

    def test_docs_and_empty_history(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        spec = self.client.get("/openapi.json").json()
        body = spec["paths"][RUNS]["post"]["requestBody"]["content"]["application/json"]
        self.assertEqual(len(body["schema"]["oneOf"]), 2)
        for ref in body["schema"]["oneOf"]:
            self.assertIn(ref["$ref"].split("/")[-1], spec["components"]["schemas"])
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get(RUNS).json(), {"total": 0, "items": []})

    def test_legacy_elapsed_time(self):
        old = dict(SAST, started_at="2026-10-19T13:39:52.333218Z",
                   finished_at="2026-10-19T16:39:52.341774+03:00")
        del old["duration_seconds"]
        saved = self.client.post(URL, json=old)
        self.assertEqual(saved.status_code, 201)
        summary = saved.json()["summary"]
        self.assertEqual(summary["duration_seconds"], 0.008556)
        self.assertNotIn("started_at", summary)
        current = self.client.post(URL, json=dict(old, duration_seconds=0.25))
        self.assertEqual(current.json()["summary"]["duration_seconds"], 0.25)

    def test_legacy_bad_time(self):
        old = dict(SAST, started_at="2026-01-02T00:00:00Z")
        del old["duration_seconds"]
        for end in [None, "bad", "2026-01-02T01:00:00", "2026-01-01T23:59:59Z"]:
            self.assertEqual(self.client.post(URL, json=dict(old, finished_at=end)).status_code, 422)

    def test_roundtrip(self):
        for report, kind, outcome in [(SAST, "sast", "gate_failed"), (DAST, "dast", "completed")]:
            result = self.client.post(URL, json=report)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["kind"], kind)
            self.assertEqual(result.json()["outcome"], outcome)
            self.assertEqual(self.client.get(result.headers["location"]).json(), result.json())

    def test_persistence(self):
        self.client.post(URL, json=DAST)
        with self.open_client() as second:
            self.assertEqual(second.get(RUNS).json()["total"], 1)

    def test_project_scoped_duplicates(self):
        first = self.client.post(URL, json=DAST)
        same = self.client.post(URL, json=dict(reversed(list(DAST.items()))))
        self.assertEqual(same.status_code, 200)
        self.assertEqual(first.json(), same.json())
        self.assertEqual(self.client.post(RUNS + "?project=second", json=DAST).status_code, 201)
        projects = self.client.get("/api/v1/projects").json()
        self.assertEqual([p["name"] for p in projects], ["second", "demo"])

    def test_concurrent_imports(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(lambda _: self.client.post(URL, json=SAST).status_code, range(8)))
        self.assertEqual(sorted(codes), [200] * 7 + [201])

    def test_pagination_and_filters(self):
        self.client.post(URL, json=SAST)
        self.client.post(URL, json=DAST)
        page = self.client.get(URL + "&limit=1&offset=1").json()
        self.assertEqual(page["total"], 2)
        self.assertEqual([r["kind"] for r in page["items"]], ["sast"])
        for suffix, total in [("?project=other", 0), ("?kind=dast", 1),
                              ("?outcome=gate_failed", 1), ("?kind=dast&outcome=gate_failed", 0)]:
            self.assertEqual(self.client.get(RUNS + suffix).json()["total"], total)

    def test_unknown_run_and_bad_parameters(self):
        for run in (1, -1, 2**65):
            self.assertEqual(self.client.get(f"{RUNS}/{run}").status_code, 404)
        for query in ("limit=101", "offset=-1", "project=../bad", "kind=unknown"):
            self.assertEqual(self.client.get(RUNS + "?" + query).status_code, 422)
        self.assertEqual(self.client.post(RUNS, json=SAST).status_code, 422)

    def test_invalid_summaries(self):
        for report in [[], {}, {**DAST, "input_used": -1}, {**SAST, "exit_code": False},
                       {**SAST, "exit_code": None}, {**SAST, **DAST},
                       {**SAST, "scanners": {"cppcheck": {"status": "success", "findings": 99}}},
                       {**DAST, "duration_seconds": "five"}]:
            with self.subTest(report=report):
                self.assertEqual(self.client.post(URL, json=report).status_code, 422)
        self.assertEqual(self.client.get(RUNS).json()["total"], 0)

    def test_malformed_and_oversized(self):
        for blob, status in [(b"\xff", 422), (b'{"mode":"a","mode":"b"}', 422),
                             (b"[" * 2000, 422), (b"x" * (MAX_BYTES + 1), 413)]:
            res = self.client.post(URL, content=blob, headers={"Content-Type": "application/json"})
            self.assertEqual(res.status_code, status)

    def test_no_sensitive_fields(self):
        secret = "PRIVATE_LOCAL_VALUE"
        report = {**DAST, "build_command": secret, "artifacts": {"out": secret}, "work_dir": secret}
        result = self.client.post(URL, json=report)
        self.assertEqual(result.status_code, 201)
        self.assertNotIn(secret, result.text)
        self.assertNotIn(secret.encode(), self.path.read_bytes())
        self.assertNotIn(secret, self.client.post(URL, json={"mode": secret}).text)

    def test_host_origin_and_content_type(self):
        self.assertEqual(self.client.get(RUNS, headers={"host": "other.invalid"}).status_code, 400)
        self.assertEqual(self.client.post(URL, json=DAST, headers={"Origin": "https://other.invalid"}).status_code, 403)
        self.assertEqual(self.client.post(URL, content="{}").status_code, 415)

    def test_cursor_survives_concurrent_insert(self):
        for i in range(105):
            self.assertEqual(self.client.post(URL, json={**DAST, "input_used": i}).status_code, 201)
        first = self.client.get(URL + "&limit=100").json()
        self.client.post(URL, json=SAST)
        last_id = first["items"][-1]["id"]
        second = self.client.get(URL + f"&before_id={last_id}").json()
        self.assertEqual(second["total"], 5)
        ids = [row["id"] for row in first["items"] + second["items"]]
        self.assertEqual(ids, list(range(105, 0, -1)))

    def test_statistics_and_privacy(self):
        data = self.client.post(URL, json=SAST).json()["summary"]["policies"]
        self.assertEqual(data["comparison"]["resolved"], 2)
        self.assertIs(data["thresholds"]["passed"], False)
        self.assertEqual(sum(data["thresholds"]["counts"].values()), 3)
        stats = {"execs_done": "123", "edges_found": "0", "command_line": "private"}
        result = self.client.post(URL, json={**DAST, "fuzzer_stats": stats})
        self.assertEqual(result.json()["summary"]["fuzzer_stats"], {"execs_done": 123, "edges_found": 0})
        self.assertNotIn("private", result.text)

    def test_reject_contradictory_metrics(self):
        report = json.loads(json.dumps(SAST))
        report["policies"]["thresholds"]["counts"]["warning"] = 44
        self.assertEqual(self.client.post(URL, json=report).status_code, 422)
        self.assertEqual(self.client.post(URL, json={**SAST, "exit_code": 0}).status_code, 422)

    def test_reimport_upgrades_legacy_metrics_in_place(self):
        import sqlite3
        from contextlib import closing

        first = self.client.post(URL, json=SAST).json()
        legacy = first["summary"]
        legacy["policies"].pop("thresholds")
        legacy["policies"].pop("comparison")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE runs SET summary=? WHERE id=?", (json.dumps(legacy), first["id"]))
        self.assertNotIn("comparison", self.client.get(RUNS).json()["items"][0]["summary"]["policies"])
        restored = self.client.post(URL, json=SAST)
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["id"], first["id"])
        self.assertEqual(restored.json()["imported_at"], first["imported_at"])
        self.assertEqual(restored.json()["summary"]["policies"]["comparison"]["new"], 1)
        self.assertEqual(self.client.get(RUNS).json()["total"], 1)
