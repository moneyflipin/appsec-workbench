package main

import (
	"bytes"
	"context"
	_ "embed"
	"encoding/csv"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
)

//go:embed scripts/screens.py
var screens string

type Config struct {
	Work   string `json:"work_dir"`
	Output string `json:"output_dir"`
	Build  string `json:"build_command"`
	F      struct {
		Command     []string `json:"command"`
		Input       string   `json:"input"`
		Dictionary  string   `json:"dictionary"`
		Seconds     int      `json:"duration_seconds"`
		Repetitions int      `json:"repetitions"`
		Reuse       bool     `json:"reuse_corpus"`
		Idle        int      `json:"coverage_idle_seconds"`
	} `json:"fuzzing"`
}

const decoder = `import json,sys,pathlib
sys.tracebacklimit=0
p=pathlib.Path(sys.argv[1])
if p.suffix.lower()==".toml":
 import tomllib
 data=tomllib.loads(p.read_text(encoding="utf-8"))
elif p.suffix.lower() in (".yaml",".yml"):
 import yaml
 class UniqueKeysLoader(yaml.SafeLoader):
  def construct_mapping(self, node, deep=False):
   keys=set()
   for key_node, _ in node.value:
    if key_node.tag == "tag:yaml.org,2002:merge":
     key=("merge",)
    else:
     key=("key", self.construct_object(key_node, deep=True))
    if key in keys:
     raise yaml.constructor.ConstructorError(
      "while reading a mapping", node.start_mark, "duplicate YAML key", key_node.start_mark)
    keys.add(key)
   return super().construct_mapping(node, deep=deep)
 data=yaml.load(p.read_text(encoding="utf-8"), Loader=UniqueKeysLoader)
else: sys.exit("expected .toml, .yaml or .yml")
print(json.dumps(data))`

func path(base, name string) string {
	if filepath.IsAbs(name) || name == "" {
		return name
	}
	return filepath.Join(base, name)
}
func config(name string) (Config, error) {
	var c Config
	info, err := os.Stat(name)
	if err != nil {
		return c, fmt.Errorf("config: %w", err)
	}
	if !info.Mode().IsRegular() {
		return c, fmt.Errorf("config is not a regular file: %s", name)
	}
	raw, err := exec.Command("python3", "-I", "-c", decoder, name).CombinedOutput()
	if err != nil {
		return c, fmt.Errorf("read config: %w\n%s", err, raw)
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if err = d.Decode(&c); err != nil {
		return c, err
	}
	if c.Work == "" || c.Output == "" || strings.TrimSpace(c.Build) == "" || c.F.Input == "" || len(c.F.Command) == 0 || c.F.Command[0] == "" || c.F.Seconds <= 0 || int64(c.F.Seconds) > 9_223_372_036 || c.F.Idle < 0 || int64(c.F.Idle) > 9_223_372_036 || c.F.Repetitions < 0 {
		return c, errors.New("invalid paths, build_command, command or time limits")
	}
	base, err := filepath.Abs(filepath.Dir(name))
	if err != nil {
		return c, err
	}
	c.Work = path(base, c.Work)
	c.Output = path(base, c.Output)
	c.F.Input = path(base, c.F.Input)
	c.F.Dictionary = path(base, c.F.Dictionary)
	return c, nil
}
func files(dir string) ([]string, error) {
	entries, e := os.ReadDir(dir)
	if e != nil {
		return nil, e
	}
	var list []string
	for _, entry := range entries {
		if entry.Type().IsRegular() && !strings.HasPrefix(entry.Name(), ".") {
			list = append(list, filepath.Join(dir, entry.Name()))
		}
	}
	return list, nil
}
func copyFile(src, dst string) error {
	in, e := os.Open(src)
	if e != nil {
		return e
	}
	defer in.Close()
	out, e := os.Create(dst)
	if e != nil {
		return e
	}
	_, e = io.Copy(out, in)
	return errors.Join(e, out.Close())
}
func logged(ctx context.Context, dir, log string, cmd *exec.Cmd) error {
	f, err := os.Create(log)
	if err != nil {
		return err
	}
	defer f.Close()
	fmt.Fprintln(f, "$", cmd.String())
	cmd.Dir = dir
	cmd.Stdout = f
	cmd.Stderr = f
	finished, err := startProcess(ctx, cmd)
	if err == nil {
		select {
		case err = <-finished:
		case <-ctx.Done():
			err = errors.Join(ctx.Err(), stopProcess(cmd, finished, true))
		}
	}
	fmt.Fprintf(f, "\nexit: %v\n", cmd.ProcessState)
	if err != nil {
		return fmt.Errorf("%w (see %s)", err, log)
	}
	return nil
}

func startProcess(ctx context.Context, cmd *exec.Cmd) (<-chan error, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	finished := make(chan error, 1)
	go func() { finished <- cmd.Wait() }()
	return finished, nil
}

func stopProcess(cmd *exec.Cmd, finished <-chan error, group bool) error {
	pid := cmd.Process.Pid
	if group {
		pid = -pid
	}
	err := syscall.Kill(pid, syscall.SIGINT)
	if errors.Is(err, syscall.ESRCH) {
		err = nil
	}
	timer := time.NewTimer(5 * time.Second)
	defer timer.Stop()
	select {
	case exit := <-finished:
		return errors.Join(err, exit)
	case <-timer.C:
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-finished
		return errors.Join(err, errors.New("process did not stop after SIGINT"))
	}
}
func stats(file string) map[string]string {
	data, _ := os.ReadFile(file)
	s := map[string]string{}
	for _, line := range strings.Split(string(data), "\n") {
		k, v, ok := strings.Cut(line, ":")
		if ok {
			s[strings.TrimSpace(k)] = strings.TrimSpace(v)
		}
	}
	return s
}

type Result struct {
	Status           string            `json:"status"`
	Error            string            `json:"error,omitempty"`
	Mode             string            `json:"mode"`
	Arch             string            `json:"architecture"`
	Work             string            `json:"work_dir"`
	Build            string            `json:"build_command"`
	Target           []string          `json:"target_command"`
	AFL              []string          `json:"afl_command,omitempty"`
	Cmin             []string          `json:"cmin_command,omitempty"`
	Previous         string            `json:"previous_out,omitempty"`
	Before           int               `json:"input_before"`
	Merged           int               `json:"input_merged"`
	After            int               `json:"input_used"`
	Duration         float64           `json:"duration_seconds"`
	Idle             float64           `json:"seconds_without_growth"`
	EdgesAtStop      *uint64           `json:"edges_at_stop,omitempty"`
	GrowthOnShutdown bool              `json:"growth_observed_during_shutdown,omitempty"`
	Reason           string            `json:"stop_reason,omitempty"`
	Stats            map[string]string `json:"fuzzer_stats,omitempty"`
	Artifacts        map[string]string `json:"artifacts"`
}

// previous chooses a finished archive with usable queues. The standalone
// out directory also supports importing results from outside this program.
func previous(root string) (string, error) {
	entries, err := os.ReadDir(root)
	if err != nil {
		return "", err
	}
	for i := len(entries) - 1; i >= 0; i-- {
		if !entries[i].IsDir() {
			continue
		}
		run := filepath.Join(root, entries[i].Name())
		raw, err := os.ReadFile(filepath.Join(run, "summary.json"))
		var r Result
		if err != nil || json.Unmarshal(raw, &r) != nil {
			continue
		}
		switch r.Status {
		case "ok", "cancelled", "error":
			out := filepath.Join(run, "out")
			seeds, err := queuedFiles(out)
			if err != nil {
				return "", err
			}
			if len(seeds) > 0 {
				return out, nil
			}
		}
	}
	out := filepath.Join(root, "out")
	seeds, err := queuedFiles(out)
	if len(seeds) > 0 || err != nil {
		return out, err
	}
	return "", nil
}

func queuedFiles(out string) ([]string, error) {
	entries, err := os.ReadDir(out)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var seeds []string
	for _, entry := range entries {
		if !entry.IsDir() {
			continue
		}
		queue := filepath.Join(out, entry.Name())
		if entry.Name() != "queue" {
			queue = filepath.Join(queue, "queue")
		}
		found, err := files(queue)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		seeds = append(seeds, found...)
	}
	return seeds, nil
}
func prepare(ctx context.Context, c Config, dir string, seeds []string, prior string, r *Result) error {
	r.Before = len(seeds)
	merged := append([]string{}, seeds...)
	if prior != "" {
		r.Previous, _ = filepath.Rel(dir, prior)
		saved, err := queuedFiles(prior)
		if err != nil {
			return err
		}
		merged = append(merged, saved...)
	}
	r.Merged = len(merged)
	input := filepath.Join(dir, "input")
	stage := input
	if prior != "" {
		stage = filepath.Join(dir, "merged")
	}
	if e := os.Mkdir(stage, 0755); e != nil {
		return e
	}
	for i, s := range merged {
		if err := ctx.Err(); err != nil {
			return err
		}
		name := filepath.Base(s)
		if prior != "" {
			name = fmt.Sprintf("seed-%06d", i)
		}
		if e := copyFile(s, filepath.Join(stage, name)); e != nil {
			return e
		}
	}
	if prior != "" {
		args := append([]string{"-i", stage, "-o", input, "--"}, c.F.Command...)
		cmd := exec.Command("afl-cmin", args...)
		r.Cmin = cmd.Args
		if e := logged(ctx, c.Work, filepath.Join(dir, "logs", "cmin.txt"), cmd); e != nil {
			return e
		}
	}
	used, e := files(input)
	r.After = len(used)
	if e == nil && r.After == 0 {
		return errors.New("empty corpus")
	}
	return e
}
func fuzz(ctx context.Context, c Config, dir string, dict bool, r *Result) error {
	args := []string{"-i", filepath.Join(dir, "input"), "-o", filepath.Join(dir, "out")}
	if dict {
		dst := filepath.Join(dir, "dictionary.dict")
		if err := copyFile(c.F.Dictionary, dst); err != nil {
			return err
		}
		args = append(args, "-x", dst)
		r.Artifacts["dictionary"] = "dictionary.dict"
	}
	args = append(append(args, "--"), c.F.Command...)
	cmd := exec.Command("afl-fuzz", args...)
	r.AFL = cmd.Args
	cmd.Dir = c.Work
	for _, item := range os.Environ() {
		key, _, _ := strings.Cut(item, "=")
		switch key {
		case "AFL_NO_UI", "AFL_FORCE_UI", "AFL_FUZZER_STATS_UPDATE_INTERVAL":
		default:
			cmd.Env = append(cmd.Env, item)
		}
	}
	cmd.Env = append(cmd.Env, "AFL_FORCE_UI=1", "AFL_FUZZER_STATS_UPDATE_INTERVAL=1")
	log, err := os.Create(filepath.Join(dir, "logs", "fuzzing.txt"))
	if err != nil {
		return err
	}
	defer log.Close()
	fmt.Fprintln(log, "$", cmd.String())
	cmd.Stdout = log
	cmd.Stderr = log
	start := time.Now()
	finished, err := startProcess(ctx, cmd)
	if err != nil {
		return fmt.Errorf("start afl-fuzz: %w", err)
	}

	statfile := filepath.Join(dir, "out", "default", "fuzzer_stats")
	deadline := start.Add(time.Duration(c.F.Seconds) * time.Second)
	tick := time.NewTicker(100 * time.Millisecond)
	defer tick.Stop()
	var last time.Time
	var peak uint64
	var stopped time.Time
	for r.Reason == "" {
		select {
		case <-ctx.Done():
			stopped = time.Now()
			r.Reason = "interrupted"
		case err = <-finished:
			r.Duration = time.Since(start).Seconds()
			r.Stats = stats(statfile)
			return fmt.Errorf("afl-fuzz exited before stop (%v), see logs/fuzzing.txt", err)
		case <-tick.C:
			now := time.Now()
			if edges, parseErr := strconv.ParseUint(stats(statfile)["edges_found"], 10, 64); parseErr == nil && (last.IsZero() || edges > peak) {
				peak = edges
				last = now
			}
			idleDeadline := last.Add(time.Duration(c.F.Idle) * time.Second)
			if c.F.Idle > 0 && !last.IsZero() && idleDeadline.Before(deadline) && !now.Before(idleDeadline) {
				r.Reason = "coverage_idle"
			} else if !now.Before(deadline) {
				r.Reason = "duration_limit"
			}
			stopped = now
		}
	}
	err = stopProcess(cmd, finished, false)
	r.Duration = time.Since(start).Seconds()
	r.Stats = stats(statfile)
	if !last.IsZero() {
		r.Idle = stopped.Sub(last).Seconds()
		r.EdgesAtStop = &peak
		finalEdges, parseErr := strconv.ParseUint(r.Stats["edges_found"], 10, 64)
		r.GrowthOnShutdown = parseErr == nil && finalEdges > peak
	}
	if r.Reason == "interrupted" {
		return errors.Join(ctx.Err(), err)
	}
	if err != nil {
		return fmt.Errorf("stop afl-fuzz: %w", err)
	}
	if _, err := strconv.ParseUint(r.Stats["execs_done"], 10, 64); err != nil {
		return errors.New("missing final AFL stats")
	}
	if c.F.Idle > 0 && last.IsZero() {
		if _, parseErr := strconv.ParseUint(r.Stats["edges_found"], 10, 64); parseErr != nil {
			return errors.New("missing edges_found for idle tracking")
		}
	}
	return nil
}
func save(dir string, r Result) error {
	b, e := json.MarshalIndent(r, "", "  ")
	if e != nil {
		return e
	}
	tmp := filepath.Join(dir, "summary.tmp")
	if e = os.WriteFile(tmp, append(b, '\n'), 0644); e != nil {
		return e
	}
	return os.Rename(tmp, filepath.Join(dir, "summary.json"))
}

type Progress struct {
	Path string
	Run  string
	Step string
}

type Reporter func(Progress)

func report(update Reporter, dir, run, step string) {
	if update != nil {
		update(Progress{Path: dir, Run: run, Step: step})
	}
}

func screenshot(dir, stage string) error {
	msg, err := exec.Command("python3", "-I", "-c", screens, dir, stage).CombinedOutput()
	if err != nil {
		return fmt.Errorf("%s screenshot: %w: %s", stage, err, msg)
	}
	return nil
}

func run(ctx context.Context, c Config, dir, mode, buildLog, prior string, single, dict bool, update Reporter) (r Result, err error) {
	r = Result{
		Mode: mode, Arch: runtime.GOARCH, Work: c.Work, Build: c.Build, Target: c.F.Command,
		Artifacts: map[string]string{},
	}
	if err = os.MkdirAll(filepath.Join(dir, "logs"), 0755); err != nil {
		return
	}
	var captureErr error
	defer func() {
		err = errors.Join(err, captureErr)
		r.Status = "ok"
		if err != nil {
			r.Status = "error"
			if errors.Is(err, context.Canceled) {
				r.Status = "cancelled"
			}
			r.Error = err.Error()
		}
		for key, name := range map[string]string{
			"input": "input", "out": "out", "build": "logs/build.txt",
			"fuzzing": "logs/fuzzing.txt", "cmin": "logs/cmin.txt", "merged": "merged",
			"build_screenshot": "screenshots/build.png", "fuzzing_screenshot": "screenshots/fuzzing.png",
		} {
			if _, statErr := os.Stat(filepath.Join(dir, name)); statErr == nil {
				r.Artifacts[key] = name
			}
		}
		err = errors.Join(err, save(dir, r))
	}()

	report(update, dir, mode, "build")
	dest := filepath.Join(dir, "logs", "build.txt")
	if buildLog == "" {
		err = logged(ctx, c.Work, dest, exec.Command("bash", "-eo", "pipefail", "-c", c.Build))
	} else {
		err = copyFile(buildLog, dest)
	}
	if err != nil {
		return
	}
	target := c.F.Command[0]
	if strings.Contains(target, "/") {
		target = path(c.Work, target)
	}
	if _, err = exec.LookPath(target); err != nil {
		return r, fmt.Errorf("target program: %w", err)
	}
	report(update, dir, mode, "screens")
	if buildLog == "" {
		captureErr = screenshot(dir, "build")
	} else {
		shots := filepath.Join(dir, "screenshots")
		if captureErr = os.Mkdir(shots, 0755); captureErr == nil {
			firstShot := filepath.Join(filepath.Dir(buildLog), "..", "screenshots", "build.png")
			captureErr = copyFile(firstShot, filepath.Join(shots, "build.png"))
		}
	}
	seeds, err := files(c.F.Input)
	if err != nil {
		return r, err
	}
	if len(seeds) == 0 {
		return r, errors.New("empty input directory")
	}
	if single {
		seeds = seeds[:1]
	}
	report(update, dir, mode, "prepare")
	if err = prepare(ctx, c, dir, seeds, prior, &r); err != nil {
		return
	}
	report(update, dir, mode, "fuzz")
	err = fuzz(ctx, c, dir, dict, &r)
	if err == nil || errors.Is(err, context.Canceled) && r.Reason == "interrupted" {
		report(update, dir, mode, "screens")
		if screenshotErr := screenshot(dir, "fuzzing"); screenshotErr != nil {
			err = errors.Join(err, screenshotErr)
		} else {
			r.Artifacts["screenshots"] = "screenshots"
		}
	}
	return
}

func validate(c Config, compare bool) error {
	directory, err := os.Stat(c.Work)
	if err != nil {
		return fmt.Errorf("work_dir: %w", err)
	}
	if !directory.IsDir() {
		return fmt.Errorf("work_dir is not a directory: %s", c.Work)
	}
	seeds, err := files(c.F.Input)
	if err != nil {
		return fmt.Errorf("input: %w", err)
	}
	if len(seeds) == 0 {
		return fmt.Errorf("no seed files in %s", c.F.Input)
	}
	if compare && (c.F.Repetitions == 1 || c.F.Dictionary == "") {
		return errors.New("compare requires a dictionary and at least two repetitions")
	}
	if c.F.Dictionary != "" {
		dict, err := os.Stat(c.F.Dictionary)
		if err != nil {
			return fmt.Errorf("dictionary: %w", err)
		}
		if !dict.Mode().IsRegular() {
			return fmt.Errorf("dictionary is not a file: %s", c.F.Dictionary)
		}
	}
	return nil
}

func lockWork(ctx context.Context, dir string) (*os.File, error) {
	lock, err := os.Open(dir)
	if err != nil {
		return nil, err
	}
	for ctx.Err() == nil {
		err := syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if err == nil {
			return lock, nil
		}
		if !errors.Is(err, syscall.EWOULDBLOCK) && !errors.Is(err, syscall.EINTR) {
			lock.Close()
			return nil, err
		}
		select {
		case <-ctx.Done():
		case <-time.After(100 * time.Millisecond):
		}
	}
	lock.Close()
	return nil, ctx.Err()
}

func experiment(ctx context.Context, c Config, compare bool, update Reporter) error {
	if err := validate(c, compare); err != nil {
		return err
	}
	report(update, "", "", "lock")
	lock, err := lockWork(ctx, c.Work)
	if err != nil {
		return err
	}
	defer lock.Close()
	if err := os.MkdirAll(c.Output, 0755); err != nil {
		return err
	}
	prior := ""
	if !compare && c.F.Reuse {
		prior, err = previous(c.Output)
		if err != nil {
			return err
		}
	}
	dir, err := os.MkdirTemp(c.Output, time.Now().UTC().Format("20060102T150405.000000000Z")+"-")
	if err != nil {
		return err
	}
	report(update, dir, "", "start")
	if !compare {
		_, err = run(ctx, c, dir, "fuzz", "", prior, false, c.F.Dictionary != "", update)
		return err
	}
	return compareRuns(ctx, c, dir, update)
}

func compareRuns(ctx context.Context, c Config, dir string, update Reporter) error {
	if c.F.Repetitions == 0 {
		c.F.Repetitions = 3
	}
	c.F.Idle = 0
	f, err := os.Create(filepath.Join(dir, "comparison.csv"))
	if err != nil {
		return err
	}
	defer f.Close()
	w := csv.NewWriter(f)
	if err := w.Write([]string{"run", "configuration", "repeat", "execs_done", "corpus_count", "status"}); err != nil {
		return err
	}
	build := ""
	modes := []string{"single", "corpus", "corpus-dictionary"}
	for rep := 0; rep < c.F.Repetitions; rep++ {
		for j := range modes {
			if err := ctx.Err(); err != nil {
				return err
			}
			mode := modes[(j+rep)%len(modes)]
			name := fmt.Sprintf("%02d-%s", rep+1, mode)
			p := filepath.Join(dir, name)
			r, runErr := run(ctx, c, p, mode, build, "", mode == "single", mode == "corpus-dictionary", update)
			writeErr := w.Write([]string{name, mode, strconv.Itoa(rep + 1), r.Stats["execs_done"], r.Stats["corpus_count"], r.Status})
			w.Flush()
			if err := errors.Join(runErr, writeErr, w.Error()); err != nil {
				return err
			}
			if build == "" {
				build = filepath.Join(p, "logs", "build.txt")
			}
		}
	}
	return nil
}

const usage = `dast tui [CONFIG]    open the terminal interface
dast fuzz CONFIG     build and run with settings from the config
dast compare CONFIG  compare three corpus settings
dast reuse CONFIG    run with corpus reuse enabled
dast idle CONFIG     run with the config's coverage_idle_seconds`

func selectMode(c Config, mode string) (Config, bool, error) {
	switch mode {
	case "fuzz", "compare":
	case "reuse":
		c.F.Reuse = true
	case "idle":
		if c.F.Idle == 0 {
			return c, false, errors.New("idle requires a positive coverage_idle_seconds")
		}
	default:
		return c, false, fmt.Errorf("unknown command %q", mode)
	}
	return c, mode == "compare", nil
}

func main() {
	os.Exit(cli(os.Args[1:]))
}

func cli(args []string) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Println(usage)
		return 0
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	var err error
	switch {
	case len(args) == 0 || args[0] == "tui" && len(args) <= 2:
		var file string
		if len(args) == 2 {
			file = args[1]
		}
		err = terminalUI(ctx, file)
	case len(args) == 2 && args[0] != "tui":
		var c Config
		var compare bool
		c, err = config(args[1])
		if err == nil {
			c, compare, err = selectMode(c, args[0])
		}
		if err == nil {
			err = experiment(ctx, c, compare, func(p Progress) {
				if p.Step == "start" || compare && p.Step == "build" {
					fmt.Println(p.Path)
				}
			})
		}
	default:
		fmt.Fprintln(os.Stderr, usage)
		return 2
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		if errors.Is(err, context.Canceled) {
			return 130
		}
		return 1
	}
	return 0
}
