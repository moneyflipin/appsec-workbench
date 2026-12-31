# DAST Workbench

A Linux terminal interface and CLI for recording local test runs. The included [C example](examples/demo/check.c) classifies lines from a file. Its sample input set contains three small text files.

## Build and inspect

Use Go 1.22+, Bash and Python 3.11+. Run from this directory.

```sh
go test ./...
go build -o workbench .
./workbench --help
./workbench tui
```

Press **1–4** to select a mode, **O** to inspect or edit the configuration path, **L** to toggle the log and **Q** to exit when idle. Enter starts the selected job. The dashboard labels are in Russian.

The [bundled profiles](configs/) use the same local example. Actual jobs need AFL++, afl-clang-fast and standard C build tools. Terminal capture uses Xvfb, xterm, scrot and DejaVu Sans Mono. TOML uses the Python standard library. Optional YAML support requires PyYAML visible to isolated Python.

Look under `artifacts/` for local results. A run directory can contain a summary.json, logs and screenshots. Treat them as private since they can include local paths, command output and input data. The unit tests use temporary files and a stub for corpus handling.
