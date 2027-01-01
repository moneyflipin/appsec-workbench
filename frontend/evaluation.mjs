import assert from "node:assert/strict";
import { parseDocument } from "./src/readers.ts";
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
  ["controls", "index.c", "arrayIndexOutOfBounds", false],
  ["controls", "loop.c", "arrayIndexOutOfBounds", false],
  ["controls", "guard.c", "nullPointer", false],
  ["controls", "optional.c", "nullPointer", false],
  ["controls", "word.c", "invalidscanf", false],
  ["controls", "pair.c", "invalidscanf", false],
];

import { readFileSync, appendFileSync } from "node:fs";
import { join } from "node:path";
const baseline = JSON.parse(
  readFileSync(new URL("./baseline-v070.json", import.meta.url), "utf8"),
);
const key = (tuple) => JSON.stringify(tuple.slice(0, 3));
const ratio = (a, b) => (b ? a / b : null);
export function metrics(cases) {
  let tp = 0,
    tn = 0,
    fp = 0,
    fn = 0;
  for (const [, , , expected, found] of cases) {
    assert.equal(typeof expected, "boolean");
    assert.equal(typeof found, "boolean");
    if (found) expected ? tp++ : fp++;
    else expected ? fn++ : tn++;
  }
  return {
    tp,
    tn,
    fp,
    fn,
    precision: ratio(tp, tp + fp),
    recall: ratio(tp, tp + fn),
    f1: ratio(2 * tp, 2 * tp + fp + fn),
    fpr: ratio(fp, tn + fp),
  };
}
export function compareBaseline(cases, previous = baseline.cases) {
  const byKey = new Map(cases.map((c) => [key(c), c]));
  assert.equal(byKey.size, cases.length, "Duplicate current label");
  assert.equal(
    new Set(previous.map(key)).size,
    previous.length,
    "Duplicate baseline label",
  );
  const shared = previous.map((c) => {
    const current = byKey.get(key(c));
    assert.ok(current, "Missing baseline case " + key(c));
    assert.equal(current[3], c[3], "Changed label " + key(c));
    return current;
  });
  const regressions = shared.filter(
    (c, i) => previous[i][3] === previous[i][4] && c[3] !== c[4],
  );
  return {
    previous: metrics(previous),
    current: metrics(shared),
    shared: shared.length,
    regressions,
  };
}
export function evaluate(inputs, suite = labels) {
  const expected = new Map(suite.map((c) => [key(c), c]));
  assert.equal(expected.size, suite.length, "Duplicate label");
  const seen = new Set(),
    unmatched = [];
  let duplicates = 0;
  for (const rev of new Set(suite.map((c) => c[0]))) {
    const { raw, log } = inputs[rev] ?? {};
    assert.ok(raw && log, "Missing report or log for " + rev);
    const checked = new Set(
      [...log.matchAll(/^Checking (.+?) \.\.\./gm)].map((m) =>
        m[1].replace(/^\.\//, ""),
      ),
    );
    for (const [group, file] of suite)
      if (group === rev)
        assert.ok(
          checked.has(file),
          "No coverage evidence for " + rev + "/" + file,
        );
    const doc = JSON.parse(raw);
    assert.ok(
      doc.runs?.length &&
        doc.runs.every(
          (r) =>
            Array.isArray(r.results) &&
            (r.invocations ?? []).every((x) => x.executionSuccessful !== false),
        ),
      "Incomplete SARIF",
    );
    const report = parseDocument(doc);
    assert.equal(report.format, "SARIF");
    assert.ok(
      report.tools.every((x) => x.toLowerCase() === "cppcheck"),
      "Unexpected scanner",
    );
    for (const r of report.rows) {
      const entry = [rev, r.file.replace(/^\.\//, ""), r.rule],
        id = key(entry);
      if (!expected.has(id)) unmatched.push(entry);
      else if (seen.has(id)) duplicates++;
      else seen.add(id);
    }
  }
  const cases = suite.map((c) => [...c, seen.has(key(c))]);
  return {
    cases,
    duplicates,
    unmatched,
    total: metrics(cases),
    byRule: Object.fromEntries(
      [...new Set(suite.map((c) => c[2]))].map((rule) => [
        rule,
        metrics(cases.filter((c) => c[2] === rule)),
      ]),
    ),
  };
}
export function markdown(score, comparison) {
  const pct = (x) => (x === null ? "—" : (x * 100).toFixed(2) + "%");
  const row = ([name, r]) =>
    "| " +
    [
      name,
      r.tp,
      r.fp,
      r.fn,
      r.tn,
      ...[r.precision, r.recall, r.f1, r.fpr].map(pct),
    ].join(" | ") +
    " |";
  return [
    "## Cppcheck · before exclusions",
    "",
    "| Scope | TP | FP | FN | TN | Precision | Recall | F1 | FPR |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ...[
      ["All labels", score.total],
      ...Object.entries(score.byRule),
      ["v0.7.0 · shared", comparison.previous],
      ["Current · shared", comparison.current],
    ].map(row),
    "",
    `Shared cases ${comparison.shared} · Regressions ${comparison.regressions.length} · Duplicate findings ${score.duplicates} · Unlabelled ${score.unmatched.length}`,
    "",
    "Small regression fixtures only. A dash means an undefined ratio.",
    ...score.cases
      .filter((c) => c[3] !== c[4])
      .map(
        (c) =>
          "- " +
          c.slice(0, 3).join(" / ") +
          (c[3] ? " missed" : " false alarm"),
      ),
    "",
  ].join("\n");
}
export function checkExamples(root) {
  const inputs = {};
  for (const [rev, dir] of Object.entries({
    before: "demo-before",
    after: "demo-exceeded",
    controls: "controls",
  })) {
    const read = (f) => readFileSync(join(root, dir, f), "utf8");
    const summary = JSON.parse(read("summary.json"));
    assert.equal(summary.scanners.cppcheck.status, "success");
    inputs[rev] = {
      raw: read("cppcheck/report.sarif"),
      log: read("cppcheck/stdout.log"),
    };
  }
  const score = evaluate(inputs),
    comparison = compareBaseline(score.cases);
  const report = markdown(score, comparison);
  console.log(report);
  if (process.env.GITHUB_STEP_SUMMARY)
    appendFileSync(process.env.GITHUB_STEP_SUMMARY, report + "\n");
  assert.deepEqual(
    comparison.regressions,
    [],
    "Previously correct case regressed",
  );
  assert.deepEqual(score.unmatched, [], "Review unlabelled findings");
  assert.equal(
    score.total.fp + score.total.fn,
    0,
    "Unexpected result on labeled fixtures",
  );
  return score;
}
