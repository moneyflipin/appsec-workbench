import assert from "node:assert/strict";
import { parse } from "./src/readers.ts";
// Fixed file/revision/rule labels, before vendor suppression.
// Each pair tests the indicated rule only. Do not treat other rules as negatives.
export const labels = [
  ["before", "common.c", "arrayIndexOutOfBounds", true],
  ["before", "sample.c", "invalidscanf", true],
  ["before", "vendor/third_party.c", "nullPointer", true],
  ["after", "common.c", "arrayIndexOutOfBounds", true],
  ["after", "sample.c", "invalidscanf", false],
  ["after", "vendor/third_party.c", "nullPointer", true],
  ["after", "new.c", "nullPointer", true],
];
export function evaluate(before, after) {
  const seen = new Set();
  const unmatched = [];
  for (const [rev, input] of [
    ["before", before],
    ["after", after],
  ]) {
    const report = parse(input);
    assert.equal(report.format, "SARIF");
    assert.ok(report.tools.some((x) => x.toLowerCase() === "cppcheck"));
    for (const r of report.rows) {
      const i = labels.findIndex(
        ([v, f, k]) =>
          rev === v && r.rule === k && (r.file === f || r.file === "./" + f),
      );
      if (i < 0) unmatched.push([rev, r.file, r.rule]);
      else seen.add(i);
    }
  }
  const score = { tp: 0, tn: 0, fp: 0, fn: 0, unmatched };
  labels.forEach(([, , , positive], i) => {
    score[seen.has(i) ? (positive ? "tp" : "fp") : positive ? "fn" : "tn"]++;
  });
  return score;
}
export function checkExamples(before, after) {
  const score = evaluate(before, after);
  console.log("Labeled Cppcheck decisions before exclusions", score);
  assert.deepEqual(score, { tp: 6, tn: 1, fp: 0, fn: 0, unmatched: [] });
  return score;
}
