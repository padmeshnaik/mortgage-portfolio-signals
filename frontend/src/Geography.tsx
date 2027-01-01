import { useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, ChevronDown, Expand, Map as MapIcon, Table2 } from 'lucide-react'
import states from './assets/us-states.json'
import type { History, Method, Run } from './api'
import { count, labels, money, month } from './format'
import { portfoliosPath } from './portfolioModel'
import {
  aggregateStates,
  displayValue,
  dollars,
  historical,
  mapScale,
  metricKeys,
  metrics,
  territoryNames,
  type MapMetric,
  type Region,
} from './mapMetrics'
import './geography.css'

const names: Record<string, string> = {
  ...Object.fromEntries(states.map((g) => [g.code, g.name])),
  ...territoryNames,
}
const small = ['VT', 'NH', 'MA', 'RI', 'CT', 'NJ', 'DE', 'MD', 'DC']
const corrections: Record<string, [number, number]> = {
  HI: [268, 593],
  FL: [795, 516],
  LA: [565, 468],
  MI: [693, 193],
  KY: [702, 322],
  CA: [77, 284],
  NY: [839, 162],
  ID: [199, 163],
}

type Props = {
  run: Run
  history?: History
  active: Method
  metric: MapMetric
  changeMetric: (metric: MapMetric) => void
  code: string
  choose: (code: string) => void
  large: boolean
}

function Regions({
  regions,
  reviewed,
  metric,
  code,
  choose,
  fill,
}: Pick<Props, 'metric' | 'code' | 'choose'> & {
  regions: Map<string, Region>
  reviewed: Set<string>
  fill: (n: number | null | undefined) => string
}) {
  const id = useId()
  const [tip, show] = useState<string>()
  const buttons = useRef(new Map<string, SVGGElement>())
  const here = states.find((g) => g.code === tip)
  const painted = states.find((g) => g.code === code)
  const value = (key: string) => regions.get(key)?.values[metric]
  const tooltip = (key: string) =>
    names[key] +
    ' · ' +
    displayValue(metric, value(key)) +
    (reviewed.has(key) ? ' · Selected for review' : regions.has(key) ? ' · Outside Top K' : '')
  const reviewStatus = (key: string) =>
    reviewed.has(key) ? 'selected' : regions.has(key) ? 'unselected' : 'excluded'
  const shapes = states.map(({ code: key, path, x, y }) => {
    const color = fill(value(key))
    const callout = small.indexOf(key)
    const [tx, ty] = callout >= 0 ? [990, 65 + callout * 62] : (corrections[key] ?? [x, y])
    const dark = ['#157e80', '#11445e', '#246699', '#cc562c', '#8a281e'].includes(color)
    return {
      key,
      path,
      x,
      y,
      tx,
      ty,
      callout,
      status: reviewStatus(key),
      paint: color === 'pattern' ? 'url(#' + id + '-unknown)' : color,
      ink: dark ? 'white' : regions.has(key) ? '#132e44' : '#63768b',
    }
  })
  const selectedStates = shapes.filter((state) => state.status === 'selected')
  const focusCode = painted?.code ?? states[0].code
  return (
    <>
      <div className="geo-canvas">
        <svg
          viewBox="-64 0 1095 628"
          role="group"
          aria-label="US state map"
          aria-describedby={id + '-guide'}
        >
          <defs>
            <pattern
              id={id + '-unknown'}
              width="9"
              height="9"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <rect width="9" height="9" fill="#f7f3fc" />
              <path d="M0 0V9" stroke="#80649f" strokeWidth="5" />
            </pattern>
          </defs>
          {shapes.map(({ key, path, x, y, tx, ty, callout, paint, status }, index) => (
            <g
              key={key}
              className="geo-state"
              data-code={key}
              data-review={status}
              fill={paint}
              ref={(node) => {
                if (node) buttons.current.set(key, node)
                else buttons.current.delete(key)
              }}
              role="button"
              tabIndex={key === focusCode ? 0 : -1}
              aria-pressed={key === code}
              aria-label={tooltip(key)}
              onMouseEnter={() => show(key)}
              onMouseLeave={() => show(undefined)}
              onFocus={() => show(key)}
              onBlur={() => show(undefined)}
              onClick={() => {
                choose(key)
                show(key)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  show(undefined)
                  return
                }
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  choose(key)
                  show(key)
                  return
                }
                const direction = ['ArrowRight', 'ArrowDown'].includes(e.key)
                  ? 1
                  : ['ArrowLeft', 'ArrowUp'].includes(e.key)
                    ? -1
                    : 0
                if (direction) {
                  e.preventDefault()
                  buttons.current
                    .get(states[(index + direction + states.length) % states.length].code)
                    ?.focus()
                }
              }}
            >
              {callout >= 0 && (
                <path
                  d={'M' + x + ' ' + y + ' L963 ' + ty}
                  fill="none"
                  stroke="#8398ab"
                  strokeWidth="1.15"
                  pointerEvents="none"
                />
              )}
              <g id={id + '-' + key}>
                <path
                  className="geo-shape"
                  d={path}
                  fillRule="evenodd"
                  vectorEffect="non-scaling-stroke"
                />
                {(key === 'HI' || callout >= 0) && (
                  <rect
                    x={tx - 30}
                    y={ty - 22}
                    width={60}
                    height={44}
                    rx={6}
                    vectorEffect="non-scaling-stroke"
                  />
                )}
              </g>
            </g>
          ))}
          {/* Draw above every fill so adjacent states cannot cover a review border. */}
          <g className="geo-outlines" fill="none" pointerEvents="none" aria-hidden="true">
            <g className="geo-unselected">
              {shapes
                .filter((s) => s.status === 'unselected')
                .map(({ key }) => (
                  <use key={key} href={'#' + id + '-' + key} />
                ))}
            </g>
            {here && (
              <use
                className="geo-hover"
                href={'#' + id + '-' + here.code}
                strokeWidth={reviewed.has(here.code) ? 8 : 2.5}
              />
            )}
            <g className="geo-halo">
              {selectedStates.map(({ key }) => (
                <use key={key} href={'#' + id + '-' + key} />
              ))}
            </g>
            {/* Restore the metric fill inside the halo, then paint the navy edge. */}
            <g className="geo-selected">
              {selectedStates.map(({ key, paint }) => (
                <use key={key} href={'#' + id + '-' + key} fill={paint} />
              ))}
            </g>
            {shapes.map(({ key, tx, ty, ink }) => (
              <text
                key={key}
                x={tx}
                y={ty + 1}
                textAnchor="middle"
                dominantBaseline="central"
                fill={ink}
                textDecoration={key === code ? 'underline' : undefined}
              >
                {key}
              </text>
            ))}
          </g>
        </svg>
        {here && (
          <div
            role="tooltip"
            className="geo-tip"
            style={{
              left: Math.min(76, Math.max(24, (here.x + 64) / 10.95)) + '%',
              top: Math.max(10, here.y / 6.28) + '%',
            }}
          >
            {tooltip(here.code)}
          </div>
        )}
      </div>
      <p className="sr-only" id={id + '-guide'}>
        Use arrow keys to move between state codes and Enter to select. The region table includes
        all jurisdictions.
      </p>
      <div className="geo-territories" aria-label="Territories without geometry">
        <span>Territories</span>
        {Object.keys(territoryNames).map((key) => (
          <button
            key={key}
            data-code={key}
            data-review={reviewStatus(key)}
            title={tooltip(key)}
            aria-label={tooltip(key)}
            aria-pressed={code === key}
            onClick={() => choose(key)}
          >
            <Chip color={fill(value(key))} />
            {key}
          </button>
        ))}
      </div>
    </>
  )
}

function Chip({ color }: { color: string }) {
  return (
    <span
      aria-hidden="true"
      className={'geo-chip' + (color === 'pattern' ? ' unknown' : '')}
      style={{ backgroundColor: color === 'pattern' ? undefined : color }}
    />
  )
}

function SidePanel({
  region,
  code,
  metric,
  run,
  active,
  history,
}: Pick<Props, 'code' | 'metric' | 'run' | 'active' | 'history'> & { region?: Region }) {
  const selected = run.selections.find((s) => s.method === active)?.selected ?? []
  return (
    <section className="geo-details" aria-label="Selected region" aria-live="polite">
      <div className="geo-eyebrow">{code} · State or territory</div>
      <h3>{names[code] ?? code}</h3>
      {region ? (
        <>
          <div className="geo-value">{displayValue(metric, region.values[metric])}</div>
          <p>
            {metrics[metric]} ·{' '}
            {historical(metric)
              ? month(run.outcome_start) + ' – ' + month(run.outcome_end)
              : month(run.snapshot)}
          </p>
          <dl>
            <div>
              <dt>Eligible loans</dt>
              <dd>{count(region.loans)}</dd>
            </div>
            <div>
              <dt>Starting balance</dt>
              <dd>{money(region.values.total_balance)}</dd>
            </div>
            <div>
              <dt>Count rate</dt>
              <dd>{displayValue('count_rate', region.values.count_rate)}</dd>
            </div>
            <div>
              <dt>Balance rate</dt>
              <dd>{displayValue('balance_rate', region.values.balance_rate)}</dd>
            </div>
            {history && (
              <div>
                <dt>Unknown balance</dt>
                <dd>{displayValue('unknown_pct', region.values.unknown_pct)}</dd>
              </div>
            )}
          </dl>
          <h4>Portfolios · {labels[active]} review</h4>
          <ul>
            {region.portfolios.map((p) => {
              const rank = selected.indexOf(p.portfolio_id)
              return (
                <li key={p.portfolio_id}>
                  <div>
                    <strong>{p.vintage} vintage</strong>
                    <span>{rank >= 0 ? 'Selected · #' + (rank + 1) : 'Outside top ' + run.k}</span>
                  </div>
                  <div className="geo-id">{p.portfolio_id}</div>
                  <Link
                    className="text-link"
                    aria-label={'Explore Portfolio ' + p.portfolio_id}
                    to={portfoliosPath(run.run_id, p.portfolio_id) + '?method=' + active}
                  >
                    Explore Portfolio <ArrowUpRight size={15} />
                  </Link>
                </li>
              )
            })}
          </ul>
        </>
      ) : (
        <>
          <div className="geo-value">Excluded</div>
          <p>No eligible portfolio for this jurisdiction in the frozen snapshot.</p>
        </>
      )}
    </section>
  )
}

export default function Geography(props: Props) {
  const { run, history, active, metric, changeMetric, code, choose, large } = props
  const [table, setTable] = useState(false)
  const regions = aggregateStates(run.portfolios, history)
  const { legend, fill } = mapScale(metric, regions)
  const getValue = (key: string) => regions.get(key)?.values[metric]
  const selected = run.selections.find((s) => s.method === active)?.selected ?? []
  const reviewed = new Set(
    run.portfolios.filter((p) => selected.includes(p.portfolio_id)).map((p) => p.state),
  )
  const jurisdictions = [...new Set([...Object.keys(names), ...regions.keys()])].sort(
    (a, b) => Number(regions.has(b)) - Number(regions.has(a)) || a.localeCompare(b),
  )
  const query = new URLSearchParams({ snapshot: run.snapshot, state: code, method: active, metric })
  return (
    <section
      id="geography"
      className={'panel geo' + (large ? ' geo-large' : '')}
      aria-labelledby="geography-heading"
    >
      <div className="geo-toolbar">
        <div>
          <h2 id="geography-heading">US portfolio map</h2>
          <p>
            {regions.size} eligible jurisdictions · {count(run.portfolios.length)} portfolios
          </p>
        </div>
        <div className="geo-controls">
          <label className="picker">
            <select
              value={metric}
              aria-label="Map metric"
              onChange={(e) => changeMetric(e.target.value as MapMetric)}
            >
              {metricKeys.map((m) => (
                <option key={m} value={m} disabled={historical(m) && !history}>
                  {metrics[m]}
                </option>
              ))}
            </select>
            <ChevronDown size={15} />
          </label>
          <div className="switch">
            <button aria-label="Show US map" aria-pressed={!table} onClick={() => setTable(false)}>
              <MapIcon />
            </button>
            <button
              aria-label="Show region table"
              aria-pressed={table}
              onClick={() => setTable(true)}
            >
              <Table2 />
            </button>
          </div>
          <Link
            className="text-link"
            to={(large ? '/' : '/map') + '?' + query}
            state={{ mapReveal: !!history }}
          >
            {!large && <Expand size={15} />}
            {large ? 'Back to dashboard' : 'Open full map'}
          </Link>
        </div>
      </div>
      <div className="geo-layout">
        <div className="geo-main">
          {!table ? (
            <>
              <Regions
                key={metric}
                regions={regions}
                reviewed={reviewed}
                code={code}
                choose={choose}
                metric={metric}
                fill={fill}
              />
              <div className="geo-legend geo-review-key" aria-label="Review borders">
                <strong>
                  {labels[active]} · Top {run.k}
                </strong>
                <span>
                  <i className="geo-key-selected" aria-hidden="true" />
                  Selected for review
                </span>
                <span>
                  <i aria-hidden="true" />
                  Eligible, unselected
                </span>
              </div>
              <div className="geo-legend" aria-label="Map legend">
                <strong>
                  {metrics[metric]} · {dollars(metric) ? 'USD' : '%'}
                </strong>
                {legend.map((entry) => (
                  <span key={entry.label}>
                    <Chip color={entry.color} />
                    {entry.label}
                  </span>
                ))}
              </div>
            </>
          ) : (
            <div
              className="scroll-table geo-table"
              tabIndex={0}
              role="region"
              aria-label="All regions"
            >
              <table aria-label="US states and territories">
                <thead>
                  <tr>
                    <th>Region</th>
                    <th>{metrics[metric]}</th>
                    <th>Loans</th>
                    <th>Portfolios</th>
                    <th>Selected</th>
                  </tr>
                </thead>
                <tbody>
                  {jurisdictions.map((key) => {
                    const item = regions.get(key)
                    return (
                      <tr key={key} className={key === code ? 'geo-current' : ''}>
                        <th scope="row">
                          <button
                            className="text-link"
                            aria-pressed={key === code}
                            onClick={() => choose(key)}
                          >
                            {names[key] ?? key} ({key})
                          </button>
                        </th>
                        <td>{displayValue(metric, getValue(key))}</td>
                        <td>{item ? count(item.loans) : '—'}</td>
                        <td>{item?.portfolios.length ?? '—'}</td>
                        <td>
                          {item
                            ? item.portfolios.filter((p) => selected.includes(p.portfolio_id))
                                .length
                            : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <SidePanel {...props} region={regions.get(code)} />
      </div>
      <div className="geo-foot">
        <p>
          {!history
            ? 'Reveal historical outcomes to enable net loss and unknown balance.'
            : 'Unknown balances reflect missing loss amounts. Negative disclosed losses are net gains.'}{' '}
          State rates use combined counts and balances across vintages.
        </p>
        <a href="/us-atlas-LICENSE.txt" target="_blank" rel="noreferrer">
          US Census Bureau · US Atlas (ISC)
        </a>
      </div>
    </section>
  )
}
