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
