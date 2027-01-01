"""Fictional two-loan portfolios with independently calculated expectations."""

import csv
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

STATES = "AK AL AZ CA CO FL GA HI IL MA PR ZZ".split()
METHODS = ("count_rate", "balance_rate", "behind_balance", "total_balance")
RAW = "data/raw/2007/"
PROCESSED = "data/processed/"
TABLES = "results/tables/"


def pipe(*fields: str) -> str:
    return "|".join(f" {value} " for value in fields) + "\n"


def period(
    key: str,
    month: str,
    upb: str = "",
    status: str = "",
    *,
    code: str = "",
    effective: str = "",
    amount: str = "",
    defect: str = "",
) -> str:
    return pipe(key, month, upb, status, code, effective, amount, defect)


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_pilot(root: Path, variant: str = "") -> None:
    for name in (RAW, PROCESSED, TABLES):
        (root / name).mkdir(parents=True)
    schema = {
        "release": "fictional-only",
        "layout": "risklens-pipe-v1",
        "orig_fields": 2,
        "performance_fields": 8,
        "jurisdictions": STATES[:-1],
        "buckets": [0, 1, 2, 3, 4],
    }
    (root / "pilot_schema.json").write_text(json.dumps(schema), encoding="utf8")
    orig = []
    perf = []
    snapshot, loans, portfolios, scores, rankings, comparisons = [], [], [], [], [], []
    # Nine affected portfolios followed by three tied zero scores.
    for i, state in enumerate(STATES):
        group = state + "_2007"
        affected = i < 9
        for j in (0, 1):
            key = f"00{2 * i + j:05d}"
            balance = "101.01" if not j else "98.99"
            serious = affected and not j
            bucket = 99 if i == j == 0 else 3 if serious else 0
            orig.append(pipe(key, state))
            perf.append(period(key, "200912", balance, str(bucket)))
            snapshot.append(
                dict(
                    loan_id=key,
                    property_state=state,
                    current_upb=balance,
                    bucket=float(bucket),
                    portfolio_id=group,
                    snapshot_month="200912",
                    seriously_behind=serious,
                    affected_balance=balance if serious else "0",
                )
            )
            status, loss = "observed_no_qualifying_exit", "0"
            code = month = amount = ""
            seen = True
            if not j and i < 3:
                code, month, amount = [
                    ("2", "201001", "100.01"),
                    ("03", "201012", "-20.01"),
                    ("09", "201005", "0"),
                ][i]
                status, loss, seen = "disclosed_loss", amount, False
            elif j and i == 0:
                status, loss, seen = "qualifying_missing_loss", None, False
                code, month = "15", "201006"
            elif j and i in (1, 2):
                status, loss, seen = "other_exit_or_incomplete_followup", None, False
                if i == 1:
                    code, month = "96", "201010"
            elif j and i == 3:
                status, seen = "normal_payoff", False
                code, month = "01", "201011"
            if seen:
                perf.append(period(key, "201012"))
            if code:
                event = period(
                    key,
                    "201102" if i == j == 0 else month,
                    code=code,
                    effective=month,
                    amount=amount,
                    defect="201101" if i == j == 0 else "",
                )
                # A late report precedes the starting observation in file order.
                perf.insert(0, event)
                if variant == "repeated" and i == j == 0:
                    perf.append(event)
            if not j and i == 5:
                perf.append(
                    period(key, "201012", code="02", effective="201101", amount="7.00")
                )
            loans.append(
                dict(
                    loan_id=key,
                    portfolio_id=group,
                    current_upb=balance,
                    outcome_status=status,
                    known_loss=loss,
                    unknown=loss is None,
                    unknown_start_balance=balance if loss is None else "0",
                    exit_code=code.zfill(2) if code else None,
                    exit_month=month or None,
                    actual_loss=amount or None,
                    # A December event row also establishes December presence.
                    seen_at_end=seen or month == "201012",
                )
            )
        scores.append(
            dict(
                snapshot_month="200912",
                portfolio_id=group,
                loan_count=2,
                behind_count=int(affected),
                total_balance="200",
                behind_balance="101.01" if affected else "0",
                count_rate=0.5 if affected else 0,
                balance_rate=0.50505 if affected else 0,
            )
        )
        portfolios.append(
            dict(
                portfolio_id=group,
                starting_loans=2,
                starting_balance="200",
                unknown_loans=int(i < 3),
                unknown_start_balance="98.99" if i < 3 else "0",
                unknown_balance_share=0.49495 if i < 3 else 0,
                disclosed_net_loss=["100.01", "-20.01"][i] if i < 2 else "0",
            )
        )
        for method in METHODS:
            rankings.append(
                dict(
                    snapshot_month="200912",
                    portfolio_id=group,
                    method=method,
                    rank=i + 1,
                    selected=i < 10,
                    score=scores[-1][method],
                )
            )
    for method in METHODS:
        comparisons.append(
            dict(
                method=method,
                portfolios_reviewed=10,
                selected_net_loss="80",
                total_net_loss="80",
                selected_balance="2000",
                selected_unknown_balance="296.97",
                selected_unknown_balance_pct=14.8485,
                selected_unknown_loans=3,
                capture_pct=100,
            )
        )
    for idx, status in enumerate(("RA", "XX", "1")):
        key = f"REJECT-{idx}"
        if idx != 2:
            orig.append(pipe(key, "AL"))
        perf.append(period(key, "200912", "0" if not idx else "5", status))
    if variant == "duplicate_orig":
        orig.append(orig[0])
    if variant == "width":
        perf.append(period("EXTRA", "201004").rstrip() + "|extra\n")
    if variant == "raw_cent":
        perf = [line.replace("100.01", "100.02") for line in perf]
    if variant == "bad_date":
        perf.append(
            period(loans[0]["loan_id"], "201202", code="02", effective="201213")
        )
    if variant == "bad_secret":
        perf.append(period("FICTITIOUS-SENSITIVE", "NEVER-PRINT-ME"))
    if variant == "duplicate_snapshot":
        snapshot.append(snapshot[0])
    if variant == "duplicate_loan":
        loans.append(loans[0])
    if variant == "surplus_loan":
        loans.append(loans[0] | {"loan_id": "FICTIONAL-EXTRA"})
    if variant == "surplus":
        portfolios.append(portfolios[0] | {"portfolio_id": "EXTRA"})
    if variant == "cent":
        portfolios[1]["disclosed_net_loss"] = "-20.00"
    if variant == "unknown_zero":
        loans[1]["known_loss"] = "0"
    if variant == "orphan_exit":
        perf.append(
            period(loans[-1]["loan_id"], "201011", effective="201011", amount="2")
        )
    if variant == "contradictory_end":
        loans[-1]["seen_at_end"] = False
        for item in loans:
            for column in ("exit_code", "exit_month", "actual_loss"):
                del item[column]
    if variant == "rank":
        rankings[0]["rank"] = 2
        rankings[0]["selected"] = False
    if variant == "denominator":
        comparisons[0]["total_net_loss"] = "320"
        comparisons[0]["capture_pct"] = 25
    if variant == "subcent":
        snapshot[0]["current_upb"] = "101.011"
    if variant == "cutoff":
        rankings[40]["score"] = "0.1"
    if variant == "wrong_widths":
        schema["orig_fields"] = 3
        (root / "pilot_schema.json").write_text(json.dumps(schema), encoding="utf8")
    if variant == "schema":
        schema["layout"] = "other"
        (root / "pilot_schema.json").write_text(json.dumps(schema), encoding="utf8")
    if variant == "mapped":
        for item in loans:
            item["starting_balance"] = item.pop("current_upb")
        schema["columns"] = {"loans": {"current_upb": "starting_balance"}}
        (root / "pilot_schema.json").write_text(json.dumps(schema), encoding="utf8")
    if variant == "net_gain":
        perf = [line.replace("100.01", "10.01") for line in perf]
        loans[0].update(known_loss="10.01", actual_loss="10.01")
        portfolios[0]["disclosed_net_loss"] = "10.01"
        for item in comparisons:
            item.update(total_net_loss="-10", selected_net_loss="-10", capture_pct="")
    if variant == "unknown_portfolio":
        loans[0].update(
            known_loss=None,
            actual_loss=None,
            unknown=True,
            outcome_status="qualifying_missing_loss",
            unknown_start_balance="101.01",
        )
    if variant == "numeric_keys":
        for item in snapshot:
            item["loan_id"] = int(item["loan_id"])
    if variant == "duplicate_raw":
        perf.append(period(loans[0]["loan_id"], "200912", "1", "0"))
    raw = root / RAW
    (raw / "originations.psv").write_text("".join(orig), encoding="utf8")
    if variant not in ("neither", "perf"):
        (raw / "servicing.psv").write_text("".join(perf), encoding="utf8")
    if variant in ("both", "perf"):
        (raw / "performance.psv").write_text("".join(perf), encoding="utf8")
    for name, rows in (
        ("snapshot_200912", snapshot),
        ("loan_outcomes_2010", loans),
        ("portfolio_outcomes_2010", portfolios),
    ):
        pq.write_table(
            pa.Table.from_pylist(rows), root / PROCESSED / (name + ".parquet")
        )
    for name, rows in (
        ("portfolio_scores", scores),
        ("rankings", rankings),
        ("method_comparison", comparisons),
    ):
        write_csv(root / TABLES / ("pilot_" + name + ".csv"), rows)
