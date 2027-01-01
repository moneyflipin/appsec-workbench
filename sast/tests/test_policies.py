import tempfile
from pathlib import Path
import unittest

from sast_project.sarif import (SarifError, check_thresholds, compare, findings,
                                load_sarif, merge_sarif, suppress, write_json)


def sarif(results, **run_fields):
    return {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "test"}},
                                           "results": results, **run_fields}]}


def result(rule="test", file="src/a.c", line=10, level="warning", message="problem"):
    return {"ruleId": rule, "level": level, "message": {"text": message},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": file},
                                                 "region": {"startLine": line}}}]}


class PolicyTests(unittest.TestCase):
    def test_comparison_identity_ignores_message_and_severity(self):
        old = findings(sarif([result(), result("gone")]), Path("/old"))
        new = findings(sarif([result(level="error", message="changed"), result("new")]), Path("/new"))
        diff = compare(old, new)
        self.assertEqual([r["rule"] for r in diff["new"]], ["new"])
        self.assertEqual([r["rule"] for r in diff["resolved"]], ["gone"])
        self.assertEqual(diff["unchanged"][0]["level"], "error")

    def test_line_change_is_new_and_resolved(self):
        diff = compare(findings(sarif([result(line=1)]), Path("/a")),
                       findings(sarif([result(line=2)]), Path("/a")))
        self.assertEqual([len(diff[k]) for k in ("new", "resolved", "unchanged")], [1, 1, 0])

    def test_sarif_message_templates_and_default_level(self):
        doc = sarif([
            {"ruleId": "A", "message": {"id": "detail", "arguments": ["<b>", "{0}"]}},
            {"ruleIndex": 0, "level": "note", "message": {"text": "direct {0}", "arguments": ["text"]}},
            {"ruleId": "B", "message": {"id": "fallback", "arguments": ["value"]}},
        ])
        driver = doc["runs"][0]["tool"]["driver"]
        driver["rules"] = [{"id": "A", "defaultConfiguration": {"level": "error"},
                            "messageStrings": {"detail": {"text": "{{item}} {0} → {1}"}}}]
        driver["globalMessageStrings"] = {"fallback": {"text": "global {0}"}}
        self.assertEqual([(r["level"], r["message"]) for r in findings(doc, Path("."))],
                         [("error", "{item} <b> → {0}"), ("note", "direct text"), ("warning", "global value")])

    def test_sarif_conflicting_descriptor(self):
        doc = sarif([{"ruleIndex": 0, "ruleId": "wrong", "message": {"text": "x"}}])
        doc["runs"][0]["tool"]["driver"]["rules"] = [{"id": "A"}]
        with self.assertRaises(SarifError):
            findings(doc, Path("."))

    def test_duplicates_are_preserved(self):
        items = findings(sarif([result(), result()]), Path("/a"))
        diff = compare(items, items[:1])
        self.assertEqual(len(diff["unchanged"]), 1)
        self.assertEqual(len(diff["resolved"]), 1)

    def test_uri_bases_and_artifact_index(self):
        document = sarif([result(file="")], originalUriBaseIds={"ROOT": {"uri": "file:///old/"}},
                         artifacts=[{"location": {"uri": "src/a%20b.c", "uriBaseId": "ROOT"}}])
        document["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"] = {"index": 0}
        self.assertEqual(findings(document, Path("/old"))[0]["file"], "src/a b.c")

    def test_absolute_paths_across_checkouts(self):
        old = findings(sarif([result(file="file:///old/src/../src/a.c")]), Path("/old"))
        new = findings(sarif([result(file="/new/src/a.c")]), Path("/new"))
        self.assertEqual(len(compare(old, new)["unchanged"]), 1)

    def test_rule_index_default_level_and_missing_location(self):
        document = sarif([{"ruleIndex": 0, "message": {"text": "x"}}])
        document["runs"][0]["tool"]["driver"]["rules"] = [{"id": "r", "defaultConfiguration": {"level": "note"}}]
        item = findings(document, Path("/a"))[0]
        self.assertEqual((item["rule"], item["level"], item["file"], item["line"]), ("r", "note", "", None))

    def test_suppression_directory_glob_and_root(self):
        items = findings(sarif([result(file=p) for p in ("vendor/a.c", "vendor2/a.c", "a.c", "src/a.c")]), Path("/a"))
        filtered = suppress(items, ["vendor/", "**/a.c"])
        self.assertEqual(len(filtered["suppressed"]), 4)
        filtered = suppress(items, ["vendor/"])
        self.assertEqual(len(filtered["suppressed"]), 1)
        self.assertEqual(len(items), 4)

    def test_threshold_equality_unbounded_levels_and_suppression(self):
        items = findings(sarif([result(level="error"), result(file="vendor/x.c", level="error"), result()]), Path("/a"))
        filtered = suppress(items, ["vendor/"])
        self.assertTrue(check_thresholds(filtered["active"], {"error": 1})["passed"])
        outcome = check_thresholds(filtered["active"], {"error": 0})
        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["exceeded"][0]["reason"], "error: 1 > 0")

    def test_merge_keeps_rule_indexes_in_separate_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(2):
                doc = sarif([{"ruleIndex": 0, "message": {"text": "x"}}])
                doc["runs"][0]["tool"]["driver"]["rules"] = [{"id": str(i)}]
                write_json(root / f"{i}.sarif", doc)
            merge_sarif([root / "0.sarif", root / "1.sarif"], root / "out.sarif")
            self.assertEqual([r["rule"] for r in findings(load_sarif(root / "out.sarif"), root)], ["0", "1"])

    def test_bad_result_is_reported(self):
        with self.assertRaises(SarifError):
            findings(sarif([result(line=-1)]), Path("/a"))


if __name__ == "__main__":
    unittest.main()
