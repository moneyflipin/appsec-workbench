import { Reports } from "./Reports";
import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowUpRight,
  Boxes,
  Braces,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Database,
  FileUp,
  FileSearch,
  FlaskConical,
  History,
  Layers,
  LayoutDashboard,
  Moon,
  RefreshCw,
  Search,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";
import { demo, history, outcomes, stats, type Run, type Outcome } from "./data";

const examples = demo();
const colors = ["var(--mint)", "var(--amber)", "var(--red)", "var(--muted)"];
const date = (r: Run) => r.imported_at.slice(0, 16).replace("T", "  ");
function App() {
  const [ru, setRu] = useState(
    localStorage.lang === "ru" ||
      (!localStorage.lang && navigator.language.startsWith("ru")),
  );
  const t = (en: string, rus: string) => (ru ? rus : en);
  const [light, setLight] = useState(localStorage.theme === "light");
  const [sample, setSample] = useState(location.hash === "#demo");
  const [rows, setRows] = useState<Run[]>([]);
  const [busy, setBusy] = useState(true),
    [problem, setProblem] = useState(false);
  const [revision, reload] = useState(0);
  const [project, setProject] = useState(""),
    [kind, setKind] = useState(""),
    [outcome, setOutcome] = useState("");
  const [page, setPage] = useState(0),
    [past, setPast] = useState(false),
    [search, setSearch] = useState("");
  const [detail, setDetail] = useState<Run | null>(null);
  const [notification, notify] = useState(""),
    [error, setError] = useState(""),
    [sending, send] = useState(false);
  const modal = useRef<HTMLDialogElement>(null);
  const [reports, setReports] = useState(false);
  const [day, setDay] = useState("");
  const names = {
    completed: t("Completed", "Завершено"),
    gate_failed: t("Gate failed", "Порог превышен"),
    error: t("Error", "Ошибка"),
    cancelled: t("Cancelled", "Отменено"),
  };
  useEffect(() => {
    document.documentElement.lang = ru ? "ru" : "en";
    localStorage.lang = ru ? "ru" : "en";
  }, [ru]);
  useEffect(() => {
    document.documentElement.dataset.theme = light ? "light" : "dark";
    localStorage.theme = light ? "light" : "dark";
  }, [light]);
  useEffect(() => {
    const c = new AbortController();
    setProblem(false);
    setBusy(true);
    history(c.signal)
      .then((data) => {
        if (!c.signal.aborted) setRows(data);
      })
      .catch(() => {
        if (!c.signal.aborted) setProblem(true);
      })
      .finally(() => {
        if (!c.signal.aborted) setBusy(false);
      });
    return () => c.abort();
  }, [revision]);
  const source = sample ? examples : rows;
  const projects = [...new Set(source.map((r) => r.project))].sort();
  const filtered = source.filter(
    (r) => (!project || r.project === project) && (!kind || r.kind === kind),
  );
  const summary = stats(filtered);
  const visible = filtered.filter(
    (r) =>
      (!outcome || r.outcome === outcome) &&
      (!day || r.imported_at.startsWith(day)) &&
      (r.project + " #" + r.id)
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const size = past ? 15 : 6;
  const dates = summary.days.slice(-14);
  const latest = filtered.find(
    (r) =>
      r.kind === "sast" &&
      (r.outcome === "completed" || r.outcome === "gate_failed"),
  );
  const comparison = latest?.summary.policies?.comparison;
  const counts = latest?.summary.policies?.thresholds?.counts;
  const series = filtered
    .filter(
      (r) =>
        r.kind === "sast" && r.summary.policies?.suppression?.active != null,
    )
    .slice(0, 12)
    .reverse();
  const high = Math.max(
    1,
    ...series.map((r) => r.summary.policies!.suppression!.active!),
  );
  const peak = Math.max(1, ...dates.map(([, v]) => v[0] + v[1]));
  function reset() {
    setPage(0);
    setDay("");
    setSearch("");
    setOutcome("");
  }
  function switchMode(next: boolean) {
    reset();
    notify("");
    setSample(next);
    setProject("");
    setKind("");
    window.history.replaceState(null, "", next ? "#demo" : location.pathname);
  }
  function open(run: Run | null) {
    setDetail(run);
    setError("");
    modal.current?.querySelector("form")?.reset();
    modal.current?.showModal();
  }
  async function upload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const file = form.get("report") as File;
    if (file.size > 1048576) {
      setError(t("File exceeds 1 MiB", "Размер файла больше 1 МиБ"));
      return;
    }
    send(true);
    setError("");
    try {
      const res = await fetch(
        "/api/v1/runs?project=" +
          encodeURIComponent(String(form.get("project"))),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: file,
        },
      );
      if (!res.ok) {
        setError(
          res.status === 422
            ? t(
                "Check the project name and summary.json format.",
                "Проверь название проекта и формат summary.json.",
              )
            : t("Import failed", "Ошибка импорта"),
        );
        return;
      }
      const r: Run = await res.json();
      switchMode(false);
      setProject(r.project);
      reload((v) => v + 1);
      modal.current?.close();
      notify(
        (res.status === 201
          ? t("Imported", "Импортировано")
          : t("Already imported", "Уже в базе")) +
          " · #" +
          r.id,
      );
    } catch {
      setError(t("API unavailable", "Сервер недоступен"));
    } finally {
      send(false);
    }
  }
  const cards = [
    [
      Layers,
      t("Total runs", "Всего запусков"),
      filtered.length,
      projects.length && !project
        ? t("Projects", "Проекты") + " · " + projects.length
        : project || "—",
    ],
    [
      CheckCircle2,
      names.completed,
      summary.completed,
      t("No execution or gate failure", "Без ошибок и превышений"),
    ],
    [
      ShieldCheck,
      "Quality Gate",
      summary.rate === null ? "—" : summary.rate + "%",
      summary.passes +
        " / " +
        summary.gates +
        " " +
        t("checks passed", "проверок пройдено"),
    ],
    [
      CircleAlert,
      t("Run errors", "Ошибки запуска"),
      summary.errors,
      t("Excludes gate failures", "Без превышений порога"),
    ],
  ] as const;
  const pageLabel = past
    ? t("Run history", "История запусков")
    : t("Overview", "Обзор");
  return (
    <>
      <header>
        <nav>
          <strong>
            <Boxes size={27} />
            AppSec <span>Workbench</span>
          </strong>
          <div className="nav">
            {[LayoutDashboard, History].map((Icon, i) => (
              <button
                key={i}
                className={!reports && past === !!i ? "selected" : ""}
                onClick={() => {
                  setReports(false);
                  setPast(!!i);
                  reset();
                }}
              >
                <Icon />
                {i ? t("History", "История") : t("Overview", "Обзор")}
              </button>
            ))}
            <button
              className={reports ? "selected" : ""}
              onClick={() => setReports(true)}
            >
              <FileSearch />
              {t("Reports", "Отчёты")}
            </button>
          </div>
          <div className="right">
            <button onClick={() => setRu(!ru)}>{ru ? "EN" : "RU"}</button>
            <button
              aria-label={t("Theme", "Тема")}
              onClick={() => setLight(!light)}
            >
              {light ? <Moon /> : <Sun />}
            </button>
          </div>
        </nav>
      </header>
      <main>
        {reports ? (
          <Reports t={t} />
        ) : (
          <>
            <div className="top">
              <div>
                <div className="eyebrow">
                  <span className={sample ? "demo" : ""} />
                  {sample
                    ? t("Synthetic demo", "Демонстрационные данные")
                    : t("Local database", "Локальная база")}
                </div>
                <h1>{pageLabel}</h1>
              </div>
              <div className="controls">
                <div className="switch">
                  <button
                    aria-pressed={!sample}
                    onClick={() => switchMode(false)}
                  >
                    <Database />
                    {t("Local", "База")}
                  </button>
                  <button
                    aria-pressed={sample}
                    onClick={() => switchMode(true)}
                  >
                    {t("Demo", "Демо")}
                  </button>
                </div>
                <button className="primary" onClick={() => open(null)}>
                  <FileUp />
                  {t("Import", "Импорт")}
                </button>
              </div>
            </div>
            {notification && <p role="status">{notification}</p>}
            {!sample && (busy || problem || !rows.length) ? (
              <section className="empty">
                <Database size={35} />
                <h2>
                  {busy
                    ? t("Loading…", "Загрузка…")
                    : problem
                      ? t("Local API unavailable", "API недоступен")
                      : t("Your first run", "Первая проверка")}
                </h2>
                <p>
                  {t(
                    "Import a saved summary.json or explore a demo without changing your database.",
                    "Загрузи summary.json или посмотри демо без записи в базу.",
                  )}
                </p>
                <button className="primary" onClick={() => switchMode(true)}>
                  {t("Explore demo", "Открыть демо")} <ArrowUpRight />
                </button>
                <button onClick={() => reload((v) => v + 1)}>
                  <RefreshCw />
                  {t("Refresh", "Обновить")}
                </button>
              </section>
            ) : (
              <>
                <div className="filters">
                  <select
                    aria-label="Project"
                    value={project}
                    onChange={(e) => {
                      setProject(e.target.value);
                      reset();
                    }}
                  >
                    <option value="">{t("All projects", "Все проекты")}</option>
                    {projects.map((p) => (
                      <option key={p}>{p}</option>
                    ))}
                  </select>
                  <select
                    aria-label="Tool"
                    value={kind}
                    onChange={(e) => {
                      setKind(e.target.value);
                      reset();
                    }}
                  >
                    <option value="">
                      {t("Both tools", "Оба инструмента")}
                    </option>
                    <option value="sast">SAST</option>
                    <option value="dast">DAST</option>
                  </select>
                  {!sample && (
                    <button
                      aria-label="Refresh"
                      onClick={() => {
                        reset();
                        reload((v) => v + 1);
                      }}
                    >
                      <RefreshCw />
                    </button>
                  )}
                </div>
                {!past && (
                  <>
                    <div className="cards">
                      {cards.map(([Icon, title, value, hint]) => (
                        <section key={title}>
                          <div className="label">
                            <Icon />
                            {title}
                          </div>
                          <b>{value}</b>
                          <small>{hint}</small>
                        </section>
                      ))}
                    </div>
                    <div className="charts">
                      <section>
                        <div className="row">
                          <h2>{t("Run activity", "Активность")}</h2>
                          <small>
                            <i />
                            SAST　
                            <i className="purple" />
                            DAST
                          </small>
                        </div>
                        <small>
                          {t(
                            "Last 14 import dates · UTC",
                            "Последние 14 дат импорта · UTC",
                          )}
                        </small>
                        <div className="plot">
                          {dates.map(([d, v]) => (
                            <button
                              key={d}
                              title={d + " · SAST " + v[0] + " · DAST " + v[1]}
                              aria-pressed={day === d}
                              onClick={() => {
                                reset();
                                setDay(day === d ? "" : d);
                              }}
                            >
                              <em>{v[0] + v[1]}</em>
                              <span
                                className="purple"
                                style={{ height: (105 * v[1]) / peak }}
                              />
                              <span style={{ height: (105 * v[0]) / peak }} />
                              <small>
                                {d.slice(-2)}.{d.slice(5, 7)}
                              </small>
                            </button>
                          ))}
                        </div>
                        <div className="means">
                          {summary.timings.map((m) => (
                            <small key={m.tool}>
                              {t("Mean", "Среднее")} {m.tool.toUpperCase()} ·{" "}
                              {m.mean === null
                                ? "—"
                                : m.mean.toFixed(2) +
                                  " " +
                                  t("s", "с") +
                                  " (n=" +
                                  m.count +
                                  ")"}
                            </small>
                          ))}
                        </div>
                      </section>
                      <section>
                        <h2>{t("Outcomes", "Результаты")}</h2>
                        <div className="donut">
                          <svg viewBox="0 0 120 120" aria-hidden="true">
                            {summary.distribution.map((v, i, a) => (
                              <circle
                                key={i}
                                cx="60"
                                cy="60"
                                r="51"
                                fill="none"
                                stroke={colors[i]}
                                strokeWidth="12"
                                pathLength={filtered.length || 1}
                                strokeDasharray={
                                  v + " " + (filtered.length || 1)
                                }
                                strokeDashoffset={
                                  -a.slice(0, i).reduce((x, y) => x + y, 0)
                                }
                                transform="rotate(-90 60 60)"
                              />
                            ))}
                            <text x="60" y="67" textAnchor="middle">
                              {filtered.length}
                            </text>
                          </svg>
                          <div>
                            {outcomes.map((o, i) => (
                              <button
                                key={o}
                                aria-pressed={outcome === o}
                                onClick={() => {
                                  reset();
                                  setOutcome(outcome === o ? "" : o);
                                }}
                              >
                                <i style={{ background: colors[i] }} />
                                {names[o]}
                                <strong>{summary.distribution[i]}</strong>
                              </button>
                            ))}
                          </div>
                        </div>
                      </section>
                    </div>
                    {latest && (
                      <section className="snapshot">
                        <div className="row">
                          <h2>
                            {t(
                              "Latest SAST result",
                              "Последний результат SAST",
                            )}
                          </h2>
                          <button onClick={() => open(latest)}>
                            {latest.project} · #{latest.id} <ArrowUpRight />
                          </button>
                        </div>
                        <div className="metrics">
                          {[
                            [
                              t("Active", "Активные"),
                              latest.summary.policies?.suppression?.active,
                            ],
                            [t("Errors", "Ошибки"), counts?.error],
                            [t("Warnings", "Предупреждения"), counts?.warning],
                            [t("Notes", "Заметки"), counts?.note],
                            [t("New", "Новые"), comparison?.new],
                            [t("Resolved", "Устранены"), comparison?.resolved],
                          ].map(([label, value]) => (
                            <div key={label}>
                              <small>{label}</small>
                              <strong>{value ?? "—"}</strong>
                            </div>
                          ))}
                        </div>
                        {series.length > 1 &&
                          (project || projects.length === 1) && (
                            <>
                              <small>
                                {t(
                                  "Active findings · click a run to inspect",
                                  "Активные замечания · выбери запуск для просмотра",
                                )}
                              </small>
                              <div className="plot trend">
                                {series.map((r) => (
                                  <button
                                    key={r.id}
                                    onClick={() => open(r)}
                                    title={"#" + r.id}
                                  >
                                    <em>
                                      {r.summary.policies?.suppression?.active}
                                    </em>
                                    <span
                                      style={{
                                        height: Math.max(
                                          1,
                                          (56 *
                                            r.summary.policies!.suppression!
                                              .active!) /
                                            high,
                                        ),
                                      }}
                                    />
                                    <small>#{r.id}</small>
                                  </button>
                                ))}
                              </div>
                            </>
                          )}
                      </section>
                    )}
                  </>
                )}
                <section className="table">
                  <div className="row">
                    <h2>
                      {past
                        ? t("All runs", "Все запуски")
                        : t("Recent runs", "Последние запуски")}{" "}
                      <small>{visible.length}</small>
                    </h2>
                    <div className="filters">
                      {day && (
                        <button
                          onClick={() => {
                            setDay("");
                            setPage(0);
                          }}
                        >
                          {day}
                          <X />
                        </button>
                      )}
                      <label>
                        <Search />
                        <input
                          placeholder={t("Project or #ID", "Проект или #ID")}
                          value={search}
                          onChange={(e) => {
                            setSearch(e.target.value);
                            setPage(0);
                          }}
                        />
                      </label>
                      <select
                        aria-label="Outcome"
                        value={outcome}
                        onChange={(e) => {
                          setOutcome(e.target.value);
                          setPage(0);
                        }}
                      >
                        <option value="">
                          {t("Any outcome", "Все статусы")}
                        </option>
                        {outcomes.map((o) => (
                          <option key={o} value={o}>
                            {names[o]}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="grid head">
                    <span>{t("Project", "Проект")}</span>
                    <span>{t("Tool", "Тип")}</span>
                    <span>{t("Outcome", "Результат")}</span>
                    <span>{t("Duration", "Время")}</span>
                    <span>{t("Imported", "Импорт")} UTC</span>
                    <span />
                  </div>
                  {visible.slice(page * size, (page + 1) * size).map((r) => (
                    <button
                      className="grid entry"
                      key={r.id}
                      onClick={() => open(r)}
                    >
                      <span>
                        <small>#{r.id}</small> {r.project}
                      </span>
                      <span className={r.kind}>
                        {r.kind === "sast" ? <Braces /> : <FlaskConical />}
                        {r.kind.toUpperCase()}
                      </span>
                      <span className={r.outcome}>{names[r.outcome]}</span>
                      <span>
                        {r.summary.duration_seconds.toFixed(2)} {t("s", "с")}
                      </span>
                      <span>{date(r)}</span>
                      <ChevronRight />
                    </button>
                  ))}
                  {!visible.length && (
                    <p>{t("No matching runs", "Нет совпадений")}</p>
                  )}
                  {visible.length > size && (
                    <div className="pager">
                      <button
                        aria-label="Previous"
                        disabled={!page}
                        onClick={() => setPage(page - 1)}
                      >
                        <ChevronLeft />
                      </button>
                      {page + 1} / {Math.ceil(visible.length / size)}
                      <button
                        aria-label="Next"
                        disabled={(page + 1) * size >= visible.length}
                        onClick={() => setPage(page + 1)}
                      >
                        <ChevronRight />
                      </button>
                    </div>
                  )}
                </section>
              </>
            )}
          </>
        )}
        <footer>
          <Activity /> AppSec Workbench · v0.6.0{" "}
          <a href="/docs">
            API <ArrowUpRight />
          </a>
        </footer>
      </main>
      <dialog
        ref={modal}
        onCancel={(e) => {
          if (sending) e.preventDefault();
        }}
      >
        <div className="row">
          <h2>
            {detail
              ? detail.project + " · #" + detail.id
              : t("Import into local history", "Импорт в локальную базу")}
          </h2>
          <button
            aria-label="Close"
            disabled={sending}
            onClick={() => modal.current?.close()}
          >
            <X />
          </button>
        </div>
        {detail ? (
          <Details r={detail} t={t} names={names} />
        ) : (
          <form onSubmit={upload}>
            <p>
              {t(
                "Choose one finished summary.json from Sentinel or Workbench. Up to 1 MiB.",
                "Выбери один готовый summary.json из Sentinel или Workbench. До 1 МиБ.",
              )}
            </p>
            <label>
              {t("Project", "Проект")}
              <input
                required
                name="project"
                placeholder="core-api"
                maxLength={63}
                pattern="[a-z0-9][a-z0-9._\-]{0,62}"
                defaultValue={sample ? "" : project}
              />
            </label>
            <input
              type="file"
              name="report"
              required
              accept=".json,application/json"
            />
            {error && <p role="alert">{error}</p>}
            <button type="submit" className="primary" disabled={sending}>
              {t("Save locally", "Сохранить в базе")}
            </button>
          </form>
        )}
      </dialog>
    </>
  );
}
function Details({
  r,
  t,
  names,
}: {
  r: Run;
  t: (en: string, ru: string) => string;
  names: Record<Outcome, string>;
}) {
  const s = r.summary,
    p = s.policies,
    f = s.fuzzer_stats;
  const metrics =
    r.kind === "sast"
      ? [
          [t("Active", "Активные"), p?.suppression?.active],
          [t("Suppressed", "Исключены"), p?.suppression?.suppressed],
          [t("New", "Новые"), p?.comparison?.new],
          [t("Resolved", "Устранены"), p?.comparison?.resolved],
          [t("Errors", "Ошибки"), p?.thresholds?.counts?.error],
          [t("Warnings", "Предупреждения"), p?.thresholds?.counts?.warning],
          [
            "Quality Gate",
            p?.thresholds?.passed == null
              ? "—"
              : p.thresholds.passed
                ? "PASS"
                : "FAIL",
          ],
        ]
      : [
          [t("Mode", "Режим"), s.mode],
          [t("Inputs", "Входы"), s.input_used],
          [t("Executions", "Выполнения"), f?.execs_done],
          [t("Edges at stop", "Рёбра при остановке"), s.edges_at_stop],
          [t("Final edges", "Итоговые рёбра"), f?.edges_found],
        ];
  return (
    <>
      <p>
        {r.kind.toUpperCase()} · {names[r.outcome]} · {r.imported_at}
      </p>
      {metrics.map(([k, v]) => (
        <div className="metric row" key={k}>
          <span>{k}</span>
          <strong>{v ?? "—"}</strong>
        </div>
      ))}
      <p>
        {t(
          "A dash means the metric was not reported.",
          "Прочерк означает, что данных нет.",
        )}
      </p>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
