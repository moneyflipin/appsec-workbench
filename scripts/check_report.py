"""Smoke-test the self-contained demo in a locally installed Chrome on Linux."""
from pathlib import Path
import html
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CHECKS = """
<script>
function check(ok, label) { if (!ok) throw Error(label); }
function change(id, value) {
  const el = document.getElementById(id);
  el.value = value;
  el.dispatchEvent(new Event('input'));
}
const visibleRows = () => document.querySelectorAll('.finding:not([hidden])').length;
check(visibleRows() === 4, 'initial count');
check(document.documentElement.scrollWidth <= innerWidth, 'page overflow');
change('status', 'suppressed');
check(visibleRows() === 1, 'suppression');
change('search', '  PARSER  ');
check(!document.getElementById('empty').hidden && !visibleRows(), 'empty state');
document.getElementById('reset').click();
check(visibleRows() === 4, 'reset');
change('level', 'error');
check(visibleRows() === 1, 'severity');
parent.document.documentElement.dataset.verified = String(innerWidth);
</script>
"""


def main():
    chrome = shutil.which('google-chrome') or shutil.which('chromium')
    if not chrome:
        raise SystemExit('Install Chrome or Chromium to run the browser checks')
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / 'report.html'
        subprocess.run([sys.executable, '-m', 'sast_project', 'report', 'examples/saved',
                        '--html', str(report), '--quiet'], cwd=ROOT / 'sast', check=True)
        for width in (360, 1140):
            test = Path(tmp) / 'test.html'
            preview = html.escape(report.read_text().replace('</html>', CHECKS + '</html>'))
            test.write_text(f'<iframe width="{width}" height="1500" srcdoc="{preview}"></iframe>')
            proc = subprocess.run([chrome, '--headless', '--disable-gpu', '--no-first-run',
                                   '--disable-background-networking', '--dump-dom',
                                   f'--user-data-dir={tmp}/profile-{width}',
                                   f'--window-size={width},1300', test.as_uri()],
                                  capture_output=True, text=True, timeout=30, check=True)
            if f'data-verified="{width}"' not in proc.stdout:
                raise SystemExit(f'Browser check failed at {width}px: {proc.stdout[:150]}')
            print(f'Report filters and layout passed at {width}px')


if __name__ == '__main__':
    main()
