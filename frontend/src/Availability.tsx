import type { Run } from './api'
import { month } from './format'

const date = (value: string | null) => (value ? month(value) : 'unverified')

export function TimingNotice({ policy }: { policy: Run['availability'] }) {
  if (!policy) return null
  if (policy.legacy_exception) {
    return (
      <p className="my-2 border-l-4 border-amber-600 bg-amber-50 px-3 py-2 text-sm text-amber-950">
        Legacy exception · Retrospective only. Disclosure requires {date(policy.required_through)},
        beyond the {date(policy.performance_cutoff)} performance cutoff.
      </p>
    )
  }
  return (
    <p className="subtle my-2">
      Performance cutoff {date(policy.performance_cutoff)} · Disclosure required through{' '}
      {date(policy.required_through)} ·{' '}
      {policy.mode === 'synthetic_as_of'
        ? 'Synthetic information cutoff ' + date(policy.information_cutoff)
        : 'Retrospective compatibility · Historical availability unverified'}
    </p>
  )
}
