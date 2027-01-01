import { Batch } from "./Batch";
import { useState, useRef, useMemo } from "react";
import { FileSearch, Upload, ChevronLeft, ChevronRight } from "lucide-react";
import {
  parse,
  compare,
  type Report,
  type Finding,
  type Point,
} from "./readers";
type T = (en: string, ru: string) => string;
type Loaded = { name: string; report: Report };
function Findings({ rows, t }: { rows: Finding[]; t: T }) {
  const [query, search] = useState(""),
    [status, filter] = useState(""),
    [level, severity] = useState(""),
    [page, go] = useState(0);
  const labels: Record<string, string> = {
    active: t("Active", "Активные"),
    suppressed: t("Suppressed", "Исключены"),
    new: t("New", "Новые"),
    resolved: t("Resolved", "Устранены"),
    unchanged: t("Unchanged", "Без изменений"),
  };
  const { levels, groups } = useMemo(() => {
    const levels = new Map<string, number>(),
      groups = new Map<string, number>();
    for (const r of rows) {
      levels.set(r.level, (levels.get(r.level) ?? 0) + 1);
      if (r.status) groups.set(r.status, (groups.get(r.status) ?? 0) + 1);
    }
    return { levels, groups };
  }, [rows]);
  const needle = query.trim().toLowerCase();
  const match = useMemo(() => {
    if (!status && !level && !needle) return rows;
    return rows.filter(
      (r) =>
        (!status || r.status === status) &&
        (!level || r.level === level) &&
        (!needle ||
          [r.rule, r.file, r.message, r.tool].some((s) =>
            s.toLowerCase().includes(needle),
          )),
    );
  }, [rows, status, level, needle]);
  return (
    <>
      <div className="filters reportFilters">
        <input
          aria-label="Search findings"
          placeholder={t("Rule, file, message", "Правило, файл, текст")}
          value={query}
          onChange={(e) => {
            search(e.target.value);
            go(0);
          }}
        />
        <select
          aria-label="Severity"
          value={level}
          onChange={(e) => {
            severity(e.target.value);
            go(0);
          }}
        >
          <option value="">{t("Any severity", "Все уровни")}</option>
          {["error", "warning", "note", "none"].map((l) => (
            <option key={l} value={l}>
              {l} · {levels.get(l) ?? 0}
            </option>
          ))}
        </select>
        {[...groups.keys()].map((s) => (
          <button
            key={s}
            data-group={s}
            aria-pressed={status === s}
            onClick={() => {
              filter(status === s ? "" : s);
              go(0);
            }}
          >
            {labels[s]} · {groups.get(s)}
          </button>
        ))}
        <button
          onClick={() => {
            filter("");
            search("");
            severity("");
            go(0);
          }}
        >
          {t("Reset", "Сбросить")}
        </button>
      </div>
      <div className="row">
        <small data-testid="finding-count">
          {match.length} / {rows.length}
        </small>
        {match.length > 25 && (
          <div className="pager">
            <button
              aria-label="Earlier"
              disabled={!page}
              onClick={() => go(page - 1)}
            >
              <ChevronLeft />
            </button>
            {page + 1} / {Math.ceil(match.length / 25)}
            <button
              aria-label="Later"
              disabled={(page + 1) * 25 >= match.length}
              onClick={() => go(page + 1)}
            >
              <ChevronRight />
            </button>
          </div>
        )}
      </div>
      {!match.length && <p>{t("No matching findings", "Совпадений нет")}</p>}
      {match.slice(page * 25, page * 25 + 25).map((r, i) => (
        <article className="findingRow" key={i}>
          <div className="row">
            <strong>
              <span className={"severity " + r.level}>{r.level}</span> {r.rule}
            </strong>
            <small>
              {r.tool} {labels[r.status]}
            </small>
          </div>
          <code>
            {r.file}
            {r.line ? ":" + r.line : ""}
          </code>
          <p>{r.message}</p>
        </article>
      ))}
    </>
  );
}
function Plot({ points, t }: { points: Point[]; t: T }) {
  const [field, set] = useState<"edges" | "execs" | "rate">("edges");
  const [index, select] = useState(points.length - 1);
  const first = points[0],
    last = points.at(-1)!,
    current = points[index];
  const peak = points.reduce((n, p) => Math.max(n, p[field]), 1);
  const x = (p: Point) =>
    8 +
    ((p.seconds - first.seconds) / Math.max(1, last.seconds - first.seconds)) *
      784;
  const y = (p: Point) => 172 - (160 * p[field]) / peak;
  return (
    <>
      <div className="filters reportFilters">
        {(["edges", "execs", "rate"] as const).map((f) => (
          <button key={f} aria-pressed={field === f} onClick={() => set(f)}>
            {f === "edges"
              ? t("Edges", "Рёбра")
              : f === "execs"
                ? t("Executions", "Выполнения")
                : t("Executions/s", "Выполнений/с")}
          </button>
        ))}
      </div>
      <div className="row">
        <strong data-testid="value">{current[field]}</strong>
        <small>
          {current.seconds} s · {index + 1} / {points.length}
        </small>
      </div>
      {points.length > 1 ? (
        <>
          <svg className="series" viewBox="0 0 800 184" aria-label={field}>
            {[12, 92, 172].map((n) => (
              <path key={n} d={"M8 " + n + "H792"} stroke="var(--line)" />
            ))}
            <polyline
              fill="none"
              stroke="var(--mint)"
              strokeWidth="2.5"
              points={points.map((p) => x(p) + "," + y(p)).join(" ")}
            />
            <circle cx={x(current)} cy={y(current)} r="6" fill="var(--mint)" />
          </svg>
          <input
            aria-label="Sample"
            type="range"
            min="0"
            max={points.length - 1}
            value={index}
            onChange={(e) => select(+e.target.value)}
          />
          <div className="row">
            <small>{first.seconds} s</small>
            <small>{last.seconds} s</small>
          </div>
        </>
      ) : (
        <p>
          {t(
            "Only one timestamp. No trend available.",
            "Только одна отметка времени. Данных для графика нет.",
          )}
        </p>
      )}
      <small>
        {t(
          "The last sample of each second is shown. The final summary may contain later measurements.",
          "Показан последний замер каждой секунды. В итоговой сводке могут быть более поздние данные.",
        )}
      </small>
    </>
  );
}
type Experiment = Extract<Report, { kind: "experiment" }>;
function Runs({ a, b, t }: { a: Experiment; b?: Experiment; t: T }) {
  const labels: Record<string, string> = {
    duration: t("Duration, s", "Время, с"),
    inputs: t("Inputs", "Входы"),
    execs: t("Executions", "Выполнения"),
    edges: t("Final edges", "Итоговые рёбра"),
    stop: t("Edges at stop", "Рёбра при остановке"),
  };
  const comparable =
    b && a.mode === b.mode && a.status === "ok" && b.status === "ok";
  return (
    <>
      <p>
        A · {a.mode} / {a.status} {b && " · B · " + b.mode + " / " + b.status}
      </p>
      {b && !comparable && (
        <p>
          {t(
            "Different modes or incomplete runs. Delta hidden.",
            "Разные режимы или незавершённые запуски. Разница скрыта.",
          )}
        </p>
      )}
      <p>
        {t(
          "Compare only runs of the same build and settings. A dash means no measurement.",
          "Сравнивай запуски одной сборки с одинаковыми настройками. Прочерк означает отсутствие замера.",
        )}
      </p>
      <div className="compareGrid">
        <b>{t("Metric", "Метрика")}</b>
        <b>A</b>
        <b>B</b>
        <b>B − A</b>
      </div>
      {Object.entries(labels).map(([k, label]) => {
        const left = a.metrics[k],
          right = b?.metrics[k];
        const fmt = (n?: number) =>
          n == null ? "—" : k === "duration" ? n.toFixed(3) : String(n);
        return (
          <div key={k} className="compareGrid" data-metric={k}>
            <span>{label}</span>
            <b>{fmt(left)}</b>
            <b>{fmt(right)}</b>
            <b>
              {comparable && left != null && right != null
                ? fmt(right - left)
                : "—"}
            </b>
          </div>
        );
      })}
    </>
  );
}
export function Reports({ t }: { t: T }) {
  const [batch, toggle] = useState(false);
  return (
    <>
      <div className="filters reportFilters">
        <button aria-pressed={!batch} onClick={() => toggle(false)}>
          {t("File comparison", "Сравнение файлов")}
        </button>
        <button aria-pressed={batch} onClick={() => toggle(true)}>
          {t("Repeated runs", "Серии запусков")}
        </button>
      </div>
      {batch ? <Batch t={t} /> : <Files t={t} />}
    </>
  );
}
function Files({ t }: { t: T }) {
  const [a, first] = useState<Loaded | null>(null),
    [b, second] = useState<Loaded | null>(null);
  const [incompleteB, markIncomplete] = useState(false);
  const [error, fail] = useState(false),
    [busy, loading] = useState(false);
  const version = useRef(0);
  async function read(file: File, other: boolean) {
    loading(true);
    markIncomplete(false);
    fail(false);
    if (other) second(null);
    else {
      first(null);
      second(null);
    }
    try {
      if (file.size > 10 * 1024 * 1024) throw Error("size");
      const report = parse(await file.text());
      if (other && report.kind === "findings" && report.incomplete) {
        markIncomplete(true);
        throw Error("incomplete");
      }
      if (other) {
        if (a?.report.kind === "findings" && report.kind === "findings")
          second({ name: file.name, report: compare(a.report, report) });
        else if (
          a?.report.kind === "experiment" &&
          report.kind === "experiment"
        )
          second({ name: file.name, report });
        else throw Error("format");
      } else first({ name: file.name, report });
      version.current++;
    } catch {
      fail(true);
    } finally {
      loading(false);
    }
  }
  const input = (other: boolean) => (
    <label className="pick">
      <Upload size={17} />
      {other
        ? t("Compare with B", "Сравнить с B")
        : t("Open file A", "Открыть файл A")}
      <input
        type="file"
        aria-label={other ? "File B" : "File A"}
        disabled={busy}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) void read(file, other);
        }}
      />
    </label>
  );
  const report = b?.report ?? a?.report;
  return (
    <div className="reports">
      <div className="top">
        <div>
          <div className="eyebrow">
            <span />
            {t("In this browser only", "Только в браузере")}
          </div>
          <h1>{t("Report explorer", "Просмотр отчётов")}</h1>
        </div>
      </div>
      <section>
        <div className="filters">
          {input(false)}
          {(a?.report.kind === "experiment" ||
            (a?.report.kind === "findings" &&
              a.report.format === "SARIF" &&
              !a.report.incomplete)) &&
            input(true)}
          {a && (
            <button
              disabled={busy}
              onClick={() => {
                first(null);
                second(null);
                fail(false);
              }}
            >
              {t("Clear", "Очистить")}
            </button>
          )}
        </div>
        <p>
          {t(
            "Up to 10 MiB per file. Files stay in this tab and are discarded when you leave this view.",
            "До 10 МиБ на файл. Содержимое остаётся во вкладке и сбрасывается при выходе из просмотра.",
          )}
        </p>
        {error && (
          <p role="alert">
            {incompleteB
              ? t(
                  "Incomplete SARIF B. Comparison disabled.",
                  "Неполный SARIF B. Сравнение отключено.",
                )
              : t(
                  "Check the file format, size and tool compatibility.",
                  "Проверь формат, размер файла и совместимость инструментов.",
                )}
          </p>
        )}
        {!a && !busy && (
          <div className="cards guide">
            {[
              ["SAST", "SARIF 2.1.0", "suppression.json · comparison.json"],
              ["DAST", "summary.json", "AFL++ · plot_data"],
            ].map(([title, file, sub]) => (
              <section key={title}>
                <FileSearch />
                <h2>{title}</h2>
                <p>{file}</p>
                <small>{sub}</small>
              </section>
            ))}
          </div>
        )}
      </section>
      {a && report && (
        <section key={version.current}>
          <h2>
            A · {a.name} {b && " → B · " + b.name}
          </h2>
          {report.kind === "findings" && (
            <>
              <p>
                {report.format} · {report.tools.join(", ")}
              </p>
              {report.incomplete && (
                <p role="alert">
                  {t(
                    "Incomplete SARIF. Results may be missing. Comparison disabled.",
                    "Неполный SARIF. Часть результатов может отсутствовать. Сравнение отключено.",
                  )}
                </p>
              )}
              {b && (
                <small>
                  {t(
                    "Matched by tool, rule, exact file URI and line. Moved lines count as changes.",
                    "Сопоставление по инструменту, правилу, точному URI файла и строке. Перенос строки считается изменением.",
                  )}
                </small>
              )}
              <Findings rows={report.rows} t={t} />
            </>
          )}
          {report.kind === "plot" && <Plot points={report.points} t={t} />}
          {a.report.kind === "experiment" && (
            <Runs
              a={a.report}
              b={b?.report.kind === "experiment" ? b.report : undefined}
              t={t}
            />
          )}
        </section>
      )}
    </div>
  );
}
