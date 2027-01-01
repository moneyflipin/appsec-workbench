import { readFileSync, statSync } from "node:fs";
import { parse } from "./src/readers.ts";

const args = process.argv.slice(2);
const fail = args[0] === "--fail-on-error";
if (fail) args.shift();
const summary = {
  reports: 0,
  results: 0,
  error: 0,
  warning: 0,
  note: 0,
  none: 0,
};
try {
  if (!args.length || args.some((path) => path.startsWith("--"))) throw Error();
  for (const path of args) {
    const stat = statSync(path);
    if (!stat.isFile() || stat.size > 10 * 1024 * 1024) throw Error();
    const report = parse(readFileSync(path, "utf8"));
    if (
      report.kind !== "findings" ||
      report.format !== "SARIF" ||
      report.incomplete
    )
      throw Error();
    for (const row of report.rows) summary[row.level]++;
    summary.results += report.rows.length;
    summary.reports++;
  }
  console.log(JSON.stringify(summary));
  if (fail && summary.error) process.exitCode = 1;
} catch {
  console.error(
    args.length
      ? "Invalid, incomplete, oversized or unreadable SARIF at input " +
          (summary.reports + 1)
      : "Usage: node frontend/sarif-summary.mjs [--fail-on-error] FILE...",
  );
  process.exitCode = 2;
}
