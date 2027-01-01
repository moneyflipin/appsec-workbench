import assert from "node:assert/strict";
import {
  evaluate,
  labels,
  metrics,
  compareBaseline,
  markdown,
} from "./evaluation.mjs";
const input = (rev, items) => ({
  log: labels
    .filter((l) => l[0] === rev)
    .map(([, file]) => "Checking ./" + file + " ...")
    .join("\n"),
  raw: JSON.stringify({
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
  }),
});
const inputs = Object.fromEntries(
  ["before", "after", "controls"].map((k) => [
    k,
    input(
      k,
      labels.filter((l) => l[0] === k && l[3]),
    ),
  ]),
);
const good = evaluate(inputs);
assert.deepEqual(good.total, {
  tp: 6,
  tn: 7,
  fp: 0,
  fn: 0,
  precision: 1,
  recall: 1,
  f1: 1,
  fpr: 0,
});
assert.equal(compareBaseline(good.cases).shared, 7);
assert.equal(good.byRule.invalidscanf.tn, 3);
const bad = evaluate({
  ...inputs,
  before: input("before", labels.slice(1, 3)),
  after: input("after", [
    ...labels.slice(3, 7),
    labels[6],
    ["after", "other.c", "extra"],
  ]),
});
assert.deepEqual(bad.total, {
  tp: 5,
  tn: 6,
  fp: 1,
  fn: 1,
  precision: 5 / 6,
  recall: 5 / 6,
  f1: 5 / 6,
  fpr: 1 / 7,
});
assert.equal(bad.duplicates, 1);
assert.deepEqual(bad.unmatched, [["after", "other.c", "extra"]]);
const diff = compareBaseline(bad.cases);
assert.equal(diff.regressions.length, 2);
assert.match(markdown(bad, diff), /83.33%/);
assert.throws(() => compareBaseline(good.cases.slice(1)), /Missing baseline/);
assert.throws(
  () => compareBaseline([...good.cases, good.cases[0]]),
  /Duplicate/,
);
assert.throws(
  () =>
    compareBaseline(good.cases, [
      ["before", "common.c", "arrayIndexOutOfBounds", false, false],
    ]),
  /Changed label/,
);
assert.throws(
  () =>
    evaluate({
      ...inputs,
      controls: { ...inputs.controls, log: "Checking guard.c ..." },
    }),
  /coverage evidence/,
);
assert.throws(
  () =>
    evaluate({
      ...inputs,
      controls: {
        ...inputs.controls,
        raw: inputs.controls.raw.replace("Cppcheck", "other"),
      },
    }),
  /Unexpected scanner/,
);
assert.throws(
  () =>
    evaluate({
      ...inputs,
      controls: { ...inputs.controls, raw: '{"runs":[]}' },
    }),
  /Incomplete/,
);
const negative = metrics([["", "", "", false, false]]);
assert.deepEqual(
  [negative.precision, negative.recall, negative.f1, negative.fpr],
  [null, null, null, 0],
);
assert.equal(metrics([["", "", "", true, false]]).f1, 0);
// A lost match cannot be masked by a fix on another file.
const a = [
  ["a", "x", "r", true, true],
  ["a", "y", "r", true, false],
];
const swapped = compareBaseline(
  a.map(([v, f, r, t, p]) => [v, f, r, t, !p]),
  a,
);
assert.deepEqual(swapped.current, swapped.previous);
assert.equal(swapped.regressions.length, 1);
console.log(
  "Quality checks passed: coverage, labels, rates, unknowns, duplicates and baseline transitions",
);
