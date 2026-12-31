# AppSec Workbench

[![Tests](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml/badge.svg)](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml)

Two local tools for C developers. **SAST Sentinel** compares static analysis reports across revisions. **DAST Workbench** records local AFL++ runs so you can compare test inputs and review what happened after a run ends.

| Tool | Start here | Output |
| --- | --- | --- |
| [SAST Sentinel](sast/) · Python 3.11+ | Compare two small C source trees with Cppcheck | SARIF, policy decisions and HTML reports |
| [DAST Workbench](dast/) · Go 1.22+ on Linux | Inspect a terminal dashboard for a bundled line classifier | Run summaries, logs and terminal captures |

Each tool works independently. No hosted service or account is required. The dashboard uses Russian labels. See the [Russian quick start](README.ru.md).

## Try it without installing analyzers

From the repository root on Linux, validate the example configuration and run the test suites.

```sh
(cd sast && python3 -m sast_project validate examples/configs/demo-before.toml)
(cd sast && python3 -m unittest discover -s tests)
(cd dast && go test ./... && go run . --help)
```

Validation checks settings without building the C example. The unit tests use temporary directories and tool doubles. They do not measure analyzer accuracy or replace a full integration run.

## Before running a configuration

Build commands execute with your permissions. Read the configuration and build files first. Use an isolated environment without credentials for unfamiliar code. Only test software you own or have permission to test. The sample C files include intentional diagnostics.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
