# US geography and map calculations

## Asset and license

The bundled map derives from [US Atlas 3.0.1](https://github.com/topojson/us-atlas/tree/v3.0.1), copyright 2013–2019 Michael Bostock, distributed under the [ISC license](../frontend/public/us-atlas-LICENSE.txt). The project converts the [U.S. Census Bureau cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) to TopoJSON. The [US Atlas documentation](https://github.com/topojson/us-atlas#states-albers-10mjson) describes the 2017 edition and Albers USA projection with insets for Alaska and Hawaii. These generalized boundaries provide geographic context for the synthetic demo. They do not reconstruct the boundaries at each snapshot.

- Source geometry is [states-albers-10m.json](https://cdn.jsdelivr.net/npm/us-atlas@3.0.1/states-albers-10m.json). The [original license](https://cdn.jsdelivr.net/npm/us-atlas@3.0.1/LICENSE) is copied into the production output. The attribution link under the map opens the local license.
- [prepare-map.mjs](../frontend/scripts/prepare-map.mjs) checks both source digests, decodes shared arcs, rounds coordinates to tenths of a projected unit, assigns two-letter postal codes from numeric state codes and computes label positions. Small regions have callouts. The derived [local paths](../frontend/src/assets/us-states.json) include all 50 states and the District of Columbia. The application makes no map service, geocoder or tile requests.
- The projected asset has no polygons for AS, GU, MP, PR, VI or UM. Their separate controls and rows use the same metrics and links as the map. A region with no eligible portfolio displays as excluded.
- The committed asset is ready to use. To reproduce it, save the two linked upstream files as `.cache/us-atlas-states-albers-10m.json` and `.cache/us-atlas-LICENSE` in the repository, then run `node frontend/scripts/prepare-map.mjs` from the repository root. The script accepts only the pinned file versions. A normal build requires no geography download.

## Scope and interpretation

Open **US map** or **Open full map** from the dashboard. Select a state code in the review table to locate it. A map selection highlights the corresponding rows. Use the arrow keys to move through map codes, Enter or Space to select and Escape to dismiss the tooltip. **Show region table** provides native buttons for all jurisdictions. **Explore Portfolio** opens the specific state-vintage detail. A snapshot change hides historical results again.

Each map is scoped to one published dashboard run and snapshot. State is the two-letter join key. The aggregate has no portfolio rank. The panel lists the original portfolio IDs by vintage, with the selected method's original top-K positions. The current demo supplies a single vintage. Synthetic tests cover multiple vintages in one jurisdiction. Runs are never pooled.

A navy border with a white outer line marks a jurisdiction with at least one portfolio in the active method's frozen Top K. Eligible jurisdictions outside the selection have a light-gray border. The inspected code is underlined. Hover or keyboard focus adds gold around the border. The legend follows the run's review budget, and the region table reports how many portfolios were selected in each jurisdiction. The number of outlined jurisdictions can be smaller than K when multiple selected vintages share a jurisdiction.

| Metric | State calculation |
| --- | --- |
| Count rate | 100 × sum of seriously delinquent loans / sum of eligible loans |
| Balance rate | 100 × sum of affected balances / sum of starting balances |
| Behind dollars | Sum of affected balances |
| Total balance | Sum of starting balances |
| Subsequent disclosed net loss | Sum of signed disclosed portfolio net losses |
| Unknown balance percentage | 100 × sum of unknown starting balances / sum of starting balances |

Money stays in integer cents until display. Portfolio rates are never averaged. Historical metrics are available only after the outcome reveal. The existing loss aggregates can include partially observed portfolios. If a required portfolio aggregate is missing, the corresponding state metric is unknown. A cream fill denotes known zero, diagonal stripes denote unknown, and gray denotes exclusion. Net gains use blue and positive net losses use orange bands. Legend breaks adjust to the selected metric and snapshot.
