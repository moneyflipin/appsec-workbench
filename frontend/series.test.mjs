import assert from "node:assert/strict";
import { describe, collect } from "./src/series.ts";
assert.equal(describe([]), null);
assert.equal(describe([1]).iqr, null);
assert.equal(describe([0, 0, 9]).relative, null);
assert.equal(describe([1, 2, 3, 4, 5]).ci, null);
assert.deepEqual(describe([8, 2, 3, 6, 1, 4]), {
  n: 6,
  median: 3.5,
  iqr: 3.25,
  relative: 325 / 3.5,
  min: 1,
  max: 8,
  ci: [1, 8],
});
assert.deepEqual(describe(Array(10).fill(7)).ci, [7, 7]);
assert.deepEqual(describe(Array.from({ length: 10 }, (_, i) => i)).ci, [1, 8]);
assert.throws(() => describe([NaN]));
const file = (d) => new File([JSON.stringify(d)], "summary.json");
const run = {
  status: "ok",
  mode: "single",
  architecture: "arm64",
  work_dir: "example",
  target_command: ["check"],
  build_command: "build",
  input_used: 1,
  stop_reason: "duration_limit",
  duration_seconds: 5.1,
  fuzzer_stats: {
    afl_version: "test",
    start_time: "123",
    fuzzer_pid: "3",
    execs_done: 0,
  },
};
const cases = [
  run,
  run,
  {
    ...run,
    duration_seconds: 5.2,
    fuzzer_stats: {
      ...run.fuzzer_stats,
      fuzzer_pid: "4",
      execs_done: undefined,
    },
  },
  { ...run, architecture: "amd64" },
  { ...run, work_dir: "other" },
  { ...run, mode: "corpus" },
  { ...run, duration_seconds: 10 },
  { ...run, stop_reason: "coverage_idle" },
  { ...run, input_used: 2 },
  { ...run, status: "error" },
  { ...run, status: "cancelled" },
  { ...run, stop_reason: "interrupted" },
  { ...run, architecture: "" },
  {},
];
const result = await collect(cases.map(file));
assert.deepEqual(
  [result.selected, result.duplicates, result.incomplete, result.invalid],
  [14, 1, 3, 1],
);
assert.deepEqual(
  result.groups.map((g) => g.rows.length),
  [2, 1, 1, 1, 1, 1, 1, 1],
);
assert.equal(result.groups.at(-1).complete, false);
assert.equal(result.groups[0].rows[0].metrics.execs, 0);
assert.equal(result.groups[0].rows[1].metrics.execs, undefined);
await assert.rejects(collect(Array(201).fill(file(run))));
console.log("Repeated-run checks passed");
import { csv, html, measurements, ciValues } from "./src/exports.ts";
assert.equal(describe(ciValues).median, 20351);
assert.equal(describe([...ciValues, 0]).median, 18539);
assert.equal(result.issues.find((i) => i.reason === "duplicate").previous, 1);
assert.deepEqual(
  measurements(result)
    .slice(0, 3)
    .map((r) => r.quality),
  ["partial", "missing", "small_sample"],
);
const tricky = await collect([
  file({
    ...run,
    architecture: "=1+1",
    stop_reason: '<img src="x">',
    work_dir: "PRIVATE_PATH",
  }),
]);
assert.ok(csv(tricky).includes('"\'=1+1"'));
const page = html(tricky, (en) => en);
assert.ok(page.includes("&lt;img"));
assert.ok(!page.includes("<img"));
for (const output of [page, csv(tricky)])
  assert.ok(!output.includes("PRIVATE_PATH"));

import { evaluate, labels } from "./evaluation.mjs";
const sarif = (items) =>
  JSON.stringify({
    version: "2.1.0",
    runs: [
      {
        tool: { driver: { name: "Cppcheck" } },
        results: items.map(([, file, ruleId]) => ({
          ruleId,
          message: { text: "test" },
          locations: [
            { physicalLocation: { artifactLocation: { uri: file } } },
          ],
        })),
      },
    ],
  });
const bad = evaluate(
  sarif(labels.slice(1, 3)),
  sarif([...labels.slice(3), labels[6], ["after", "other.c", "extra"]]),
);
assert.deepEqual(bad, {
  tp: 5,
  tn: 0,
  fp: 1,
  fn: 1,
  unmatched: [["after", "other.c", "extra"]],
});
