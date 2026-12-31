package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

func TestBuildStopsAtFirstError(t *testing.T) {
	dir := t.TempDir()
	c := Config{Work: dir, Build: "false | true\ntouch unexpected"}
	_, err := run(context.Background(), c, filepath.Join(dir, "run"), "fuzz", "", "", false, false, nil)
	if err == nil {
		t.Fatal("failed build reported success")
	}
	if _, err := os.Stat(filepath.Join(dir, "unexpected")); !os.IsNotExist(err) {
		t.Fatal("next command executed")
	}
	if _, err := os.Stat(filepath.Join(dir, "run", "summary.json")); err != nil {
		t.Fatal(err)
	}
}
func TestQueueNamesFromMultipleInstances(t *testing.T) {
	root := t.TempDir()
	prior := filepath.Join(root, "out")
	runDir := filepath.Join(root, "next")
	for _, name := range []string{"a", "b"} {
		q := filepath.Join(prior, name, "queue")
		if err := os.MkdirAll(q, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(q, "same"), []byte(name), 0644); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.MkdirAll(filepath.Join(runDir, "logs"), 0755); err != nil {
		t.Fatal(err)
	}
	// The stub isolates merge behavior.
	if err := os.WriteFile(filepath.Join(root, "afl-cmin"), []byte("#!/bin/sh\ncp -r \"$2\" \"$4\"\n"), 0755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", root+":"+os.Getenv("PATH"))
	seed := filepath.Join(root, "same")
	if err := os.WriteFile(seed, []byte("original"), 0644); err != nil {
		t.Fatal(err)
	}
	var r Result
	if err := prepare(context.Background(), Config{Work: root}, runDir, []string{seed}, prior, &r); err != nil {
		t.Fatal(err)
	}
	if r.Before != 1 || r.Merged != 3 || r.After != 3 {
		t.Fatal(r)
	}
	seen := map[string]bool{}
	inputs, e := files(filepath.Join(runDir, "input"))
	if e != nil {
		t.Fatal(e)
	}
	for _, p := range inputs {
		b, e := os.ReadFile(p)
		if e != nil {
			t.Fatal(e)
		}
		seen[string(b)] = true
	}
	for _, expected := range []string{"a", "b", "original"} {
		if !seen[expected] {
			t.Fatalf("lost input %q", expected)
		}
	}
}

func TestPreviousFindsSavedQueueFromCancelledRun(t *testing.T) {
	root := filepath.Join(t.TempDir(), "results [1]")
	old := filepath.Join(root, "01")
	newer := filepath.Join(root, "02")
	for _, run := range []string{old, newer} {
		if err := os.MkdirAll(filepath.Join(run, "out", "default", "queue"), 0755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(old, "out", "default", "queue", "saved"), []byte("case"), 0644); err != nil {
		t.Fatal(err)
	}
	for run, state := range map[string]string{old: "cancelled", newer: "error"} {
		if err := os.WriteFile(filepath.Join(run, "summary.json"), []byte(`{"status":"`+state+`"}`), 0644); err != nil {
			t.Fatal(err)
		}
	}
	out, err := previous(root)
	if err != nil || out != filepath.Join(old, "out") {
		t.Fatalf("previous = %q, %v", out, err)
	}
	seeds, err := queuedFiles(out)
	if err != nil || len(seeds) != 1 || filepath.Base(seeds[0]) != "saved" {
		t.Fatalf("queue = %v, %v", seeds, err)
	}
}

func TestCoverageObservationDuringShutdown(t *testing.T) {
	root := t.TempDir()
	runDir := filepath.Join(root, "run")
	if err := os.MkdirAll(filepath.Join(runDir, "logs"), 0755); err != nil {
		t.Fatal(err)
	}
	const mockAFL = `#!/bin/sh
set -eu
stats="$4/default/fuzzer_stats"
mkdir -p "$4/default"
publish() {
    printf 'execs_done : 10\nedges_found : %s\n' "$1" > "$stats"
}
trap 'publish 2; exit 0' INT
publish 1
while :; do sleep 0.05; done
`
	if err := os.WriteFile(filepath.Join(root, "afl-fuzz"), []byte(mockAFL), 0755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", root+":"+os.Getenv("PATH"))
	c := Config{Work: root}
	c.F.Command = []string{"./check"}
	c.F.Seconds = 5
	c.F.Idle = 1
	r := Result{}
	if err := fuzz(context.Background(), c, runDir, false, &r); err != nil {
		t.Fatal(err)
	}
	if r.Reason != "coverage_idle" || r.Idle < 1 || r.EdgesAtStop == nil || *r.EdgesAtStop != 1 ||
		!r.GrowthOnShutdown || r.Stats["edges_found"] != "2" {
		t.Fatalf("inconsistent coverage report: %+v", r)
	}
}
