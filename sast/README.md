# SAST Sentinel

Use Python 3.11+ on Linux. No third-party Python packages are needed for the CLI. Run these commands from this directory.

```sh
python3 -m sast_project --help
python3 -m sast_project validate examples/configs/demo-all.toml
python3 -m unittest discover -s tests -v
```

## Compare two revisions

Install Cppcheck with SARIF support and check it with `python3 -m sast_project doctor`. The first run creates a baseline. The second reads that baseline, excludes the synthetic vendor directory and evaluates thresholds on the changed example.

```sh
python3 -m sast_project scan examples/configs/demo-before.toml
python3 -m sast_project scan examples/configs/demo-all.toml
python3 -m sast_project report artifacts/demo-all
```

Look for the baseline in `artifacts/demo-before/cppcheck/report.sarif`. Check the policy summary before interpreting a nonzero exit status. The [stricter example](examples/configs/demo-exceeded.toml) illustrates a threshold failure. The [parallel example](examples/configs/showcase.toml) additionally needs Clang Static Analyzer, scan-build, make and a C compiler.

The [tests](tests/) cover CLI behavior, policy decisions, process cleanup and packaging checks. The packaging helpers are optional and separate from the Python CLI.
