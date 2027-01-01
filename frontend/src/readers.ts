// Display-only readers. File contents never become URLs, HTML or server requests.
type Obj = Record<string, unknown>;
function obj(value: unknown): Obj {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw Error("object");
  return value as Obj;
}
function array(v: unknown): unknown[] {
  if (!Array.isArray(v)) throw Error("array");
  return v;
}
function text(v: unknown) {
  if (typeof v !== "string") throw Error("text");
  return v;
}
function number(v: unknown) {
  if (typeof v === "string" && /^\d+(\.\d+)?$/.test(v)) v = Number(v);
  if (
    typeof v !== "number" ||
    !Number.isFinite(v) ||
    v < 0 ||
    v > Number.MAX_SAFE_INTEGER
  )
    throw Error("number");
  return v;
}
function count(v: unknown) {
  const n = number(v);
  if (!Number.isSafeInteger(n)) throw Error("counter");
  return n;
}
export type Finding = {
  tool: string;
  rule: string;
  file: string;
  line: number;
  level: string;
  message: string;
  status: string;
};
export type Point = {
  seconds: number;
  execs: number;
  edges: number;
  rate: number;
};
type Findings = {
  kind: "findings";
  format: string;
  rows: Finding[];
  tools: string[];
};
type Plot = { kind: "plot"; points: Point[] };
type Experiment = {
  kind: "experiment";
  mode: string;
  status: string;
  metrics: Record<string, number | undefined>;
};
export type Report = Findings | Plot | Experiment;
function finding(raw: Obj, tool: string, status = ""): Finding {
  const level = text(raw.level ?? "warning");
  if (!["error", "warning", "note", "none"].includes(level))
    throw Error("level");
  return {
    tool,
    rule: text(raw.rule ?? "—"),
    file: text(raw.file ?? "—"),
    line: count(raw.line ?? 0),
    level,
    message: text(raw.message ?? ""),
    status,
  };
}
function sarif(doc: Obj): Findings {
  const tools = new Set<string>(),
    rows: Finding[] = [];
  for (const raw of array(doc.runs)) {
    const run = obj(raw),
      driver = obj(obj(run.tool).driver),
      tool = text(driver.name);
    tools.add(tool);
    const rules = array(driver.rules ?? []),
      artifacts = array(run.artifacts ?? []);
    for (const item of array(run.results ?? [])) {
      const result = obj(item);
      const rule = obj(
        typeof result.ruleIndex === "number"
          ? (rules[result.ruleIndex] ?? {})
          : {},
      );
      const message = obj(result.message);
      const location = obj(array(result.locations ?? [])[0] ?? {});
      const physical = obj(location.physicalLocation ?? {}),
        artifact = obj(physical.artifactLocation ?? {});
      const indexed = obj(
        typeof artifact.index === "number"
          ? (artifacts[artifact.index] ?? {})
          : {},
      );
      rows.push(
        finding(
          {
            rule: result.ruleId ?? rule.id,
            file: artifact.uri ?? obj(indexed.location ?? {}).uri,
            line: obj(physical.region ?? {}).startLine,
            level: result.level ?? obj(rule.defaultConfiguration ?? {}).level,
            message: message.text ?? message.markdown ?? message.id,
          },
          tool,
        ),
      );
    }
  }
  return { kind: "findings", format: "SARIF", rows, tools: [...tools].sort() };
}
function timeline(input: string): Plot {
  const [header, ...lines] = input.trim().split(/\r?\n/);
  const columns = header
    .replace(/^#\s*/, "")
    .split(",")
    .map((s) => s.trim());
  const indexes = [
    "relative_time",
    "total_execs",
    "edges_found",
    "execs_per_sec",
  ].map((name) => columns.indexOf(name));
  if (indexes.includes(-1) || !lines.length || lines.length > 100000)
    throw Error("plot");
  const points: Point[] = [];
  for (const line of lines) {
    const fields = line.split(",").map((s) => s.trim());
    const [seconds, execs, edges, rate] = indexes.map((i) => fields[i]);
    const p = {
      seconds: count(seconds),
      execs: count(execs),
      edges: count(edges),
      rate: number(rate),
    };
    const prev = points.at(-1);
    if (prev && (p.seconds < prev.seconds || p.execs < prev.execs))
      throw Error("sequence");
    // AFL++ may flush an additional final sample in the same whole second.
    if (prev?.seconds === p.seconds) points.pop();
    points.push(p);
  }
  return { kind: "plot", points };
}
export function parse(input: string): Report {
  input = input.trim();
  if (input.startsWith("#")) return timeline(input);
  return parseDocument(JSON.parse(input));
}

export function parseDocument(value: unknown): Findings | Experiment {
  const d = obj(value);
  if (d.version === "2.1.0") return sarif(d);
  for (const groups of [
    ["active", "suppressed"],
    ["new", "resolved", "unchanged"],
  ]) {
    if (groups.every((g) => Array.isArray(d[g]))) {
      return {
        kind: "findings",
        format: groups[0] === "active" ? "Suppression" : "Comparison",
        tools: ["Cppcheck"],
        rows: groups.flatMap((g) =>
          array(d[g]).map((row) => finding(obj(row), "Cppcheck", g)),
        ),
      };
    }
  }
  const status = text(d.status),
    mode = text(d.mode),
    stats = obj(d.fuzzer_stats ?? {});
  if (
    !["ok", "cancelled", "error"].includes(status) ||
    !["fuzz", "corpus", "single", "corpus-dictionary"].includes(mode)
  )
    throw Error("summary");
  const optional = (x: unknown) => (x == null ? undefined : count(x));
  return {
    kind: "experiment",
    status,
    mode,
    metrics: {
      duration: number(d.duration_seconds),
      inputs: count(d.input_used),
      execs: optional(stats.execs_done),
      edges: optional(stats.edges_found),
      stop: optional(d.edges_at_stop),
    },
  };
}

export function compare(before: Findings, after: Findings): Findings {
  if (
    before.format !== "SARIF" ||
    after.format !== "SARIF" ||
    JSON.stringify(before.tools) !== JSON.stringify(after.tools)
  )
    throw Error("tool");
  // Match Sentinel's multiset semantics. Keep repeated occurrences separate.
  const key = (r: Finding) => JSON.stringify([r.tool, r.rule, r.file, r.line]);
  const remaining = new Map<string, number>();
  for (const r of before.rows)
    remaining.set(key(r), (remaining.get(key(r)) ?? 0) + 1);
  const rows = after.rows.map((r) => {
    const k = key(r),
      n = remaining.get(k) ?? 0;
    if (n) remaining.set(k, n - 1);
    return { ...r, status: n ? "unchanged" : "new" };
  });
  for (const r of before.rows) {
    const k = key(r),
      n = remaining.get(k) ?? 0;
    if (n) {
      remaining.set(k, n - 1);
      rows.push({ ...r, status: "resolved" });
    }
  }
  return { kind: "findings", format: "Comparison", tools: before.tools, rows };
}
