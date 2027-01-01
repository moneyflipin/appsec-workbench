import { Case, Save } from "./Case";
import { useState } from "react";
import { collect, describe } from "./series";
type T = (en: string, ru: string) => string;
export function Batch({ t }: { t: T }) {
  const [data, set] = useState<Awaited<ReturnType<typeof collect>> | null>(
    null,
  );
  const [example, show] = useState(false);
  const [metric, choose] = useState("execs"),
    [busy, start] = useState(false),
    [error, fail] = useState(false);
  async function read(files: File[]) {
    show(false);
    set(null);
    fail(false);
    start(true);
    try {
      set(await collect(files));
    } catch {
      fail(true);
    } finally {
      start(false);
    }
  }
  const reasons = {
    duplicate: t("Duplicate of", "Дубль файла"),
    incomplete: t("Unsuccessful or interrupted", "Сбой или остановка"),
    invalid: t(
      "Cannot read as a DAST summary",
      "Не удалось прочитать сводку DAST",
    ),
    metadata: t(
      "Grouping data missing, kept separate",
      "Неполные параметры, учтён отдельно",
    ),
    missing: t(
      "Missing executions or edges, available metrics retained",
      "Нет числа выполнений или рёбер, доступные метрики учтены",
    ),
  };
  const fmt = (x: number | null) =>
    x === null
      ? "—"
      : Number.isInteger(x)
        ? String(x)
        : Number(x.toPrecision(12)).toString();
  return (
    <div className="reports">
      <h1>{t("Repeated runs", "Серии запусков")}</h1>
      <section>
        <div className="filters">
          {[false, true].map((folder) => (
            <label key={String(folder)} className="pick">
              {folder
                ? t("Select folder", "Выбрать папку")
                : t("Select summaries", "Выбрать сводки")}
              <input
                type="file"
                multiple
                aria-label={folder ? "Series folder" : "Series files"}
                disabled={busy}
                ref={(el) => {
                  if (el && folder) el.setAttribute("webkitdirectory", "");
                }}
                onChange={(e) => {
                  const files = Array.from(e.target.files ?? []).filter(
                    (f) => !folder || f.name === "summary.json",
                  );
                  e.target.value = "";
                  void read(files);
                }}
              />
            </label>
          ))}
          {!data && (
            <button
              disabled={busy}
              aria-pressed={example}
              onClick={() => show(!example)}
            >
              {t("Real CI example", "Пример из CI")}
            </button>
          )}
          {data && (
            <button onClick={() => set(null)}>{t("Clear", "Очистить")}</button>
          )}
        </div>
        <p>
          {t(
            "Select DAST summary.json files or a folder of runs. Only summary.json files are read in folder mode. Local only · 200 files · 20 MiB total.",
            "Выбери сводки DAST или папку запусков. В папке читаются только файлы summary.json. Локально · до 200 файлов · всего до 20 МиБ.",
          )}
        </p>
        {error && (
          <p role="alert">
            {t(
              "No summaries or selection too large.",
              "Нет сводок или превышен лимит.",
            )}
          </p>
        )}
        {busy && <p>{t("Reading…", "Чтение…")}</p>}
        {data && (
          <>
            {!!data.groups.length && <Save data={data} t={t} />}
            <p data-testid="account">
              {t("Selected", "Выбрано")} {data.selected} ·{" "}
              {t("Included", "Учтено")}{" "}
              {data.selected - data.duplicates - data.incomplete - data.invalid}{" "}
              · {t("Duplicates", "Дубли")} {data.duplicates} ·{" "}
              {t("Unsuccessful", "Незавершённые")} {data.incomplete} ·{" "}
              {t("Invalid", "Некорректные")} {data.invalid}
            </p>
            {!!data.issues.length && (
              <details className="batch">
                <summary>
                  {t("Review input issues", "Проверить входные данные")} ·{" "}
                  {data.issues.length}
                </summary>
                {data.issues.map((x) => (
                  <p key={x.index + x.reason}>
                    #{x.index} · {x.name} — {reasons[x.reason]}{" "}
                    {x.previous && "#" + x.previous}
                  </p>
                ))}
              </details>
            )}
            <div className="filters reportFilters">
              {Object.entries({
                execs: t("Executions", "Выполнения"),
                edges: t("Edges", "Рёбра"),
                duration: t("Duration, s", "Время, с"),
              }).map(([key, title]) => (
                <button
                  key={key}
                  aria-pressed={metric === key}
                  onClick={() => choose(key)}
                >
                  {title}
                </button>
              ))}
            </div>
            <p>
              {t(
                "Groups use recorded settings and elapsed time rounded to seconds. Verify the build, inputs and time limit yourself. Only independent repeats of the same experiment support inference.",
                "Группы учитывают записанные параметры и время с округлением до секунды. Сверь сборку, входные данные и лимит времени. Для статистических выводов нужны независимые повторы одного опыта.",
              )}
            </p>
            <small>
              {t(
                "IQR spans the middle 50%. A smaller IQR relative to the median means less variation here. A 95% median interval requires at least six observations.",
                "IQR — ширина центральных 50% выборки. Чем меньше IQR относительно медианы, тем меньше наблюдаемый разброс. Для 95% интервала медианы нужно минимум шесть замеров.",
              )}
            </small>
          </>
        )}
      </section>
      {example && <Case t={t} />}
      {data?.groups.map((g, i) => {
        const values = g.rows.flatMap((r) => r.metrics[metric] ?? []);
        const s = describe(values);
        return (
          <section className="batch" key={i + "-" + metric}>
            <h2>
              #{i + 1} · {g.mode} · {g.arch || "—"}
            </h2>
            <p>
              {g.inputs} {t("inputs", "вх.")} · {g.stop || "—"} · ≈ {g.seconds}{" "}
              {t("s", "с")} · n = {values.length} / {g.rows.length}
            </p>
            {!g.complete && (
              <p>
                {t(
                  "Missing grouping data. Kept separate.",
                  "Неполные параметры. Запуск показан отдельно.",
                )}
              </p>
            )}
            {s ? (
              <dl>
                <dt>{t("Median", "Медиана")}</dt>
                <dd data-stat="median">{fmt(s.median)}</dd>
                <dt>Min – Max</dt>
                <dd>
                  {fmt(s.min)} – {fmt(s.max)}
                </dd>
                <dt>IQR</dt>
                <dd data-stat="iqr">{fmt(s.iqr)}</dd>
                <dt>{t("IQR / median", "IQR / медиана")}</dt>
                <dd>{s.relative === null ? "—" : fmt(s.relative) + "%"}</dd>
                <dt>{t("95% median CI", "95% ДИ медианы")}</dt>
                <dd data-stat="ci">
                  {s.ci
                    ? s.ci.map(fmt).join(" – ")
                    : t("Too few samples", "Мало замеров")}
                </dd>
              </dl>
            ) : (
              <p>{t("No measurements", "Нет замеров")}</p>
            )}
            <details>
              <summary>
                {t(
                  "Source values by selection order",
                  "Значения по порядку выбора",
                )}
              </summary>
              {g.rows.map((r) => (
                <p key={r.index}>
                  #{r.index} · {r.name} · {r.metrics[metric] ?? "—"}
                </p>
              ))}
            </details>
          </section>
        );
      })}
    </div>
  );
}
