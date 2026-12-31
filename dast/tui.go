package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unicode"
	"unicode/utf8"
	"unsafe"
)

type menuItem struct {
	title, mode, preset, description string
	budget                           string
}

var menu = []menuItem{
	{"Сравнение корпуса и словаря", "compare", "demo.toml", "Один вход, весь корпус и корпус со словарём на одной сборке.", "9 × 5 с"},
	{"Переиспользование корпуса", "reuse", "reuse.toml", "Объединяет прошлые очереди с исходным корпусом и минимизирует входы.", "5 с"},
	{"Остановка по покрытию", "idle", "idle.toml", "Завершает прогон по общему лимиту или при остановке роста покрытия.", "до 15 с · простой 3 с"},
	{"Запуск по конфигурации", "fuzz", "demo.toml", "Локальный пример на C.", "5 с"},
}


type plan struct {
	seconds, total int
	idle           int
}

type stageUpdate struct {
	progress Progress
	plan     plan
}

type dashboard struct {
	selected int
	file     string
	editing  bool
	showLog  bool
	draft    []rune
	output   string
	progress Progress
	plan     plan
	index    int
	state    string
	stageAt  time.Time
	message  string
	cancel   context.CancelFunc
}

const (
	keyUp rune = -iota - 1
	keyDown
)

func terminalUI(ctx context.Context, file string) error {
	rows, columns, err := windowSize()
	if err != nil {
		return errors.New("tui requires an interactive terminal; see dast --help")
	}
	saved, err := stty("-g")
	if err != nil {
		return fmt.Errorf("configure terminal input: %w", err)
	}
	if _, err := stty("-icanon", "-echo", "-isig", "-ixon", "min", "0", "time", "1"); err != nil {
		return err
	}
	fmt.Print("\x1b[?1049h\x1b[?25l")
	defer func() {
		fmt.Print("\x1b[0m\x1b[?25h\x1b[?1049l")
		_, _ = stty(strings.TrimSpace(saved))
	}()

	d := dashboard{file: file}
	screen := terminalScreen{color: os.Getenv("TERM") != "dumb"}
	if _, plain := os.LookupEnv("NO_COLOR"); plain {
		screen.color = false
	}
	keys := make(chan rune)
	keyContext, stopReading := context.WithCancel(ctx)
	defer stopReading()
	go readKeys(keyContext, keys)
	updates := make(chan stageUpdate, 1)
	done := make(chan error, 1)
	tick := time.NewTicker(400 * time.Millisecond)
	defer tick.Stop()

	stopRun := func() {
		if d.cancel != nil {
			d.cancel()
			<-done
		}
	}
	for {
		screen.draw(rows, columns, d.view(rows, max(0, columns-1)))
		select {
		case <-ctx.Done():
			stopRun()
			return nil
		case u := <-updates:
			d.apply(u)
		case err := <-done:
			// A buffered stage event can arrive just before the run returns.
			select {
			case u := <-updates:
				d.apply(u)
			default:
			}
			d.finish(err)
		case key, ok := <-keys:
			if !ok {
				stopRun()
				return nil
			}
			switch {
			case d.editing:
				d.edit(key)
			case d.cancel != nil:
				if key == 's' || key == 'S' || key == 3 {
					d.state = "stopping"
					d.cancel()
				} else if key == 'l' || key == 'L' {
					d.showLog = !d.showLog
				}
			default:
				switch key {
				case 'q', 'Q', 3:
					return nil
				case keyUp, 'k':
					d.selected = (d.selected + len(menu) - 1) % len(menu)
				case keyDown, 'j':
					d.selected = (d.selected + 1) % len(menu)
				case '1', '2', '3', '4':
					d.selected = int(key - '1')
				case 'o', 'O':
					d.editing = true
					d.draft = []rune(d.configPath())
				case 'r', 'R':
					d.file = ""
				case 'l', 'L':
					d.showLog = !d.showLog
				case '\r', '\n':
					item := menu[d.selected]
					campaign, cancel := context.WithCancel(ctx)
					d.cancel = cancel
					d.output, d.message, d.index = "", "", 0
					d.plan = plan{}
					d.state = "running"
					d.progress = Progress{Step: "config"}
					d.stageAt = time.Now()
					go runFromDashboard(campaign, d.configPath(), item.mode, updates, done)
				}
			}
		case <-tick.C:
			if height, width, err := windowSize(); err == nil {
				rows, columns = height, width
			}
		}
	}
}

func windowSize() (int, int, error) {
	var size struct{ rows, columns, x, y uint16 }
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, os.Stdout.Fd(), syscall.TIOCGWINSZ, uintptr(unsafe.Pointer(&size)))
	if errno != 0 {
		return 0, 0, errno
	}
	if size.rows == 0 || size.columns == 0 {
		return 24, 80, nil
	}
	return int(size.rows), int(size.columns), nil
}

func stty(args ...string) (string, error) {
	cmd := exec.Command("stty", args...)
	cmd.Stdin = os.Stdin
	output, err := cmd.Output()
	return string(output), err
}

func readKeys(ctx context.Context, keys chan<- rune) {
	defer close(keys)
	var input []byte
	var block [512]byte
	for ctx.Err() == nil {
		n, err := syscall.Read(int(os.Stdin.Fd()), block[:])
		if err == syscall.EINTR {
			continue
		}
		if err != nil {
			return
		}
		input = append(input, block[:n]...)
		for len(input) > 0 {
			key, consumed := decodeKey(input, n == 0)
			if consumed == 0 {
				break
			}
			input = input[consumed:]
			if key == 0 {
				continue
			}
			select {
			case keys <- key:
			case <-ctx.Done():
				return
			}
		}
	}
}

func decodeKey(data []byte, timedOut bool) (rune, int) {
	if data[0] != 27 {
		if !utf8.FullRune(data) && !timedOut {
			return 0, 0
		}
		return utf8.DecodeRune(data)
	}
	if len(data) == 1 || data[1] != '[' && data[1] != 'O' {
		if len(data) == 1 && !timedOut {
			return 0, 0
		}
		return 27, 1
	}
	for i, b := range data[2:] {
		if b >= 0x40 && b <= 0x7e {
			switch b {
			case 'A':
				return keyUp, i + 3
			case 'B':
				return keyDown, i + 3
			}
			return 0, i + 3
		}
	}
	if timedOut || len(data) > 32 {
		return 0, len(data)
	}
	return 0, 0
}

func runFromDashboard(ctx context.Context, name, mode string, updates chan<- stageUpdate, done chan<- error) {
	send := func(u stageUpdate) {
		select {
		case updates <- u:
		case <-ctx.Done():
		}
	}
	c, err := config(dashboardConfig(name))
	if err == nil {
		var compare bool
		c, compare, err = selectMode(c, mode)
		if err == nil {
			p := plan{seconds: c.F.Seconds, total: 1, idle: c.F.Idle}
			if compare {
				repetitions := c.F.Repetitions
				if repetitions == 0 {
					repetitions = 3
				}
				p.total, p.idle = repetitions*3, 0
			}
			send(stageUpdate{plan: p})
			err = experiment(ctx, c, compare, func(p Progress) {
				send(stageUpdate{progress: p})
			})
		}
	}
	done <- err
}

func (d *dashboard) apply(u stageUpdate) {
	if u.plan.total > 0 {
		d.plan = u.plan
		return
	}
	d.progress = u.progress
	d.stageAt = time.Now()
	switch u.progress.Step {
	case "start":
		d.output = u.progress.Path
	case "build":
		d.index++
	}
}

func (d *dashboard) finish(err error) {
	d.cancel()
	d.cancel = nil
	d.state = "done"
	switch {
	case errors.Is(err, context.Canceled):
		d.state = "cancelled"
	case err != nil:
		d.state = "failed"
		d.message = strings.TrimSpace(err.Error())
	}
}

func (d *dashboard) preset() (file, budget, description string) {
	item := menu[d.selected]
	file, budget, description = item.preset, item.budget, item.description
	return locatePreset(filepath.Join("configs", file)), budget, description
}

func dashboardConfig(name string) string {
	name = strings.TrimSpace(name)
	if strings.HasPrefix(name, "~/") {
		if home, err := os.UserHomeDir(); err == nil {
			name = filepath.Join(home, strings.TrimPrefix(name, "~/"))
		}
	}
	external := os.Getenv("DAST_WORKSPACE")
	if external == "" {
		return name
	}
	if filepath.IsAbs(name) {
		if rel, err := filepath.Rel(external, name); err == nil && filepath.IsLocal(rel) {
			return filepath.Join("/workspace", rel)
		}
	} else if filepath.IsLocal(name) {
		if _, err := os.Stat(name); os.IsNotExist(err) {
			if candidate := filepath.Join("/workspace", name); fileExists(candidate) {
				return candidate
			}
		}
	}
	return name
}

func fileExists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func locatePreset(relative string) string {
	if fileExists(relative) {
		return relative
	}
	if executable, err := os.Executable(); err == nil {
		if resolved, err := filepath.EvalSymlinks(executable); err == nil {
			executable = resolved
		}
		candidate := filepath.Join(filepath.Dir(executable), "..", relative)
		if fileExists(candidate) {
			return candidate
		}
	}
	return relative
}

func (d *dashboard) configPath() string {
	if d.file != "" {
		return d.file
	}
	file, _, _ := d.preset()
	return file
}

func (d *dashboard) edit(key rune) {
	switch key {
	case 3, 27:
		d.editing = false
	case '\r', '\n':
		d.file = strings.TrimSpace(string(d.draft))
		d.editing = false
	case 21:
		d.draft = nil
	case 8, 127:
		if len(d.draft) > 0 {
			d.draft = d.draft[:len(d.draft)-1]
		}
	default:
		if unicode.IsPrint(key) {
			d.draft = append(d.draft, key)
		}
	}
}

func readResult(path string) Result {
	var r Result
	if path != "" {
		if data, err := os.ReadFile(filepath.Join(path, "summary.json")); err == nil {
			_ = json.Unmarshal(data, &r)
		}
	}
	return r
}

func tail(path string, lines int) []string {
	file, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return nil
	}
	const limit = 8192
	offset := max(0, info.Size()-limit)
	if _, err := file.Seek(offset, io.SeekStart); err != nil {
		return nil
	}
	data, err := io.ReadAll(io.LimitReader(file, limit))
	if err != nil {
		return nil
	}
	log := strings.Split(strings.TrimSpace(string(data)), "\n")
	if offset > 0 && len(log) > 1 {
		log = log[1:]
	}
	return log[max(0, len(log)-lines):]
}
