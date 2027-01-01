# Synthetic mortgage review pilot

## Decision and evaluation

A team can review ten state and origination-year portfolios. The default experiment takes the eligible loans from the 2007 vintage at December 2009 and observes January through December 2010. Each loan contributes once to its snapshot. The [engine](engine.md) freezes the four orders before reading follow-up. Changing the review budget takes a different prefix of the same order.

The snapshot supplies active loan count N, seriously delinquent count D, starting principal B and seriously delinquent principal U. Rank descending by D/N, U/B, U or B, then ascending by portfolio ID. Compare rates before rounding. Report a tie at the boundary without expanding the review list.

For each method, divide the signed disclosed loss on its selected portfolios by the signed loss across all eligible portfolios and multiply by 100. Count each portfolio once per run and snapshot. A nonpositive denominator makes capture undefined. Track unknown counts and starting principal separately. An entirely unknown portfolio blocks evaluation. A last-month observation alone cannot establish uninterrupted reporting.

## Research attribution

Freddie Mac's [Single-Family Loan-Level Dataset](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) documentation informed the terminology and the interpretation of delinquency and disposition loss. Mortgage Portfolio Signals is an independent project with no affiliation with or endorsement by Freddie Mac. All demonstration loans, screenshots and reported demo results are synthetic.

The [General User Guide](https://www.freddiemac.com/fmac-resources/research/pdf/user_guide.pdf) describes delinquency on page 10 and signed loss on page 13. The following comparison concerns public definitions only. It does not certify a file layout, vintage or historical release.

| Topic | Public guide | Mortgage Portfolio Signals demonstration |
| --- | --- | --- |
| Delinquency | The third delinquency bucket begins at 90 days. Numeric values are capped at 99. | The default threshold is 3. Strict mode uses a fictional range of 0 through 12. Compatibility mode separately flags out-of-range numbers. |
| Signed loss | A loss is positive and a gain is negative. Certain defect settlements make the amount inapplicable. | The engine preserves signs and known zeros in integer cents. A missing qualifying amount stays unknown. A defect date alongside an amount raises an audit flag. |
| Timing | Loss amounts are withheld for dispositions in the three months preceding the performance cutoff. | The synthetic release uses a one-month delay. The offline comparison is retrospective and makes no claim about historical availability. |

The selection rules and capture metric are Mortgage Portfolio Signals design choices. The [offline verifier](offline-pilot.md) reads a compact Mortgage Portfolio Signals interchange format. Its field names, ordering and fixtures are local to this project. No vendor files, manuals or release dictionaries are included.

Consult the [dataset terms](https://capitalmarkets.freddiemac.com/crt/docs/pdfs/fre_terms_conditions_sflld.pdf) and [website terms](https://www.freddiemac.com/terms) before any separate research use. This repository grants no rights to third-party data or documentation. Keep research inputs, mappings and reports outside the project.
