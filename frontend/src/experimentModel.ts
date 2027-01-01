import type { Catalog, Settings, Experiment, Preset, Method } from './api'
import { labels } from './format'

export function validSettings(c: Catalog, p: Settings) {
  return (
    c.dataset_versions.includes(p.dataset_version) &&
    c.vintages.includes(p.vintage) &&
    c.snapshots.includes(p.snapshot_month) &&
    c.horizons.includes(p.horizon_months) &&
    Object.hasOwn(c.dpd_to_bucket, p.dpd) &&
    c.min_active_choices.includes(p.min_active) &&
    c.k_choices.includes(p.k)
  )
}

export function active(status: Experiment['status']) {
  return status === 'running' || status === 'queued'
}

export function pollDelay(count: number) {
  return Math.min(8000, 1000 * 2 ** Math.min(3, Math.max(0, count - 1)))
}

export const dateTime = (timestamp: string) =>
  new Date(timestamp).toLocaleString('en-US', {
    dateStyle: 'medium',
    timeStyle: 'medium',
  })

export const runPath = (id: string) => '/experiments/' + encodeURIComponent(id)

export const failures: Record<string, string> = {
  deadline_exceeded: 'The run exceeded its time limit. Try again when the queue is quieter.',
  worker_interrupted:
    'The worker stopped during both attempts. Check worker health before retrying.',
  delivery_exhausted: 'The queue could not deliver this run. Check the broker and dispatcher.',
  computation_failed: 'Calculation or validation failed. No partial results were published.',
}

export function presetPreview(preset: Preset, k: number): Experiment {
  const {
    run_id,
    release,
    result_hash,
    created_at,
    finished_at,
    vintage,
    snapshot_month,
    horizon_months,
    dpd,
    min_active,
    portfolios,
    orders,
  } = preset
  const all = Object.values(portfolios)
  if (!Number.isInteger(k) || k < 1 || k > all.length) throw new Error('Invalid preview budget.')
  const total = all.reduce<number | null>(
    (sum, p) => (sum === null || p.net_loss_cents === null ? null : sum + p.net_loss_cents),
    0,
  )
  const summaries = (Object.keys(labels) as Method[]).flatMap((method) => {
    const selected = orders[method].slice(0, k).map((id) => portfolios[id])
    if (selected.length !== k || total === null) return []
    const exposure = selected.reduce((sum, p) => sum + p.balance_cents, 0)
    const unknown = selected.reduce((sum, p) => sum + p.unknown_balance_cents, 0)
    const loss = selected.reduce((sum, p) => sum + p.net_loss_cents!, 0)
    return [
      {
        method,
        selected_net_loss_cents: loss,
        selected_unknown_balance_cents: unknown,
        selected_unknown_balance_pct: (100 * unknown) / exposure,
        selected_unknown_loans: selected.reduce((sum, p) => sum + p.unknown_loans, 0),
        capture_pct: total > 0 ? (100 * loss) / total : null,
        capture_unavailable_reason: total > 0 ? null : 'total disclosed net loss is nonpositive',
      },
    ]
  })
  return {
    availability: preset.availability,
    run_id,
    release,
    result_hash,
    created_at,
    finished_at,
    parameters: {
      dataset_version: release,
      vintage,
      snapshot_month,
      horizon_months,
      dpd,
      min_active,
      k,
    },
    progress: {},
    attempts: 0,
    failure: null,
    status: 'completed',
    summaries,
  }
}
