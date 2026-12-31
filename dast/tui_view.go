package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
	"unicode"
)

type ink string

const (
	plain   ink = ""
	dim     ink = "90"
	strong  ink = "1"
	accent  ink = "1;36"
	good    ink = "1;32"
	warning ink = "1;33"
	bad     ink = "1;31"
)

type segment struct {
	ink  ink
	text string
}

type row []segment

func line(color ink, text string) row {
	return row{{color, text}}
}

type terminalScreen struct {
	rows, columns int
	last          []string
	color         bool
}

func (s *terminalScreen) draw(rows, columns int, view []row) {
	var out strings.Builder
	if rows != s.rows || columns != s.columns {
		s.rows, s.columns = rows, columns
		s.last = make([]string, rows)
		out.WriteString("\x1b[2J")
	}
	for i := 0; i < rows; i++ {
		next := ""
		if i < len(view) {
			next = s.render(view[i], columns-1)
		}
		if next != s.last[i] {
			fmt.Fprintf(&out, "\x1b[%d;1H%s\x1b[K", i+1, next)
			s.last[i] = next
		}
	}
	if out.Len() != 0 {
		_, _ = os.Stdout.WriteString(out.String())
	}
}

func (s *terminalScreen) render(row row, width int) string {
	var out strings.Builder
	for _, part := range row {
		value := clip(part.text, width)
		if value == "" {
			continue
		}
		if s.color && part.ink != plain {
			fmt.Fprintf(&out, "\x1b[%sm%s\x1b[0m", part.ink, value)
		} else {
			out.WriteString(value)
		}
		width -= textWidth(value)
	}
	return out.String()
}

func (d *dashboard) view(height, width int) []row {
	if height < 9 || width < 39 {
		return []row{
			line(accent, " DAST / Workbench"),
			line(plain, " Размер окна — от 40 × 9"),
			line(dim, " Q выход · S остановить"),
		}
	}
	gutter := "  "
	if width < 61 {
		gutter = " "
	}
	rule := line(dim, gutter+strings.Repeat("─", max(0, width-2*len(gutter))))
	header := row{{accent, gutter + "DAST"}, {dim, "  /  "}, {strong, "Workbench"}, {dim, "  ·  AFL++"}}
	body := []row{header, rule}
	item := menu[d.selected]
	preset, budget, description := d.preset()
	profile := "Быстрая проверка"
	if d.file != "" {
		profile, budget, description = "Свой конфиг", "Из конфигурации", item.description
	}

	choices := make([]row, 0, len(menu))
	for i, choice := range menu {
		if i == d.selected {
			choices = append(choices, line(accent, fmt.Sprintf("%s› %d  %s", gutter, i+1, choice.title)))
		} else {
			choices = append(choices, line(plain, fmt.Sprintf("%s  %d  %s", gutter, i+1, choice.title)))
		}
	}
	configFile := preset
	if d.file != "" {
		configFile = d.file
	}
	details := []row{
		{{dim, "Профиль    "}, {strong, profile}},
		{{dim, "Время      "}, {plain, budget}},
		{{dim, "Конфиг     "}, {plain, configFile}},
		line(dim, description),
	}
	if width >= 105 {
		leftWidth := 38
		for i, choice := range choices {
			padding := strings.Repeat(" ", leftWidth-textWidth(choice[0].text))
			body = append(body, append(append(choice, segment{dim, padding + "│   "}), details[i]...))
		}
	} else {
		body = append(body, choices...)
		body = append(body, nil)
		body = append(body, row{{dim, gutter}, {strong, profile}, {dim, "  ·  "}, {plain, budget}})
		body = append(body, pathRow(gutter, "Конфиг", configFile, width))
	}
	if d.editing {
		body = append(body, rule, line(accent, gutter+"Изменить конфигурацию"))
		body = append(body, line(plain, gutter+clipStart(string(d.draft)+"▏", width-len(gutter))))
	} else if d.state != "" {
		body = append(body, rule)
		body = append(body, d.runView(gutter, width, max(0, height-len(body)-2))...)
	} else if height >= 16 && width < 105 {
		body = append(body, nil, line(dim, gutter+description))
	}
	footer := d.footer(gutter, width)
	limit := height - len(footer) - 1
	// Prioritize the editor and run status over the menu in a short window.
	if len(body) > limit {
		if d.editing || d.state != "" {
			body = append(body[:2], body[len(body)-(limit-2):]...)
		} else {
			body = body[:limit]
		}
	}
	for len(body) < limit {
		body = append(body, nil)
	}
	body = append(body, rule)
	return append(body, footer...)
}

func (d *dashboard) footer(gutter string, width int) []row {
	guide := func(pairs ...string) row {
		result := row{{plain, gutter}}
		for i := 0; i < len(pairs); i += 2 {
			result = append(result, segment{accent, pairs[i]}, segment{plain, " " + pairs[i+1] + "   "})
		}
		return result
	}
	if d.editing {
		return []row{guide("Enter", "принять", "Esc", "отмена", "Ctrl+U", "очистить")}
	}
	if d.cancel != nil {
		return []row{guide("S / Ctrl+C", "остановить", "L", "журнал")}
	}
	first := guide("↑↓ / 1–4", "режим", "Enter", "запуск", "O", "конфиг")
	if width < 67 {
		return []row{first, guide("R", "сброс", "L", "журнал", "Q", "выход")}
	}
	return []row{append(first, guide("R", "сброс", "L", "журнал", "Q", "выход")...)}
}

func (d *dashboard) runView(gutter string, width, space int) []row {
	p := d.progress
	r := readResult(p.Path)
	caption, color := runStatus(d.state)
	phase := map[string]string{
		"config": "Чтение конфига", "lock": "Ожидание рабочего каталога",
		"start": "Открытие серии", "build": "Сборка", "prepare": "Подготовка входов",
		"fuzz": "Фаззинг", "screens": "Сохранение снимка",
	}[p.Step]
	if d.state == "running" {
		caption = phase
	}
	if d.index > 0 && d.plan.total > 1 {
		caption += fmt.Sprintf("  ·  %d/%d  ·  %s", d.index, d.plan.total, runName(p.Run))
	}
	rows := []row{line(color, gutter+caption)}
	if d.message != "" {
		rows = append(rows, line(bad, gutter+diagnostic(d.message)))
	}
	if p.Path != "" {
		metrics := r.Stats
		if len(metrics) == 0 {
			metrics = stats(filepath.Join(p.Path, "out", "default", "fuzzer_stats"))
		}
		duration := int(r.Duration)
		if d.state == "running" && p.Step == "fuzz" {
			elapsed := int(time.Since(d.stageAt).Seconds())
			barWidth := min(28, width-len(gutter)-19)
			used := progressCells(elapsed, d.plan.seconds, barWidth)
			rows = append(rows, row{
				{accent, gutter + strings.Repeat("━", used)}, {dim, strings.Repeat("─", barWidth-used)},
				{plain, fmt.Sprintf("  %d / %d с", elapsed, d.plan.seconds)},
			})
			if d.plan.idle > 0 {
				rows = append(rows, line(dim, fmt.Sprintf("%sЛимит простоя покрытия · %d с", gutter, d.plan.idle)))
			}
		} else if r.StopLabel() != "" {
			rows = append(rows, line(dim, fmt.Sprintf("%s%s · %d с", gutter, r.StopLabel(), duration)))
		}
		if len(metrics) > 0 || p.Step == "fuzz" {
			rows = append(rows, metricRows(gutter, width, metrics)...)
		}
	}
	if d.output != "" {
		rows = append(rows, pathRow(gutter, "Результаты", displayPath(d.output), width))
		if d.state == "done" && d.plan.total > 1 {
			rows = append(rows, line(dim, gutter+"Таблица  comparison.csv"))
		}
	}
	if d.showLog && p.Path != "" {
		log := "build.txt"
		for _, name := range []string{"cmin.txt", "fuzzing.txt"} {
			if _, err := os.Stat(filepath.Join(p.Path, "logs", name)); err == nil {
				log = name
			}
		}
		rows = append(rows, line(dim, gutter+"Журнал  logs/"+log))
		for _, entry := range tail(filepath.Join(p.Path, "logs", log), min(7, max(0, space-len(rows)))) {
			rows = append(rows, line(plain, gutter+entry))
		}
	}
	return rows
}

func runStatus(state string) (string, ink) {
	switch state {
	case "done":
		return "Готово", good
	case "failed":
		return "Ошибка запуска", bad
	case "stopping":
		return "Останавливаю процесс и сохраняю результаты", warning
	case "cancelled":
		return "Запуск остановлен", warning
	default:
		return "В работе", accent
	}
}

func runName(mode string) string {
	switch mode {
	case "single":
		return "один вход"
	case "corpus":
		return "корпус"
	case "corpus-dictionary":
		return "корпус со словарём"
	default:
		return mode
	}
}

func (r Result) StopLabel() string {
	switch r.Reason {
	case "duration_limit":
		return "Истёк лимит времени"
	case "coverage_idle":
		return "Покрытие перестало расти"
	case "interrupted":
		return "Остановлено пользователем"
	default:
		return ""
	}
}

func progressCells(elapsed, limit, width int) int {
	if limit <= 0 {
		return 0
	}
	return int(float64(min(elapsed, limit)) / float64(limit) * float64(width))
}

func metricRows(gutter string, width int, values map[string]string) []row {
	run := row{{plain, gutter}}
	result := []row{}
	for _, metric := range []struct{ label, key string }{
		{"Выполнения", "execs_done"},
		{"Корпус", "corpus_count"},
		{"Рёбра", "edges_found"},
		{"Покрытие", "bitmap_cvg"},
		{"Сбои", "saved_crashes"},
	} {
		value := values[metric.key]
		if value == "" {
			value = "—"
		}
		if n, err := strconv.ParseUint(value, 10, 64); err == nil {
			value = grouped(n)
		}
		widthUsed := 0
		for _, part := range run {
			widthUsed += textWidth(part.text)
		}
		if widthUsed+textWidth(metric.label+" "+value)+3 > width {
			result = append(result, run)
			run = row{{plain, gutter}}
		}
		run = append(run, segment{dim, metric.label + " "}, segment{strong, value}, segment{plain, "   "})
	}
	return append(result, run)
}

func grouped(number uint64) string {
	s := strconv.FormatUint(number, 10)
	for i := len(s) - 3; i > 0; i -= 3 {
		s = s[:i] + " " + s[i:]
	}
	return s
}

func pathRow(gutter, label, name string, width int) row {
	prefix := gutter + label + "  "
	return row{{dim, prefix}, {plain, clipStart(name, max(0, width-textWidth(prefix)))}}
}

func displayPath(path string) string {
	for _, mount := range []struct{ inside, variable string }{
		{"/project/artifacts", "DAST_RESULT_DIR"},
		{"/workspace", "DAST_WORKSPACE"},
	} {
		external := os.Getenv(mount.variable)
		if external != "" && strings.HasPrefix(path, mount.inside+"/") {
			return filepath.Join(external, strings.TrimPrefix(path, mount.inside+"/"))
		}
	}
	return path
}

func diagnostic(raw string) string {
	lines := strings.Split(raw, "\n")
	if len(lines) == 1 {
		return lines[0]
	}
	if strings.HasPrefix(lines[0], "read config:") {
		return strings.TrimSpace(lines[len(lines)-1])
	}
	return lines[0]
}

func clip(s string, width int) string {
	var result strings.Builder
	for _, ch := range s {
		if ch == 27 {
			// Log lines can contain terminal sequences. Strip them before measuring.
			return clip(plainText(s), width)
		}
		if ch == '\t' {
			ch = ' '
		}
		if !unicode.IsPrint(ch) {
			continue
		}
		w := cellWidth(ch)
		if width < w {
			break
		}
		result.WriteRune(ch)
		width -= w
	}
	return result.String()
}

func clipStart(s string, width int) string {
	s = plainText(s)
	if textWidth(s) <= width {
		return s
	}
	if width <= 0 {
		return ""
	}
	runes := []rune(s)
	left, suffix := width-1, len(runes)
	for suffix > 0 && cellWidth(runes[suffix-1]) <= left {
		suffix--
		left -= cellWidth(runes[suffix])
	}
	return "…" + string(runes[suffix:])
}

func plainText(s string) string {
	var visible strings.Builder
	const (
		text = iota
		escape
		csi
		controlString
		controlEscape
		charset
	)
	state := text
	for _, ch := range s {
		switch state {
		case text:
			switch {
			case ch == 27:
				state = escape
			case ch == '\t':
				visible.WriteByte(' ')
			case unicode.IsPrint(ch):
				visible.WriteRune(ch)
			}
		case escape:
			state = text
			switch ch {
			case '[':
				state = csi
			case ']', 'P', '^', '_':
				state = controlString
			case '(', ')':
				state = charset
			}
		case csi:
			if ch >= '@' && ch <= '~' {
				state = text
			}
		case controlString:
			if ch == 7 {
				state = text
			} else if ch == 27 {
				state = controlEscape
			}
		case controlEscape:
			state = controlString
			if ch == '\\' {
				state = text
			}
		case charset:
			state = text
		}
	}
	return visible.String()
}

func textWidth(s string) int {
	width := 0
	for _, ch := range s {
		width += cellWidth(ch)
	}
	return width
}

func cellWidth(ch rune) int {
	if unicode.Is(unicode.Mn, ch) || unicode.Is(unicode.Me, ch) || !unicode.IsPrint(ch) {
		return 0
	}
	if ch >= 0x1100 && (ch <= 0x115f || ch >= 0x2329 && ch <= 0x232a ||
		ch >= 0x2e80 && ch <= 0xa4cf || ch >= 0xac00 && ch <= 0xd7a3 ||
		ch >= 0xf900 && ch <= 0xfaff || ch >= 0xfe10 && ch <= 0xfe6f ||
		ch >= 0xff00 && ch <= 0xffe6 || ch >= 0x1f300 && ch <= 0x1faff ||
		ch >= 0x20000) {
		return 2
	}
	return 1
}
