import { chromium } from "playwright-core";
import { readFileSync, readdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawn } from "node:child_process";
import assert from "node:assert/strict";
import { stats } from "./src/data.ts";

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
  const mix = stats([
    run,
    run,
    { ...run, outcome: "gate_failed", summary: a },
    { ...run, outcome: "error", summary: { duration_seconds: 100 } },
  ]);
  assert.equal(mix.rate, 67);
  assert.equal(mix.timings[0].mean, a.duration_seconds / 3);
  assert.equal(mix.timings[1].mean, null);
  assert.equal(
    mix.distribution.reduce((a, b) => a + b),
    4,
  );
  console.log(
    "Dashboard checks passed: uploads, deduplication, cursor, filters, metrics, themes and layouts",
  );
} finally {
  await browser?.close();
  server.kill();
  rmSync(temp, { recursive: true, force: true });
}
