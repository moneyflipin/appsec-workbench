import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sast_project.config import ConfigError, load_config


PROJECT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="sast test ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "src").mkdir()
        (self.root / "src" / "a.c").write_text("int main(void) {return 0;}\n")

    def executable(self, name, code):
        path = self.root / name
        path.write_text(f"#!{sys.executable}\n" + code)
        path.chmod(0o755)
        return str(path)

    def config(self, extra="", scanners='["cppcheck"]', build='""'):
        path = self.root / "config.toml"
        path.write_text(f'work_dir = "src"\noutput_dir = "out"\nbuild_command = {build}\n[sast]\nscanners = {scanners}\n' + extra)
        return path

    def invoke(self, config):
        # Invoke from a different cwd: all configured paths must remain config-relative.
        env = {**os.environ, "PYTHONPATH": str(PROJECT)}
        return subprocess.run([sys.executable, "-m", "sast_project", "scan", str(config)],
                              cwd=self.root, env=env, capture_output=True, text=True, timeout=15)

    def summary(self):
        return json.loads((self.root / "out" / "summary.json").read_text())

    def fake_cppcheck(self):
        return self.executable("cppcheck", """import json, sys
from pathlib import Path
report = next(x.split('=', 1)[1] for x in sys.argv if x.startswith('--output-file='))
json.dump({'version': '2.1.0', 'runs': [{'tool': {'driver': {'name': 'fake'}}, 'results': [{'ruleId': 'test', 'level': 'error', 'message': {'text': 'test'}}]}]}, open(report, 'w'))
""")

    def test_success_and_all_three_policies(self):
        exe = self.fake_cppcheck()
        (self.root / "before.sarif").write_text('{"version":"2.1.0","runs":[]}')
        cfg = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n[sast.comparison]\nprevious_sarif = "before.sarif"\n[sast.suppression]\nexclude_paths = ["vendor/"]\n[sast.thresholds]\nerror = 1\n')
        run = self.invoke(cfg)
        self.assertEqual(run.returncode, 0, run.stderr)
        summary = self.summary()
        self.assertEqual(summary["policies"]["comparison"]["new"], 1)
        self.assertTrue(summary["policies"]["thresholds"]["passed"])
        self.assertTrue((self.root / "out" / "cppcheck" / "command.json").exists())
        self.assertEqual(self.invoke(cfg).returncode, 2)  # No stale/overwritten evidence.

    def test_threshold_failure_exit_one(self):
        exe = self.fake_cppcheck()
        run = self.invoke(self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n[sast.thresholds]\nerror = 0\n'))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(self.summary()["policies"]["thresholds"]["status"], "exceeded")

    def test_missing_scanner_does_not_block_other(self):
        scan_build = self.executable("scan-build", "import sys\nsys.exit(0)\n")
        cfg = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "/no/such/cppcheck"\n[sast.scanner_options.clangsa]\nexecutable = "{scan_build}"\n', '["cppcheck", "clangsa"]', '"true"')
        run = self.invoke(cfg)
        self.assertEqual(run.returncode, 2, run.stderr)
        summary = self.summary()
        self.assertEqual(summary["scanners"]["cppcheck"]["status"], "missing_program")
        self.assertEqual(summary["scanners"]["clangsa"]["status"], "success")

    def test_build_script_stops_after_failure(self):
        scan_build = self.executable("scan-build", "import subprocess, sys\nsys.exit(subprocess.call(sys.argv[4:]))\n")
        cfg = self.config(f'[sast.scanner_options.clangsa]\nexecutable = "{scan_build}"\n', '["clangsa"]', "'''false\ntouch should-not-exist'''" )
        self.assertEqual(self.invoke(cfg).returncode, 2)
        self.assertFalse((self.root / "src" / "should-not-exist").exists())
        self.assertEqual(self.summary()["scanners"]["clangsa"]["status"], "failed")

    def test_timeout_kills_descendant(self):
        executable = self.executable("slow", "import subprocess, time\nsubprocess.Popen(['/bin/sh', '-c', 'sleep 1; touch leaked-child'])\ntime.sleep(10)\n")
        cfg = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{executable}"\ntimeout = 0.1\n')
        self.assertEqual(self.invoke(cfg).returncode, 2)
        self.assertEqual(self.summary()["scanners"]["cppcheck"]["status"], "timeout")
        subprocess.run(["sleep", "1.1"], check=True)
        self.assertFalse((self.root / "src" / "leaked-child").exists())

    def test_invalid_report(self):
        exe = self.executable("bad", "import sys\nfrom pathlib import Path\nPath(next(x.split('=',1)[1] for x in sys.argv if x.startswith('--output-file='))).write_text('oops')\n")
        cfg = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n')
        self.assertEqual(self.invoke(cfg).returncode, 2)
        self.assertEqual(self.summary()["scanners"]["cppcheck"]["status"], "invalid_report")

    def test_invalid_previous_report_still_checks_thresholds(self):
        exe = self.fake_cppcheck()
        cfg = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n[sast.comparison]\nprevious_sarif = "missing.sarif"\n[sast.thresholds]\nerror = 0\n')
        self.assertEqual(self.invoke(cfg).returncode, 2)
        self.assertEqual(self.summary()["policies"]["comparison"]["status"], "failed")
        self.assertEqual(self.summary()["policies"]["thresholds"]["status"], "exceeded")

    def test_invalid_toml_and_semantics(self):
        cfg = self.root / "config.toml"
        cfg.write_text("[not closed")
        self.assertEqual(self.invoke(cfg).returncode, 2)
        for extra in ('[sast.thresholds]\nerror = -1', '[sast.thresholds]\nerror = true',
                      '[sast.scanner_options.cppcheck]\ntimeout = nan',
                      '[sast.scanner_options.cppcheck]\npaths = ["../"]',
                      '[sast]\nscanners = ["typo"]'):
            with self.subTest(extra=extra), self.assertRaises(ConfigError):
                load_config(self.config(extra))


if __name__ == "__main__":
    unittest.main()
