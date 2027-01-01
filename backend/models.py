"""Allowlist report fields. Never interpret paths or commands from a saved run."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Count = Annotated[int, Field(ge=0, le=2**63 - 1)]
Duration = Annotated[float, Field(ge=0, le=1e10, allow_inf_nan=False)]
Kind = Literal["sast", "dast"]
Outcome = Literal["completed", "gate_failed", "error", "cancelled"]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class Scanner(Input):
    status: Literal["success", "failed", "cancelled", "timeout", "missing_program", "invalid_report"]
    findings: Count | None = None


class Suppression(Input):
    status: Literal["success", "skipped"]
    active: Count | None = None
    suppressed: Count | None = None


class Comparison(Input):
    new: Count | None = None
    resolved: Count | None = None
    unchanged: Count | None = None


class Thresholds(Input):
    passed: bool | None = None
    counts: dict[Literal["error", "warning", "note", "none"], Count] | None = None


class Policies(Input):
    thresholds: Thresholds | None = None
    comparison: Comparison | None = None
    suppression: Suppression | None = None


class Sentinel(Input):
    exit_code: Literal[0, 1, 2, 130]
    duration_seconds: Duration
    scanners: dict[Literal["cppcheck", "clangsa"], Scanner] = Field(min_length=1)
    policies: Policies = Field(default_factory=Policies)

    @model_validator(mode="before")
    @classmethod
    def check_format(cls, value):
        if not isinstance(value, dict) or type(value.get("exit_code")) is not int or "mode" in value:
            raise ValueError("Expected a finished Sentinel report")
        # Legacy summaries only have wall-clock timestamps. Prefer the CLI timer.
        if "duration_seconds" not in value:
            start, end = value.get("started_at"), value.get("finished_at")
            if not isinstance(start, str) or not isinstance(end, str):
                raise ValueError("Missing duration or timestamps")
            a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
            if a.tzinfo is None or b.tzinfo is None:
                raise ValueError("Timestamps must include UTC offsets")
            return {**value, "duration_seconds": (b - a).total_seconds()}
        return value

    @model_validator(mode="after")
    def check_counts(self):
        policy = self.policies.suppression
        if policy and policy.status == "success":
            if policy.active is None or policy.suppressed is None:
                raise ValueError("Missing suppression counts")
            scanner = self.scanners.get("cppcheck")
            if not scanner or scanner.findings != policy.active + policy.suppressed:
                raise ValueError("Inconsistent Cppcheck counts")
        gate = self.policies.thresholds
        if gate and gate.counts and policy and policy.status == "success":
            if sum(gate.counts.values()) != policy.active:
                raise ValueError("Severity counts must describe active findings")
        if gate and ((self.exit_code == 1 and gate.passed is True)
                     or (self.exit_code == 0 and gate.passed is False)):
            raise ValueError("Contradictory gate result")
        return self

    def outcome(self) -> Outcome:
        return {0: "completed", 1: "gate_failed", 2: "error", 130: "cancelled"}[self.exit_code]


class FuzzerStats(Input):
    execs_done: Count | None = None
    edges_found: Count | None = None

    @field_validator("execs_done", "edges_found", mode="before")
    @classmethod
    def from_counter(cls, value):
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        return value


class Workbench(Input):
    fuzzer_stats: FuzzerStats | None = None
    status: Literal["ok", "error", "cancelled"]
    mode: Literal["single", "corpus", "corpus-dictionary", "fuzz"]
    duration_seconds: Duration
    input_before: Count
    input_used: Count
    edges_at_stop: Count | None = None
    stop_reason: Literal["duration_limit", "coverage_idle", "interrupted"] | None = None

    @model_validator(mode="before")
    @classmethod
    def check_format(cls, value):
        if not isinstance(value, dict) or "scanners" in value or "exit_code" in value:
            raise ValueError("Expected a Workbench report")
        return value

    def outcome(self) -> Outcome:
        return "completed" if self.status == "ok" else self.status


class Run(BaseModel):
    id: int
    project: str
    kind: Kind
    outcome: Outcome
    imported_at: str
    summary: Sentinel | Workbench


class History(BaseModel):
    total: int
    items: list[Run]


class Project(BaseModel):
    name: str
    runs: int
    last_import: str
