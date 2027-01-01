import { parseDocument } from "./readers.ts";

export function describe(values: number[]) {
  const sorted = values.slice().sort((a, b) => a - b),
    n = sorted.length;
  if (!n) return null;
  if (n > 200 || !sorted.every(Number.isFinite)) throw Error("sample");
  const quantile = (p: number) => {
    const pos = (n - 1) * p,
      i = Math.floor(pos);
    return sorted[i] + (sorted[Math.ceil(pos)] - sorted[i]) * (pos - i);
  };
  const median = quantile(0.5);
  const iqr = n > 1 ? quantile(0.75) - quantile(0.25) : null;
  // Invert the two-sided sign test. Keep both binomial tails together <= 1/20.
  const total = 1n << BigInt(n);
  let term = 1n,
    tail = 0n,
    k = 0;
  while (40n * (tail + term) <= total) {
    tail += term;
    term = (term * BigInt(n - k)) / BigInt(k + 1);
    k++;
  }
  return {
    n,
    median,
    iqr,
    relative: median > 0 && iqr !== null ? (100 * iqr) / median : null,
    min: sorted[0],
    max: sorted[n - 1],
    ci: k ? [sorted[k - 1], sorted[n - k]] : null,
  };
}
export type Group = {
  mode: string;
  arch: string;
  inputs: number;
  stop: string;
  seconds: number;
  complete: boolean;
  rows: {
    index: number;
    name: string;
    metrics: Record<string, number | undefined>;
  }[];
};
export async function collect(files: File[]) {
  if (
    !files.length ||
    files.length > 200 ||
    files.reduce((s, f) => s + f.size, 0) > 20 * 1024 * 1024
  )
    throw Error("batch");
  const groups = new Map<string, Group>(),
    seen = new Map<string, number>();
  const issues: {
    index: number;
    name: string;
    reason: "duplicate" | "incomplete" | "invalid" | "missing" | "metadata";
    previous?: number;
  }[] = [];
  let duplicates = 0,
    incomplete = 0,
    invalid = 0;
  for (const [i, file] of files.entries()) {
    const source = { index: i + 1, name: file.webkitRelativePath || file.name };
    try {
      if (file.size > 10 * 1024 * 1024) throw Error("size");
      const raw = (await file.text()).trim();
      if (!raw.startsWith("{")) throw Error("json");
      const d = JSON.parse(raw),
        r = parseDocument(d);
      if (r.kind !== "experiment") throw Error("type");
      if (r.status !== "ok" || d.stop_reason === "interrupted") {
        issues.push({ ...source, reason: "incomplete" });
        incomplete++;
        continue;
      }
      const stats = d.fuzzer_stats ?? {};
      const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");
      const command = (v: unknown) =>
        Array.isArray(v) && v.every((x) => typeof x === "string") && v.length
          ? JSON.stringify(v)
          : str(v);
      const arch = str(d.architecture),
        stop = str(d.stop_reason),
        inputs = r.metrics.inputs!,
        seconds = Math.round(r.metrics.duration!);
      const fields = [
        arch,
        stop,
        str(d.work_dir),
        command(d.build_command),
        command(d.target_command),
        str(stats.afl_version),
      ];
      const complete =
        fields.every(Boolean) &&
        ["duration_limit", "coverage_idle"].includes(stop);
      const key = JSON.stringify([r.mode, inputs, seconds, ...fields]);
      const id =
        stats.start_time && stats.fuzzer_pid
          ? JSON.stringify([
              key,
              String(stats.start_time),
              String(stats.fuzzer_pid),
            ])
          : JSON.stringify(d);
      if (seen.has(id)) {
        issues.push({ ...source, reason: "duplicate", previous: seen.get(id) });
        duplicates++;
        continue;
      }
      seen.set(id, i + 1);
      if (!complete) issues.push({ ...source, reason: "metadata" });
      if (r.metrics.execs === undefined || r.metrics.edges === undefined)
        issues.push({ ...source, reason: "missing" });
      const bucket = complete ? key : String(i);
      let g = groups.get(bucket);
      if (!g) {
        g = { mode: r.mode, arch, inputs, stop, seconds, complete, rows: [] };
        groups.set(bucket, g);
      }
      g.rows.push({
        index: i + 1,
        name: file.webkitRelativePath || file.name,
        metrics: r.metrics,
      });
    } catch {
      issues.push({ ...source, reason: "invalid" });
      invalid++;
    }
  }
  return {
    groups: [...groups.values()].sort((a, b) => b.rows.length - a.rows.length),
    duplicates,
    incomplete,
    invalid,
    selected: files.length,
    issues,
  };
}
