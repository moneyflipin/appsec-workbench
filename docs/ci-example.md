# Two decisions from real CI runs

[English quick start](../README.md) · [Инструкция на русском](../README.ru.md) · [Workflow](../.github/workflows/integration.yml)

These are recorded GitHub Actions jobs on the [bundled C examples](../scripts/check_examples.sh). They show how the reports support a review. They do not measure detection accuracy on production software.

## Should this change pass the gate?

Three findings before, three after. A count-only check would show no change. The [v0.5.0 job](https://github.com/moneyflipin/appsec-workbench/actions/runs/53049742937) recorded the following Cppcheck 2.19.0 comparison before exclusions.

| New | Resolved | Unchanged | Suppressed after comparison | Active errors |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 2 | 1 | 2 |

**Hold for review.** Inspect the new finding and verify the removal. The [policy](../sast/examples/configs/demo-exceeded.toml) allows zero active errors. The CLI exits with code 1. The integration job passes because it verifies that the gate rejects this example. A moved line can also change the match, so review the messages before calling a fix complete.

## Did throughput drop to zero?

The [classifier configuration](../dast/configs/demo.toml) specifies a five-second budget. Each successful job below checked three inputs and compared final counters with the raw telemetry. Follow the run links to the **examples** job. Look for **Verified** and **SAST delta** in the FastAPI step.

| Release commit | Workflow run | Classifier executions |
| --- | --- | ---: |
| 7b351e9 | [53019278793](https://github.com/moneyflipin/appsec-workbench/actions/runs/53019278793) | 41,658 |
| 7b351e9 | [53048268963](https://github.com/moneyflipin/appsec-workbench/actions/runs/53048268963) | CPU governor check failed |
| 8d0adb0 | [53048995120](https://github.com/moneyflipin/appsec-workbench/actions/runs/53048995120) | 20,398 |
| 8d0adb0 | [53049285693](https://github.com/moneyflipin/appsec-workbench/actions/runs/53049285693) | 16,028 |
| 8064484 | [53049742937](https://github.com/moneyflipin/appsec-workbench/actions/runs/53049742937) | 20,351 |
| 8064484 | [53050092726](https://github.com/moneyflipin/appsec-workbench/actions/runs/53050092726) | 16,727 |

**Investigate the runner.** The aborted job produced no verified count. Entering a zero would lower the median from 20,351 to 18,539. Even on commit 8064484 the two counts differ by 3,624. Repeat on the same host and build before attributing a performance change to code.

## Check the numbers

1. [Start the dashboard](../frontend/README.md#start-on-linux-or-macos). Open **Reports → Repeated runs → Real CI example**. No scanner installation or GitHub login is needed to view the snapshot.
2. Download CSV or HTML. The [frozen observations](../frontend/src/exports.ts) include only the reported counts and run IDs. This example uses the same statistics and export functions as local batches. It bypasses file import because the historical logs contain no complete summaries.
3. For an independent check, sort the five counts. The middle value is 20,351. The interquartile range is 20,398 − 16,727 = 3,671. Hosts and revisions vary, so these numbers describe this snapshot only.
4. To check a new build, inspect the [latest integration run](https://github.com/moneyflipin/appsec-workbench/actions/workflows/integration.yml). The workflow regenerates the CLI reports and checks browser output. Counts can vary and the snapshot remains fixed.

## What does the accuracy check measure?

The [seven labels](../frontend/evaluation.mjs) cover individual revision, file and rule combinations in the [small C fixtures](../sast/examples/demo). Six combinations should produce a finding and one should stay silent. The check runs on actual Cppcheck SARIF before vendor exclusions. It counts presence once per combination and reports unlabelled results separately. The test fails on any mismatch. An additional controlled test deliberately supplies one omission and one false alarm to verify the scorer.

The revisions share files. These seven checks are neither independent nor representative of other codebases. They guard against regressions in these examples. Estimating detection accuracy in production requires a separate labelled dataset with many more negative cases.

## Reproduce the report and timing checks

Run `npm --prefix frontend run showcase` with Node 24 to regenerate the two offline HTML reports, the CSV and the README chart. The integration test checks the committed files against the generator.

For a local comparison, use a trusted checkout of v0.6.0 and a directory of completed, distinct DAST summaries. The second argument points to code that Node imports.

```sh
git worktree add --detach ../workbench-v060 v0.6.0
node frontend/benchmark.mjs /path/to/summaries ../workbench-v060/frontend/src
```

The benchmark checks deep equality before timing. It alternates versions for six warm-up rounds and 30 measured rounds, with 40 calls per version per round. Each reported time covers one in-memory batch. Disk reads, scanning and rendering are excluded. Results depend on the machine and input files.
