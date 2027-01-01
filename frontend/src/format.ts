import type { Method, Portfolio } from './api'

export const labels: Record<Method, string> = {
  count_rate: 'Count rate',
  balance_rate: 'Balance rate',
  behind_balance: 'Behind balance',
  total_balance: 'Total balance',
}
export const stateNames: Record<string, string> = {
  AK: 'Alaska',
  AL: 'Alabama',
  AZ: 'Arizona',
  CA: 'California',
  CO: 'Colorado',
  FL: 'Florida',
  GA: 'Georgia',
  HI: 'Hawaii',
  IL: 'Illinois',
  MA: 'Massachusetts',
  NJ: 'New Jersey',
  NY: 'New York',
  PR: 'Puerto Rico',
  TX: 'Texas',
  VA: 'Virginia',
  WA: 'Washington',
}
export const count = (value: number) => value.toLocaleString('en-US')

export function money(cents: number | null, compact = false) {
  if (cents === null) return 'Unknown'
  if (!Number.isSafeInteger(cents)) throw new RangeError('Expected safe integer cents')
  const amount = Math.abs(cents)
  const prefix = cents < 0 ? '-$' : '$'
  if (compact && amount >= 100_000_000) return prefix + (amount / 100_000_000).toFixed(2) + 'M'
  if (compact && amount >= 100_000) return prefix + (amount / 100_000).toFixed(2) + 'K'
  return prefix + count(Math.floor(amount / 100)) + '.' + String(amount % 100).padStart(2, '0')
}

export const percent = (pct: number | null) => (pct === null ? 'Unavailable' : pct.toFixed(2) + '%')
export const rate = (fraction: number) => percent(fraction * 100)
export const month = (yyyymm: string) =>
  new Date(+yyyymm.slice(0, 4), +yyyymm.slice(4) - 1, 1).toLocaleString('en-US', {
    month: 'short',
    year: 'numeric',
  })

export function score(p: Portfolio, method: Method) {
  if (method === 'count_rate' || method === 'balance_rate') return rate(p[method])
  return money(method === 'behind_balance' ? p.behind_balance_cents : p.balance_cents, true)
}

// The immutable release ID remains part of API payloads and reproducibility checks.
export function releaseLabel(value: string) {
  return value === 'risklens-synthetic-v1' ? 'Synthetic release v1' : value
}
