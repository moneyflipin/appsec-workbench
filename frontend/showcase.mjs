import { readFileSync, writeFileSync } from "node:fs";
import assert from "node:assert/strict";
import { describe } from "./src/series.ts";
import { ciValues, observations, html, csv } from "./src/exports.ts";
import { labels } from "./evaluation.mjs";

const stats = describe(ciValues);
const num = (n) => n.toLocaleString("en-US");
const store = (file, content) => {
  const path = new URL("../docs/" + file, import.meta.url);
  if (process.argv.includes("--write")) writeFileSync(path, content);
  else
    assert.equal(
      readFileSync(path, "utf8"),
      content,
      "Refresh reports with npm run showcase",
    );
};
const plot = `<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="424" viewBox="0 0 1040 424" role="img" aria-labelledby="title description">
<title id="title">AppSec Workbench — CI results</title>
<desc id="description">Three Cppcheck findings in each revision, one new and one removed. Five classifier measurements and one failed CPU check.</desc>
<style>text{font-family:system-ui,sans-serif;fill:#edf6fb;font-size:18px} .k{fill:#76e4c3;letter-spacing:2px;font-size:15px;font-weight:700}.small{fill:#aec2d8;font-size:16px}.strong{font-size:30px;font-weight:700}.num{font-family:monospace;font-size:17px}.bad{fill:#ffb889}</style>
<rect width="1040" height="424" rx="22" fill="#101e30"/>
<path d="M470 35V385" stroke="#30455b"/>
<text x="36" y="52" class="k">01 / CPPCHECK</text>
<text x="36" y="101" class="strong">3 before → 3 after</text>
<text x="36" y="134" class="small">One warning replaced another.</text>
${[
  ["New", "new.c", "#ffb889"],
  ["Removed", "sample.c", "#76e4c3"],
  ["Unchanged", "common.c", "#9ab9ff"],
  ["Excluded", "vendor/third_party.c", "#aec2d8"],
]
  .map(
    ([label, file, color], i) =>
      `<circle cx="44" cy="${188 + i * 40}" r="5" fill="${color}"/><text x="63" y="${194 + i * 40}">${label}</text><text x="210" y="${194 + i * 40}" class="num">${file}</text>`,
  )
  .join("\n")}
<rect x="36" y="340" width="395" height="48" rx="10" fill="#382e2c"/>
<text x="54" y="371" class="bad">Review required · 2 active errors</text>
<text x="510" y="52" class="k">02 / CLASSIFIER EXECUTIONS</text>
<text x="510" y="101" class="strong">${num(stats.median)} median</text>
<text x="510" y="134" class="small">Five completed jobs · one missing result</text>
${observations.map(([id, n], i) => `<text x="510" y="${181 + i * 34}" class="num">${id}</text><rect x="645" y="${169 + i * 34}" height="12" rx="6" width="${n ? Math.round((261 * n) / stats.max) : 0}" fill="#76e4c3"/><text x="998" y="${181 + i * 34}" class="num${n ? "" : " bad"}" text-anchor="end">${n ? num(n) : "CPU check failed"}</text>`).join("\n")}
<text x="510" y="389" class="small">Across revisions and hosts · descriptive only</text>
</svg>\n`;
store("ci-results.svg", plot);
store("ci-results.csv", csv(null).replaceAll("\r\n", "\n"));
for (const ru of [false, true]) {
  const t = (en, rus) => (ru ? rus : en);
  const rows = labels
    .map(
      ([rev, file, rule, flag]) =>
        `<tr><td>${rev}</td><td>${file}</td><td>${rule}</td><td>${flag ? t("Yes", "Да") : t("No", "Нет")}</td></tr>`,
    )
    .join("");
  const insert = `<h1>${t("Should the change pass?", "Пропустить изменение?")}</h1>
<p>${t("Three findings in both revisions. One appeared and one disappeared. The vendor exclusion leaves two active errors against a limit of zero. Hold for review.", "В обеих версиях три замечания. Одно появилось, одно исчезло. После исключения vendor остались две ошибки при допустимом нуле. Требуется ревью.")}</p>
<div style="overflow:auto">${plot.replace('width="1040" height="424"', 'style="display:block;width:100%;min-width:680px"')}</div>
<h2>${t("Expected Cppcheck results before exclusions", "Ожидаемые результаты Cppcheck до исключений")}</h2>
<section><table><thead><tr>${[t("Revision", "Версия"), t("File", "Файл"), t("Rule", "Правило"), t("Expected", "Ожидается")].map((x) => "<th>" + x + "</th>").join("")}</tr></thead><tbody>${rows}</tbody></table></section>
<p>${t("A small regression suite. Repeated files are counted once per revision. See the", "Небольшой регрессионный набор. Файлы учитываются отдельно для каждой версии. См.")} <a href="https://github.com/moneyflipin/appsec-workbench/actions/workflows/integration.yml">${t("integration jobs", "интеграционные прогоны")}</a>.</p>`;
  store(
    ru ? "ci-results.ru.html" : "ci-results.html",
    html(null, t).replace("</header>", "</header>" + insert),
  );
}
