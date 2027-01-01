import { TimingNotice } from './Availability'
import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { NavLink, useSearchParams } from 'react-router-dom'
import {
  BookOpen,
  CalendarDays,
  ChartNoAxesColumn,
  ChevronDown,
  Database,
  FlaskConical,
  LayoutDashboard,
  SlidersHorizontal,
  History,
  ListOrdered,
  Menu,
  Map,
  X,
  CircleAlert,
} from 'lucide-react'
import { StartupStatus } from './SessionGate'
import { getRuns, type Run } from './api'
import { month } from './format'
import App from './App'
import { SessionControls } from './SessionGate'

export function Navigation({ run, largeMap = false }: { run?: Run; largeMap?: boolean }) {
  const [info, setInfo] = useState<'guide' | 'run'>('guide')
  const [open, setOpen] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  function show(view: 'guide' | 'run') {
    setInfo(view)
    setOpen(false)
    dialog.current?.showModal()
  }
  return (
    <>
      <button
        className="menu"
        aria-label="Toggle navigation"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? <X /> : <Menu />}
      </button>
      {open && (
        <button aria-label="Dismiss navigation" className="scrim" onClick={() => setOpen(false)} />
      )}
      <aside
        className={open ? 'open' : ''}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setOpen(false)
        }}
      >
        <div className="brand">
          <img src="/mortgage-portfolio-signals.svg" width="30" height="30" alt="" />
          <span>Mortgage <strong>Portfolio Signals</strong></span>
        </div>
        <nav aria-label="Workspace">
          <p className="overline">Workspace</p>
          <NavLink to="/" end onClick={() => setOpen(false)}>
            <LayoutDashboard />
            Dashboard
          </NavLink>
          <NavLink
            to={run ? '/map?snapshot=' + run.snapshot : '/map'}
            onClick={() => setOpen(false)}
          >
            <Map /> US map
          </NavLink>
          <NavLink to="/simulate" onClick={() => setOpen(false)}>
            <SlidersHorizontal />
            Simulate
          </NavLink>
          <NavLink to="/experiments" onClick={() => setOpen(false)}>
            <History />
            Experiments
          </NavLink>
          <NavLink to="/backtests" onClick={() => setOpen(false)}>
            <CalendarDays />
            Backtests
          </NavLink>
          {run && !largeMap && <p className="overline">Dashboard sections</p>}
          {(
            [
              ['#review', 'Review list', ListOrdered],
              ['#methods', 'Method comparison', ChartNoAxesColumn],
              ['#geography', 'Geography', Map],
            ] as const
          ).map(
            ([href, title, Icon]) =>
              run &&
              !largeMap && (
                <a key={href} href={href} onClick={() => setOpen(false)}>
                  <Icon />
                  {title}
                </a>
              ),
          )}
          {run && (
            <>
              <p className="overline">Reference</p>
              <button onClick={() => show('guide')}>
                <BookOpen />
                Method guide
              </button>
              <button onClick={() => show('run')}>
                <Database />
                Run details
              </button>
            </>
          )}
          <SessionControls />
        </nav>
        {run && (
          <div className="side-foot">
            <span className="status-dot" /> Frozen snapshot
            <p>
              {month(run.snapshot)} ·{' '}
              {[...new Set(run.portfolios.map((p) => p.vintage))].sort().join(', ')} vintage
            </p>
          </div>
        )}
      </aside>
      <dialog ref={dialog} aria-labelledby="info-title">
        <button className="close" onClick={() => dialog.current?.close()} aria-label="Close">
          <X />
        </button>
        <h2 id="info-title">{info === 'guide' ? 'Method guide' : 'Run details'}</h2>
        {run &&
          (info === 'guide' ? (
            <>
              <p>
                Loans at least {run.serious_bucket} months behind count as seriously delinquent in
                this demo.
              </p>
              <dl>
                <dt>Count rate</dt>
                <dd>Share of loans seriously behind.</dd>
                <dt>Balance rate</dt>
                <dd>Share of starting balance on loans seriously behind.</dd>
                <dt>Behind balance</dt>
                <dd>Total outstanding balance on those loans.</dd>
                <dt>Total balance</dt>
                <dd>Outstanding balance across all eligible loans in a portfolio.</dd>
              </dl>
              <p>
                Each method takes the highest {run.k} scores. Exact ties are resolved by portfolio
                ID in alphabetical order.
              </p>
            </>
          ) : (
            <>
              <p>
                This demo uses invented loans, a synthetic status dictionary and a one-month
                disclosure delay.
              </p>
              <dl>
                <dt>Run ID</dt>
                <dd className="break-all font-mono">{run.run_id}</dd>
                <dt>Snapshot</dt>
                <dd>
                  {month(run.snapshot)} · Vintage{' '}
                  {[...new Set(run.portfolios.map((p) => p.vintage))].sort().join(', ')}
                </dd>
                <dt>Historical outcome period</dt>
                <dd>
                  {month(run.outcome_start)} – {month(run.outcome_end)}
                </dd>
                <dt>Review limit</dt>
                <dd>
                  {run.k} of {run.portfolios.length} portfolios
                </dd>
              </dl>
            </>
          ))}
      </dialog>
    </>
  )
}

export default function Dashboard({ largeMap = false }: { largeMap?: boolean }) {
  const runs = useQuery({
    queryKey: ['demo-runs'],
    queryFn: ({ signal }) => getRuns(signal),
    retry: false,
  })
  const [params, setParams] = useSearchParams()
  const run = runs.data?.find((r) => r.snapshot === params.get('snapshot')) ?? runs.data?.[0]
  const hasRows = run && run.selections.length > 0 && run.portfolios.length > 0
  const vintages = [...new Set(run?.portfolios.map((p) => p.vintage))].sort().join(', ')
  return (
    <div id="overview">
      <a className="skip" href="#content">
        Skip to dashboard
      </a>
      <Navigation run={hasRows ? run : undefined} largeMap={largeMap} />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">{largeMap ? 'US map' : 'Executive dashboard'}</span>
            <span className="badge">
              <FlaskConical size={14} /> Synthetic demo
            </span>
          </div>
          {run && (
            <div className="context">
              <div>
                Vintage <b>{vintages}</b>
              </div>
              <label>
                Snapshot{' '}
                <span className="picker">
                  <CalendarDays size={15} />
                  <select
                    aria-label="Snapshot"
                    value={run.snapshot}
                    onChange={(e) => setParams({ snapshot: e.target.value })}
                  >
                    {runs.data?.map((r) => (
                      <option key={r.run_id} value={r.snapshot}>
                        {month(r.snapshot)}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={14} />
                </span>
              </label>
              <div>
                Outcome period{' '}
                <b>
                  {month(run.outcome_start)} – {month(run.outcome_end)}
                </b>
              </div>
            </div>
          )}
        </header>
        <main id="content" tabIndex={-1}>
          <TimingNotice policy={run?.availability} />
          {runs.isPending ? (
            <StartupStatus />
          ) : runs.isError ? (
            <div className="panel notice" role="alert">
              <CircleAlert />
              Could not load synthetic runs. Check the API connection.
              <button className="action" onClick={() => runs.refetch()}>
                Retry
              </button>
            </div>
          ) : !hasRows ? (
            <div className="panel notice" role="status">
              No eligible portfolios for review.
            </div>
          ) : (
            <App key={run.run_id + '-' + largeMap} run={run} largeMap={largeMap} />
          )}
        </main>
      </div>
    </div>
  )
}
