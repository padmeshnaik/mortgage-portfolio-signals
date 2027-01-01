# Research engine

The [Python engine](../backend/src/risklens/engine) evaluates one vintage and one snapshot per pipeline call. It is independent of HTTP and storage. The [application API](api.md) exposes synthetic results and separately authorized experiments. The [pilot specification](pilot-spec.md) explains the decision, research sources and synthetic assumptions.

## Source and test map

All test files are under `backend/tests/`.

| Stage | Engine modules | Independent checks |
| --- | --- | --- |
| 01 · File check and exploration | `loader.py`, `metadata.py` | `test_preprocessing.py` checks field positions, whitespace, leading zeros, widths, signed dollars and the two-pass adapter. `test_ranking.py` checks input order independence. No download or record preview is needed. |
| 02 · Snapshot | `parameters.py`, `preprocessing.py` | `test_preprocessing.py` checks calendar arithmetic, uniqueness, overlapping failures, minimum counts, compatibility, territories and a second strict dictionary. |
| 03 · Ranking | `ranking.py`, `pipeline.py` | `test_ranking.py` verifies N, D, B, U, exact rates, ties, K limits, immutability and independence from future outcomes. |
| 04 · Future losses | `outcomes.py` | `test_outcomes.py` checks the five classes, reasons, missing versus zero, gains, date boundaries, reporting mismatches, defect flags and duplicate events. |
| 05 · Evaluation | `evaluation.py`, `synthetic.py` and `../cli.py` | `test_ranking.py` checks the unique denominator. `test_outcomes.py` checks joins, signed capture and coverage. `test_synthetic.py` compares annual runs and checks CLI output. The CLI prints summaries without plotting. |

## Inputs, units and eligibility

`Parameters()` sets vintage 2007, snapshot 200912, a 12-month horizon, serious threshold 3, minimum active count 1 and K=10. The inclusive horizon starts one calendar month after the snapshot and ends at snapshot plus horizon. The default spans 201001 through 201012.

Use one origination stream per vintage. IDs are trimmed strings and must be unique within that stream and within the chosen snapshot. A loan may recur in other months. Mixing vintage files would make the origination key ambiguous. Supply a fresh performance iterator for the second pass.

```python
from risklens.engine.loader import observations, originations, snapshot_rows
from risklens.engine.parameters import Parameters
from risklens.engine.pipeline import run

params = Parameters()
result = run(
    params,
    originations(origination_lines),
    snapshot_rows(performance_lines(), params.snapshot),
    lambda ids: observations(performance_lines(), ids),
)
```

Here `origination_lines` is an iterable of synthetic text lines and `performance_lines` is a factory returning a fresh iterable. Both passes use the [Mortgage Portfolio Signals pipe format](offline-pilot.md#raw-declaration-and-synthetic-example). The reader rejects missing or extra fields. Snapshot projection never parses the subsequent loss.

**Dollar-to-cents adapter.** Current principal and signed loss are signed dollar strings. `dollars_to_cents` parses whole dollars and up to two decimal digits. For example, `"-12.05"` becomes `-1205`. Blank means `None`. Invalid amounts and fractional cents raise an error. The history adapter checks supplied amounts on all starting-loan observations, including rows without an exit, to support the defect audit. Only qualifying events contribute their reported amounts. Typed inputs and API fields ending in `_cents` already use integer cents. Pass them through unchanged and preserve missing amounts as JSON `null`. The CLI rounds only displayed percentages.

**Compatibility** is the default. Require a matching origination, state matching `[A-Z]{2}`, positive UPB, status matching `[0-9]+` and blank exit code and exit month. Status values `RA` and `XX` fail the numeric test and receive a special-status flag. Numeric status is interpreted as an integer, so leading zeros are allowed. A syntactically valid unknown jurisdiction or out-of-dictionary bucket is flagged but stays eligible. This can count a numeric sentinel as seriously behind.

**Strict** applies both dictionary membership tests as additional exclusions. For example, use `Parameters(mode="strict", release=DEMO_RELEASE)`. The bundled `risklens-synthetic-v1` dictionary defines the 50 states, DC, AS, GU, MP, PR and VI, and buckets 0 through 12 for invented records. These limits are a [simulation policy](pilot-spec.md#research-attribution). To test a different dictionary, supply a reviewed `Release(name, jurisdictions, buckets)` with immutable sets. Both sets and the release name are part of the run identity.

After loan checks, drop portfolios below `min_active`. Inspect `result.frozen.snapshot` for `excluded` (distinct rows), `exclusion_counts` (each failed rule), `overlapping` (exact multi-rule combinations), `flagged` and per-row `audit`. Rows with flags alone remain eligible in compatibility mode. Duplicate IDs and absent snapshots fail early.

## Freeze, then evaluate

1. Group by jurisdiction and vintage, for example `PR_2007`. N counts active loans, D counts loans at or above the serious threshold, B sums starting cents and U sums starting cents on seriously behind loans. Rank by D/N, U/B, U or B in descending order. Rates use exact fractions. Resolve equality by ascending portfolio ID. The ordered tuple gives one-based ranks by position.
2. Select exactly K within each snapshot. Reject K outside 1 through population. `cutoff_tie` compares scores K and K+1 before alphabetical ordering resolves the tie. At K equal to population, `trivial` is true and `cutoff_tie` is null because there is no next score.
3. The input SHA-256 covers normalized snapshot fields and joined states, including excluded rows, sorted by loan ID. It excludes unrelated origination rows and future outcomes. The deterministic run ID also covers the engine version, parameters, seed and release dictionary. It identifies the ranking inputs, not a revision of future disclosures. The pipeline freezes the scores and selections before calling the history provider.
4. For starting IDs, first restrict reports to the evaluation policy below. Trim and zero-pad exit codes. Validate every visible coded exit's effective month and include both horizon endpoints. Flag reporting/effective discrepancies and any populated defect date with an amount, including zero. Reject repeated in-window terminations. A final-month observation establishes presence for one month only.
5. Codes 02, 03, 09 and 15 use the available signed amount including zero (`disclosed_loss`). A missing amount remains unknown (`qualifying_missing_loss`). A qualifying amount with unavailable timing in as-of mode has the same class and reason `disclosure_unavailable`. Code 01 (`normal_payoff`) and a clean final-month observation without a qualifying or other in-window exit (`observed_no_qualifying_exit`) give zero for this disposition measure. A coded event effective outside the window cannot itself prove a clean final observation. The fifth class, `other_exit_or_incomplete_followup`, includes `other_exit`, `incomplete_followup` and `inconsistent_exit_evidence`. All three are unknown. A date or amount without a code in the outcome window is inconsistent even with a separate clean observation. It blocks publication.
6. A portfolio sums known amounts with a minimum of one known observation. An entirely unknown portfolio stays null and blocks evaluation. Mixed portfolios retain unknown counts and exposure. Inspect those even when the known sum is zero.
7. Require exactly one outcome per run, snapshot and portfolio, the same portfolio set for every method, and matching starting counts and balances. Sum the distinct portfolio losses once before joining to methods. Signed capture is 100 times selected net loss divided by total net loss when the latter is positive. Otherwise it is null with an explanation. Do not clamp percentages. Selected unknown balance percentage is 100 times the sum of unknown starting balances divided by the sum of selected starting balances.

## Information available for evaluation

The pilot still freezes rankings in December 2009 and measures exits effective January through December 2010 inclusive. Evaluation timing is independent of the snapshot eligibility setting (`compatibility` or `strict`). Neither evaluation mode feeds outcome columns into ranking.

| Timing field | Meaning |
| --- | --- |
| `outcome_end` | Last month of the effective exit window and the month required for final observation |
| `performance_cutoff` | Last reporting month in the dataset release |
| `information_cutoff` | Latest information allowed for this evaluation, inclusive |
| `required_through` | Outcome end plus the release's disclosure delay |
| `disclosure_month` | Availability of the individual signed amount |

In `synthetic_as_of`, the performance window must fit the release and the information cutoff must reach the disclosure deadline. Reports after either cutoff are invisible, including later corrections. A late or undated disclosure on a visible qualifying event leaves its amount unknown. Invented fixtures assume disclosure at reporting unless an explicit month or unknown timing (`None`) is supplied. This assumption applies only to the synthetic dictionary. The raw adapter has no verified disclosure field.

`retrospective_compatibility` uses the supplied timeline, including later reports with in-window effective months. It retains the pilot's retrospective event rule and records a null information cutoff. It cannot establish historical availability. No historical release has been certified for use with this adapter.

## Reproduction checks

The two-portfolio fixture uses AL as A and CA as B. Each has 100 loans and $10 million starting balance. A has 10 serious loans and $500,000 affected. B has 5 and $1.5 million affected. At K=1 the $80,000 and $240,000 losses give one $320,000 denominator. Count rate captures 25%, balance rate and U capture 75%, and size ties with A first.

Run `python -m risklens.cli demo --seed 42` twice in the installed environment. The demo uses separate seeded streams for snapshots and events, 16 portfolios and December snapshots in 2009, 2010 and 2011. Surviving IDs recur across months. Exited loans leave the next cohort. Sparse follow-up and rare events are deliberate. These invented balances and histories test equations and do not model a real population. The automated reproduction test checks full scores, rankings, selections and outcomes, beyond the rounded CLI display.
