![DAST Workbench — time limits per run for the bundled profiles](../docs/workbench.svg)

[← AppSec Workbench](../README.md) · [Русский](../README.ru.md) · [Profiles](configs/) · [Go tests](main_test.go)

**Compare local test runs from a terminal.** Workbench records each run in a separate directory. The bundled [C program](examples/demo/check.c) reads a text file and classifies each line.

## Open the dashboard

From the **dast** directory on Linux, use Go 1.22+, Bash and Python 3.11+. You can inspect the dashboard without starting a job.

```sh
go test ./...
go build -o workbench .
./workbench --help
./workbench tui
```

| Key | Action |
| --- | --- |
| <kbd>1</kbd> – <kbd>4</kbd> | Select a mode |
| <kbd>O</kbd> / <kbd>R</kbd> | Edit the configuration path / restore the preset |
| <kbd>L</kbd> | Toggle the log |
| <kbd>Enter</kbd> | Start the selected job |
| <kbd>Q</kbd> | Exit while idle |

## Read the bundled profiles

| Profile | Question | Limit per run |
| --- | --- | ---: |
| [Compare](configs/demo.toml) | What changes across three input strategies? | 5 s |
| [Reuse](configs/reuse.toml) | What changes when earlier inputs are included? | 5 s |
| [Idle](configs/idle.toml) | When does coverage stop growing? | 15 s |

Compare uses three repetitions per strategy. Idle can stop early after three seconds without growth. These are configured limits, not benchmarks.

## Find a result

Open the relevant folder under **artifacts/**. Start with **summary.json** and inspect the logs if the job stopped early.

| Field | What to look for |
| --- | --- |
| `status` and `error` | Whether the job completed and any failure message |
| `duration_seconds` and `stop_reason` | How long it ran and why it stopped |
| `input_before` and `input_used` | Initial and final input counts |
| `artifacts` | Paths to the files written by the run |

<details>
<summary><strong>Runtime dependencies and privacy</strong></summary>

- The sample jobs require AFL++, afl-clang-fast and standard C build tools. Unit tests use temporary files and a stub for corpus handling.
- Terminal capture uses Xvfb, xterm, scrot and DejaVu Sans Mono. The dashboard labels are in Russian.
- TOML uses the Python standard library. Optional YAML support requires PyYAML visible to isolated Python.

Review build commands before starting a job. Only test authorized code. Keep logs, screenshots and inputs private as they may contain local paths or sensitive data.

</details>
