import { TimingNotice } from './Availability'
import { useEffect, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, FlaskConical, Play } from 'lucide-react'
import { Navigation } from './Dashboard'
import {
  getQuality,
  runQualityExample,
  type Method,
  type QualityCheck,
  type QualityReport,
} from './api'
import { getFrozenUniverse, ranking } from './disagreementModel'
import { methods, portfoliosPath } from './portfolioModel'
import { count, labels, money, month, score, releaseLabel } from './format'
import { LoanPicker } from './Loans'
import { canResearch } from './api'
import './quality.css'

const origins = {
  publication: 'Checked at publication',
  replay: 'Verified synthetic replay',
  rejected: 'Publication blocked',
  unavailable: 'Evidence unavailable',
}
const names: Record<string, string> = {
  counts: 'N ≥ D ≥ 0',
  balances: 'B ≥ U ≥ 0',
  unique_top_k: 'Exactly K unique picks',
  unique_loan_ids: 'Unique loan IDs',
  denominator: 'Shared loss denominator',
  ranking_inputs: 'Snapshot-only ranking',
  qualifying_missing: 'Missing qualifying amounts',
  defects: 'Defect date with amount',
  reporting_differences: 'Report vs effective month',
}
const title = (key: string) =>
  names[key] ?? key[0].toUpperCase() + key.slice(1).replaceAll('_', ' ')
function amount(value: number | null | undefined, unit: QualityCheck['unit']) {
  if (value == null) return '—'
  return unit === 'cents' ? money(value) : count(value)
}

function Registry({ rows }: { rows: QualityCheck[] }) {
  const [phase, setPhase] = useState('')
  const [status, setStatus] = useState('')
  const executed = (r: QualityCheck) => r.status === 'passed' || r.status === 'failed'
  const shown = rows.filter(
    (r) =>
      (!phase || phase === r.phase) &&
      (!status || (status === 'executed' ? executed(r) : r.status === status)),
  )
  return (
    <section className="panel pf-section">
      <h2>Validation registry</h2>
      <p className="subtle">
        Executed checks include passes and failures. Every blocking check must pass for publication.
        Informational counts describe the cohort. A dash means no measurement.
      </p>
      <div className="qa-controls">
        <label>
          Phase
          <select value={phase} onChange={(e) => setPhase(e.target.value)}>
            <option value="">All phases</option>
            {[...new Set(rows.map((r) => r.phase))].map((p) => (
              <option key={p} value={p}>
                {title(p)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Check status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {['executed', 'passed', 'failed', 'skipped', 'unavailable'].map((s) => (
              <option key={s} value={s}>
                {title(s)}
              </option>
            ))}
          </select>
        </label>
        <span role="status">
          {shown.length} of {rows.length} checks
        </span>
      </div>
      {shown.length ? (
        <div className="scroll-table" role="region" tabIndex={0} aria-label="Quality evidence">
          <table aria-label="Validation registry">
            <thead>
              <tr>
                <th>Rule · version</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Count</th>
                <th>Numerator</th>
                <th>Denominator</th>
                <th>Explanation</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.name}>
                  <th scope="row">
                    {title(row.name)}
                    <small>
                      {title(row.phase)} · v{row.rule_version}
                    </small>
                  </th>
                  <td>{title(row.severity)}</td>
                  <td>
                    <span className={'qa-state qa-' + row.status}>{title(row.status)}</span>
                  </td>
                  <td>{amount(row.count, 'rows')}</td>
                  <td>{amount(row.numerator, row.unit)}</td>
                  <td>{amount(row.denominator, row.unit)}</td>
                  <td>{row.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="subtle">No checks match these filters.</p>
      )}
      <p className="subtle">
        A skipped rule does not apply or lacks a prerequisite. Unavailable means evidence was never
        collected or the source lacks that field. For monetary rows, Count is the number of loans
        and the two amounts are shown in dollars.
      </p>
    </section>
  )
}

const formulas: Record<Method, string> = {
  count_rate: 'D / N',
  balance_rate: 'U / B',
  behind_balance: 'U',
  total_balance: 'B',
}

function Trace({ data }: { data: QualityReport }) {
  const [method, setMethod] = useState<Method>('balance_rate')
  const [rank, setRank] = useState(1)
  const universe = useQuery({
    queryKey: ['quality-trace', data.run_id],
    queryFn: () => getFrozenUniverse(data.run_id),
    retry: false,
    gcTime: 0,
    staleTime: 0,
  })
  const ctx = data.context
  if (!ctx) return null
  const rows = universe.data?.rows.toSorted(
    (p, q) => ranking(p, method).rank - ranking(q, method).rank,
  )
  const p = rows?.[rank - 1]
  return (
    <section className="panel pf-section qa-trace">
      <h2>Trace a frozen rank</h2>
      <p className="subtle">
        Inspect the snapshot inputs behind a score. The review budget remains {ctx.k}.
      </p>
      {universe.isPending ? (
        <p role="status">Loading frozen ranks…</p>
      ) : universe.error || !p || universe.data?.context.snapshot_month !== data.snapshot_month ? (
        <p role="alert">Rank evidence unavailable for this run.</p>
      ) : (
        <>
          <div className="qa-controls">
            <label>
              Ranking method
              <select value={method} onChange={(e) => setMethod(e.target.value as Method)}>
                {methods.map((m) => (
                  <option key={m} value={m}>
                    {labels[m]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Frozen rank
              <select value={rank} onChange={(e) => setRank(+e.target.value)}>
                {rows?.map((row, i) => (
                  <option key={row.portfolio_id} value={i + 1}>
                    #{i + 1} · {row.portfolio_id}
                  </option>
                ))}
              </select>
            </label>
            <Link className="text-link" to={portfoliosPath(data.run_id, p.portfolio_id)}>
              Explore portfolio →
            </Link>
          </div>
          <div className="pf-scope" aria-live="polite">
            <strong>
              #{rank} · {p.portfolio_id}
            </strong>
            <span>
              {labels[method]} · {formulas[method]} = {score(p, method)}
            </span>
            <span>
              {ranking(p, method).selected ? 'Selected' : 'Outside review budget'} · {ctx.dpd} DPD
            </span>
          </div>
          <dl className="pf-metrics">
            <div>
              <dt>Active loans · N</dt>
              <dd>{count(p.loans)}</dd>
            </div>
            <div>
              <dt>Behind loans · D</dt>
              <dd>{count(p.behind_loans)}</dd>
            </div>
            <div>
              <dt>Starting balance · B</dt>
              <dd>{money(p.balance_cents)}</dd>
            </div>
            <div>
              <dt>Affected balance · U</dt>
              <dd>{money(p.behind_balance_cents)}</dd>
            </div>
          </dl>
          {ctx.experiment && !canResearch() ? (
            <p className="subtle">
              This view permits aggregate evidence only. Analyst access is required for owned
              experiment histories.
            </p>
          ) : (
            <LoanPicker key={p.portfolio_id} runId={data.run_id} portfolioId={p.portfolio_id} />
          )}
        </>
      )}
    </section>
  )
}

function Example() {
  const sample = useMutation({ mutationFn: runQualityExample, retry: false })
  const failed = sample.data?.filter((c) => c.severity === 'blocking' && c.status === 'failed')
  return (
    <section className="panel pf-section qa-example">
      <div>
        <h2>Synthetic invalid-data example</h2>
        <p className="subtle">
          A separate fixture reports two behind loans in a portfolio of one. Run the publication
          checks without saving the fixture or changing this run.
        </p>
      </div>
      <button className="pf-secondary" disabled={sample.isPending} onClick={() => sample.mutate()}>
        <Play size={15} />
        {sample.isPending ? 'Checking…' : 'Run invalid example'}
      </button>
      {sample.isError ? (
        <p role="alert">The example could not run.</p>
      ) : (
        failed && (
          <div role="status">
            {failed.length ? (
              <>
                <strong>Publication blocked · synthetic example</strong>
                <ul>
                  {failed.map((c) => (
                    <li key={c.name}>
                      {title(c.name)} · {c.explanation}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              'No blocking failure returned.'
            )}
          </div>
        )
      )}
    </section>
  )
}

function Report({ data }: { data: QualityReport }) {
  const rows = data.checks
  const failed = rows.filter((r) => r.status === 'failed')
  const passed = rows.filter((r) => r.status === 'passed')
  const ctx = data.context
  return (
    <>
      <div className="intro">
        <div>
          <h1>Run quality</h1>
          <p>
            {origins[data.origin]} · {releaseLabel(data.release)}
            {!ctx?.availability && ' · Performance cutoff ' + month(data.cutoff_month)}
          </p>
          <TimingNotice policy={ctx?.availability} />
        </div>
        {ctx && (
          <a className="pf-secondary" href="#trace">
            Trace a rank ↓
          </a>
        )}
      </div>
      <section className="panel pf-section qa-summary">
        <dl className="pf-metrics">
          <div>
            <dt>Executed</dt>
            <dd>
              {passed.length + failed.length} of {rows.length}
            </dd>
          </div>
          <div>
            <dt>Failed</dt>
            <dd>
              {failed.length}{' '}
              <small>· {failed.filter((c) => c.severity === 'blocking').length} blocking</small>
            </dd>
          </div>
          <div>
            <dt>Skipped</dt>
            <dd>{rows.filter((c) => c.status === 'skipped').length}</dd>
          </div>
          <div>
            <dt>Unavailable</dt>
            <dd>{rows.filter((c) => c.status === 'unavailable').length}</dd>
          </div>
        </dl>
        <details open>
          <summary>Source and reproducibility</summary>
          <dl className="qa-source">
            <dt>Run ID</dt>
            <dd>{data.run_id}</dd>
            <dt>Input layout</dt>
            <dd>
              {data.schema_version
                ? 'v' + data.schema_version + ' · YYYYMM · integer cents · synthetic string IDs'
                : 'Unavailable'}
            </dd>
            <dt>Snapshot digest</dt>
            <dd>{data.input_digest ?? 'Unavailable'}</dd>
            <dt>Dataset checksum</dt>
            <dd>{data.dataset_checksum ?? 'Unavailable'}</dd>
            <dt>Code revision</dt>
            <dd>{data.source_revision ?? 'Unavailable'}</dd>
          </dl>
        </details>
        {data.origin === 'replay' && (
          <p className="subtle">
            These checks ran on a synthetic replay matched to the saved input and result hashes.
          </p>
        )}
        {data.origin === 'unavailable' && (
          <p className="subtle">
            This run has no saved validation evidence. No passes are inferred.
          </p>
        )}
      </section>
      <div className="pf-scope">
        <strong>Follow-up coverage</strong>
        <p>
          A year-end observation confirms only that month. The horizon check uses the final month
          {ctx ? ' (' + month(ctx.outcome_end) + ')' : ''} or an in-window exit. Uninterrupted
          reporting requires a record in every month. Early exits can shorten histories.
        </p>
      </div>
      <Example />
      <Registry rows={rows} />
      {ctx && (
        <div id="trace">
          <Trace data={data} />
        </div>
      )}
    </>
  )
}

export default function Quality() {
  const { runId = '' } = useParams()
  const result = useQuery({
    queryKey: ['quality', runId],
    queryFn: () => getQuality(runId),
    gcTime: 0,
    staleTime: 0,
    retry: false,
  })
  const data = result.data
  useEffect(() => {
    document.getElementById('content')?.focus()
  }, [runId])
  return (
    <div className="experiments pf qa">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">Validation</span>
            <span className="badge">
              <FlaskConical size={14} />
              Synthetic demo
            </span>
          </div>
          {data && (
            <div className="context">
              <div>
                Run <b>{runId.slice(0, 8)}</b>
              </div>
              <div>
                Snapshot <b>{month(data.snapshot_month)}</b>
              </div>
            </div>
          )}
        </header>
        <main id="content" tabIndex={-1}>
          <Link
            className="text-link back"
            to={
              !data
                ? '/'
                : data.context?.experiment === false
                  ? '/runs/' + runId + '/compare'
                  : '/experiments/' + runId
            }
          >
            <ArrowLeft size={15} />
            {!data
              ? 'Back to dashboard'
              : data.context?.experiment === false
                ? 'Back to comparison'
                : 'Back to experiment'}
          </Link>
          {result.isPending ? (
            <p className="panel notice" role="status">
              Loading quality checks…
            </p>
          ) : result.error ? (
            <div className="panel notice" role="alert">
              {result.error.message}
              <button className="text-link" onClick={() => result.refetch()}>
                Try again
              </button>
            </div>
          ) : (
            <Report key={runId} data={result.data} />
          )}
        </main>
      </div>
    </div>
  )
}
