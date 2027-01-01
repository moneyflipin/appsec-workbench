import { describe, type collect } from "./series.ts";

export type BatchData = Awaited<ReturnType<typeof collect>>;
export type T = (en: string, ru: string) => string;
// Frozen public workflow observations. No inferred elapsed times or edge counts.
export const observations = [
  [53019278793, 41658],
  [53048268963, null],
  [53048995120, 20398],
  [53049285693, 16028],
  [53049742937, 20351],
  [53050092726, 16727],
] as const;
export const ciValues = observations.flatMap(([, n]) =>
  n === null ? [] : [n],
);
export const ciUrl =
  "https://github.com/moneyflipin/appsec-workbench/actions/runs/";
export const ciNote = (t: T) =>
  t(
    "Five completed jobs across three releases. One runner stopped at the CPU governor check. Different hosts make this a descriptive snapshot only.",
    "Пять завершённых заданий в трёх релизах. Один прогон остановился при проверке режима частоты CPU. Машины CI различаются, по этим данным нельзя судить об ускорении.",
  );
export const metrics = ["execs", "edges", "duration"] as const;
export function measurements(data: BatchData | null) {
  if (!data)
    return [
      {
        group: 1,
        mode: "CI",
        arch: "",
        inputs: 3,
        stop: "",
        seconds: null,
        quality: "snapshot",
        metric: "execs",
        runs: ciValues.length,
        s: describe(ciValues),
      },
    ];
  return data.groups.flatMap((g, i) =>
    metrics.map((metric) => {
      const values = g.rows.flatMap((r) => r.metrics[metric] ?? []);
      return {
        group: i + 1,
        mode: g.mode,
        arch: g.arch,
        inputs: g.inputs,
        stop: g.stop,
        seconds: g.seconds,
        quality: !g.complete
          ? "metadata_missing"
          : values.length === 0
            ? "missing"
            : values.length < g.rows.length
              ? "partial"
              : values.length < 6
                ? "small_sample"
                : "check_conditions",
        metric,
        runs: g.rows.length,
        s: describe(values),
      };
    }),
  );
}
const head = [
  "group",
  "mode",
  "architecture",
  "inputs",
  "stop",
  "rounded_s",
  "quality",
  "metric",
  "runs",
  "n",
  "missing",
  "median",
  "min",
  "max",
  "iqr",
  "iqr_pct",
  "ci_low",
  "ci_high",
];
function cells(r: ReturnType<typeof measurements>[number]) {
  const { s } = r;
  return [
    r.group,
    r.mode,
    r.arch,
    r.inputs,
    r.stop,
    r.seconds,
    r.quality,
    r.metric,
    r.runs,
    s?.n ?? 0,
    r.runs - (s?.n ?? 0),
    s?.median,
    s?.min,
    s?.max,
    s?.iqr,
    s?.relative,
    s?.ci?.[0],
    s?.ci?.[1],
  ];
}
const totals = (d: BatchData | null) =>
  d
    ? [d.selected, d.duplicates, d.incomplete, d.invalid]
    : [observations.length, 0, observations.length - ciValues.length, 0];
function quote(v: unknown) {
  if (typeof v === "number") return String(v);
  const raw = String(v ?? "");
  const safe = /^[\s\u0000-\u001f]*[=+@\-＝＋＠－]/u.test(raw)
    ? "'" + raw
    : raw;
  return '"' + safe.replaceAll('"', '""') + '"';
}
export function csv(d: BatchData | null) {
  const rows = measurements(d).map((r) => [...cells(r), ...totals(d)]);
  return (
    [
      [
        ...head,
        "batch_selected",
        "batch_duplicates",
        "batch_incomplete",
        "batch_invalid",
      ],
      ...rows,
    ]
      .map((row) => row.map(quote).join(","))
      .join("\r\n") + "\r\n"
  );
}
const esc = (x: unknown) =>
  String(x ?? "—")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
export function html(d: BatchData | null, t: T) {
  const title = d
    ? t("Repeated runs", "Серии запусков")
    : t("CI · Local classifier", "CI · Локальный классификатор");
  const [selected, duplicates, incomplete, invalid] = totals(d);
  const tr = (a: unknown[]) =>
    "<tr>" + a.map((x) => "<td>" + esc(x) + "</td>").join("") + "</tr>";
  const fmt = (x?: number | null) =>
    x == null ? "—" : Number(x.toPrecision(12));
  const labels: Record<string, string> = {
    execs: t("Executions", "Выполнения"),
    edges: t("Edges", "Рёбра"),
    duration: t("Duration, s", "Время, с"),
  };
  return `<!doctype html><html lang="${t("en", "ru")}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>${title}</title>
<style>body{max-width:980px;margin:4% auto;padding:0 16px;color:#183346;font:16px/1.55 system-ui}header{color:#05655a;font-weight:700;letter-spacing:2px}h1{line-height:1.15}section{border-top:3px solid #148272;margin:24px 0;break-inside:avoid;overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:9px;text-align:right;border-bottom:1px solid #c9dedb}td:first-child,th:first-child{text-align:left}th{background:#e8f4f3}h2{font-size:18px;overflow-wrap:anywhere}p{color:#40566a}a{color:#05655a} @media print{body{font-size:10pt}section{overflow:visible}}</style>
<header>APPSEC WORKBENCH · 0.7.0</header><h1>${title}</h1>
<p>${t("Selected", "Выбрано")} ${selected} · ${t("Included", "Учтено")} ${selected - duplicates - incomplete - invalid} · ${t("Duplicates", "Дубли")} ${duplicates} · ${t("Unsuccessful", "Незавершённые")} ${incomplete} · ${t("Invalid", "Некорректные")} ${invalid}</p>
<p>${d ? t("Check build and settings before comparing groups. Intervals assume independent repeats under identical conditions.", "Перед сравнением проверь сборку и настройки. Интервалы предполагают независимые повторы в одинаковых условиях.") : ciNote(t)}</p>
${measurements(d)
  .map((r) => {
    const s = r.s;
    return `${r.metric === "execs" ? `<section><h2>#${r.group} · ${esc(r.mode)} · ${esc(r.arch)} · ${r.inputs} ${t("inputs", "вх.")} ${d ? "· " + esc(r.stop) + " · ≈ " + r.seconds + " s" : ""}</h2>${r.quality === "metadata_missing" ? t("Isolated due to missing metadata", "Неполные параметры, запуск показан отдельно") : ""}<table><thead><tr>${[t("Metric", "Метрика"), "n", t("Median", "Медиана"), "Min", "Max", "IQR", "IQR %", t("95% CI", "95% ДИ")].map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>` : ""}
${tr([labels[r.metric], (s?.n ?? 0) + " / " + r.runs, fmt(s?.median), fmt(s?.min), fmt(s?.max), fmt(s?.iqr), fmt(s?.relative), s?.ci ? s.ci.map(fmt).join(" – ") : "—"])}
${!d || r.metric === "duration" ? "</tbody></table></section>" : ""}`;
  })
  .join("")}
<p>${t("n counts available measurements out of included runs. A dash means unavailable. IQR % is relative to the median. Median intervals require six observations.", "n — число замеров среди учтённых запусков. Прочерк означает отсутствие оценки. IQR % — разброс относительно медианы. Для интервала медианы нужно шесть наблюдений.")}</p>
${d ? "" : observations.map(([id, n]) => `<p><a href="${ciUrl}${id}">${id}</a> · ${n ?? t("CPU check failed", "Сбой проверки CPU")}</p>`).join("")}</html>`;
}
export function download(d: BatchData | null, t: T, format: "html" | "csv") {
  const blob = new Blob([format === "csv" ? csv(d) : html(d, t)], {
    type: "text/" + format + ";charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "workbench-" + (d ? "series" : "ci") + "." + format;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
