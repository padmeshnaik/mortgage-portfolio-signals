import { useId, useState } from 'react'
import { CircleHelp } from 'lucide-react'
import type { RunComparison, Method } from './api'
import { labels, money, percent } from './format'

const ink: Record<Method, string> = {
  count_rate: '#265fa4',
  balance_rate: '#00796e',
  behind_balance: '#ac5912',
  total_balance: '#7a51aa',
}

export function Formula({ label, text }: { label: string; text: string }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  return (
    <span
      className="cmp-formula"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        aria-label={label + ' formula'}
        aria-describedby={id}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setOpen(false)
        }}
      >
        <CircleHelp size={16} />
      </button>
      <span role="tooltip" id={id} hidden={!open}>
        {text}
      </span>
    </span>
  )
}

function budgetLabel(data: RunComparison) {
  return 'K = ' + data.context.k + ' of ' + data.context.population
}

export function LossBars({ data }: { data: RunComparison }) {
  const rows = data.methods.map(({ method, curve }) => ({
    method,
    loss: curve[data.context.k - 1].selected_net_loss_cents,
  }))
  const amounts = rows.map((r) => r.loss)
  const low = Math.min(0, ...amounts)
  const high = Math.max(0, ...amounts)
  const x = (n: number) => (100 * (n - low)) / (high - low || 1)
  return (
    <section className="panel cmp-block">
      <h2>
        Selected net loss · {budgetLabel(data)}{' '}
        <Formula
          label="Selected net loss"
          text="Sum signed disclosed losses for the first K portfolios in each frozen ranking. Gains reduce the sum."
        />
      </h2>
      <p className="subtle">Signed dollars over the outcome window</p>
      <div className="cmp-bars" aria-hidden="true">
        {rows.map(({ method, loss }) => (
          <div
            key={method}
            title={
              labels[method] + ' · sum of top ' + data.context.k + ' signed losses = ' + money(loss)
            }
          >
            <div className="cmp-line">
              <span>{labels[method]}</span>
              <b>{money(loss)}</b>
            </div>
            <div className="cmp-track">
              <span
                style={{
                  left: x(Math.min(0, loss)) + '%',
                  width: Math.abs(x(loss) - x(0)) + '%',
                  background: ink[method],
                }}
              />
              <i style={{ left: x(0) + '%' }} />
            </div>
          </div>
        ))}
      </div>
      <p className="subtle">
        A negative total is a net gain. Each bar uses the same eligible portfolios and review
        capacity.
      </p>
    </section>
  )
}

export function BudgetCurve({ data }: { data: RunComparison }) {
  const { k, population: n } = data.context
  const [inspect, select] = useState(k)
  const capture = data.capture_unavailable_reason === null
  const series = data.methods.map(({ method, curve }) => ({
    method,
    values: curve.map((p) => (capture ? p.capture_pct : p.selected_net_loss_cents)),
  }))
  const values = series.flatMap((s) => s.values).filter((v) => v !== null)
  const bottom = Math.min(...values, 0)
  const top = Math.max(...values, 0)
  const range = top - bottom || 1
  const x = (budget: number) => (n === 1 ? 50 : (100 * (budget - 1)) / (n - 1))
  const y = (v: number) => (100 * (top - v)) / range
  const axis = (v: number) => (capture ? Number(v.toFixed(2)) + '%' : money(Math.round(v), true))
  const ticks = top === bottom ? [0] : [top, top - range / 2, bottom]
  return (
    <section className="panel cmp-block">
      <h2>
        Review budget curve · {budgetLabel(data)}{' '}
        <Formula
          label="Review budget"
          text="At each K, add signed losses from ranks 1 through K. Divide by the full universe loss and multiply by 100 only when the denominator is positive."
        />
      </h2>
      <p className="subtle">
        {capture ? 'Signed capture (%)' : 'Cumulative signed loss ($)'} · Dashed line marks the
        run’s K
      </p>
      <div className="cmp-chart" aria-hidden="true">
        <div
          className="cmp-plot"
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            select(
              1 + Math.round(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * (n - 1)),
            )
          }}
        >
          {ticks.map((v) => (
            <div key={v} className="cmp-tick" style={{ top: y(v) + '%' }}>
              <span>{axis(v)}</span>
            </div>
          ))}
          <div className="cmp-zero" style={{ top: y(0) + '%' }} />
          <div className="cmp-current" style={{ left: x(k) + '%' }}>
            <b>K={k}</b>
          </div>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            {series.map(({ method, values }, i) => (
              <path
                key={method}
                stroke={ink[method]}
                fill="none"
                strokeWidth="2.4"
                vectorEffect="non-scaling-stroke"
                strokeDasharray={['', '8 3', '3 3', '10 3 2 3'][i]}
                d={values
                  .map((v, j) =>
                    v === null
                      ? ''
                      : (j === 0 || values[j - 1] === null ? 'M' : 'L') + x(j + 1) + ' ' + y(v),
                  )
                  .join(' ')}
              />
            ))}
          </svg>
          {series.map(({ method, values }) => {
            const v = values[inspect - 1]
            return (
              v !== null && (
                <i
                  key={method}
                  style={{ left: x(inspect) + '%', top: y(v) + '%', background: ink[method] }}
                />
              )
            )
          })}
          {Array.from({ length: n }, (_, i) => i + 1)
            .filter(
              (b) => b === 1 || b === n || ((b - 1) % Math.ceil(n / 5) === 0 && n - b >= n / 8),
            )
            .map((b) => (
              <small key={b} style={{ left: x(b) + '%' }}>
                {b}
              </small>
            ))}
        </div>
      </div>
      <label className="cmp-slider">
        Inspect K = {inspect}
        <input
          type="range"
          min="1"
          max={n}
          value={inspect}
          onChange={(e) => select(+e.target.value)}
          disabled={n === 1}
        />
      </label>
      <div className="cmp-legend" aria-live="polite">
        {data.methods.map(({ method, curve }) => {
          const p = curve[inspect - 1]
          return (
            <div key={method}>
              <span style={{ borderColor: ink[method] }}>{labels[method]}</span>
              <b>{capture ? percent(p.capture_pct) : money(p.selected_net_loss_cents)}</b>
            </div>
          )
        })}
      </div>
    </section>
  )
}
