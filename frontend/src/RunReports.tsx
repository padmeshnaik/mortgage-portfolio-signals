import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowRightLeft, Download, TriangleAlert } from 'lucide-react'
import { historyComparison, type Artifact, type Experiment } from './api'
import { downloadReport } from './reportDownload'
import { labels, money, month, percent, releaseLabel } from './format'
import { runPath } from './experimentModel'
import './runReports.css'

const titles = { csv: 'Aggregate CSV', pdf: 'Printable PDF', json: 'Run manifest' }
export function Downloads({
  runId,
  other,
  csvOnly = false,
}: {
  runId: string
  other?: string
  csvOnly?: boolean
}) {
  const download = useMutation({
    mutationFn: (kind: Artifact['kind']) => downloadReport(runId, kind, other),
    retry: false,
  })
  return (
    <div className="report-downloads" aria-busy={download.isPending}>
      {!csvOnly && <strong>{other ? 'Export both runs' : 'Export saved run'}</strong>}
      {(['csv', 'pdf', 'json'] as const)
        .filter((kind) => !csvOnly || kind === 'csv')
        .map((kind) => (
          <button
            key={kind}
            className={csvOnly ? 'action' : 'report-file'}
            disabled={download.isPending}
            onClick={() => download.mutate(kind)}
          >
            <Download size={15} />
            {csvOnly ? 'Export aggregate CSV' : titles[kind]}
          </button>
        ))}
      {download.isPending && <span role="status">Preparing download…</span>}
      {download.error && (
        <span role="alert">Download unavailable. Check access and try again.</span>
      )}
    </div>
  )
}

export function RunPicker({ runs }: { runs: Experiment[] }) {
  const [pair, set] = useState([runs[1].run_id, runs[0].run_id])
  const a = runs.find((r) => r.run_id === pair[0]) ?? runs[0]
  const b = runs.find((r) => r.run_id === pair[1] && r !== a) ?? runs.find((r) => r !== a)!
  function pick(index: number, id: string) {
    const current = [a.run_id, b.run_id]
    if (current[1 - index] === id) current.reverse()
    else current[index] = id
    set(current)
  }
  return (
    <div className="report-picker">
      {[a, b].map((item, i) => (
        <label key={i}>
          Run {i ? 'B' : 'A'}
          <select
            aria-label={i ? 'Run B' : 'Run A'}
            value={item.run_id}
            onChange={(e) => pick(i, e.target.value)}
          >
            {runs.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.run_id.slice(0, 8)} · {month(r.parameters.snapshot_month)} · {r.parameters.dpd}{' '}
                DPD · Min {r.parameters.min_active} · K {r.parameters.k}
              </option>
            ))}
          </select>
        </label>
      ))}
      <Link className="action" to={runPath(a.run_id) + '?compare=' + b.run_id + '#comparison'}>
        <ArrowRightLeft />
        Compare runs
      </Link>
    </div>
  )
}

export function RunDifferences({ a, b }: { a: Experiment; b: Experiment }) {
  const result = useQuery({
    queryKey: ['history-comparison', a.run_id, b.run_id],
    queryFn: () => historyComparison(a.run_id, b.run_id),
    retry: false,
    gcTime: 0,
    staleTime: 0,
  })
  if (result.error)
    return (
      <p role="alert" className="compare-note">
        Comparison checks unavailable. Verify both runs before interpreting the results.
      </p>
    )
  if (!result.data)
    return (
      <p role="status" className="compare-note">
        Checking saved configurations…
      </p>
    )
  const {
    warnings,
    changes,
    overlap,
    denominator_a_cents: left,
    denominator_b_cents: right,
  } = result.data
  return (
    <div className="report-compare">
      <div className="report-totals">
        {[a, b].map((run, i) => (
          <div key={run.run_id}>
            <div>
              <b>
                {i ? 'B' : 'A'} · {run.run_id.slice(0, 8)}
              </b>{' '}
              {month(run.parameters.snapshot_month)} · K {run.parameters.k}
            </div>
            <p>
              Signed denominator <strong>{money(i ? right : left)}</strong>
            </p>
          </div>
        ))}
      </div>
      {!!warnings.length && (
        <div className="report-warnings" role="note">
          <div>
            <TriangleAlert size={16} />
            Read before comparing
          </div>
          <ul>
            {warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      {changes.length ? (
        <details open>
          <summary>Configuration and input changes ({changes.length})</summary>
          <table aria-label="Configuration changes">
            <thead>
              <tr>
                <th>Field</th>
                <th>A</th>
                <th>B</th>
              </tr>
            </thead>
            <tbody>
              {changes.map((c) => (
                <tr key={c.field}>
                  <th scope="row">{c.field}</th>
                  <td>{releaseLabel(c.a)}</td>
                  <td>{releaseLabel(c.b)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ) : (
        <p>No configuration or input changes.</p>
      )}
      <div className="scroll-table" role="region" aria-label="Shared selections" tabIndex={0}>
        <table aria-label="Selection overlap and signed losses">
          <thead>
            <tr>
              <th>Method</th>
              <th>Shared picks</th>
              <th>Share of A</th>
              <th>Share of B</th>
              <th>Loss · A</th>
              <th>Loss · B</th>
            </tr>
          </thead>
          <tbody>
            {overlap.map((o) => (
              <tr key={o.method_a}>
                <th scope="row">{labels[o.method_a]}</th>
                <td>{o.shared}</td>
                <td>{percent(o.share_a_pct)}</td>
                <td>{percent(o.share_b_pct)}</td>
                <td>
                  {money(
                    a.summaries.find((m) => m.method === o.method_a)?.selected_net_loss_cents ??
                      null,
                  )}
                </td>
                <td>
                  {money(
                    b.summaries.find((m) => m.method === o.method_b)?.selected_net_loss_cents ??
                      null,
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
