"""Entry point inside the portable userspace; normal commands use the same CLI."""

import sys
from sast_project.cli import main
from sast_project.portable import demo

if __name__ == '__main__':
    if len(sys.argv) == 1 or sys.argv[1] == 'demo':
        raise SystemExit(demo(sys.argv[2:] if len(sys.argv) > 1 else []))
    if sys.argv[1:] == ['--help']:
        print('Portable edition: run without arguments, or use "demo", for a complete built-in demonstration.\n')
    raise SystemExit(main())
