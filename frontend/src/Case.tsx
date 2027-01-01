import {
  observations,
  ciValues,
  ciNote,
  ciUrl,
  download,
  type BatchData,
  type T,
} from "./exports";
import { describe } from "./series";
export function Save({ data, t }: { data: BatchData | null; t: T }) {
  return (
    <div className="filters reportFilters">
      {(["html", "csv"] as const).map((f) => (
        <button key={f} onClick={() => download(data, t, f)}>
          {t("Download", "Скачать")} {f.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
export function Case({ t }: { t: T }) {
  const s = describe(ciValues)!;
  return (
    <section className="batch">
      <h2>
        {t("What happens when CI stops early?", "Что происходит при сбое CI?")}
      </h2>
      <p>{ciNote(t)}</p>
      {observations.map(([id, n]) => (
        <div key={id} className="caseRow">
          <a href={ciUrl + id} target="_blank" rel="noreferrer">
            {id}
          </a>
          <span style={{ width: (100 * (n ?? 0)) / s.max + "%" }} />
          <b>{n ?? "CPU"}</b>
        </div>
      ))}
      <p>
        {t("Median executions", "Медиана выполнений")}{" "}
        <b data-testid="case-median">{s.median}</b> · IQR {s.iqr}
      </p>
      <p>
        {t(
          "The failed job has no measurement. Recording zero would change the median to",
          "Сбой не дал замера. Если подставить ноль, медиана изменится до",
        )}{" "}
        {describe([...ciValues, 0])!.median}.
      </p>
      <Save data={null} t={t} />
    </section>
  );
}
