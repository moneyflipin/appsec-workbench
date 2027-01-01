#!/usr/bin/env bash
# Run only the repository's small, deterministic fixtures in a fresh checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -e sast/artifacts/controls || -e sast/artifacts/demo-before || -e sast/artifacts/demo-exceeded || -e dast/artifacts/compare ]]; then
  echo 'Use a fresh checkout so existing results are preserved.' >&2
  exit 1
fi
(
  cd sast
  python3 -m sast_project scan examples/configs/demo-before.toml --plain
  python3 -m sast_project report artifacts/demo-before --html artifacts/demo-before/preview.html
  code=0
  python3 -m sast_project scan examples/configs/demo-exceeded.toml --plain || code=$?
  test "$code" = 1
  python3 -m sast_project scan examples/configs/controls.toml --plain
)
(
  cd dast
  go build -o workbench .
  ./workbench fuzz configs/demo.toml || {
    tail -30 artifacts/compare/*/logs/build.txt || true
    tail -30 artifacts/compare/*/logs/fuzzing.txt || true
    exit 1
  }
  printf 'label\nlimit\nstrict\n' > artifacts/expected.txt
  for input in examples/demo/input/{a,b,c}; do
    examples/demo/check "$input"
  done > artifacts/actual.txt
  diff -u artifacts/expected.txt artifacts/actual.txt
)
