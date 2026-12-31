export type Outcome = "completed" | "gate_failed" | "error" | "cancelled";
export const outcomes: Outcome[] = [
  "completed",
  "gate_failed",
  "error",
  "cancelled",
];
export type Run = {
  id: number;
  project: string;
  kind: "sast" | "dast";
  outcome: Outcome;
  imported_at: string;
  summary: {
    duration_seconds: number;
    fuzzer_stats?: { execs_done?: number; edges_found?: number };
    mode?: string;
    input_used?: number;
    edges_at_stop?: number;
    policies?: {
      suppression?: { active?: number; suppressed?: number };
      thresholds?: { passed?: boolean; counts?: Record<string, number> };
      comparison?: { new?: number; resolved?: number; unchanged?: number };
    };
  };
};

export function demo(): Run[] {
  return Array.from({ length: 56 }, (_, i): Run => {
    const project = ["core-api", "image-codec", "parser-kit"][i % 3];
    const date = new Date();
    const hours = [0, 2, 4, 7, 10, 14, 17, 21, 23, 26, 32, 49, 60, 65];
    date.setTime(
      date.getTime() - (hours[i % 14] + Math.floor(i / 14) * 84) * 3600000,
    );
    const dynamic = i % 4 === 1 || i % 7 === 4;
    const failed = i % 11 === 2;
    const errors = i % 5 === 0 ? 1 : 0;
    const warning = 1 + ((7 * i) % 5);
    return {
      id: 182 - i,
      project,
      imported_at: date.toISOString(),
      kind: dynamic ? "dast" : "sast",
      outcome: failed
        ? "error"
        : i % 19 === 8
          ? "cancelled"
          : !dynamic && errors
            ? "gate_failed"
            : "completed",
      summary: {
        duration_seconds: dynamic ? 5.12 : 0.21 + (i % 4) * 0.13,
        ...(dynamic
          ? {
              mode: "single",
              input_used: 1,
              edges_at_stop: 12 + (i % 14),
              fuzzer_stats: {
                execs_done: 12030 + i * 125,
                edges_found: 12 + (i % 14),
              },
            }
          : failed || i % 19 === 8
            ? {}
            : {
                policies: {
                  thresholds: {
                    passed: !errors,
                    counts: { error: errors, warning, note: 2 },
                  },
                  suppression: {
                    active: errors + warning + 2,
                    suppressed: i % 3,
                  },
                  comparison: {
                    new: i % 4,
                    resolved: (i + 2) % 6,
                    unchanged: 2,
                  },
                },
              }),
      },
    };
  });
}

export async function history(signal: AbortSignal) {
  const rows: Run[] = [];
  let total: number | undefined;
  do {
    const cursor = rows.length ? "&before_id=" + rows.at(-1)!.id : "";
    const res = await fetch("/api/v1/runs?limit=100" + cursor, {
      signal,
      cache: "no-store",
    });
    if (!res.ok) throw Error();
    const page = (await res.json()) as { items: Run[]; total: number };
    total ??= page.total;
    if (!page.items.length && total > rows.length) throw Error();
    rows.push(...page.items);
  } while (rows.length < total);
  return rows;
}

export function stats(rows: Run[]) {
  const gates = rows.filter(
    (r) =>
      r.kind === "sast" &&
      typeof r.summary.policies?.thresholds?.passed === "boolean",
  );
  const passes = gates.filter(
    (r) => r.summary.policies?.thresholds?.passed,
  ).length;
  const completed = rows.filter((r) => r.outcome === "completed").length;
  const errors = rows.filter((r) => r.outcome === "error").length;
  const days = new Map<string, number[]>();
  for (const r of rows) {
    const date = r.imported_at.slice(0, 10);
    const counts = days.get(date) ?? [0, 0];
    counts[r.kind === "sast" ? 0 : 1]++;
    days.set(date, counts);
  }
  const timed = rows.filter(
    (r) => r.outcome === "completed" || r.outcome === "gate_failed",
  );
  const timings = (["sast", "dast"] as const).map((tool) => {
    const group = timed.filter((r) => r.kind === tool);
    const seconds = group.reduce(
      (sum, r) => sum + r.summary.duration_seconds,
      0,
    );
    return {
      tool,
      count: group.length,
      mean: group.length ? seconds / group.length : null,
    };
  });
  const distribution = outcomes.map(
    (o) => rows.filter((r) => r.outcome === o).length,
  );
  return {
    timings,
    passes,
    gates: gates.length,
    rate: gates.length ? Math.round((passes * 100) / gates.length) : null,
    completed,
    errors,
    distribution,
    days: [...days].sort(([a], [b]) => a.localeCompare(b)),
  };
}
