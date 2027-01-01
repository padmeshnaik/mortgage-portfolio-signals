import { TimingNotice } from './Availability'
import { useEffect, useRef } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Copy, Plus } from 'lucide-react'
import type { Experiment } from './api'
import { viewer } from './api'
import { Downloads, RunDifferences, RunPicker } from './RunReports'
import { dateTime, active, failures, runPath } from './experimentModel'
import { percent, money, month, labels, releaseLabel } from './format'

function Status({ run }: { run: Experiment }) {
  return <span className={'run-status ' + run.status}>{run.status}</span>
}

function description(run: Experiment) {
  const p = run.parameters
  return month(p.snapshot_month) + ' · ' + p.dpd + ' DPD · Min ' + p.min_active + ' · K = ' + p.k
}

export function RunList({ runs, readOnly = false }: { runs: Experiment[]; readOnly?: boolean }) {
  const completed = runs.filter((r) => r.status === 'completed')
  return (
    <>
      <div className="intro">
        <div>
          <h1>{readOnly ? 'Preset experiments' : 'Experiments'}</h1>
          <p>
            {readOnly
              ? 'Explore frozen synthetic rankings and historical results.'
              : 'Return to runs started in this browser session. Active runs update automatically.'}
          </p>
        </div>
        {!viewer() && (
          <Link className="action" to="/simulate">
            <Plus />
            {readOnly ? 'Explore presets' : 'New simulation'}
          </Link>
        )}
      </div>
      {!runs.length ? (
        <div className="panel notice">
          {readOnly
            ? 'No presets are available.'
            : 'No experiments yet. Start a simulation to see your results here.'}
        </div>
      ) : (
        <section className="panel run-list">
          <div className="table-title">
            <h2>
              {readOnly ? 'Saved presets' : 'Run history'} <span>{runs.length}</span>
            </h2>
          </div>
          {completed.length > 1 && <RunPicker runs={completed} />}
          <ul>
            {runs.map((r) => {
              const path = runPath(r.run_id)
              return (
                <li key={r.run_id}>
                  <div>
                    <Link className="text-link" to={path}>
                      Run {r.run_id.slice(0, 8)}
                    </Link>
                    <p className="subtle">{dateTime(r.created_at)}</p>
                  </div>
                  <Status run={r} />
                  <div>
                    {description(r)}
                    {r.availability?.legacy_exception && (
                      <p className="subtle">Legacy exception · Retrospective only</p>
                    )}
                    <p className="subtle">
                      {r.parameters.vintage} vintage · {r.parameters.horizon_months} months
                    </p>
                  </div>
                  <div className="run-links">
                    {r.status === 'completed' && (
                      <Link className="text-link" to={'/runs/' + r.run_id + '/compare'}>
                        Compare methods
                      </Link>
                    )}
                    {!readOnly && !viewer() && (
                      <Link className="text-link" to={'/simulate?clone=' + r.run_id}>
                        Clone settings
                      </Link>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </>
  )
}

const phases = ['cohort', 'ranking', 'outcomes', 'evaluation', 'publication']

export function RunDetails({ run, readOnly = false }: { run: Experiment; readOnly?: boolean }) {
  const p = run.parameters
  return (
    <>
      <Link className="text-link back" to="/experiments">
        <ArrowLeft size={15} /> All experiments
      </Link>
      <div className="intro">
        <div>
          <div className="flex items-center gap-3 flex-wrap">
            <h1>Run {run.run_id.slice(0, 8)}</h1>
            <div role="status">
              <Status run={run} />
            </div>
          </div>
          <p>{description(run)}</p>
          {(run.status === 'completed' || run.status === 'failed') && (
            <Link className="text-link" to={'/runs/' + run.run_id + '/quality'}>
              Run quality →
            </Link>
          )}
          {run.status === 'completed' && (
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              <Link className="text-link" to={'/runs/' + run.run_id + '/portfolios'}>
                Browse frozen portfolios →
              </Link>
              <Link className="text-link" to={'/runs/' + run.run_id + '/compare'}>
                Compare review budgets →
              </Link>
            </div>
          )}
        </div>
        {!readOnly && !viewer() && (
          <Link className="action" to={'/simulate?clone=' + run.run_id}>
            <Copy />
            Clone settings
          </Link>
        )}
      </div>
      {run.status === 'failed' && (
        <p className="panel notice" role="alert">
          {failures[run.failure ?? ''] ?? 'The experiment failed before publication.'}{' '}
          {run.failure && <code>{run.failure}</code>}
        </p>
      )}
      {run.status === 'cancelled' && (
        <p className="panel notice">
          This run was cancelled before publication. No results are available.
        </p>
      )}
      <section className="panel metadata">
        <h2>Run parameters</h2>
        <dl>
          {!readOnly && (
            <div>
              <dt>Dataset</dt>
              <dd>{p.dataset_version}</dd>
            </div>
          )}
          <div>
            <dt>Release</dt>
            <dd>{releaseLabel(run.release)}</dd>
          </div>
          <div>
            <dt>Vintage</dt>
            <dd>{p.vintage}</dd>
          </div>
          <div>
            <dt>Snapshot</dt>
            <dd>{month(p.snapshot_month)}</dd>
          </div>
          <div>
            <dt>Horizon</dt>
            <dd>{p.horizon_months} months</dd>
          </div>
          <div>
            <dt>Delinquency</dt>
            <dd>{p.dpd} DPD</dd>
          </div>
          <div>
            <dt>Minimum active loans</dt>
            <dd>{p.min_active}</dd>
          </div>
          <div>
            <dt>Review budget</dt>
            <dd>
              {p.k} {p.k === 1 ? 'portfolio' : 'portfolios'}
            </dd>
          </div>
          <div>
            <dt>Created</dt>
            <dd>{dateTime(run.created_at)}</dd>
          </div>
          <div>
            <dt>Finished</dt>
            <dd>{run.finished_at ? dateTime(run.finished_at) : 'Pending'}</dd>
          </div>
          <div className="span-two">
            <dt>Run ID</dt>
            <dd>
              <code>{run.run_id}</code>
            </dd>
          </div>
          <div className="span-all">
            <dt>{readOnly ? 'Preset result hash' : 'Result hash'}</dt>
            <dd>
              <code>
                {run.result_hash ??
                  (active(run.status) ? 'Pending publication' : 'No published result')}
              </code>
            </dd>
          </div>
        </dl>
        {!readOnly && (
          <div className="phases">
            <h3>Progress · {run.attempts === 0 ? 'Awaiting worker' : 'Attempt ' + run.attempts}</h3>
            <div>
              {phases.map((phase) => {
                const value = run.progress[phase] ?? 0
                return (
                  <label key={phase}>
                    {phase} <span>{value}%</span>
                    <progress max={100} value={value} />
                  </label>
                )
              })}
            </div>
            {active(run.status) && (
              <p className="subtle">
                You can leave this page and return from Experiments while the run continues.
              </p>
            )}
          </div>
        )}
      </section>
    </>
  )
}

export function Results({
  run,
  other,
  preview = false,
}: {
  run: Experiment
  other?: Experiment
  preview?: boolean
}) {
  const [search, setSearch] = useSearchParams()
  const { hash } = useLocation()
  const section = useRef<HTMLElement>(null)
  useEffect(() => {
    if (hash === '#comparison') section.current?.scrollIntoView?.()
  }, [hash, run.run_id])
  const compare = other?.status === 'completed'
  const reason = run.summaries.find((s) => s.capture_pct === null)?.capture_unavailable_reason
  return (
    <section id="comparison" className="panel results" ref={section}>
      <TimingNotice policy={run.availability} />
      {other?.availability && (
        <div>
          Comparison run {other.run_id.slice(0, 8)}
          <TimingNotice policy={other.availability} />
        </div>
      )}
      <div className="table-title">
        <div>
          <h2>Method comparison</h2>
          <p className="subtle">
            Captured is the share of disclosed net loss in the{' '}
            {run.parameters.k === 1 ? 'top portfolio' : 'top ' + run.parameters.k + ' portfolios'}{' '}
            for each method.
          </p>
        </div>
        {search.has('compare') && (
          <button
            className="text-link"
            onClick={() => {
              search.delete('compare')
              setSearch(search)
            }}
          >
            Remove comparison
          </button>
        )}
      </div>
      {other && (
        <p className="compare-note">
          Comparing capture with{' '}
          <Link className="text-link" to={runPath(other.run_id)}>
            run {other.run_id.slice(0, 8)}
          </Link>{' '}
          ({description(other)}).{' '}
          {compare
            ? 'Each run uses its own eligible population.'
            : 'Only completed runs have results.'}
        </p>
      )}
      {compare && !preview && <RunDifferences a={run} b={other} />}
      {preview && (
        <p className="compare-note">
          This K is a local preview. Restore the saved budget for comparison checks and prebuilt
          downloads.
        </p>
      )}
      {run.summaries.length === 0 ? (
        <p className="notice">Comparison unavailable because outcomes are incomplete.</p>
      ) : (
        <div className="scroll-table" tabIndex={0} role="region" aria-label="Method results">
          <table aria-label="Method comparison">
            <thead>
              <tr>
                <th>Method</th>
                <th>Captured</th>
                {compare && <th>Captured · {other.run_id.slice(0, 8)}</th>}
                <th>Selected net loss</th>
                <th>Unknown balance</th>
                <th>Unknown share</th>
                <th>Unknown loans</th>
              </tr>
            </thead>
            <tbody>
              {run.summaries.map((s) => (
                <tr key={s.method}>
                  <th scope="row">{labels[s.method]}</th>
                  <td className="score">{percent(s.capture_pct)}</td>
                  {compare && (
                    <td>
                      {percent(
                        other.summaries.find((row) => row.method === s.method)?.capture_pct ?? null,
                      )}
                    </td>
                  )}
                  <td>{money(s.selected_net_loss_cents)}</td>
                  <td>{money(s.selected_unknown_balance_cents)}</td>
                  <td>{percent(s.selected_unknown_balance_pct)}</td>
                  <td>{s.selected_unknown_loans}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {reason && <p className="compare-note">Capture unavailable because {reason}.</p>}
      {!preview && (!search.has('compare') || compare) && (
        <Downloads runId={run.run_id} other={other?.run_id} />
      )}
    </section>
  )
}
