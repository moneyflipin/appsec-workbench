"""Self-contained demonstration for the portable executable."""

import argparse
from dataclasses import replace
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

from .config import ConfigError, load_config
from .engine import scan
from .sarif import SarifError
from .ui import Console


def demo(argv=None):
    parser = argparse.ArgumentParser(prog='sast-sentinel demo', description='Real Cppcheck + Clang analysis, baseline comparison, suppression and thresholds.')
    parser.add_argument('--output', type=Path, help='New or empty demonstration directory')
    parser.add_argument('--art', choices=('sentinel', 'robot', 'shield'), default='robot')
    parser.add_argument('--theme', choices=('ocean', 'ember', 'mono'), default='ocean')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--plain', action='store_true')
    args = parser.parse_args(argv)
    output = (args.output or Path.cwd() / 'sast-demo' / (datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])).resolve()
    assets = Path(os.environ.get('SAST_ASSETS_DIR', Path(__file__).resolve().parents[1] / 'examples')) / 'demo'
    try:
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ConfigError(f'Choose a new or empty demonstration directory: {output}')
        if not assets.is_dir():
            raise ConfigError('Demonstration assets are missing; use the portable binary or run from a source checkout.')
        output.mkdir(parents=True, exist_ok=True)
        for name in ('before', 'after'):
            shutil.copytree(assets / name, output / 'source' / name, ignore=shutil.ignore_patterns('*.o', '__pycache__'))
        baseline = output / 'baseline.toml'
        baseline.write_text('''language = "C"
work_dir = "source/before"
output_dir = "baseline"
[sast]
scanners = ["cppcheck"]
[sast.scanner_options.cppcheck]
enable = ["warning"]
timeout = 60
''')
        console = Console({'art': args.art, 'theme': args.theme}, plain=args.plain, json_mode=args.json)
        console.line('  Preparing a real baseline scan...', 'accent')
        previous = scan(load_config(baseline), Console(quiet=True))
        if previous['exit_code']:
            if args.json:
                print(json.dumps(previous, ensure_ascii=False, indent=2))
            else:
                console.summary(previous)
            return previous['exit_code']
        current = output / 'demo.toml'
        current.write_text('''language = "C"
work_dir = "source/after"
output_dir = "result"
build_command = """
make clean
make -j2
"""
[execution]
parallel = true
[sast]
scanners = ["cppcheck", "clangsa"]
[sast.scanner_options.cppcheck]
enable = ["warning"]
timeout = 120
jobs = 2
[sast.scanner_options.clangsa]
timeout = 120
[sast.comparison]
previous_sarif = "baseline/cppcheck/report.sarif"
previous_work_dir = "source/before"
[sast.suppression]
exclude_paths = ["vendor/"]
[sast.thresholds]
error = 2
warning = 0
''')
        config = replace(load_config(current), ui=console.settings)
        result = scan(config, console)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return result['exit_code']
    except (OSError, ConfigError, SarifError) as exc:
        if args.json:
            print(json.dumps({'error': str(exc), 'exit_code': 2}, ensure_ascii=False))
        else:
            print(f'Error: {exc}', file=sys.stderr)
        return 2
