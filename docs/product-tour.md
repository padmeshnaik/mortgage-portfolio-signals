# Product tour

Follow one decision in Mortgage Portfolio Signals from the review list to its audit trail. These Playwright captures use a 1440 × 1000 desktop viewport, the public synthetic demo and seed 42. To follow along, start with the [local setup](../README.md#run-locally).

## 1. Freeze the review list

Choose **Dec 2009** and **Balance rate**. The [executive dashboard](images/dashboard.png) shows ten of sixteen eligible portfolios. Select **Reveal historical outcomes**. The same order stays on screen while the bars switch from selected exposure to signed loss capture.

![Mortgage Portfolio Signals dashboard after revealing outcomes with selected exposure, unknown balance share and four capture percentages](images/outcomes.png)

## 2. Follow a state to its inputs

On the [US map](images/risk-map.png), a dark outline marks states with a selected portfolio. Select California or use the equivalent region table. The [geographic aggregation rules](geography.md) explain multiple vintages and territories.

In **Browse all portfolios**, choose California and apply the filter. One row is visible. The original 16-portfolio universe and its loss denominator still apply.

![California filtered in the portfolio explorer, with the unfiltered run denominator retained](images/portfolios.png)

Open a portfolio such as Texas. **Score formulas** explains how active loan counts, delinquency and principal determine each frozen rank.

![Texas 2007 snapshot figures, method ranks and separately labeled subsequent outcomes](images/portfolio-detail.png)

Choose **Reported disposition amount** from the synthetic loan list and open **View loan history**. The example shows an exit with a signed amount. Five months before the snapshot are illustrations. A gap in follow-up indicates missing evidence.

![Fictional mortgage showing the snapshot contribution separately from the later disposition](images/mortgage-history.png)

## 3. Change the budget

In **Simulate**, move the slider. The public preview takes the first K entries of each stored order. Restore the saved K to enable prebuilt downloads. The [comparison screen](images/comparison.png) plots capture across all budgets.

![Preset simulator showing review budget and all four methods](images/simulator.png)

Open [disagreements](images/disagreements.png) from the comparison. Method A ranks by count rate and B by balance rate. Nine picks overlap. Reverse the methods to check that the signed difference changes direction.

## 4. Check stability and publication

The [annual backtest](images/backtests.png) shows missing coverage explicitly. Open a year to inspect the vintage range and its own denominator. See [how the holdout works](backtests.md) for private protocols.

Under **Run quality**, select **Run invalid example**. The deliberately inconsistent fixture fails a blocking check. The saved run is unchanged. Review source metadata, unavailable checks and the rank trace below it.

![Quality registry with the independent synthetic example blocked from publication](images/quality.png)

## 5. Compare saved runs and export evidence

**Experiments** lists the three public presets. Private researchers instead have an owner-scoped job history. Select December 2010 for A and December 2009 for B, then **Compare runs**.

![Preset experiment history with selectors for two saved runs](images/experiments.png)

Read the warnings before comparing percentages. Different cohorts and denominators make this a different question from switching two methods within one snapshot. Expand the configuration changes to see the inputs. Download **Aggregate CSV**, **Printable PDF** or **Run manifest**. Private report generation checks permissions for each referenced run. This public view retrieves prebuilt reports.

![Run comparison with denominator warnings, selection overlap and export controls](images/reports.png)

Map attribution and font and icon notices are in [third-party notices](../THIRD_PARTY_NOTICES.md).
