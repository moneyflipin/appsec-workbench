// Run with Node 24. Read only saved summary.json files, outside the timed section.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { collect, describe } from "./src/series.ts";
import assert from "node:assert/strict";
const [folder, baseline] = process.argv.slice(2);
if (!folder || !baseline)
  throw Error("Supply a report folder and a v0.6.0 frontend/src directory");
const old = await import(pathToFileURL(join(baseline, "series.ts")).href);
const paths = globSync("**/summary.json", { cwd: folder }).sort();
if (!paths.length || paths.length > 200)
  throw Error("Expected 1–200 summaries");
const files = paths.map(
  (p) => new File([readFileSync(join(folder, p))], "summary.json"),
);
const current = await collect(files);
assert.equal(current.invalid + current.incomplete + current.duplicates, 0);
assert.deepEqual(current, await old.collect(files));
const samples = [[], []];
for (let round = 0; round < 36; round++) {
  for (const j of [round % 2, 1 - (round % 2)]) {
    const fn = [old.collect, collect][j];
    const start = performance.now();
    for (let i = 0; i < 40; i++) await fn(files);
    if (round >= 6) samples[j].push((performance.now() - start) / 40);
  }
}
console.log("In-memory batch, files", files.length);
for (const [i, times] of samples.entries()) {
  const { median, iqr } = describe(times);
  console.log(i ? "Current" : "Baseline", { median_ms: median, iqr_ms: iqr });
}
