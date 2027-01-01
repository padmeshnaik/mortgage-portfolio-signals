import { TimingNotice } from './Availability'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
  SlidersHorizontal,
} from 'lucide-react'
import { Navigation } from './Dashboard'
import {
  getPortfolioView,
  type Method,
  type PortfolioContext,
  type PortfolioPage,
  type PortfolioRow,
} from './api'
import { count, labels, money, month, rate, stateNames } from './format'
import {
  dollarInput,
  methods,
  portfoliosPath,
  readFilters,
  allowedSorts,
  safePortfolioQuery,
} from './portfolioModel'
import { ChangeUniverse, FormulaDrawer } from './PortfolioActions'
import { LoanPicker } from './Loans'
import { canResearch } from './api'
import './portfolios.css'

const amount = (v?: number | null) => money(v ?? null)
const quantity = (v?: number | null) => (v == null ? 'Unknown' : count(v))
const ratio = (v?: number | null) => (v == null ? 'Unknown' : rate(v))
const tabs = { snapshot: 'Snapshot', ranks: 'Frozen ranks', outcomes: 'Subsequent outcomes' }

function Filters({ page }: { page: PortfolioPage }) {
  const [params, setParams] = useSearchParams()
  const [error, setError] = useState('')
  function field(name: string) {
    return params.get(name) ?? ''
  }
  return (
    <form
      className="panel pf-form"
      onSubmit={(e) => {
        e.preventDefault()
        try {
          const next = readFilters(new FormData(e.currentTarget))
          for (const key of ['view', 'sort', 'direction', 'page_size'])
            if (field(key)) next.set(key, field(key))
          setError('')
          setParams(next)
        } catch (err) {
          setError((err as Error).message)
        }
      }}
    >
      <div className="pf-inputs">
        <label>
          Search
          <input
            type="search"
            name="search"
            placeholder="Portfolio ID"
            maxLength={64}
            defaultValue={field('search')}
          />
        </label>
        <label>
          State / territory
          <select name="state" defaultValue={field('state').toUpperCase()}>
            <option value="">All jurisdictions</option>
            {Array.from(new Set([...page.states, field('state').toUpperCase()]))
              .filter(Boolean)
              .map((s) => (
                <option value={s} key={s}>
                  {stateNames[s] ?? s} ({s})
                </option>
              ))}
          </select>
        </label>
        <label>
          Vintage
          <input
            type="number"
            name="vintage"
            min={1000}
            max={9999}
            placeholder="All"
            defaultValue={field('vintage')}
          />
        </label>
        <label>
          Minimum loans
          <input
            type="number"
            min={1}
            max={2147483647}
            name="min_loans"
            placeholder="Any"
            defaultValue={field('min_loans')}
          />
        </label>
        <label>
          Ranking method
          <select name="method" defaultValue={field('method') || 'balance_rate'}>
            {methods.map((m) => (
              <option value={m} key={m}>
                {labels[m]}
              </option>
            ))}
          </select>
        </label>
        {['min', 'max'].map((side) => (
          <label key={side}>
            {side === 'min' ? 'Min' : 'Max'} balance ($)
            <input
              name={side + '_balance_cents'}
              inputMode="decimal"
              defaultValue={dollarInput(field(side + '_balance_cents'))}
              placeholder="Any"
            />
          </label>
        ))}
        {['min', 'max'].map((side) => (
          <label key={side}>
            {side === 'min' ? 'Min' : 'Max'} D/N (%)
            <input
              type="number"
              step="any"
              min={0}
              max={100}
              name={side + '_rate_pct'}
              defaultValue={field(side + '_rate_pct')}
              placeholder="Any"
            />
          </label>
        ))}
        <label className="pf-check">
          <input
            type="checkbox"
            name="selected_only"
            value="true"
            defaultChecked={['true', '1'].includes(field('selected_only'))}
          />
          Selected only
        </label>
      </div>
      <div className="pf-line">
        <p className="subtle">
          D/N is the serious delinquency rate. The chosen method controls rank and “Selected only”.
        </p>
        <div className="pf-actions">
          <button
            type="button"
            className="text-link"
            onClick={(e) => {
              e.currentTarget.form?.reset()
              setError('')
              setParams({})
            }}
          >
            Reset
          </button>
          <button className="action" type="submit">
            <SlidersHorizontal />
            Apply filters
          </button>
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}

function Rank({ row, method }: { row: PortfolioRow; method: Method }) {
  const rank = row.ranks?.find((r) => r.method === method)
  if (!rank) return <>Unavailable</>
  return (
    <div className="pf-rank">
      <span className={rank.selected ? 'picked' : ''}>
        #{rank.rank} {rank.tied ? '· Tie' : ''}
      </span>
      <small>{rank.selected ? 'Selected' : 'Not selected'}</small>
    </div>
  )
}

function PortfolioList({ page }: { page: PortfolioPage }) {
  const [params, setParams] = useSearchParams()
  const { search } = useLocation()
  const view = params.get('view') || 'snapshot'
  const method = methods.find((m) => m === params.get('method')) ?? 'balance_rate'
  const desc = params.get('direction') === 'desc'
  const pages = Math.max(1, Math.ceil(page.total / page.page_size))
  const ctx = page.context
  const update = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params)
    if (!patch.view) next.delete('page')
    for (const [key, value] of Object.entries(patch)) next.set(key, value)
    setParams(safePortfolioQuery(next))
  }
  const ranks = view === 'ranks'
  const outcomes = view === 'outcomes'
  return (
    <>
      <Filters key={search} page={page} />
      <section className="panel pf-list">
        <div className="pf-line">
          <div className="pf-tabs" aria-label="Portfolio columns">
            {Object.entries(tabs).map(([key, name]) => (
              <button key={key} aria-pressed={key === view} onClick={() => update({ view: key })}>
                {name}
              </button>
            ))}
          </div>
          <div className="pf-sort">
            <label>
              Sort by
              <select
                value={params.get('sort') || 'rank'}
                onChange={(e) => update({ sort: e.target.value })}
              >
                {allowedSorts(view).map(([key, name]) => (
                  <option value={key} key={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="pf-secondary"
              aria-label={desc ? 'Sort ascending' : 'Sort descending'}
              onClick={() => update({ direction: desc ? 'asc' : 'desc' })}
            >
              {desc ? <ArrowDown size={16} /> : <ArrowUp size={16} />}
            </button>
          </div>
        </div>
        <div className="pf-caption" role="status">
          <b>
            {page.total} of {ctx.population} portfolios
          </b>{' '}
          ·{' '}
          {outcomes
            ? month(ctx.outcome_start) + ' – ' + month(ctx.outcome_end)
            : month(ctx.snapshot_month)}
          {ranks ? ' · Equal scores use portfolio ID order.' : ' · ' + labels[method] + ' rank'}
        </div>
        {page.items.length === 0 ? (
          <div className="notice">
            {page.total ? 'Page outside the result range.' : 'No matching portfolios.'}
            <button
              className="text-link"
              onClick={() => (page.total ? update({ page: '1' }) : setParams({}))}
            >
              {page.total ? 'First page' : 'Clear filters'}
            </button>
          </div>
        ) : (
          <div className="scroll-table" role="region" aria-label="Portfolio results" tabIndex={0}>
            <table
              aria-label={ranks ? 'Frozen ranks' : outcomes ? 'Subsequent outcomes' : 'Snapshot'}
            >
              <thead>
                <tr>
                  <th>Portfolio</th>
                  {ranks ? (
                    methods.map((m) => <th key={m}>{labels[m]}</th>)
                  ) : (
                    <>
                      <th>Rank</th>
                      {outcomes ? (
                        <>
                          <th>Disclosed loss</th>
                          <th>Unknown loans</th>
                          <th>Unknown balance</th>
                          <th>Coverage</th>
                        </>
                      ) : (
                        <>
                          <th>Loans N</th>
                          <th>Behind D</th>
                          <th>Balance B</th>
                          <th>Affected U</th>
                          <th>D/N</th>
                          <th>U/B</th>
                        </>
                      )}
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {page.items.map((p) => (
                  <tr key={p.portfolio_id}>
                    <th scope="row">
                      <Link
                        className="text-link"
                        to={portfoliosPath(ctx.run_id, p.portfolio_id) + search}
                      >
                        {stateNames[p.state] ?? p.state}
                        <small>{p.portfolio_id}</small>
                      </Link>
                    </th>
                    {ranks ? (
                      methods.map((m) => (
                        <td key={m}>
                          <Rank row={p} method={m} />
                        </td>
                      ))
                    ) : (
                      <>
                        <td>
                          <Rank row={p} method={method} />
                        </td>
                        {outcomes ? (
                          <>
                            <td>{amount(p.net_loss_cents)}</td>
                            <td>{quantity(p.unknown_loans)}</td>
                            <td>{amount(p.unknown_balance_cents)}</td>
                            <td>{ratio(p.coverage)}</td>
                          </>
                        ) : (
                          <>
                            <td>{quantity(p.loans)}</td>
                            <td>{quantity(p.behind_loans)}</td>
                            <td>{amount(p.balance_cents)}</td>
                            <td>{amount(p.behind_balance_cents)}</td>
                            <td>{ratio(p.count_rate)}</td>
                            <td>{ratio(p.balance_rate)}</td>
                          </>
                        )}
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="pf-pagination">
          <label>
            Rows per page
            <select value={page.page_size} onChange={(e) => update({ page_size: e.target.value })}>
              {Array.from(new Set([5, 10, 25, 50, page.page_size]))
                .sort((a, b) => a - b)
                .map((n) => (
                  <option key={n}>{n}</option>
                ))}
            </select>
          </label>
          <div className="pf-actions">
            <button
              className="pf-secondary"
              disabled={page.page <= 1}
              aria-label="Previous page"
              onClick={() => update({ page: String(page.page - 1) })}
            >
              <ChevronLeft size={16} />
            </button>
            Page {page.page} of {pages}
            <button
              className="pf-secondary"
              disabled={page.page >= pages}
              aria-label="Next page"
              onClick={() => update({ page: String(page.page + 1) })}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </section>
    </>
  )
}

function Details({ row: p, ctx }: { row: PortfolioRow; ctx: PortfolioContext }) {
  const scores = {
    count_rate: ratio(p.count_rate),
    balance_rate: ratio(p.balance_rate),
    behind_balance: amount(p.behind_balance_cents),
    total_balance: amount(p.balance_cents),
  }
  return (
    <>
      <section className="panel pf-section">
        <h2>Snapshot · {month(ctx.snapshot_month)}</h2>
        <dl className="pf-metrics">
          <div>
            <dt>Active loans · N</dt>
            <dd>{quantity(p.loans)}</dd>
          </div>
          <div>
            <dt>Seriously behind · D</dt>
            <dd>{quantity(p.behind_loans)}</dd>
          </div>
          <div>
            <dt>Total balance · B</dt>
            <dd>{amount(p.balance_cents)}</dd>
          </div>
          <div>
            <dt>Affected balance · U</dt>
            <dd>{amount(p.behind_balance_cents)}</dd>
          </div>
        </dl>
        <h3>Frozen ranks</h3>
        <div className="scroll-table" tabIndex={0} role="region" aria-label="Method scores">
          <table>
            <thead>
              <tr>
                <th>Method</th>
                <th>Score</th>
                <th>Rank</th>
                <th>Equal score</th>
                <th>Cutoff tie</th>
                <th>Top {ctx.k}</th>
              </tr>
            </thead>
            <tbody>
              {methods.map((method) => {
                const rank = p.ranks?.find((r) => r.method === method)
                return (
                  <tr key={method}>
                    <th scope="row">{labels[method]}</th>
                    <td>{scores[method]}</td>
                    <td>{rank ? '#' + rank.rank : 'Unavailable'}</td>
                    <td>{!rank ? 'Unavailable' : rank.tied ? 'Yes' : 'No'}</td>
                    <td>
                      {!rank
                        ? 'Unavailable'
                        : rank.cutoff_tie == null
                          ? 'No next rank'
                          : rank.cutoff_tie
                            ? 'Yes'
                            : 'No'}
                    </td>
                    <td className={rank?.selected ? 'score' : ''}>
                      {!rank ? 'Unavailable' : rank.selected ? 'Selected' : 'Not selected'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="subtle">
          Equal score marks a tie with another portfolio. Cutoff tie compares ranks {ctx.k} and{' '}
          {ctx.k + 1} for the whole run.
        </p>
      </section>
      <section className="panel pf-section">
        <h2>
          Subsequent outcomes · {month(ctx.outcome_start)} – {month(ctx.outcome_end)}
        </h2>
        <dl className="pf-metrics">
          <div>
            <dt>Disclosed net loss</dt>
            <dd>{amount(p.net_loss_cents)}</dd>
          </div>
          <div>
            <dt>Unknown loans</dt>
            <dd>{quantity(p.unknown_loans)}</dd>
          </div>
          <div>
            <dt>Unknown balance</dt>
            <dd>{amount(p.unknown_balance_cents)}</dd>
          </div>
          <div>
            <dt>Balance coverage</dt>
            <dd>{ratio(p.coverage)}</dd>
          </div>
        </dl>
        <p className="subtle">
          Coverage measures the starting balance with known outcomes. Unknown amounts are excluded
          from disclosed loss.
        </p>
      </section>
      {(!ctx.experiment || canResearch()) && (
        <LoanPicker
          key={ctx.run_id + p.portfolio_id}
          runId={ctx.run_id}
          portfolioId={p.portfolio_id}
        />
      )}
    </>
  )
}

export default function Portfolios() {
  const { runId = '', portfolioId } = useParams()
  const { search } = useLocation()
  const [params, setParams] = useSearchParams()
  const normalized = safePortfolioQuery(params).toString()
  useEffect(() => {
    if (params.toString() !== normalized) setParams(normalized, { replace: true })
  }, [params, normalized, setParams])
  const filters = portfolioId ? '' : normalized
  const result = useQuery({
    queryKey: ['portfolios', runId, portfolioId, filters],
    queryFn: () => getPortfolioView(runId, portfolioId, filters),
  })
  const data = result.data
  const ctx = data?.context
  const row = data && 'portfolio' in data ? data.portfolio : null
  const list = portfoliosPath(runId)
  const content = useRef<HTMLElement>(null)
  useEffect(() => {
    content.current?.scrollIntoView?.()
  }, [portfolioId, runId])
  return (
    <div className="experiments pf">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">Portfolios</span>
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
                Threshold <b>{ctx.dpd} DPD</b>
              </div>
            </div>
          )}
        </header>
        <main ref={content} id="content" tabIndex={-1}>
          <TimingNotice policy={ctx?.availability} />
          <Link
            className="text-link back"
            to={
              portfolioId
                ? list + search
                : ctx?.experiment
                  ? '/experiments/' + runId
                  : ctx
                    ? '/?snapshot=' + ctx.snapshot_month
                    : '/'
            }
          >
            <ArrowLeft size={15} />
            {portfolioId
              ? 'Back to portfolios'
              : ctx?.experiment
                ? 'Back to experiment'
                : 'Back to dashboard'}
          </Link>
          {result.isPending ? (
            <p role="status" className="panel notice">
              Loading portfolios…
            </p>
          ) : result.error ? (
            <div className="panel notice" role="alert">
              {result.error.message}
              <button className="text-link" onClick={() => result.refetch()}>
                Try again
              </button>
              {search && (
                <Link className="text-link" to={list}>
                  Reset view
                </Link>
              )}
            </div>
          ) : (
            data &&
            ctx && (
              <>
                <div className="intro">
                  <div>
                    <h1>
                      {row
                        ? (stateNames[row.state] ?? row.state) + ' · ' + row.vintage
                        : 'Portfolio explorer'}
                    </h1>
                    <p>
                      {row ? row.portfolio_id + ' · ' : ''}Run {runId.slice(0, 8)} · Minimum{' '}
                      {ctx.min_active} active {ctx.min_active === 1 ? 'loan' : 'loans'}
                    </p>
                  </div>
                  <div className="pf-actions">
                    <FormulaDrawer ctx={ctx} />
                    <ChangeUniverse key={ctx.run_id} ctx={ctx} />
                  </div>
                </div>
                <p className="pf-scope">
                  <strong>
                    Frozen top {ctx.k} of {ctx.population}
                  </strong>
                  <span>
                    Run loss denominator <b>{amount(ctx.total_net_loss_cents)}</b>
                  </span>
                  <span>View filters leave both unchanged.</span>
                </p>
                {'portfolio' in data ? (
                  <Details row={data.portfolio} ctx={ctx} />
                ) : (
                  <PortfolioList page={data} />
                )}
              </>
            )
          )}
        </main>
      </div>
    </div>
  )
}
