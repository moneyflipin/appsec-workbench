# Dashboard

[Project](../README.md) · [Local API](../backend/) · [Browser tests](smoke.mjs)

![Dashboard with synthetic data](../docs/dashboard.png)

## Start on Linux or macOS

Use Node.js 24 and Python 3.11 or newer. From the repository root, build the assets **before** starting FastAPI. No separate frontend server is required.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open [local history](http://127.0.0.1:8000/) or [the demo](http://127.0.0.1:8000/#demo). **Demo** displays synthetic rows, never writes them to SQLite and does not require Cppcheck or AFL++. **Import** always writes to the local database and returns you to Local mode. The service is single-user. Keep it on loopback.

Use [a SAST summary](../sast/examples/saved/summary.json) and [a DAST summary](../backend/examples/dast.json) to try the importer. Choose the same project for both. Importing the same JSON again for the same project retains its original ID and refreshes the stored metrics. Reimport v0.2 reports to restore metrics that were previously omitted.

## What the numbers mean

| Display | Calculation |
| --- | --- |
| Total runs | All imported rows in the selected project and tool scope, across every API page. |
| Completed | SAST exit 0 or DAST status ok. A failed gate, execution error and cancellation are separate outcomes. |
| Quality Gate | Passed / evaluated SAST gates, rounded to the nearest percent. Reports without a boolean decision are excluded. |
| Mean duration | Separate arithmetic means of reported seconds for each tool, including completed runs and gate failures. Errors and cancellations are excluded. Sample sizes are shown. |
| Activity | Counts by UTC **import** date, limited to the last 14 dates with activity. This is not a timeline of source commits. |
| Latest SAST | Most recently imported completed or gate-failed SAST report. Severity counts cover active findings. New and resolved counts come from the original baseline comparison **before** exclusions. |
| Trend | Up to 12 recent SAST reports with an active count, displayed for one project at a time in import order. |
| DAST details | Execution count and final edges come from the saved final counters. Edges at stop are a separate observation and may differ. |

A dash means no value was reported. Measured zeroes stay zero. A date or outcome selection narrows the run list without changing the overview. The refresh button reloads the history. The client keeps the selected database snapshot in memory, so very large histories may load slowly.

## Verify

Run from the root with Chrome installed. Set CHROME to your executable if it differs from /usr/bin/google-chrome. Tests launch an isolated server on port 18786 and use a temporary database.

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
PYTHON="$PWD/.venv/bin/python" npm --prefix frontend test
```

[Integration CI](../.github/workflows/integration.yml) runs the shipped C examples in a clean environment and checks the generated summaries through the API and browser. It validates normal classifier execution and telemetry, not crash detection or performance. The browser suite also tests pagination, duplicate imports, missing values, navigation and responsive layouts.

## Local reports

Select **Reports → Open file A**. Try the [saved SARIF](../sast/examples/saved/cppcheck/report.sarif) or [suppression report](../sast/examples/saved/suppression.json). Each file can be up to 10 MiB. This view reads files in memory, sends no report data to the API and clears the selection when you leave. Use **Import** separately to save a summary in history.

| File A | What to check | Optional file B |
| --- | --- | --- |
| SARIF 2.1.0 | Search messages, rules and paths across runs. Filter by severity. | A second SARIF with the same set of driver names. |
| Sentinel suppression.json or comparison.json | Filter by the recorded status. | — |
| DAST summary.json | Inspect duration, input count and final counters. Missing values appear as a dash. | Another summary. B − A is shown only for successful runs in the same mode. |
| AFL++ plot_data | Inspect edges, total executions or executions per second at each recorded time. | — |

SARIF matching uses the driver name, rule, exact first location URI and start line. Repeated entries count separately. Moving a line or changing path prefixes can produce a resolved and a new entry. Use consistent paths and review the messages before claiming a fix.

For AFL++, the last sample in each second wins. A single time point shows the measured value only. The reader rejects decreasing times or execution counts and accepts at most 100,000 samples. A delta between two summaries describes those runs only. Check the target, build and duration before interpreting it.

## Repeated runs

In **Reports → Repeated runs**, select multiple DAST summaries or a folder containing run directories. Folder selection reads only files named `summary.json`. Processing stays in this tab. The limit is 200 files, 10 MiB each and 20 MiB combined. Selecting again replaces the batch.

1. Check the counts of excluded, invalid and duplicate files. Only successful runs are included. Within matching metadata, the first report per AFL++ start time and PID wins. Without both identifiers the reader compares serialized JSON, so review copies manually.
2. Check group membership under **Source values**. Groups match on mode, architecture, work directory, build and target commands, AFL++ version, input count, stop reason and elapsed time rounded to seconds. Incomplete grouping metadata keeps a run separate. Matching labels cannot verify identical binaries, input contents, hardware or configured time limits. Rounding may split similar runs. Selecting by elapsed time can bias duration estimates.
3. Choose executions, final edges or duration. The denominator counts included runs in the group. The numerator counts available measurements, including zero. A dash means unavailable.

The median and quartiles use linear interpolation at zero-based position `(n − 1) × p`. IQR is Q3 minus Q1. Relative spread is 100 × IQR / median and is omitted for a zero median. One observation gives no spread estimate. Small samples describe observed variation only.

For independent observations from the same distribution, the interval for the population median uses the two-sided sign test. Choose the largest k with P(Binomial(n, 0.5) < k) ≤ 0.025. Report the kth smallest and kth largest values. Coverage is at least 95% under these assumptions. Fewer than six observations cannot give a bounded interval by this method. The interval does not establish reproducibility across environments or account for excluded runs.

## Export and review

Open **Reports → Repeated runs → Real CI example** for the [recorded classifier jobs](../docs/ci-example.md). For your own reports, choose files or a folder instead. **Review input issues** identifies duplicates, failed or unreadable reports, missing counters and isolated runs. A single file can trigger multiple notices. The file list stays in the browser.

- **Download HTML** saves a standalone report in the selected language. Open it offline or print it from your browser.
- **Download CSV** saves UTF-8 data with one row per group and metric, regardless of which metric is visible. The CI snapshot contains executions only. Local batches include executions, edges and duration in seconds. Empty numeric fields indicate unavailable estimates. Batch counts repeat on every row, so read them once.
- **Quality** identifies historical snapshots, missing metadata, missing or partial observations and small samples. For six or more complete observations, check the experimental conditions before using the interval.

Both formats omit source filenames, working directories and command lines. Architecture, mode and stop reason are included. Check the report before sharing. Only the public example links to GitHub jobs.

## Third-party SARIF

Use **Reports → Open file A** to inspect saved SARIF. The browser resolves driver rules by index or ID, displays message templates as plain text and flags explicitly failed invocations. A missing results array blocks comparison. An explicit empty results array can be compared when the invocation did not report failure. This does not check the scanner's actual file coverage.

[Run the offline summary and reproduce the DefectDojo check](../docs/defectdojo.md).
