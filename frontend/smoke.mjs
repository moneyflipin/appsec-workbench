import "./sarif.test.mjs";
import "./evaluation.test.mjs";
import { checkExamples } from "./evaluation.mjs";
import "./series.test.mjs";
import { chromium } from "playwright-core";
import {
  appendFileSync,
  readFileSync,
  readdirSync,
  mkdtempSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawn } from "node:child_process";
import assert from "node:assert/strict";
import { stats } from "./src/data.ts";

import { parse, compare } from "./src/readers.ts";

const header = "# relative_time,total_execs,edges_found,execs_per_sec\n";
assert.deepEqual(parse(header + "2,3,1,1.5\n2,4,2,2").points, [
  { seconds: 2, execs: 4, edges: 2, rate: 2 },
]);
for (const data of ["", "2,3,1,1\n1,4,1,1", "2,3,1,1\n3,2,1,1", "1,NaN,2,3"])
  assert.throws(() => parse(header + data));
const sample = parse(
  readFileSync("../sast/examples/saved/cppcheck/report.sarif", "utf8"),
);
const twice = { ...sample, rows: sample.rows.concat(sample.rows) };
for (const [a, b, status] of [
  [twice, sample, "resolved"],
  [sample, twice, "new"],
]) {
  const diff = compare(a, b);
  for (const name of ["unchanged", status])
    assert.equal(
      diff.rows.filter((r) => r.status === name).length,
      sample.rows.length,
    );
}
assert.throws(() => compare(sample, { ...sample, tools: ["different"] }));

const real = process.argv.includes("--real");
const temp = mkdtempSync(join(tmpdir(), "workbench-test-"));
const url = "http://127.0.0.1:18786";
const api = url + "/api/v1/runs?project=fixture";
const server = spawn(
  process.env.PYTHON || "python3",
  ["-m", "uvicorn", "backend.app:app", "--port", "18786", "--no-access-log"],
  {
    cwd: "..",
    stdio: "inherit",
    env: { ...process.env, APPSEC_DB: join(temp, "test.db") },
  },
);
let browser;
try {
  for (let n = 0; n < 60; n++) {
    if (server.exitCode !== null) throw Error("API did not start");
    if (
      await fetch(url + "/health")
        .then((r) => r.ok)
        .catch(() => false)
    )
      break;
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  browser = await chromium.launch({
    executablePath: process.env.CHROME || "/usr/bin/google-chrome",
  });
  const page = await browser.newPage({ locale: "en-US" });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  const $ = (s) => page.locator(s);
  const click = async (name) =>
    page.getByRole("button", { name, exact: true }).click();
  const values = () => $(".cards b").allTextContents();
  const json = (f) => JSON.parse(readFileSync(f, "utf8"));
  const post = async (data) =>
    (
      await fetch(api, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      })
    ).status;
  await page.goto(url);
  await click("Explore demo");
  assert.equal((await values())[0], "56");
  await click("RU");
  await click("Тема");
  assert.equal(await $("html").getAttribute("data-theme"), "light");
  for (const width of [360, 768, 1370]) {
    await page.setViewportSize({ width, height: 900 });
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
  }
  await click("EN");
  await click("Theme");
  await $(".plot button").first().click();
  assert.ok((await $(".entry").count()) > 0);
  await click("History");
  await click("Next");
  await click("Previous");
  await click("Overview");
  await click("Local");
  await page.getByText("Your first run").waitFor();
  const sast = real
    ? "../sast/artifacts/demo-exceeded/summary.json"
    : "../sast/examples/saved/summary.json";
  const root = "../dast/artifacts/compare/";
  const dast = real
    ? root + readdirSync(root).find((f) => /^\d{8}T/.test(f)) + "/summary.json"
    : "../backend/examples/dast.json";
  const a = json(sast),
    b = json(dast);
  await click("Reports");
  const requests = [];
  const track = (req) => requests.push(req.url());
  page.on("request", track);
  const openA = (f) => $('[aria-label="File A"]').setInputFiles(f);
  const openB = (f) => $('[aria-label="File B"]').setInputFiles(f);
  const report = sast.replace("summary.json", "cppcheck/report.sarif");
  if (real) checkExamples("../sast/artifacts");
  const total = json(report).runs.reduce(
    (sum, r) => sum + (r.results?.length ?? 0),
    0,
  );
  await openA(real ? report.replace("demo-exceeded", "demo-before") : report);
  const count = $("[data-testid=finding-count]");
  await count.waitFor();
  if (real) {
    await openB(report);
    const expected = json(sast.replace("summary.json", "comparison.json"));
    for (const group of ["new", "resolved", "unchanged"]) {
      await $(`[data-group=${group}]`).click();
      assert.equal(await $(".findingRow").count(), expected[group].length);
    }
  } else assert.equal(await count.innerText(), `${total} / ${total}`);
  await openA(sast.replace("summary.json", "suppression.json"));
  await $("[data-group=active]").click();
  assert.equal(await $(".findingRow").count(), a.policies.suppression.active);
  await $('[aria-label="Search findings"]').fill("no-such-finding-123");
  assert.equal(await $(".findingRow").count(), 0);
  await openA(dast);
  const counters = $("[data-metric=execs] b");
  assert.equal(
    await counters.first().innerText(),
    b.fuzzer_stats?.execs_done ?? "—",
  );
  await openB(dast);
  await page.waitForFunction(
    () => document.querySelector('[aria-label="File B"]')?.disabled === false,
  );
  assert.equal(
    await counters.last().innerText(),
    b.fuzzer_stats?.execs_done == null ? "—" : "0",
  );
  if (real) {
    const plot = dast.replace("summary.json", "out/default/plot_data");
    const lines = readFileSync(plot, "utf8").trim().split(/\r?\n/);
    const fields = lines[0].split(",").map((x) => x.trim());
    await openA(plot);
    if (lines.length > 1) {
      await click("Executions");
      assert.equal(
        await $("[data-testid=value]").innerText(),
        lines.at(-1).split(",")[fields.indexOf("total_execs")].trim(),
      );
    } else await $(".reports [role=alert]").waitFor();
  }
  await openA({
    name: "broken.json",
    mimeType: "application/json",
    buffer: Buffer.from("{"),
  });
  await $(".reports [role=alert]").waitFor();
  assert.equal(await $(".reports > section").count(), 1);
  const sampleRun = {
    tool: {
      driver: {
        name: "Example",
        rules: [
          {
            id: "A",
            defaultConfiguration: { level: "error" },
            messageStrings: { detail: { text: "Message {0}" } },
          },
        ],
      },
    },
    results: [
      { ruleId: "A", message: { id: "detail", arguments: ["<b>literal</b>"] } },
    ],
  };
  const uploadReport = (run) => ({
    name: "test.sarif",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify({ version: "2.1.0", runs: [run] })),
  });
  const partial = uploadReport({
    ...sampleRun,
    invocations: [{ executionSuccessful: false }],
  });
  await openA(uploadReport(sampleRun));
  assert.equal(await $(".findingRow .severity").innerText(), "error");
  assert.equal(await $(".findingRow p").innerText(), "Message <b>literal</b>");
  await openB(partial);
  await page
    .getByText("Incomplete SARIF B. Comparison disabled.", { exact: true })
    .waitFor();
  assert.equal(await $("[data-group=resolved]").count(), 0);
  await openA(partial);
  await page
    .getByText(
      "Incomplete SARIF. Results may be missing. Comparison disabled.",
      { exact: true },
    )
    .waitFor();
  assert.equal(await $('[aria-label="File B"]').count(), 0);
  await click("Repeated runs");
  async function download(format) {
    const pending = page.waitForEvent("download");
    await click("Download " + format);
    const file = await pending;
    const dest = join(temp, file.suggestedFilename());
    await file.saveAs(dest);
    return readFileSync(dest, "utf8");
  }
  await click("Real CI example");
  assert.equal(await $("[data-testid=case-median]").innerText(), "20351");
  assert.match(await download("HTML"), /53048268963/);
  assert.match(await download("CSV"), /,20351,16028,41658,/);
  await click("Real CI example");
  await $('[aria-label="Series files"]').setInputFiles([dast, dast]);
  assert.match(
    await $("[data-testid=account]").innerText(),
    /Included 1 · Duplicates 1/,
  );
  if (real)
    assert.equal(
      await $("[data-stat=median]").innerText(),
      String(b.fuzzer_stats.execs_done),
    );
  else await page.getByText("No measurements", { exact: true }).waitFor();
  assert.ok(
    (await $("details.batch").innerText()).includes("Review input issues"),
  );
  const csvText = await download("CSV"),
    htmlText = await download("HTML");
  assert.equal(csvText.trim().split("\r\n").length, 4);
  assert.ok(!htmlText.includes("summary.json"));
  if (real) {
    assert.ok(csvText.includes("," + b.fuzzer_stats.execs_done + ","));
    assert.ok(htmlText.includes("<td>" + b.fuzzer_stats.edges_found + "</td>"));
  }
  await click("Duration, s");
  assert.ok(
    Math.abs(
      Number(await $("[data-stat=median]").innerText()) - b.duration_seconds,
    ) < 1e-6,
  );
  assert.equal(await $("[data-stat=iqr]").innerText(), "—");
  await click("Clear");
  assert.equal(await $(".batch").count(), 0);
  if (real) {
    await $('[aria-label="Series folder"]').setInputFiles(root);
    assert.match(
      await $("[data-testid=account]").innerText(),
      /Selected 1 · Included 1/,
    );
    await click("Executions");
    assert.equal(
      await $("[data-stat=median]").innerText(),
      String(b.fuzzer_stats.execs_done),
    );
  }
  page.off("request", track);
  assert.deepEqual(requests, []);
  await click("Overview");
  console.log("Report checks passed including local-only file access");
  for (const file of [sast, dast, dast]) {
    await click("Import");
    await $("form input[name=project]").fill("fixture");
    await $("input[type=file]").setInputFiles(file);
    await click("Save locally");
    await $("dialog").waitFor({ state: "hidden" });
    await $(".cards").waitFor();
  }
  assert.deepEqual(await values(), ["2", "1", "0%", "0"]);
  assert.match(await $("[role=status]").innerText(), /Already imported/);
  const metrics = await $(".metrics strong").allTextContents();
  assert.equal(+metrics[0], a.policies.suppression.active);
  assert.equal(+metrics[5], a.policies.comparison.resolved);
  await $(".entry").first().click();
  assert.equal(
    await $(".metric strong").nth(2).innerText(),
    b.fuzzer_stats?.execs_done ?? "—",
  );
  await click("Close");
  await $("[aria-label=Tool]").selectOption("dast");
  assert.deepEqual(await values(), ["1", "1", "—", "0"]);
  if (real) {
    const before = json("../sast/artifacts/demo-before/summary.json");
    assert.equal(await post(before), 201);
    await click("Refresh");
    await $("[aria-label=Tool]").selectOption("");
    await page.waitForFunction(
      () => document.querySelector(".cards b")?.textContent === "3",
    );
    assert.deepEqual(await values(), ["3", "2", "0%", "0"]);
    console.log("Browser matches actual Cppcheck comparison and AFL++ summary");
  }
  for (let i = 0; i < 103; i++)
    assert.equal(await post({ ...b, run_number: i }), 201);
  await page.reload();
  await $(".cards").waitFor();
  assert.equal((await values())[0], real ? "106" : "105");
  await $("[aria-label=Outcome]").selectOption("gate_failed");
  assert.equal(await $(".entry").count(), 1);
  await $(".entry").first().click();
  await page.keyboard.press("Escape");
  assert.deepEqual(errors, []);
  const testRows = (await (await fetch(api)).json()).items;
  assert.equal(stats(testRows).rate, null);
  const run = {
    kind: "sast",
    outcome: "completed",
    imported_at: "2026-01-01",
    summary: {
      duration_seconds: 0,
      policies: { thresholds: { passed: true } },
    },
  };
  const imported = (
    await (await fetch(api + "&outcome=gate_failed")).json()
  ).items.find(
    (row) => row.kind === "sast" && row.outcome === "gate_failed",
  ).summary;
  const mix = stats([
    run,
    run,
    { ...run, outcome: "gate_failed", summary: imported },
    { ...run, outcome: "error", summary: { duration_seconds: 100 } },
  ]);
  assert.equal(mix.rate, 67);
  assert.equal(mix.timings[0].mean, imported.duration_seconds / 3);
  assert.equal(mix.timings[1].mean, null);
  assert.equal(
    mix.distribution.reduce((a, b) => a + b),
    4,
  );
  if (real && process.env.GITHUB_STEP_SUMMARY) {
    const c = a.policies.comparison;
    const numbers = [
      c.new,
      c.resolved,
      c.unchanged,
      a.policies.suppression.active,
      b.fuzzer_stats.execs_done,
      b.fuzzer_stats.edges_found,
    ].map(Number);
    assert.ok(numbers.every(Number.isSafeInteger));
    appendFileSync(
      process.env.GITHUB_STEP_SUMMARY,
      [
        "## AppSec Workbench · bundled C examples",
        "",
        "",
        "| New | Resolved | Unchanged | Active | Executions | Edges |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
        "| " + numbers.join(" | ") + " |",
        "",
        "The example intentionally exceeds the error threshold. The job checks that the gate rejects it. Browser downloads were checked against this run's CLI output.",
        "",
      ].join("\n"),
    );
    console.log("Published measured CLI results to the job summary");
  }
  console.log(
    "Dashboard checks passed: uploads, deduplication, cursor, filters, metrics, themes and layouts",
  );
} finally {
  await browser?.close();
  server.kill();
  rmSync(temp, { recursive: true, force: true });
}
