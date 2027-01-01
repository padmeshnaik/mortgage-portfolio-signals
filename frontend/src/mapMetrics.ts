import type { History, Method, Portfolio } from './api'
import { money, percent } from './format'

export const metrics = {
  count_rate: 'Count rate',
  balance_rate: 'Balance rate',
  behind_balance: 'Behind dollars',
  total_balance: 'Total balance',
  net_loss: 'Subsequent disclosed net loss',
  unknown_pct: 'Unknown balance percentage',
}
export type MapMetric = keyof typeof metrics
export const historical = (key: MapMetric) => key === 'net_loss' || key === 'unknown_pct'
export const metricKeys = Object.keys(metrics) as MapMetric[]
export const territoryNames: Record<string, string> = {
  AS: 'American Samoa',
  GU: 'Guam',
  MP: 'Northern Mariana Islands',
  PR: 'Puerto Rico',
  VI: 'U.S. Virgin Islands',
  UM: 'U.S. Minor Outlying Islands',
}

export type Region = {
  code: string
  portfolios: Portfolio[]
  loans: number
  values: Record<MapMetric, number | null>
}

// Null denotes unavailable observations. An absent state is excluded, never a zero.
export function aggregateStates(rows: Portfolio[], history?: History) {
  const groups = new Map<string, Portfolio[]>()
  for (const p of rows) {
    const group = groups.get(p.state) ?? []
    group.push(p)
    groups.set(p.state, group)
  }
  const regions = new Map<string, Region>()
  for (const [code, portfolios] of groups) {
    portfolios.sort((a, b) => a.vintage - b.vintage || a.portfolio_id.localeCompare(b.portfolio_id))
    const total = (field: 'loans' | 'behind_loans' | 'balance_cents' | 'behind_balance_cents') =>
      portfolios.reduce((sum, p) => sum + p[field], 0)
    const loans = total('loans'),
      balance = total('balance_cents'),
      behind = total('behind_balance_cents')
    function disclosed(values?: Record<string, number | null>) {
      let sum = 0
      for (const p of portfolios) {
        const cents = values?.[p.portfolio_id]
        if (cents == null) return null
        sum += cents
      }
      return sum
    }
    const unknown = disclosed(history?.portfolio_unknown_balance_cents)
    regions.set(code, {
      code,
      portfolios,
      loans,
      values: {
        count_rate: loans > 0 ? (100 * total('behind_loans')) / loans : null,
        balance_rate: balance > 0 ? (100 * behind) / balance : null,
        behind_balance: behind,
        total_balance: balance,
        net_loss: disclosed(history?.portfolio_loss_cents),
        unknown_pct: unknown === null || balance <= 0 ? null : (100 * unknown) / balance,
      },
    })
  }
  return regions
}

export function mapMethod(metric: MapMetric, active: Method): Method {
  return metric === 'net_loss' || metric === 'unknown_pct' ? active : metric
}

export function dollars(key: MapMetric) {
  return key === 'behind_balance' || key === 'total_balance' || key === 'net_loss'
}
export function displayValue(key: MapMetric, value: number | null | undefined) {
  if (value === undefined) return 'Excluded'
  if (value === null) return 'Unknown'
  if (!dollars(key)) return percent(value)
  return money(value) + (value < 0 && key === 'net_loss' ? ' net gain' : '')
}

export type Swatch = { color: string; label: string }

export function mapScale(key: MapMetric, regions: Map<string, Region>) {
  const signed = key === 'net_loss'
  const values = Array.from(regions.values(), (r) => r.values[key] ?? 0)
  const max = Math.max(0, ...values)
  const colors = signed
    ? ['#ffd49d', '#ef9451', '#cc562c', '#8a281e']
    : ['#b4e6df', '#5abcb3', '#157e80', '#11445e']
  const step = max / 4
  const power = 10 ** Math.floor(Math.log10(step || 1))
  const size = Math.max(dollars(key) ? 1 : 0.01, Math.ceil(step / power) * power)
  const unit = (n: number) => (dollars(key) ? money(n, true) : Number(n.toFixed(2)) + '%')
  const zero = { color: '#fff7db', label: dollars(key) ? '$0' : '0%' }
  const gain = { color: '#246699', label: 'Net gain (< $0)' }
  const unknown = { color: 'pattern', label: 'Unknown' }
  const excluded = { color: '#dce3eb', label: 'Excluded' }
  const bands = colors.map((color, i) => ({
    color,
    label: i === 3 ? '> ' + unit(3 * size) : '> ' + unit(i * size) + ' – ' + unit((i + 1) * size),
  }))
  const legend = [
    ...(signed ? [gain] : []),
    zero,
    ...(max > 0 ? bands.filter((_, i) => i * size < max) : []),
    unknown,
    excluded,
  ]
  function fill(value: number | null | undefined) {
    if (value === undefined) return excluded.color
    if (value === null) return unknown.color
    if (value < 0) return gain.color
    if (value === 0) return zero.color
    return bands.find((_, i) => value <= (i + 1) * size)?.color ?? colors[3]
  }
  return { legend, fill }
}
