![SAST Sentinel — three active findings and one suppressed in the demo](../docs/sentinel.svg)

[← AppSec Workbench](../README.md) · [Русский](../README.ru.md) · [Example configurations](examples/configs/) · [Tests](tests/)

**Review a change without losing the baseline.** Sentinel reads Cppcheck SARIF, compares findings across revisions, applies exclusions and checks severity limits. It can also run Clang Static Analyzer. The findings table and SARIF policies below are for Cppcheck.

## Inspect a saved run

From the **sast** directory, use Python 3.11+ with no additional packages.

```sh
python3 -m sast_project report examples/saved --html preview.html
python3 -m sast_project report examples/saved --level error --json
```

The [synthetic example](examples/saved/) contains four findings. Its error limit is zero, so the recorded quality gate fails. Open **preview.html** to explore the data offline.

| Filter | Active | Suppressed |
| --- | ---: | ---: |
| No filter | 3 | 1 |
| `--level error` | 1 | 0 |
| `--rule 'unused*'` | 1 | 1 |
| `--path 'vendor/*'` | 0 | 1 |

Filters narrow the exported rows. The policy decisions and scanner totals describe the original run.

## Compare two revisions

Install Cppcheck with SARIF support on Linux. Check the environment, then run the baseline before the comparison.

```sh
python3 -m sast_project doctor
python3 -m sast_project scan examples/configs/demo-before.toml
python3 -m sast_project scan examples/configs/demo-all.toml
python3 -m sast_project report artifacts/demo-all --html comparison.html
```

The [comparison profile](examples/configs/demo-all.toml) reads the baseline from `artifacts/demo-before/cppcheck/report.sarif` and excludes the synthetic vendor directory. The [stricter profile](examples/configs/demo-exceeded.toml) sets the error limit to zero.

<details>
<summary><strong>Scan exit codes and troubleshooting</strong></summary>

| Code | Meaning | Next step |
| ---: | --- | --- |
| 0 | Completed | Review the report |
| 1 | Policy failed | Compare counts with configured limits |
| 2 | Analysis or configuration error | Check the tool paths and logs |
| 130 | Interrupted | Review partial output before retrying |

The [parallel profile](examples/configs/showcase.toml) also needs Clang Static Analyzer, scan-build, make and a C compiler. Review all build commands before running them.

</details>

## Verify locally

```sh
python3 -m unittest discover -s tests -v
python3 ../scripts/check_report.py
```

The second command requires Chrome or Chromium and checks filters at mobile and desktop widths.
