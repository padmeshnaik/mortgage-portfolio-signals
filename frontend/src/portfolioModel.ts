import type { Method, PortfolioFilters } from './api'
import { labels } from './format'

export const methods = Object.keys(labels) as Method[]
export const sorts: Record<NonNullable<PortfolioFilters['sort']>, string> = {
  rank: 'Method rank',
  portfolio_id: 'Portfolio ID',
  loans: 'Loans (N)',
  behind_loans: 'Behind (D)',
  balance_cents: 'Balance (B)',
  behind_balance_cents: 'Affected (U)',
  count_rate: 'Count rate',
  balance_rate: 'Balance rate',
  net_loss_cents: 'Disclosed loss',
  unknown_loans: 'Unknown loans',
  unknown_balance_cents: 'Unknown balance',
  coverage: 'Coverage',
}

const outcomeOnly = new Set([
  'net_loss_cents',
  'unknown_loans',
  'unknown_balance_cents',
  'coverage',
])
export function allowedSorts(view: string) {
  return Object.entries(sorts).filter(([key]) => view === 'outcomes' || !outcomeOnly.has(key))
}

export function safePortfolioQuery(input: URLSearchParams) {
  const query = new URLSearchParams(input)
  const view = query.get('view') ?? 'snapshot'
  if (!['snapshot', 'ranks', 'outcomes'].includes(view) || query.getAll('view').length > 1)
    query.delete('view')
  const sort = query.get('sort')
  if (
    query.getAll('sort').length > 1 ||
    (sort !== null && !allowedSorts(query.get('view') ?? 'snapshot').some(([key]) => key === sort))
  ) {
    query.delete('sort')
    query.delete('direction')
    query.delete('page')
  }
  if (
    !['asc', 'desc'].includes(query.get('direction') ?? 'asc') ||
    query.getAll('direction').length > 1
  ) {
    query.delete('direction')
    query.delete('page')
  }
  return query
}

export function portfoliosPath(runId: string, portfolioId?: string) {
  return (
    '/runs/' +
    encodeURIComponent(runId) +
    '/portfolios' +
    (portfolioId ? '/' + encodeURIComponent(portfolioId) : '')
  )
}

export function dollarInput(cents: string | null) {
  if (!cents || !/^\d+$/.test(cents)) return ''
  return cents.padStart(3, '0').slice(0, -2) + '.' + cents.padStart(3, '0').slice(-2)
}

export function asCents(value: string) {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value))
    throw new Error('Use nonnegative dollar amounts with up to two decimal places.')
  const [whole, part = ''] = value.split('.')
  const cents = Number(whole + part.padEnd(2, '0'))
  if (!Number.isSafeInteger(cents)) throw new Error('This balance is too large.')
  return cents
}

export function readFilters(data: FormData) {
  const params = new URLSearchParams()
  for (const [field, value] of data) {
    const token = String(value).trim()
    if (!token) continue
    params.set(field, field.endsWith('_cents') ? String(asCents(token)) : token)
  }
  for (const suffix of ['rate_pct', 'balance_cents']) {
    const low = params.get('min_' + suffix)
    const high = params.get('max_' + suffix)
    if (low && high && Number(low) > Number(high))
      throw new Error('Minimum values must not exceed maximum values.')
  }
  return params
}
