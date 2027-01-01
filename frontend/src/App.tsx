import { lazy, Suspense, useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams, useLocation } from 'react-router-dom'
import {
  ArrowDown,
  Banknote,
  ChartBar,
  ChevronDown,
  Eye,
  EyeOff,
  Info,
  Landmark,
  Layers,
  LockKeyhole,
  Table2,
  Trophy,
  Wallet,
  CircleHelp,
  FileText,
} from 'lucide-react'
import { getHistory, type History, type Method, type Run } from './api'
import { count, labels, money, percent, score, stateNames } from './format'
import { historical, mapMethod, metricKeys, type MapMetric } from './mapMetrics'
import './App.css'

const Bars = lazy(() => import('./Bars'))
const Geography = lazy(() => import('./Geography'))

function Comparison({ run, active, history }: { run: Run; active: Method; history?: History }) {
  const [table, setTable] = useState(false)
  const rows = run.selections.map((s) => {
    const observed = history?.methods.find((m) => m.method === s.method)
    return {
      method: s.method,
      value: observed ? observed.capture_pct : s.exposure_cents,
      display: observed ? percent(observed.capture_pct) : money(s.exposure_cents, true),
      observed,
    }
  })
  const selected = rows.find((row) => row.method === active)!.observed
  return (
    <div className="comparison">
      <section className="panel" id="methods" tabIndex={-1} aria-labelledby="methods-heading">
        <div className="flex items-center justify-between gap-2">
          <h2 id="methods-heading">Method comparison</h2>
          <div className="switch">
            <button aria-label="Chart view" aria-pressed={!table} onClick={() => setTable(false)}>
              <ChartBar />
            </button>
            <button aria-label="Table view" aria-pressed={table} onClick={() => setTable(true)}>
              <Table2 />
            </button>
          </div>
        </div>
        <p className="subtitle">
          {history ? 'Share of disclosed net loss captured' : 'Selected exposure by ranking method'}
        </p>
        <table className={table ? 'equivalent' : 'sr-only'}>
          <caption className="sr-only">Comparison of all ranking methods</caption>
          <thead>
            <tr>
              <th>Method</th>
              {history && <th>Net loss</th>}
              <th>{history ? 'Captured' : 'Exposure'}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.method}>
                <th scope="row">{labels[row.method]}</th>
                {row.observed && <td>{money(row.observed.selected_net_loss_cents)}</td>}
                <td>{row.observed ? row.display : money(row.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!table &&
          (rows.every((row) => row.value === null) ? (
            <p className="py-5">Capture unavailable. {selected?.capture_unavailable_reason}</p>
          ) : (
            <Suspense fallback={<p role="status">Loading comparison…</p>}>
              <Bars rows={rows} active={active} capture={!!history} />
            </Suspense>
          ))}
        <div className="legend">
          <span className="swatch" />
          Current method <span className="swatch other" />
          Other methods
        </div>
      </section>
      <section className="note">
        {selected && history ? (
          <>
            <h3>
              <Info />
              What does “captured” mean?
            </h3>
            <p>
              The selected portfolios accounted for{' '}
              <strong>{money(selected.selected_net_loss_cents)}</strong> of{' '}
              {money(history.total_net_loss_cents)} in disclosed net loss across all portfolios.
            </p>
            <p>
              {selected.capture_unavailable_reason ??
                'Capture divides selected loss by total loss.'}{' '}
              Unknown amounts are excluded from both sums.
            </p>
          </>
        ) : (
          <>
            <h3>
              <LockKeyhole />
              Selection frozen
            </h3>
            <p>
              Rankings use only snapshot data. Reveal historical outcomes to see how much of the
              total disclosed net loss each selection captured.
            </p>
          </>
        )}
      </section>
    </div>
  )
}

export default function App({ run, largeMap = false }: { run: Run; largeMap?: boolean }) {
  const [params] = useSearchParams()
  const location = useLocation()
  useEffect(() => {
    if (largeMap) document.getElementById('overview')?.scrollIntoView?.()
  }, [largeMap])
  const [method, setMethod] = useState<Method>(
    run.selections.find((s) => s.method === params.get('method'))?.method ?? 'balance_rate',
  )
  const [reveal, setReveal] = useState(location.state?.mapReveal === true)
  const [metric, setMetric] = useState<MapMetric>(
    metricKeys.find((key) => key === params.get('metric')) ?? method,
  )
  const query = useQuery({
    queryKey: ['demo-history', run.run_id],
    queryFn: () => getHistory(run),
    enabled: reveal,
    staleTime: Infinity,
  })
  const history = reveal ? query.data : undefined
  const selection = run.selections.find((s) => s.method === method) ?? run.selections[0]
  const active = selection.method
  const selected = selection.selected.map(
    (id) => run.portfolios.find((p) => p.portfolio_id === id)!,
  )
  const [region, setRegion] = useState(
    /^[A-Z]{2}$/.test(params.get('state') ?? '')
      ? params.get('state')!
      : (selected[0]?.state ?? run.portfolios[0].state),
  )
  function changeMetric(key: MapMetric) {
    setMetric(key)
    setMethod(mapMethod(key, active))
  }
  const map = (
    <Suspense fallback={<p>Loading US geography…</p>}>
      <Geography
        run={run}
        history={history}
        metric={historical(metric) && !history ? active : metric}
        changeMetric={changeMetric}
        active={active}
        large={largeMap}
        code={region}
        choose={setRegion}
      />
    </Suspense>
  )
  const loans = run.portfolios.reduce((n, p) => n + p.loans, 0)
  const exposure = run.portfolios.reduce((sum, p) => sum + p.balance_cents, 0)
  const behind = selected.reduce((sum, p) => sum + p.behind_balance_cents, 0)
  const observed = history?.methods.find((m) => m.method === active)
  const best =
    history?.methods.filter(
      (m) =>
        m.capture_pct !== null &&
        !history.methods.some((o) => o.capture_pct !== null && o.capture_pct > m.capture_pct!),
    ) ?? []
  const metrics = [
    { title: 'Eligible loans', value: count(loans), icon: FileText },
    { title: 'Portfolios', value: count(run.portfolios.length), icon: Layers },
    {
      title: 'Selected exposure',
      value: money(selection.exposure_cents, true),
      icon: Wallet,
      detail: money(selection.exposure_cents),
    },
    {
      title: 'Selected balance behind',
      value: money(behind, true),
      icon: Landmark,
      detail: money(behind),
    },
  ]
  const facts =
    history && observed
      ? [
          {
            title: 'Total net loss',
            value: money(history.total_net_loss_cents, true),
            icon: Banknote,
            detail: money(history.total_net_loss_cents),
          },
          {
            title: 'Strongest observed',
            value: best.length ? best.map((m) => labels[m.method]).join(' / ') : 'Unavailable',
            icon: Trophy,
            detail: best.length
              ? percent(best[0].capture_pct) + ' captured'
              : 'Nonpositive total loss',
          },
          {
            title: 'Selected exposure',
            value: money(selection.exposure_cents, true),
            icon: Wallet,
            detail: money(selection.exposure_cents),
          },
          {
            title: 'Unknown exposure',
            value: percent(observed.selected_unknown_balance_pct),
            icon: CircleHelp,
            detail:
              money(observed.selected_unknown_balance_cents, true) +
              ' · ' +
              count(observed.selected_unknown_loans) +
              ' loans',
          },
        ]
      : metrics

  return (
    <>
      <div className="intro">
        {largeMap ? (
          <div>
            <h1>Geographic exposure</h1>
            <p>Select a region to inspect its portfolios and frozen selection.</p>
          </div>
        ) : (
          <div>
            <h1>Which {run.k} portfolios would you review?</h1>
            <p>
              {history
                ? count(loans) +
                  ' eligible loans across ' +
                  run.portfolios.length +
                  ' portfolios · ' +
                  money(exposure, true) +
                  ' total exposure'
                : 'Compare ' +
                  run.selections.length +
                  ' ranking methods across ' +
                  money(exposure, true) +
                  ' in total exposure.'}
            </p>
          </div>
        )}
        <button className="action" aria-pressed={reveal} onClick={() => setReveal(!reveal)}>
          {reveal ? <EyeOff /> : <Eye />}
          {reveal ? 'Hide historical outcomes' : 'Reveal historical outcomes'}
        </button>
      </div>
      {reveal && query.isPending && <p role="status">Loading historical outcomes…</p>}
      {reveal && query.isError && (
        <div className="notice panel" role="alert">
          Could not load outcomes. Your selection is unchanged.
          <button className="action" onClick={() => query.refetch()}>
            Retry
          </button>
        </div>
      )}
      {!largeMap && (
        <>
          <div className="metrics grid grid-cols-2 gap-3 lg:grid-cols-4" aria-live="polite">
            {facts.map(({ title, value, icon: Icon, detail }) => (
              <div className="panel metric" key={title}>
                <div className="metric-icon">
                  <Icon />
                </div>
                <div>
                  <div className="metric-label">{title}</div>
                  <div
                    className={'metric-value' + (title === 'Strongest observed' ? ' winner' : '')}
                    title={detail}
                  >
                    {value}
                  </div>
                  {history && <small>{detail}</small>}
                </div>
              </div>
            ))}
          </div>
          <div className="analysis">
            <section
              className="panel review"
              id="review"
              aria-labelledby="review-heading"
              tabIndex={-1}
            >
              <div className="table-title">
                <h2 id="review-heading">
                  Review list <span>{run.k}</span>
                </h2>
                <label className="picker">
                  <select
                    aria-label="Ranking method"
                    value={active}
                    onChange={(e) => changeMetric(e.target.value as Method)}
                  >
                    {run.selections.map((s) => (
                      <option value={s.method} key={s.method}>
                        {labels[s.method]}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={15} />
                </label>
              </div>
              <div
                className="scroll-table"
                role="region"
                aria-label="Ranked portfolios"
                tabIndex={0}
              >
                <table>
                  <caption className="sr-only">
                    Frozen selection by {labels[active]}, descending
                  </caption>
                  <thead>
                    <tr>
                      <th>Rank</th>
                      <th>Portfolio</th>
                      <th className="wide-detail">Loans</th>
                      {active !== 'total_balance' && <th className="wide-detail">Exposure</th>}
                      <th aria-sort="descending">
                        {labels[active]} <ArrowDown size={13} />
                      </th>
                      {history && <th>Net loss</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {selected.map((p, i) => {
                      const state = p.state
                      return (
                        <tr key={p.portfolio_id} className={region === state ? 'mapped-row' : ''}>
                          <td>{i + 1}</td>
                          <th scope="row">
                            <a
                              className="state"
                              href="#geography"
                              aria-label={'Locate ' + state + ' on map'}
                              onClick={() => setRegion(state)}
                            >
                              {state}
                            </a>
                            <Link
                              className="hover:underline"
                              to={
                                '/runs/' +
                                run.run_id +
                                '/portfolios/' +
                                p.portfolio_id +
                                '?method=' +
                                active
                              }
                            >
                              {stateNames[state] ?? state}
                              {run.portfolios.some((other) => other.vintage !== p.vintage)
                                ? ' · ' + p.vintage
                                : ''}
                            </Link>
                            <small className="phone-detail">
                              {count(p.loans)} loans · {money(p.balance_cents, true)}
                            </small>
                          </th>
                          <td className="wide-detail">{count(p.loans)}</td>
                          {active !== 'total_balance' && (
                            <td className="wide-detail" title={money(p.balance_cents)}>
                              {money(p.balance_cents, true)}
                            </td>
                          )}
                          <td className="score">{score(p, active)}</td>
                          {history && (
                            <td>{money(history.portfolio_loss_cents[p.portfolio_id])}</td>
                          )}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <div className="px-5 py-3 flex flex-wrap gap-x-5 gap-y-2">
                <Link
                  className="text-link"
                  to={'/runs/' + run.run_id + '/portfolios?method=' + active}
                >
                  Browse all portfolios →
                </Link>
                {history && (
                  <Link className="text-link" to={'/runs/' + run.run_id + '/compare'}>
                    Compare review budgets →
                  </Link>
                )}
              </div>
              <footer>
                <Info size={15} />
                {selection.cutoff_tie
                  ? 'Cutoff tie resolved by portfolio ID.'
                  : active === 'balance_rate'
                    ? 'Balance rate is the share of exposure on loans ' +
                      run.serious_bucket +
                      '+ months behind.'
                    : active === 'count_rate'
                      ? 'Count rate is the share of loans ' +
                        run.serious_bucket +
                        '+ months behind.'
                      : active === 'behind_balance'
                        ? 'Outstanding balance on loans ' + run.serious_bucket + '+ months behind.'
                        : 'Total outstanding balance at the snapshot.'}
              </footer>
            </section>
            <Comparison run={run} active={active} history={history} />
          </div>
        </>
      )}
      {map}
    </>
  )
}
