import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { FlaskConical, LockKeyhole, Plus, ArrowRight } from 'lucide-react'
import {
  advanceBacktest,
  getBacktest,
  getCatalog,
  listBacktests,
  saveBacktest,
  type BacktestPlan,
  type BacktestReport,
  type Method,
} from './api'
import { Navigation } from './Dashboard'
import { labels, money, month, percent, count, releaseLabel } from './format'
import { methods } from './portfolioModel'
import './backtests.css'
import { viewer } from './api'

type Period = BacktestReport['development']
type Year = Period['years'][number]
const label = (key: string) => labels[key as Method]
const cohortNames = {
  preceding_five: 'Preceding five years',
  fixed: 'Fixed vintage range',
  pilot: 'Single-vintage pilot',
}
const defaultPlan: BacktestPlan = {
  cohort: 'preceding_five',
  first_year: 2004,
  last_year: 2012,
  holdout_start: 2009,
  first_vintage: null,
  last_vintage: null,
  k: 10,
  min_active: 1,
  dpd: 90,
  method_a: 'count_rate',
  method_b: 'balance_rate',
}
const pilot = {
  ...defaultPlan,
  cohort: 'pilot' as const,
  first_year: 2009,
  last_year: 2009,
  holdout_start: null,
  first_vintage: 2007,
  last_vintage: 2007,
}
const range = (start: number, end: number) =>
  Array.from({ length: end - start + 1 }, (_, i) => start + i)
const years = range(2004, 2012)
const vintages = range(1999, 2011)

function ProtocolForm({
  save,
  busy,
  cancel,
}: {
  save: (plan: BacktestPlan) => void
  busy: boolean
  cancel: () => void
}) {
  const [p, set] = useState(defaultPlan)
  const fixed = p.cohort === 'fixed'
  const locked = p.cohort === 'pilot'
  const issue =
    p.first_year > p.last_year
      ? 'End year must follow or equal the first year.'
      : p.holdout_start !== null &&
          (p.holdout_start <= p.first_year || p.holdout_start > p.last_year)
        ? 'Start the holdout after development and within the snapshot range.'
        : fixed && Number(p.first_vintage) > Number(p.last_vintage)
          ? 'Choose an ordered vintage range.'
          : p.method_a === p.method_b
            ? 'Choose two distinct methods.'
            : ''
  function numberChoice(
    title: string,
    key: 'first_year' | 'last_year' | 'dpd' | 'first_vintage' | 'last_vintage',
    values: number[],
  ) {
    return (
      <label>
        {title}
        <select
          disabled={locked}
          value={p[key] ?? ''}
          onChange={(e) => set({ ...p, [key]: Number(e.target.value) })}
        >
          {values.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
    )
  }
  return (
    <form
      className="panel pf-section"
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy && !issue) save(p)
      }}
    >
      <h2>New protocol</h2>
      <p className="subtle">
        Each December uses the following January through December. Every method reviews the same
        number of portfolios.
      </p>
      <fieldset disabled={busy} className="bt-fields">
        <label>
          Cohort
          <select
            value={p.cohort}
            onChange={(e) => {
              const mode = e.target.value
              set(
                mode === 'pilot'
                  ? pilot
                  : {
                      ...(locked ? defaultPlan : p),
                      cohort: mode === 'fixed' ? 'fixed' : 'preceding_five',
                      first_vintage: mode === 'fixed' ? 1999 : null,
                      last_vintage: mode === 'fixed' ? 2003 : null,
                    },
              )
            }}
          >
            {Object.entries(cohortNames).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {numberChoice('First December', 'first_year', years)}
        {numberChoice('Last December', 'last_year', years)}
        <label>
          Holdout starts
          <select
            disabled={locked}
            value={p.holdout_start ?? ''}
            onChange={(e) => set({ ...p, holdout_start: Number(e.target.value) || null })}
          >
            <option value="">No holdout</option>
            {years.slice(1).map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        {(fixed || locked) && (
          <>
            {numberChoice('First vintage', 'first_vintage', vintages)}
            {numberChoice('Last vintage', 'last_vintage', vintages)}
          </>
        )}
        {numberChoice('Delinquency (DPD)', 'dpd', [60, 90, 120])}
        <label>
          Minimum active loans
          <input
            disabled={locked}
            type="number"
            min={1}
            max={60}
            required
            value={p.min_active || ''}
            onChange={(e) => set({ ...p, min_active: Number(e.target.value) })}
          />
        </label>
        <label>
          Review budget (K)
          <input
            disabled={locked}
            type="number"
            min={1}
            max={100}
            required
            value={p.k || ''}
            onChange={(e) => set({ ...p, k: Number(e.target.value) })}
          />
        </label>
        {(['method_a', 'method_b'] as const).map((key, i) => (
          <label key={key}>
            Method {i ? 'B' : 'A'}
            <select value={p[key]} onChange={(e) => set({ ...p, [key]: e.target.value })}>
              {methods.map((m) => (
                <option value={m} key={m}>
                  {labels[m]}
                </option>
              ))}
            </select>
          </label>
        ))}
      </fieldset>
      <p className="subtle">
        {locked
          ? 'The pilot uses the original synthetic 2007 vintage at December 2009.'
          : fixed
            ? 'Both endpoints are inclusive. Years before the entire range has completed will be excluded.'
            : 'For December Y, use vintages Y−5 through Y−1. The snapshot year is excluded.'}{' '}
        Years with fewer than K portfolios are excluded.
      </p>
      <p className="subtle">
        The annual panel lacks December 2007. December 2011 and 2012 lack the full follow-up or
        disclosure window. Saving identical settings reopens the existing protocol.
      </p>
      {issue && <p role="alert">{issue}</p>}
      <div className="pf-actions mt-4">
        <button disabled={!!issue || busy} className="action">
          {busy ? 'Saving…' : 'Save and run development'}
        </button>
        <button className="pf-secondary" type="button" disabled={busy} onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function Grid({
  title,
  headings,
  children,
}: {
  title: string
  headings: string[]
  children: ReactNode
}) {
  return (
    <div className="scroll-table" tabIndex={0} role="region" aria-label={title + ' results'}>
      <table aria-label={title}>
        <thead>
          <tr>
            {headings.map((x) => (
              <th scope="col" key={x}>
                {x}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
function windowLabel(y: Year) {
  return month(y.window_start) + ' – ' + month(y.horizon_end)
}
function AuditYear({ row }: { row: Year }) {
  return (
    <div className="bt-inspect">
      <p>
        {windowLabel(row)} · Disclosure through {month(row.required_through)} · Vintages{' '}
        {row.first_vintage}–{row.last_vintage}
      </p>
      {row.exclusion && <p className="bt-excluded">Excluded · {row.exclusion}</p>}
      {row.population !== null && row.loans !== null && (
        <p className="subtle">
          {row.population} portfolios · {count(row.loans)} loans · Unknown principal{' '}
          {money(row.unknown_balance_cents)}
          {row.trivial ? ' · Trivial evaluation, K equals population' : ''}
        </p>
      )}
      {row.methods.map((m) => (
        <details key={m.ranking.method}>
          <summary>
            {label(m.ranking.method)} · {money(m.selected_loss_cents)} selected · Stability{' '}
            {percent(m.stability_pct)}
            {m.ranking.cutoff_tie ? ' · Tie at K' : ''}
          </summary>
          <p>
            <b>Review in rank order</b> {m.ranking.selected.join(' · ')}
          </p>
          {m.ranking.ordered.length > m.ranking.selected.length && (
            <p>
              <b>Below K</b> {m.ranking.ordered.slice(m.ranking.selected.length).join(' · ')}
            </p>
          )}
        </details>
      ))}
      {row.input_digest && <p className="subtle">Snapshot hash {row.input_digest}</p>}
    </div>
  )
}

function Results({ period, title, plan }: { period: Period; title: string; plan: BacktestPlan }) {
  const [focus, select] = useState(period.included[0] ?? period.years[0]?.snapshot)
  const selected = period.years.find((y) => y.snapshot === focus)
  const n = period.included.length
  return (
    <section className="panel pf-section bt-results">
      <div className="pf-line">
        <h2>{title}</h2>
        <span className="bt-count">
          {n} of {period.years.length} years included
        </span>
      </div>
      <p className="subtle">
        Common years · {period.included.map((x) => x.slice(0, 4)).join(', ') || 'None'} &nbsp; /
        &nbsp; Pooled signed total · {n ? money(period.pooled_total_cents) : 'Unavailable'}
      </p>
      {n > 0 ? (
        <div className="bt-metrics">
          {period.summaries.map((m) => (
            <div key={m.method}>
              <h3>{label(m.method)}</h3>
              <div>
                <strong>{percent(m.mean_capture_pct)}</strong> mean
              </div>
              <p>{percent(m.pooled_capture_pct)} pooled</p>
              <p>{money(m.pooled_selected_cents)} selected</p>
            </div>
          ))}
        </div>
      ) : (
        <p className="bt-excluded">
          Capture summaries unavailable. No common year has an eligible, positive denominator.
        </p>
      )}
      <h3>Annual capture · Top {plan.k}</h3>
      <p className="subtle">
        B − A is selected signed loss for {label(plan.method_b)} minus {label(plan.method_a)}.
        Overlap is the share of K selected by both.
      </p>
      <Grid
        title={title + ' annual capture'}
        headings={['December', ...methods.map(label), 'Total loss', 'B − A', 'Overlap', 'Coverage']}
      >
        {period.years.map((y) => (
          <tr key={y.snapshot} className={focus === y.snapshot ? 'bt-current' : ''}>
            <th scope="row">
              <button
                className="text-link"
                aria-label={'Inspect ' + month(y.snapshot)}
                aria-pressed={focus === y.snapshot}
                onClick={() => select(y.snapshot)}
              >
                {y.snapshot.slice(0, 4)}
              </button>
              {y.trivial && ' · Trivial'}
            </th>
            {y.methods.length ? (
              <>
                {y.methods.map((m) => (
                  <td key={m.ranking.method}>{percent(m.capture_pct)}</td>
                ))}
                <td>{money(y.total_loss_cents)}</td>
                <td>{money(y.difference_cents)}</td>
                <td>{percent(y.overlap_pct)}</td>
                <td>{percent(y.coverage_pct)}</td>
              </>
            ) : (
              <td colSpan={8} className="bt-excluded">
                Excluded · {y.exclusion}
              </td>
            )}
          </tr>
        ))}
      </Grid>
      {period.years
        .filter((y) => y.exclusion && y.methods.length)
        .map((y) => (
          <p className="bt-excluded" key={y.snapshot}>
            {month(y.snapshot)} excluded · {y.exclusion}
          </p>
        ))}
      <div className="pf-line">
        <h3>Frozen selections &amp; stability</h3>
        <label>
          Inspect year
          <select value={focus} onChange={(e) => select(e.target.value)}>
            {period.years.map((y) => (
              <option key={y.snapshot} value={y.snapshot}>
                {month(y.snapshot)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {selected && <AuditYear row={selected} />}
    </section>
  )
}

function Report({
  data,
  busy,
  advance,
}: {
  data: BacktestReport
  busy: boolean
  advance: (step: 'freeze' | 'holdout') => void
}) {
  const { plan: p, policy: r } = data
  return (
    <>
      <section className="bt-protocol panel pf-section">
        <div className="pf-line">
          <h2>
            {cohortNames[p.cohort]} · {p.first_year}
            {p.first_year !== p.last_year && '–' + p.last_year}
          </h2>
          <span>
            {!data.created_at
              ? 'Read-only preset'
              : data.holdout
                ? 'Holdout evaluated'
                : data.frozen_at
                  ? 'Protocol frozen'
                  : 'Protocol saved'}
          </span>
        </div>
        <p>
          {p.cohort === 'preceding_five'
            ? 'December Y uses Y−5 through Y−1'
            : p.cohort === 'pilot'
              ? '2007 vintage'
              : 'Vintages ' + p.first_vintage + '–' + p.last_vintage}{' '}
          · {p.dpd} DPD · Minimum {p.min_active} active · K = {p.k}
        </p>
        <p className="subtle">
          {r.dataset} · {releaseLabel(r.release)} · Performance cutoff {month(r.cutoff)} · Synthetic information
          cutoff {r.information_cutoff ? month(r.information_cutoff) : 'unverified'} ·{' '}
          {r.horizon_months} months of follow-up + {r.delay_months} month disclosure delay
        </p>
        <details>
          <summary>Protocol and calculation details</summary>
          <p>
            Seed {r.seed} · Protocol hash {data.protocol_hash}
          </p>
          <p>Engine {data.revision}</p>
          {data.created_at && (
            <p>
              Saved {data.created_at} {data.frozen_at && ' · Frozen ' + data.frozen_at}{' '}
              {data.evaluated_at && ' · Evaluated ' + data.evaluated_at}
            </p>
          )}
          <p>
            Annual capture divides selected signed loss by the disclosed loss of all distinct
            eligible portfolios that December. A nonpositive total leaves capture undefined. The
            mean gives each included year one vote. Pooled capture divides summed selected losses by
            summed totals over those same years.
          </p>
          <p>
            Coverage is the share of starting principal with a known outcome. Stability is the share
            of K retained from the previous December within the same period. It is unavailable
            across gaps. Trivial means the review budget covers the population.
          </p>
        </details>
        {data.created_at && p.holdout_start && (
          <div className="bt-gate pf-line">
            <div>
              <b>
                Holdout · {p.holdout_start}–{p.last_year}
              </b>
              <p className="subtle">
                {data.holdout
                  ? 'Evaluated once using the frozen protocol.'
                  : data.frozen_at
                    ? 'Settings locked. Held-out years have not been evaluated.'
                    : 'Inspect development results before freezing all settings.'}
              </p>
            </div>
            {!data.holdout && !viewer() && (
              <button
                disabled={busy}
                className="action"
                onClick={() => advance(data.frozen_at ? 'holdout' : 'freeze')}
              >
                {data.frozen_at ? <ArrowRight /> : <LockKeyhole />}
                {busy ? 'Working…' : data.frozen_at ? 'Evaluate holdout' : 'Freeze protocol'}
              </button>
            )}
          </div>
        )}
      </section>
      <Results title="Development" period={data.development} plan={p} />
      {data.holdout && <Results title="Holdout" period={data.holdout} plan={p} />}
    </>
  )
}

export default function Backtests() {
  const [params, navigate] = useSearchParams()
  const key = params.get('run') ?? 'preview'
  const [editing, edit] = useState(false)
  const client = useQueryClient()
  const catalog = useQuery({ queryKey: ['catalog'], queryFn: getCatalog })
  const local = !!catalog.data
  const saved = useQuery({
    queryKey: ['backtests'],
    queryFn: listBacktests,
    enabled: local,
    gcTime: 0,
    staleTime: 0,
  })
  const preset = key === 'preview' || key === 'pilot'
  const report = useQuery({
    queryKey: ['backtest', key],
    queryFn: () => getBacktest(key),
    enabled: local || preset,
    gcTime: 0,
    staleTime: 0,
  })
  const mutation = useMutation({
    mutationFn: (input: BacktestPlan | 'freeze' | 'holdout') =>
      typeof input === 'string' ? advanceBacktest(key, input) : saveBacktest(input),
    onSuccess: (data) => {
      client.setQueryData(['backtest', data.run_id], data)
      void client.invalidateQueries({ queryKey: ['backtests'] })
      edit(false)
      navigate({ run: data.run_id })
    },
  })
  const error = catalog.error ?? saved.error ?? mutation.error
  return (
    <div className="experiments pf bt">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">Backtests</span>
            <span className="badge">
              <FlaskConical size={14} />
              Synthetic demo
            </span>
          </div>
        </header>
        <main id="content" tabIndex={-1}>
          <div className="intro">
            <div>
              <h1>Historical backtests</h1>
              <p>
                Retrospective analysis · Inputs may be revised. Differences describe these synthetic
                years only.
              </p>
            </div>
            {local && !viewer() && !editing && (
              <button
                className="action"
                disabled={mutation.isPending}
                onClick={() => {
                  mutation.reset()
                  edit(true)
                }}
              >
                <Plus />
                New protocol
              </button>
            )}
          </div>
          {error && <p role="alert">{error.message}</p>}
          {editing && local ? (
            <ProtocolForm
              save={mutation.mutate}
              busy={mutation.isPending}
              cancel={() => {
                mutation.reset()
                edit(false)
              }}
            />
          ) : (
            <>
              <div className="bt-picker">
                <label>
                  View protocol
                  <select
                    disabled={mutation.isPending}
                    value={key}
                    onChange={(e) => {
                      mutation.reset()
                      navigate({ run: e.target.value })
                    }}
                  >
                    <option value="preview">Annual preview · 2004–2008</option>
                    <option value="pilot">Pilot · 2007 vintage</option>
                    {saved.data?.map((s) => (
                      <option value={s.run_id} key={s.run_id}>
                        {s.plan.first_year}–{s.plan.last_year} · {cohortNames[s.plan.cohort]} · K{' '}
                        {s.plan.k} · {s.run_id.slice(0, 6)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {!local && !preset && !catalog.isPending ? (
                <p role="alert">Saved protocols require a local demo session.</p>
              ) : report.error ? (
                <p role="alert">{report.error.message}</p>
              ) : report.data ? (
                <Report
                  key={key}
                  data={report.data}
                  busy={mutation.isPending}
                  advance={mutation.mutate}
                />
              ) : (
                <p role="status">Loading backtest…</p>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  )
}
