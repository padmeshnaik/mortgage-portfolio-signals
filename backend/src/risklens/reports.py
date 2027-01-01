"""Aggregate export contract. Only the stored frozen order enters the report."""

import csv
import io
from datetime import datetime
from itertools import combinations
from typing import Literal

from pydantic import BaseModel

from .compare import BudgetPoint, RunComparison
from .dashboard import Method
from .portfolios import PortfolioContext

VERSION = 2
CAVEATS = [
    "Retrospective synthetic inputs may be revised. No predictive or causal claims.",
    "Capture divides by each run's signed disclosed total only when positive.",
    "Unknown amounts are excluded from disclosed losses, never imputed as zero.",
    "Exclusions can overlap. A final observation cannot prove continuous reporting.",
    "The vendor release dictionary and disclosure timing remain unverified.",
]


class ReportMethod(BaseModel):
    method: Method
    selected: list[str]
    metrics: BudgetPoint


class SelectionOverlap(BaseModel):
    method_a: Method
    method_b: Method
    shared: int
    share_a_pct: float
    share_b_pct: float


class ReportRun(BaseModel):
    parameters: PortfolioContext
    horizon_months: int
    seed: int
    eligibility_mode: str
    dataset_version: str
    release: str
    cutoff_month: str
    dataset_checksum: str
    input_digest: str
    result_hash: str
    source_revision: str
    engine_version: str
    started_at: datetime
    finished_at: datetime
    eligible_loans: int
    starting_balance_cents: int
    unknown_balance_cents: int
    excluded: int | None
    exclusion_reasons: dict[str, int] | None
    capture_unavailable_reason: str | None
    methods: list[ReportMethod]
    selection_overlap: list[SelectionOverlap]


class Change(BaseModel):
    field: str
    a: str
    b: str


class HistoryComparison(BaseModel):
    changes: list[Change]
    warnings: list[str]
    overlap: list[SelectionOverlap]
    denominator_a_cents: int | None
    denominator_b_cents: int | None


class Manifest(BaseModel):
    schema_version: int = VERSION
    mode: Literal["synthetic"] = "synthetic"
    runs: list[ReportRun]
    comparison: HistoryComparison | None
    caveats: list[str] = CAVEATS


def intersection(a: ReportMethod, b: ReportMethod) -> SelectionOverlap:
    shared = len(set(a.selected).intersection(b.selected))
    return SelectionOverlap(
        method_a=a.method,
        method_b=b.method,
        shared=shared,
        share_a_pct=100 * shared / len(a.selected),
        share_b_pct=100 * shared / len(b.selected),
    )


def selection_summary(
    data: RunComparison, orders: dict[str, list[str]]
) -> tuple[list[ReportMethod], list[SelectionOverlap]]:
    k = data.context.k
    methods = [
        ReportMethod(
            method=m.method, selected=orders[m.method][:k], metrics=m.curve[k - 1]
        )
        for m in data.methods
    ]
    return methods, [intersection(a, b) for a, b in combinations(methods, 2)]


def _configuration(run: ReportRun) -> dict[str, str]:
    p = run.parameters
    policy = p.availability
    return {
        "Release": run.release,
        "Dataset": run.dataset_version,
        "Vintage": str(p.vintage),
        "Snapshot": p.snapshot_month,
        "Outcome window": f"{p.outcome_start} – {p.outcome_end}",
        "Horizon (months)": str(run.horizon_months),
        "Performance cutoff": run.cutoff_month,
        "Evaluation mode": policy.mode if policy else "unavailable",
        "Information cutoff": (policy.information_cutoff if policy else None)
        or "unverified",
        "Required through": (policy.required_through if policy else None)
        or "unverified",
        "DPD": str(p.dpd),
        "Minimum active loans": str(p.min_active),
        "Review budget (K)": str(p.k),
        "Eligibility": run.eligibility_mode,
        "Seed": str(run.seed),
        "Eligible loans": str(run.eligible_loans),
        "Portfolios": str(p.population),
        "Methods": ", ".join(sorted(m.method for m in run.methods)),
        "Engine": run.engine_version,
        "Code revision": run.source_revision,
        "Snapshot digest": run.input_digest,
        "Dataset checksum": run.dataset_checksum,
    }


def differences(a: ReportRun, b: ReportRun) -> HistoryComparison:
    left, right = _configuration(a), _configuration(b)
    changes = [
        Change(field=k, a=v, b=right[k]) for k, v in left.items() if v != right[k]
    ]
    fields = {c.field for c in changes}
    warnings = []
    if any(
        r.parameters.availability and r.parameters.availability.legacy_exception
        for r in (a, b)
    ):
        warnings.append(
            "Legacy exception: the disclosure delay extends beyond available data."
        )
    if (
        fields.intersection(
            {
                "Release",
                "Dataset",
                "Seed",
                "Vintage",
                "Minimum active loans",
                "Eligibility",
                "Eligible loans",
                "Portfolios",
                "Snapshot digest",
                "Snapshot",
            }
        )
        or a.starting_balance_cents != b.starting_balance_cents
    ):
        warnings.append(
            "Cohorts or eligibility inputs differ. Population totals may change."
        )
    if fields.intersection({"Methods", "DPD", "Engine", "Code revision"}):
        warnings.append(
            "Methods, scoring thresholds or implementation versions differ."
        )
    if fields.intersection(
        {
            "Snapshot",
            "Outcome window",
            "Performance cutoff",
            "Horizon (months)",
            "Information cutoff",
            "Evaluation mode",
            "Required through",
        }
    ):
        warnings.append("Dates differ. Each snapshot uses its own observation window.")
    if "Review budget (K)" in fields:
        warnings.append("Review budgets differ. Overlap is shown relative to each K.")
    if "Dataset checksum" in fields and "Snapshot digest" not in fields:
        warnings.append(
            "The saved dataset checksums differ. Outcome coverage may differ."
        )
    da, db = a.parameters.total_net_loss_cents, b.parameters.total_net_loss_cents
    if da != db:
        warnings.append(
            "Denominators differ. Compare signed amounts alongside capture."
        )
    if any(d is None or d <= 0 for d in (da, db)):
        warnings.append(
            "Capture is unavailable where the denominator is missing or nonpositive."
        )
    other = {m.method: m for m in b.methods}
    return HistoryComparison(
        changes=changes,
        warnings=warnings,
        denominator_a_cents=da,
        denominator_b_cents=db,
        overlap=[
            intersection(m, other[m.method]) for m in a.methods if m.method in other
        ],
    )


def csv_cell(value: object) -> object:
    # Keep actual signed numbers numeric. Untrusted text stays text in spreadsheets.
    if isinstance(value, str):
        trimmed = value.lstrip(" \t\r\n\v\f\ufeff\u00a0")
        if trimmed.startswith(("=", "-", "+", "@")) or value.startswith(
            ("\t", "\r", "\n")
        ):
            return "'" + value
    return value


def aggregate_csv(manifest: Manifest, curves: list[RunComparison]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "run",
            "release",
            "snapshot_month",
            "outcome_start",
            "outcome_end",
            "performance_cutoff",
            "information_cutoff",
            "required_through",
            "evaluation_mode",
            "disclosure_eligible",
            "legacy_exception",
            "vintage",
            "dpd",
            "min_active",
            "population",
            "current_k",
            "method",
            "k",
            "review_capacity_pct",
            "selected_net_loss_cents",
            "selected_balance_cents",
            "universe_net_loss_cents",
            "capture_pct",
            "capture_unavailable_reason",
            "unknown_balance_cents",
            "unknown_share_pct",
            "qualifying_events",
            "disclosed_events",
            "disclosure_pct",
            "universe_qualifying_events",
            "universe_disclosed_events",
            "universe_disclosure_pct",
            "is_saved_budget",
        ]
    )
    for i, (run, data) in enumerate(zip(manifest.runs, curves, strict=True)):
        ctx = data.context
        policy = ctx.availability
        if not policy:
            raise ValueError("Missing evaluation metadata")
        if ctx != run.parameters:
            raise ValueError("Mismatched aggregate inputs")
        for method in data.methods:
            for p in method.curve:
                fields = [
                    "AB"[i],
                    run.release,
                    ctx.snapshot_month,
                    ctx.outcome_start,
                    ctx.outcome_end,
                    policy.performance_cutoff,
                    policy.information_cutoff,
                    policy.required_through,
                    policy.mode,
                    int(policy.disclosure_eligible)
                    if policy.disclosure_eligible is not None
                    else None,
                    int(policy.legacy_exception),
                    ctx.vintage,
                    ctx.dpd,
                    ctx.min_active,
                    ctx.population,
                    ctx.k,
                    method.method,
                    p.k,
                    100 * p.k / ctx.population,
                    p.selected_net_loss_cents,
                    p.selected_balance_cents,
                    ctx.total_net_loss_cents,
                    p.capture_pct,
                    data.capture_unavailable_reason,
                    p.unknown_balance_cents,
                    p.unknown_share_pct,
                    p.qualifying_events,
                    p.disclosed_events,
                    p.disclosure_pct,
                    data.qualifying_events,
                    data.disclosed_events,
                    data.disclosure_pct,
                    int(ctx.k == p.k),
                ]
                writer.writerow(map(csv_cell, fields))
    return output.getvalue().encode("utf-8-sig")
