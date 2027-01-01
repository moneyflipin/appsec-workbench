![AppSec Workbench — static and dynamic testing for C](docs/overview.svg)

[![Tests](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml/badge.svg)](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-65f2cd?style=flat-square)](LICENSE)
[![Source preview](https://img.shields.io/badge/release-source_preview-ffb577?style=flat-square)](https://github.com/moneyflipin/appsec-workbench/releases)
  **English** · [Русский](README.ru.md)

**What changed in my C code, and what happened when I tested it?** Use either tool independently. Reports stay on your machine.

| If you want to… | Start with | What you get |
| --- | --- | --- |
| Review new warnings between revisions | [SAST Sentinel](sast/) · Python | SARIF, policy decisions and a searchable HTML report |
| Compare input sets on the same local build | [DAST Workbench](dast/) · Go | A terminal dashboard, run summaries and logs |

## Review results without installing

[External check with OWASP DefectDojo](docs/defectdojo.md) · 22 published SARIF fixtures revealed 50 understated error levels. Compare browser results and reproduce the offline CI check.

[Quality checks](docs/quality.md) · [Measured Cppcheck results in Actions](https://github.com/moneyflipin/appsec-workbench/actions/workflows/integration.yml)

[![Cppcheck changes and six real CI runs](docs/ci-results.svg)](docs/ci-example.md)

[Read the case study](docs/ci-example.md) · [View the CSV](docs/ci-results.csv) · [Download standalone HTML](https://raw.githubusercontent.com/moneyflipin/appsec-workbench/main/docs/ci-results.html)

### What did the checks catch?

**Three findings before, three after.** Cppcheck recorded one new finding and one removal. Two active errors exceeded the policy limit. On the dynamic side, one CI job stopped before producing a measurement. Treating it as zero would lower the median by 1,812 executions.

[Inspect six real jobs and the review decision](docs/ci-example.md) · [Run the example locally](frontend/README.md#export-and-review)

## Explore the dashboard

[Repeated runs](frontend/README.md#repeated-runs) groups DAST summaries and shows the median, spread and a 95% median interval when enough measurements are available.

Open **Reports** to [compare two SARIF files or inspect AFL++ measurements](frontend/README.md#local-reports). Files stay in the browser.

[Start the React dashboard](frontend/) · [How metrics are calculated](frontend/README.md#what-the-numbers-mean) · [Integration tests](https://github.com/moneyflipin/appsec-workbench/actions/workflows/integration.yml)

![Local dashboard showing synthetic run history](docs/dashboard.png)

Import saved runs, filter by project and inspect the underlying counts. The screenshot uses demo data.

## Open a report in under a minute

With Git and Python 3.11+ installed, run the following in a terminal. The demo reads a synthetic saved run and needs no analyzers.

```sh
git clone https://github.com/moneyflipin/appsec-workbench.git
cd appsec-workbench/sast
python3 -m sast_project report examples/saved --html preview.html
```

Open **preview.html** in a browser. Select **suppressed** to isolate the vendor warning. Press **Reset filters**, then search for `parser.c` to see which error failed the quality gate.

> [!NOTE]
> The sample intentionally shows **Gate failed**. The saved run had one error against a limit of zero. Exporting the report itself succeeds.

## Keep a local history

The optional [FastAPI service](backend/) imports SAST and DAST summaries into SQLite. Filter by project, tool and outcome, or inspect a single run in Swagger UI. Try the two synthetic examples without installing either analyzer. Keep this single-user API on localhost.

## Explore the examples

- [Compare two revisions](sast/README.md#compare-two-revisions) with Cppcheck or inspect the [saved data](sast/examples/saved/).
- [Open the dashboard](dast/README.md#open-the-dashboard) to review the three local test profiles.
- [Check the test workflow](.github/workflows/tests.yml) for the exact commands used on Ubuntu.

## Contribute

A useful first contribution is a small example that reproduces a reporting or display problem. Follow the [contribution guide](CONTRIBUTING.md) and keep private logs out of public issues.

**[Security policy](SECURITY.md) · [MIT license](LICENSE) · [Releases](https://github.com/moneyflipin/appsec-workbench/releases)**

**Before running a scan**, review the configuration and build scripts. They run with your permissions. Only test projects you own or have permission to test.
