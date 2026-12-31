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
