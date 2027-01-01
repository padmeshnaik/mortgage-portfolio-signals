import { TimingNotice } from './Availability'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowLeftRight } from 'lucide-react'
import type { Method, PortfolioRow } from './api'
import {
  average,
  disagreements,
  ranking,
  type FrozenUniverse,
  type Selection,
} from './disagreementModel'
import { count, labels, money, month, rate, score } from './format'
import { methods, portfoliosPath } from './portfolioModel'
import './disagreements.css'

function rule(value: string | null, fallback: Method): Method {
  return methods.find((m) => m === value) ?? fallback
}

function MethodChoice({
  side,
  method,
  change,
}: {
  side: string
  method: Method
  change: (m: Method) => void
}) {
  return (
    <label>
      Method {side}
      <select
        aria-label={'Method ' + side}
        value={method}
        onChange={(e) => change(e.target.value as Method)}
      >
        {methods.map((m) => (
          <option value={m} key={m}>
            {labels[m]}
          </option>
        ))}
      </select>
    </label>
  )
}

function SetList({ name, rows, runId }: { name: string; rows: PortfolioRow[]; runId: string }) {
  return (
    <section>
      <h3>
        {name} <span>{rows.length}</span>
      </h3>
      {rows.length ? (
        <ul>
          {rows.map((p) => (
            <li key={p.portfolio_id}>
              <Link to={portfoliosPath(runId, p.portfolio_id)}>{p.portfolio_id}</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="subtle">None</p>
      )}
    </section>
  )
}

function signed(value: number | null) {
  return value !== null && value > 0 ? '+' + money(value) : money(value)
}

function coverage(value: number | null) {
  return value == null ? 'Unknown' : rate(value)
}

function Cutoff({ side, pick, k }: { side: string; pick: Selection; k: number }) {
  const { method, last, next, cutoffTie } = pick
  return (
    <div>
      <h3>
        {side} · {labels[method]}
      </h3>
      {[last, next].map(
        (p, i) =>
          p && (
            <div className="dg-cut" key={p.portfolio_id}>
              <span>
                #{k + i} · {p.portfolio_id}
              </span>
              <b>{score(p, method)}</b>
            </div>
          ),
      )}
      <p className="subtle">
        {!next
          ? 'All portfolios selected. No next rank.'
          : cutoffTie === null
            ? 'Cutoff tie unavailable.'
            : cutoffTie
              ? 'Exact tie at the cutoff. Portfolio ID decided the order.'
              : 'Distinct scores at the cutoff.'}
      </p>
    </div>
  )
}

function Rank({ method, row, side }: { method: Method; row: PortfolioRow; side: string }) {
  const rank = ranking(row, method)
  return (
    <div className={rank.selected ? 'dg-in' : ''}>
      <dt>
        {side} · {labels[method]}
      </dt>
      <dd>
        #{rank.rank} · {score(row, method)}
        {rank.tied ? ' · Tied' : ''}
      </dd>
    </div>
  )
}

function Changed({
  p,
  side,
  a,
  b,
  runId,
}: {
  p: PortfolioRow
  side: string
  a: Method
  b: Method
  runId: string
}) {
  return (
    <article className="panel dg-card" aria-label={side + '-only ' + p.portfolio_id}>
      <h3>
        <span>{side}-only</span>
        <Link className="text-link" to={portfoliosPath(runId, p.portfolio_id)}>
          {p.portfolio_id} →
        </Link>
      </h3>
      <dl>
        <Rank method={a} row={p} side="A" />
        <Rank method={b} row={p} side="B" />
        <div>
          <dt>Behind loans · D</dt>
          <dd>{count(p.behind_loans)}</dd>
        </div>
        <div>
          <dt>Active loans · N</dt>
          <dd>{count(p.loans)}</dd>
        </div>
        <div>
          <dt>Affected balance · U</dt>
          <dd>{money(p.behind_balance_cents)}</dd>
        </div>
        <div>
          <dt>Total balance · B</dt>
          <dd>{money(p.balance_cents)}</dd>
        </div>
        <div>
          <dt>Count rate · D/N</dt>
          <dd>{rate(p.count_rate)}</dd>
        </div>
        <div>
          <dt>Balance rate · U/B</dt>
          <dd>{rate(p.balance_rate)}</dd>
        </div>
        <div>
          <dt>Average loan · B/N</dt>
          <dd>{money(average(p.balance_cents, p.loans))}</dd>
        </div>
        <div>
          <dt>Affected average · U/D</dt>
          <dd>
            {p.behind_loans
              ? money(average(p.behind_balance_cents, p.behind_loans))
              : 'N/A · D = 0'}
          </dd>
        </div>
      </dl>
      <dl className="dg-later">
        <div>
          <dt>Balance coverage</dt>
          <dd>{coverage(p.coverage)}</dd>
        </div>
        <div>
          <dt>Subsequent net loss</dt>
          <dd>{money(p.net_loss_cents)}</dd>
        </div>
      </dl>
    </article>
  )
}

export default function Disagreements({ data }: { data: FrozenUniverse }) {
  const [params, setParams] = useSearchParams()
  const methodA = rule(params.get('a'), 'count_rate')
  const methodB = rule(params.get('b'), 'balance_rate')
  const { context: ctx } = data
  const { a, b, shared, overlap, totalDelta, onlyDelta, reconciled } = disagreements(
    data,
    methodA,
    methodB,
  )
  const unchanged = a.only.length === 0
  return (
    <div className="dg">
      <div className="intro">
        <div>
          <h1>Where do the methods disagree?</h1>
          <TimingNotice policy={ctx.availability} />
          <p>
            Frozen top {ctx.k} of {ctx.population} · {ctx.dpd} DPD · Outcomes{' '}
            {month(ctx.outcome_start)} – {month(ctx.outcome_end)}
          </p>
        </div>
      </div>
      <div className="panel dg-overview">
        <div className="dg-controls">
          <MethodChoice side="A" method={methodA} change={(m) => setParams({ a: m, b: methodB })} />
          <button className="pf-secondary" onClick={() => setParams({ a: methodB, b: methodA })}>
            <ArrowLeftRight size={16} />
            Reverse methods
          </button>
          <MethodChoice side="B" method={methodB} change={(m) => setParams({ a: methodA, b: m })} />
        </div>
        <dl className="dg-stats" aria-live="polite">
          <div>
            <dt>Overlap · intersection / K</dt>
            <dd>
              {shared.length} / {ctx.k} · {rate(overlap)}
            </dd>
          </div>
          <div>
            <dt>Selected balance coverage</dt>
            <dd>
              A {coverage(a.coverage)} · B {coverage(b.coverage)}
            </dd>
          </div>
          <div>
            <dt>Signed selected loss · B minus A</dt>
            <dd>{signed(totalDelta)}</dd>
          </div>
        </dl>
        <div className="dg-sets">
          <SetList name="A-only" rows={a.only} runId={ctx.run_id} />
          <SetList name="Intersection" rows={shared} runId={ctx.run_id} />
          <SetList name="B-only" rows={b.only} runId={ctx.run_id} />
        </div>
      </div>
      <section className="panel cmp-block">
        <h2>Loss reconciliation · B minus A</h2>
        <div className="scroll-table" role="region" tabIndex={0} aria-label="Loss reconciliation">
          <table aria-label="Signed loss reconciliation">
            <thead>
              <tr>
                <th>Disclosed net loss</th>
                <th>B · {labels[methodB]}</th>
                <th>A · {labels[methodA]}</th>
                <th>B minus A</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">All selected</th>
                <td>{money(b.loss)}</td>
                <td>{money(a.loss)}</td>
                <td>{signed(totalDelta)}</td>
              </tr>
              <tr>
                <th scope="row">Changed only</th>
                <td>{money(b.onlyLoss)}</td>
                <td>{money(a.onlyLoss)}</td>
                <td>{signed(onlyDelta)}</td>
              </tr>
            </tbody>
          </table>
        </div>
        {reconciled === null ? (
          <p className="subtle">
            Reconciliation unavailable. A selected portfolio has no disclosed loss amount. Unknown
            amounts stay unknown.
          </p>
        ) : reconciled ? (
          <p className="score">
            Reconciled · B-only minus A-only equals B minus A at {signed(onlyDelta)}.
          </p>
        ) : (
          <p role="alert">The two loss differences do not reconcile.</p>
        )}
        <p className="subtle">
          Shared portfolios cancel in the difference. A positive value means B selected more signed
          net loss. Negative losses are net gains. Coverage is the share of starting balance with
          known outcomes.
        </p>
      </section>
      <section className="panel cmp-block">
        <h2>
          Selection boundary · rank {ctx.k}
          {ctx.k < ctx.population ? ' versus ' + (ctx.k + 1) : ''}
        </h2>
        <p className="subtle">
          Rank {ctx.k} is the last selected portfolio.
          {ctx.k < ctx.population
            ? ' Rank ' + (ctx.k + 1) + ' is the first outside the budget.'
            : ''}{' '}
          Scores are compared before rounding. Exact ties use ascending portfolio ID. “Tied” marks
          any equal score in the run.
        </p>
        <div className="dg-cutoffs">
          <Cutoff side="A" pick={a} k={ctx.k} />
          <Cutoff side="B" pick={b} k={ctx.k} />
        </div>
      </section>
      <section>
        <h2>Changed portfolios · {a.only.length + b.only.length}</h2>
        {unchanged ? (
          <p className="panel notice">
            Identical picks. Both methods select the same {ctx.k} portfolios.
          </p>
        ) : (
          <>
            <p className="subtle">
              Scores and balances use the {month(ctx.snapshot_month)} snapshot. The shaded row shows
              subsequent performance. Averages are rounded to the nearest cent.
            </p>
            <div className="dg-changes">
              {[a, b].map((pick, index) => (
                <div key={index}>
                  {pick.only.map((p) => (
                    <Changed
                      key={p.portfolio_id}
                      side={index ? 'B' : 'A'}
                      a={methodA}
                      b={methodB}
                      runId={ctx.run_id}
                      p={p}
                    />
                  ))}
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  )
}
