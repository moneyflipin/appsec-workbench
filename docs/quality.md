# How to read the Cppcheck quality check

[Fixture labels](../frontend/evaluation.mjs) · [Baseline run](https://github.com/moneyflipin/appsec-workbench/actions/runs/53062839297) · [Current integration jobs](https://github.com/moneyflipin/appsec-workbench/actions/workflows/integration.yml)

Open a run and read the **examples** job summary. The raw counts accompany each percentage. A passing run means the recorded Cppcheck decisions on these small C examples agreed with the labels. This check covers the Cppcheck integration, not AFL++ detection performance.

## What counts as one decision?

Each label identifies a fixture group, relative file path and rule. Repeated warnings for the same key count once. A second warning is reported as a duplicate. Findings outside the labels trigger review and fail the gate. They cannot silently become false positives or true negatives.

| Inputs | Expected present | Expected absent | Role |
| --- | ---: | ---: | --- |
| [Before](../sast/examples/demo/before) | 3 | 0 | Existing findings |
| [After](../sast/examples/demo/after) | 3 | 1 | Change and fixed case |
| [Controls](../sast/examples/controls) | 0 | 6 | Two additional negatives for each rule |

The inputs include guarded pointer access, bounded array indices and width-limited string reads. The labels apply to the specified rules only. A silent result does not certify the entire file. The check runs before vendor filtering. It requires successful scanner status, SARIF results and a Cppcheck progress entry for each labelled file. Missing evidence invalidates the run. The policy check separately verifies that two active errors exceed the configured limit.

## Counts and rates

| Ground truth | Warning present | Warning absent |
| --- | --- | --- |
| Warning expected | TP | FN |
| Warning not expected | FP | TN |

- Precision = TP / (TP + FP). What fraction of reported label matches were expected?
- Recall = TP / (TP + FN). What fraction of expected matches were reported?
- F1 = 2TP / (2TP + FP + FN).
- False positive rate = FP / (FP + TN). Its denominator differs from precision.

A zero denominator displays a dash. The overall row uses pooled counts. Per-rule rows make weak categories visible. Compare the two shared rows for release changes. The [v0.7.0 snapshot](../frontend/baseline-v070.json) reconstructs the seven predictions from that release's seven labels and its verified zero mistakes. New controls never alter that comparison. Removing or relabelling a baseline key fails the check. A newly missed case fails even when a different improvement leaves the totals unchanged.

## Limits and reproduction

These examples were selected by the maintainers and reuse files across revisions. Six positive decisions include repeated code. There is no independent holdout. One false alarm moves the seven-negative rate by about 14 percentage points. Treat this as a regression check only. See [NIST SATE](https://www.nist.gov/itl/csd/secure-systems-and-applications/samate/static-analysis-tool-exposition-sate) for the broader evaluation context.

The [integration workflow](../.github/workflows/integration.yml) regenerates all three SARIF inputs. Run the following separately from the repository root to verify the scorer without running analyzers. The optional Python check needs scikit-learn 1.3 or later and compares Node with [scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.precision_recall_fscore_support.html) over 1,007 nonempty count combinations with up to six positives and seven negatives. Those are arithmetic tests, not new C programs.

```sh
node frontend/evaluation.test.mjs
python3 frontend/verify_metrics.py
```
