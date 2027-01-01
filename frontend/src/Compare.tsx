import { TimingNotice } from './Availability'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, FlaskConical } from 'lucide-react'
import { Navigation } from './Dashboard'
import { getComparison, type RunComparison } from './api'
import { labels, money, month, percent } from './format'
import { BudgetCurve, Formula, LossBars } from './ComparisonCharts'
import { Downloads } from './RunReports'
import Disagreements from './Disagreements'
import { getFrozenUniverse } from './disagreementModel'
import './compare.css'

function disclosure(
  row: Pick<RunComparison, 'qualifying_events' | 'disclosed_events' | 'disclosure_pct'>,
) {
  return row.qualifying_events === 0
    ? 'No qualifying events'
    : row.disclosed_events + ' of ' + row.qualifying_events + ' · ' + percent(row.disclosure_pct)
}

function Results({ data }: { data: RunComparison }) {
  const ctx = data.context
  const reason = data.capture_unavailable_reason
  return (
    <>
      <div className="intro">
        <div>
          <h1>Compare ranking methods</h1>
          <TimingNotice policy={ctx.availability} />
          <p>
            Run {ctx.run_id.slice(0, 8)} · {ctx.dpd} DPD · Outcomes {month(ctx.outcome_start)} –{' '}
            {month(ctx.outcome_end)}
          </p>
        </div>
        <div className="pf-actions">
          <Link className="text-link" to={'/runs/' + ctx.run_id + '/quality'}>
            Run quality →
          </Link>
          <Link className="pf-secondary" to={'/runs/' + ctx.run_id + '/disagreements'}>
            Inspect disagreements
          </Link>
          <Downloads runId={ctx.run_id} csvOnly />
        </div>
      </div>
      <dl className="panel cmp-stats">
        <div>
          <dt>
            Review capacity{' '}
            <Formula
              label="Review capacity"
              text="K divided by the eligible portfolio count, multiplied by 100."
            />
          </dt>
          <dd>
            {ctx.k} of {ctx.population} · {percent((100 * ctx.k) / ctx.population)}
          </dd>
        </div>
        <div>
          <dt>
            Universe net loss{' '}
            <Formula
              label="Universe net loss"
              text="Sum signed disclosed loss once per eligible portfolio, before applying any ranking. All four methods share this denominator."
            />
          </dt>
          <dd>{money(ctx.total_net_loss_cents)}</dd>
        </div>
        <div>
          <dt>
            Qualifying events disclosed{' '}
            <Formula
              label="Disclosure"
              text="Qualifying exits with a reported signed amount divided by all exits with codes 02, 03, 09 or 15. A reported zero counts. No qualifying events means the rate is undefined."
            />
          </dt>
          <dd>{disclosure(data)}</dd>
        </div>
      </dl>
      {reason && (
        <p role="status" className="panel notice">
          Capture unavailable. {reason}
        </p>
      )}
      <div className="cmp-panels">
        <LossBars data={data} />
        <BudgetCurve data={data} />
      </div>
      <section className="panel cmp-block">
        <div className="cmp-line">
          <h2>
            Frozen selection · K = {ctx.k} of {ctx.population}
          </h2>
          <Link className="text-link" to={'/runs/' + ctx.run_id + '/portfolios'}>
            Browse portfolios →
          </Link>
        </div>
        <p className="subtle cmp-explain">
          Signed capture{' '}
          <Formula
            label="Signed capture"
            text="100 × selected net loss ÷ universe net loss. Gains can push capture below 0% or above 100%."
          />{' '}
          uses the common universe denominator. Unknown share{' '}
          <Formula
            label="Unknown share"
            text="100 × sum of unknown starting principal ÷ sum of selected starting balances."
          />{' '}
          measures selected principal without a known outcome. Disclosure counts selected qualifying
          exits with reported amounts.
        </p>
        <div className="scroll-table" tabIndex={0} role="region" aria-label="Selection measures">
          <table aria-label={'Selected results at K = ' + ctx.k + ' of ' + ctx.population}>
            <thead>
              <tr>
                <th>Method</th>
                <th>Selected loss</th>
                <th>Selected balance</th>
                <th>Signed capture</th>
                <th>Unknown principal</th>
                <th>Unknown share</th>
                <th>Disclosure</th>
              </tr>
            </thead>
            <tbody>
              {data.methods.map(({ method, curve }) => {
                const p = curve[ctx.k - 1]
                return (
                  <tr key={method}>
                    <th scope="row">
                      <Link
                        className="text-link"
                        to={
                          '/runs/' + ctx.run_id + '/portfolios?selected_only=true&method=' + method
                        }
                      >
                        {labels[method]}
                      </Link>
                    </th>
                    <td>{money(p.selected_net_loss_cents)}</td>
                    <td>{money(p.selected_balance_cents)}</td>
                    <td className="score">{percent(p.capture_pct)}</td>
                    <td>{money(p.unknown_balance_cents)}</td>
                    <td>{percent(p.unknown_share_pct)}</td>
                    <td>{disclosure(p)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <details>
          <summary>Review budget table · K = 1 to {ctx.population}</summary>
          <p className="subtle">
            Each cell shows cumulative signed loss and capture. The highlighted row is the run’s
            review budget. Inspecting another K leaves the frozen selection unchanged.
          </p>
          <div className="scroll-table" tabIndex={0} role="region" aria-label="All review budgets">
            <table aria-label="Cumulative loss and signed capture by review budget">
              <thead>
                <tr>
                  <th>K</th>
                  {data.methods.map((m) => (
                    <th key={m.method}>{labels[m.method]}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Array.from({ length: ctx.population }, (_, i) => (
                  <tr key={i} className={i + 1 === ctx.k ? 'cmp-highlight' : ''}>
                    <th scope="row">
                      {i + 1}
                      {i + 1 === ctx.k ? ' · Current' : ''}
                    </th>
                    {data.methods.map(({ method, curve }) => (
                      <td key={method}>
                        {money(curve[i].selected_net_loss_cents)} · {percent(curve[i].capture_pct)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
    </>
  )
}

export default function Compare({ showDisagreements = false }: { showDisagreements?: boolean }) {
  const { runId = '' } = useParams()
  const result = useQuery({
    queryKey: [showDisagreements ? 'disagreements' : 'compare', runId],
    queryFn: async () => (showDisagreements ? getFrozenUniverse(runId) : getComparison(runId)),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })
  const data = result.data
  const ctx = data?.context
  useEffect(() => {
    document.getElementById('content')?.focus()
  }, [runId, showDisagreements])
  return (
    <div className="experiments pf cmp">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">{showDisagreements ? 'Disagreements' : 'Comparison'}</span>
            <span className="badge">
              <FlaskConical size={14} />
              Synthetic demo
            </span>
          </div>
          {ctx && (
            <div className="context">
              <div>
                Vintage <b>{ctx.vintage}</b>
              </div>
              <div>
                Snapshot <b>{month(ctx.snapshot_month)}</b>
              </div>
              <div>
                Review budget{' '}
                <b>
                  {ctx.k} of {ctx.population}
                </b>
              </div>
            </div>
          )}
        </header>
        <main id="content" tabIndex={-1}>
          <Link
            className="text-link back"
            to={
              showDisagreements
                ? '/runs/' + encodeURIComponent(runId) + '/compare'
                : ctx?.experiment
                  ? '/experiments/' + runId
                  : ctx
                    ? '/?snapshot=' + ctx.snapshot_month
                    : '/'
            }
          >
            <ArrowLeft size={15} />
            {showDisagreements
              ? 'Back to comparison'
              : ctx?.experiment
                ? 'Back to experiment'
                : 'Back to dashboard'}
          </Link>
          {result.isPending ? (
            <p className="panel notice" role="status">
              Loading frozen results…
            </p>
          ) : result.error ? (
            <div role="alert" className="panel notice">
              {result.error.message}
              <button className="text-link" onClick={() => result.refetch()}>
                Try again
              </button>
            </div>
          ) : 'rows' in result.data ? (
            <Disagreements key={runId} data={result.data} />
          ) : (
            <Results key={runId} data={result.data} />
          )}
        </main>
      </div>
    </div>
  )
}
