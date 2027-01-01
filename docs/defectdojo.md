# A report compatibility check with OWASP DefectDojo

[Input manifest](defectdojo.json) · [Upstream fixtures](https://github.com/DefectDojo/django-DefectDojo/tree/f50394218cd9c229a7a9736117aa002325fe7ff6/unittests/scans) · [Verification script](../scripts/verify_sarif.py)

We opened 22 published SARIF fixtures from DefectDojo's parser tests in AppSec Workbench. They contain 243 results across 12 driver names. Some are constructed examples and some overlap. Counts refer to records, not unique vulnerabilities. We did not scan DefectDojo or run any of its code.

## When a dashboard understates errors

The [Semgrep fixture](https://github.com/DefectDojo/django-DefectDojo/blob/f50394218cd9c229a7a9736117aa002325fe7ff6/unittests/scans/sarif/issue_10191.json) has 77 results. The old browser reader classified all 77 as warnings. It used the rule's default level only when given a numeric rule index. With lookup by rule ID as well, the dashboard shows 35 errors and 42 warnings. An explicit result level still wins.

| Browser output across all 22 files | v0.8.0 | v0.9.0 |
| --- | ---: | ---: |
| Error | 13 | 63 |
| Warning | 122 | 72 |
| Note | 108 | 108 |
| Total | 243 | 243 |

The browser and Python reader now also substitute numbered arguments into rule and driver message templates. This changed 58 displayed messages. No placeholder text is executed as HTML.

## When a report has findings but the tool failed

The [SpotBugs fixture](https://github.com/DefectDojo/django-DefectDojo/blob/f50394218cd9c229a7a9736117aa002325fe7ff6/unittests/scans/sarif/spotbugs.sarif) declares an unsuccessful invocation and contains 56 notes. The dashboard keeps them visible with a warning and disables comparison. The summary command rejects the entire batch with status 2. Selecting only the other 21 files yields 187 results, including 63 errors, 72 warnings and 52 notes. A missing failure flag does not prove that the scan covered all intended files.

## Reproduce with no scanner installation

Use Node 24 and Python 3.11 or newer. From the Workbench root, pass the path to a local DefectDojo checkout at the pinned revision above. The verifier reads only the 22 manifest files, checks SHA-256 digests and compares ordered rule IDs, levels and rendered messages across both Workbench readers. It also checks aggregate totals and exit codes. It does not download the files.

```sh
python3 scripts/verify_sarif.py /path/to/django-DefectDojo
```

For a single file or a batch, run the summary command directly. It counts every result once per input. Suppression and deduplication policies are not applied. The limit is 10 MiB per file.

```sh
node frontend/sarif-summary.mjs sast/examples/saved/cppcheck/report.sarif
node frontend/sarif-summary.mjs --fail-on-error report-a.sarif report-b.sarif
```

| Exit | Meaning |
| ---: | --- |
| 0 | Summary produced. With the optional gate, no result had level error. |
| 1 | Summary produced. At least one error triggered the requested gate. |
| 2 | Input missing, unreadable, unsupported, oversized or incomplete. No partial totals. |

CLI output includes only aggregate counts. The fixture check measures interoperability. It provides no ground truth for detection precision or recall and does not establish full SARIF conformance.
