import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { parse, compare } from "./src/readers.ts";
const driver = {
  name: "Fixture",
  rules: [
    {
      id: "A",
      defaultConfiguration: { level: "error" },
      messageStrings: { detail: { text: "{{item}} {0} → {1}" } },
    },
  ],
  globalMessageStrings: { fallback: { text: "global {0}" } },
};
const message = { id: "detail", arguments: ["<b>", "{0}"] };
const raw = (run) =>
  JSON.stringify({ version: "2.1.0", runs: [{ tool: { driver }, ...run }] });
const ok = raw({
  results: [
    { ruleId: "A", message },
    {
      ruleIndex: 0,
      level: "note",
      message: { text: "direct {0}", arguments: ["text"] },
    },
    { ruleId: "B", message: { id: "fallback", arguments: ["value"] } },
  ],
});
const report = parse(ok);
assert.deepEqual(
  report.rows.map((r) => [r.level, r.message]),
  [
    ["error", "{item} <b> → {0}"],
    ["note", "direct text"],
    ["warning", "global value"],
  ],
);
assert.throws(() =>
  parse(raw({ results: [{ ruleIndex: 0, ruleId: "B", message }] })),
);
assert.throws(() => parse(raw({ results: [{ ruleIndex: 12, message }] })));
const failed = raw({
  results: [],
  invocations: [{ executionSuccessful: false }],
});
for (const input of [
  failed,
  raw({}),
  JSON.stringify({ version: "2.1.0", runs: [] }),
]) {
  const item = parse(input);
  assert.equal(item.incomplete, true);
  assert.throws(() => compare(report, item));
  assert.throws(() => compare(item, report));
}
assert.equal(
  compare(report, parse(raw({ results: [] }))).rows.filter(
    (x) => x.status === "resolved",
  ).length,
  3,
);
const dir = mkdtempSync(join(tmpdir(), "sarif-check-"));
try {
  const path = join(dir, "sensitive-name.sarif"),
    bad = join(dir, "invalid.sarif");
  writeFileSync(path, ok);
  writeFileSync(bad, failed);
  const run = (...options) =>
    spawnSync(process.execPath, ["sarif-summary.mjs", ...options], {
      encoding: "utf8",
    });
  const normal = run(path);
  assert.equal(normal.status, 0);
  assert.deepEqual(JSON.parse(normal.stdout), {
    reports: 1,
    results: 3,
    error: 1,
    warning: 1,
    note: 1,
    none: 0,
  });
  assert.equal(run("--fail-on-error", path).status, 1);
  const rejected = run("--fail-on-error", path, bad);
  assert.equal(rejected.status, 2);
  assert.equal(rejected.stdout, "");
  assert.ok(!rejected.stderr.includes(dir));
} finally {
  rmSync(dir, { recursive: true, force: true });
}
