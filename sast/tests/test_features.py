import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

import test_cli
from sast_project.config import ConfigError, cpu_budget, load_config
from sast_project.reporting import html_report
from sast_project.runner import cache_lock
from sast_project.sarif import findings, load_sarif, matches
from sast_project.ui import Console


class FeatureTests(unittest.TestCase):
    setUp = test_cli.CliTests.setUp
    executable = test_cli.CliTests.executable
    config = test_cli.CliTests.config
    fake_cppcheck = test_cli.CliTests.fake_cppcheck
    summary = test_cli.CliTests.summary

    def command(self, *arguments, env=None):
        return subprocess.run([sys.executable, '-m', 'sast_project', *map(str, arguments)],
                              cwd=self.root, env={**os.environ, 'PYTHONPATH': str(test_cli.PROJECT), **(env or {})},
                              capture_output=True, text=True, timeout=15)

    def test_saved_report_filters_apply_to_suppressed_rows(self):
        sample = test_cli.PROJECT / 'examples/saved'
        for args, active, suppressed in [
            (['--level', 'error'], 1, 0),
            (['--path', 'vendor/*'], 0, 1),
            (['--rule', 'unused*'], 1, 1),
            (['--level', 'note', '--rule', 'unused*'], 0, 0),
        ]:
            with self.subTest(args=args):
                result = self.command('report', sample, '--json', *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(len(data['findings']), active)
                self.assertEqual(len(data['suppressed']), suppressed)

    def test_saved_html_escapes_duration(self):
        path = self.root / 'time.html'
        html_report(path, {'duration_seconds': '<b>time</b>'}, [])
        self.assertIn('&lt;b&gt;time&lt;/b&gt;', path.read_text())

    def test_clean_json_success_failure_and_global_options(self):
        exe = self.fake_cppcheck()
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n')
        run = self.command('--color', 'always', '--json', 'scan', config)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['exit_code'], 0)
        self.assertNotIn('\x1b', run.stdout)
        run = self.command('scan', config, '--json')
        self.assertEqual(json.loads(run.stdout)['exit_code'], 2)
        self.assertNotIn('Traceback', run.stderr)

    def test_overrides_are_persisted_without_modifying_config(self):
        exe = self.fake_cppcheck()
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n')
        before = config.read_bytes()
        run = self.command('scan', config, '--output', 'custom', '--new-run', '--jobs', '2',
                           '--timeout', '3', '--threshold', 'error=1', '--exclude', 'vendor/', '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        summary = json.loads(run.stdout)
        saved = Path(summary['summary_path']).parent
        effective = json.loads((saved / 'effective.json').read_text())
        self.assertEqual(effective['options']['cppcheck']['jobs'], 2)
        self.assertEqual(effective['options']['cppcheck']['timeout'], 3)
        self.assertEqual(effective['thresholds'], {'error': 1})
        self.assertEqual(config.read_bytes(), before)
        self.assertTrue((saved / 'report.html').exists())

    def test_bad_jobs_do_not_raise_traceback(self):
        for value in ('0', '-1', 'fast'):
            run = self.command('scan', 'missing.toml', '--jobs', value)
            self.assertEqual(run.returncode, 2)
            self.assertNotIn('Traceback', run.stderr)

    def test_art_presets_and_mono_theme(self):
        path = self.root / 'art.toml'
        for art in ('sentinel', 'robot', 'shield'):
            if path.exists():
                path.unlink()
            self.assertEqual(self.command('init', '--output', path, '--profile', 'minimal', '--json').returncode, 0)
            run = self.command('validate', path, '--banner', '--art', art, '--theme', 'mono', '--color', 'always')
            self.assertEqual(run.returncode, 0)
            self.assertIn('S A S T', run.stdout)
            self.assertNotIn('\x1b', run.stdout)

    def test_invalid_cli_exclusion_and_saved_report_fail_cleanly(self):
        config = self.config()
        run = self.command('scan', config, '--exclude', '../outside/', '--json')
        self.assertEqual(run.returncode, 2)
        self.assertIn('project-relative', json.loads(run.stdout)['error'])
        summary = self.root / 'broken.json'
        summary.write_text('{"scanners":{},"policies":[]}')
        run = self.command('report', summary, '--json')
        self.assertEqual(run.returncode, 2)
        self.assertIn('policies', json.loads(run.stdout)['error'])

    def test_init_profiles_validate_and_never_overwrite(self):
        for profile in ('minimal', 'full', 'ci'):
            path = self.root / f'{profile}.toml'
            run = self.command('init', '--output', path, '--work-dir', self.root / 'src', '--profile', profile, '--both', '--json')
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(load_config(path).scanners, ['cppcheck', 'clangsa'])
            self.assertEqual(self.command('validate', path, '--json').returncode, 0)
            before = path.read_bytes()
            self.assertEqual(self.command('init', '--output', path).returncode, 2)
            self.assertEqual(path.read_bytes(), before)

    def test_extended_cppcheck_options_and_environment_reach_process(self):
        (self.root / 'src/include').mkdir()
        exe = self.executable('configured', '''import os, sys, json
from pathlib import Path
assert os.environ['SAST_EXAMPLE'] == 'configured value'
report = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--output-file='))
Path(report).write_text(json.dumps({'version':'2.1.0','runs':[]}))
''')
        config = self.config(f'''[sast.scanner_options.cppcheck]
executable = "{exe}"
jobs = "auto"
include_dirs = ["include"]
defines = ["FEATURE=1"]
undefines = ["DISABLED"]
standard = "c11"
platform = "unix64"
inconclusive = true
force = true
max_configs = 10
cache_dir = "cache"
extra_args = ["--check-level=exhaustive"]
[sast.scanner_options.cppcheck.env]
SAST_EXAMPLE = "configured value"
''')
        run = self.command('scan', config, '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        command = json.loads(run.stdout)['scanners']['cppcheck']['command']
        for flag in ('-DFEATURE=1', '-UDISABLED', '--std=c11', '--platform=unix64', '--force', '--inconclusive', '--max-configs=10'):
            self.assertIn(flag, command)
        self.assertTrue((self.root / 'cache/.sast.lock').exists())

    def test_compile_database_replaces_positional_paths(self):
        database = self.root / 'src/compile_commands.json'
        database.write_text('[]')
        config = self.config('[sast.scanner_options.cppcheck]\nproject = "compile_commands.json"\n')
        opt = load_config(config).options['cppcheck']
        self.assertEqual(opt['paths'], [])
        self.assertEqual(opt['project'], str(database))
        with self.assertRaises(ConfigError):
            load_config(self.config('[sast.scanner_options.cppcheck]\nproject = "compile_commands.json"\npaths = ["."]\n'))

    def test_managed_output_flags_and_invalid_ui_are_rejected(self):
        for extra in ('[sast.scanner_options.cppcheck]\nextra_args = ["--output-file=elsewhere"]',
                      '[sast.scanner_options.clangsa]\nextra_args = ["-o", "elsewhere"]',
                      '[ui]\nmax_findings = -1', '[ui]\ntheme = "unknown"', '[execution]\nparallel = "yes"'):
            with self.subTest(extra=extra), self.assertRaises(ConfigError):
                load_config(self.config(extra))

    def test_cache_cannot_be_written_by_two_processes_at_once(self):
        exe = self.fake_cppcheck()
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\ncache_dir = "cache"\n')
        with cache_lock(str(self.root / 'cache')):
            run = self.command('scan', config, '--json')
        self.assertEqual(run.returncode, 2)
        self.assertIn('cache is busy', json.loads(run.stdout)['scanners']['cppcheck']['error'])

    def test_parallel_analyzers_overlap_using_a_barrier(self):
        cppcheck = self.executable('cppcheck', '''import json, sys, time
from pathlib import Path
Path('cpp.started').touch()
end=time.monotonic()+3
while not Path('clang.started').exists():
    if time.monotonic()>end: sys.exit(9)
    time.sleep(.02)
report=next(x.split('=',1)[1] for x in sys.argv if x.startswith('--output-file='))
Path(report).write_text(json.dumps({'version':'2.1.0','runs':[]}))
''')
        clang = self.executable('scan-build', '''import sys, time
from pathlib import Path
Path('clang.started').touch()
end=time.monotonic()+3
while not Path('cpp.started').exists():
    if time.monotonic()>end: sys.exit(9)
    time.sleep(.02)
''')
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{cppcheck}"\n[sast.scanner_options.clangsa]\nexecutable = "{clang}"\n', '["cppcheck", "clangsa"]', '"true"')
        run = self.command('scan', config, '--parallel', '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['execution'], 'parallel')

    def _assert_interrupted(self, interruption):
        slow = self.executable('slow', '''import os, subprocess, time
from pathlib import Path
subprocess.Popen(['/bin/sh','-c','sleep 1; touch leaked-descendant'])
Path('started-' + str(os.getpid())).touch()
time.sleep(10)
''')
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{slow}"\n[sast.scanner_options.clangsa]\nexecutable = "{slow}"\n', '["cppcheck", "clangsa"]', '"true"')
        process = subprocess.Popen([sys.executable, '-m', 'sast_project', 'scan', str(config), '--parallel', '--json'],
                                   cwd=self.root, env={**os.environ,'PYTHONPATH':str(test_cli.PROJECT)},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        deadline = time.monotonic() + 5
        while len(list((self.root / 'src').glob('started-*'))) != 2:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.02)
        process.send_signal(interruption)
        stdout, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 130, stderr)
        summary = json.loads(stdout)
        self.assertEqual(summary['exit_code'], 130)
        self.assertTrue(all(state['status'] == 'cancelled' for state in summary['scanners'].values()))
        self.assertEqual(self.summary()['exit_code'], 130)
        time.sleep(1.1)
        self.assertFalse((self.root / 'src/leaked-descendant').exists())

    def test_interrupt_cancels_both_groups_and_saves_summary(self):
        self._assert_interrupted(signal.SIGINT)

    def test_sigterm_also_cancels_both_groups_and_saves_summary(self):
        self._assert_interrupted(signal.SIGTERM)

    def test_report_survives_relocation_and_exports_html(self):
        exe = self.fake_cppcheck()
        config = self.config(f'[sast.scanner_options.cppcheck]\nexecutable = "{exe}"\n')
        self.assertEqual(self.command('scan', config, '--quiet').returncode, 0)
        archive = self.root / 'archive'
        shutil.move(self.root / 'out', archive)
        run = self.command('report', archive, '--html', self.root / 'view.html', '--rule', 'test', '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(len(json.loads(run.stdout)['findings']), 1)
        self.assertIn('Search rule, path or message', (self.root / 'view.html').read_text())

    def test_offline_compare_does_not_run_scanners(self):
        old = self.root / 'old.sarif'
        new = self.root / 'new.sarif'
        old.write_text('{"version":"2.1.0","runs":[]}')
        new.write_text('{"version":"2.1.0","runs":[]}')
        run = self.command('compare', old, new, '--output', self.root / 'comparison.json', '--json')
        self.assertEqual(run.returncode, 0)
        self.assertEqual(json.loads(run.stdout), {'new': [], 'resolved': [], 'unchanged': []})
        self.assertEqual(self.command('compare', old, new, '--output', old).returncode, 2)

    def test_failed_or_absent_scan_cannot_resolve_findings(self):
        old = self.root / "old.sarif"
        new = self.root / "new.sarif"
        run = {"tool": {"driver": {"name": "example"}}, "results": [{"ruleId": "x"}]}
        old.write_text(json.dumps({"version": "2.1.0", "runs": [run]}))
        for runs in [[], [{"tool": run["tool"]}],
                     [dict(run, results=[], invocations=[{"executionSuccessful": False}])]]:
            new.write_text(json.dumps({"version": "2.1.0", "runs": runs}))
            result = self.command("compare", old, new, "--json")
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("resolved", json.loads(result.stdout))

    def test_doctor_reports_missing_tool_without_traceback(self):
        config = self.config('[sast.scanner_options.cppcheck]\nexecutable = "/missing/cppcheck"\n')
        run = self.command('doctor', config, '--json')
        self.assertEqual(run.returncode, 2)
        self.assertFalse(json.loads(run.stdout)['passed'])
        self.assertNotIn('Traceback', run.stderr)

    def test_html_escapes_source_content_and_does_not_expand_markers(self):
        output = self.root / 'safe.html'
        html_report(output, {'work_dir':'__ROWS__','scanners':{},'exit_code':0},
                    [{'rule':'x','file':'<img src=x>','line':1,'message':'</script><script>alert(1)</script>','level':'error'}])
        text = output.read_text()
        self.assertNotIn('<img src=x>', text)
        self.assertNotIn('<script>alert(1)', text)
        self.assertIn('&lt;/script&gt;', text)
        self.assertIn('__ROWS__', text)
        self.assertEqual(text.count('<script>'), 1)

    def test_console_plain_and_narrow_layout_are_escape_free(self):
        stream = io.StringIO()
        console = Console({'color':'always'}, plain=True, stream=stream)
        with patch('sast_project.ui.shutil.get_terminal_size', return_value=os.terminal_size((45,24))):
            console.table(['SCANNER','STATUS','DETAIL'], [['cppcheck','missing','a'*300]])
        self.assertNotIn('\x1b', stream.getvalue())
        self.assertTrue(all(len(line) <= 44 for line in stream.getvalue().splitlines()))

    def test_empty_table_is_valid(self):
        stream = io.StringIO()
        Console(plain=True, stream=stream).table(['CHECK', 'RESULT'], [])
        self.assertIn('CHECK', stream.getvalue())

    def test_globs_with_multiple_optional_directories(self):
        for filename in ('root.c','a/root.c','a/b/root.c'):
            self.assertTrue(matches(filename, '**/**/root.c'))
        self.assertFalse(matches('src/main.h', '**/*.c'))

    def test_cpu_quota_and_affinity(self):
        with patch('sast_project.config.os.sched_getaffinity', return_value={0,1,2,3}), patch.object(Path, 'read_text', return_value='150000 100000'):
            self.assertEqual(cpu_budget(), 1)

    def test_sarif_accepts_utf8_bom(self):
        path = self.root / 'bom.sarif'
        path.write_text('{"version":"2.1.0","runs":[]}', encoding='utf-8-sig')
        self.assertEqual(findings(load_sarif(path), self.root), [])
