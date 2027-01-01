import { getPortfolioView, type PortfolioContext, type Method, type PortfolioRow } from './api'
import { methods } from './portfolioModel'

export type FrozenUniverse = {
  context: PortfolioContext
  rows: PortfolioRow[]
}

export function ranking(row: PortfolioRow, method: Method) {
  const rank = row.ranks.find((r) => r.method === method)
  if (!rank) throw new Error('Missing frozen rank.')
  return rank
}

export function validateUniverse({ context, rows }: FrozenUniverse) {
  const { population, k } = context
  if (
    !Number.isInteger(k) ||
    k < 1 ||
    k > population ||
    rows.length !== population ||
    new Set(rows.map((p) => p.portfolio_id)).size !== population
  )
    throw new Error('Incomplete portfolio universe.')
  for (const method of methods) {
    const ranks = new Set<number>()
    for (const row of rows) {
      const r = ranking(row, method)
      const inBudget = r.rank <= k
      if (
        row.ranks.length !== methods.length ||
        !Number.isInteger(r.rank) ||
        r.rank < 1 ||
        r.rank > population ||
        ranks.has(r.rank) ||
        r.selected !== inBudget
      )
        throw new Error('Inconsistent frozen selection.')
      ranks.add(r.rank)
    }
  }
}

export async function getFrozenUniverse(runId: string): Promise<FrozenUniverse> {
  const rows: PortfolioRow[] = []
  let context: PortfolioContext | undefined
  for (let page = 1; ; page++) {
    const result = await getPortfolioView(
      runId,
      undefined,
      'sort=portfolio_id&page_size=100&page=' + page,
    )
    context ??= result.context
    if (
      !('items' in result) ||
      result.page !== page ||
      !result.items.length ||
      result.total !== context.population ||
      result.context.k !== context.k ||
      result.context.snapshot_month !== context.snapshot_month
    )
      throw new Error('Missing or inconsistent portfolio page.')
    rows.push(...result.items)
    if (rows.length >= context.population) break
  }
  validateUniverse({ context, rows })
  return { context, rows }
}

// Keep integer cents through addition, subtraction and averaging. Only the
// presentation of an average rounds a fractional cent (half up).
export function average(cents: number, count: number) {
  if (count === 0) return null
  const n = BigInt(count)
  return Number((BigInt(cents) + n / 2n) / n)
}

function loss(rows: PortfolioRow[]) {
  let total = 0
  for (const p of rows) {
    if (p.net_loss_cents == null) return null
    total += p.net_loss_cents
    if (!Number.isSafeInteger(total)) throw new Error('Loss exceeds the supported range.')
  }
  return total
}

function coverage(rows: PortfolioRow[]) {
  let balance = 0,
    unknown = 0
  for (const p of rows) {
    if (p.unknown_balance_cents == null) return null
    balance += p.balance_cents
    unknown += p.unknown_balance_cents
  }
  return balance > 0 ? (balance - unknown) / balance : null
}

function difference(b: number | null, a: number | null) {
  if (a === null || b === null) return null
  if (!Number.isSafeInteger(b - a)) throw new Error('Difference exceeds the supported range.')
  return b - a
}

function selection({ context, rows }: FrozenUniverse, method: Method, other: Method) {
  const ordered = rows.toSorted((p, q) => ranking(p, method).rank - ranking(q, method).rank)
  const selected = ordered.filter((p) => ranking(p, method).selected)
  const only = selected.filter((p) => !ranking(p, other).selected)
  const last = ordered[context.k - 1]
  const next = ordered[context.k]
  return {
    method,
    selected,
    only,
    last,
    next,
    cutoffTie: ranking(last, method).cutoff_tie,
    loss: loss(selected),
    onlyLoss: loss(only),
    coverage: coverage(selected),
  }
}

export function disagreements(data: FrozenUniverse, methodA: Method, methodB: Method) {
  const a = selection(data, methodA, methodB)
  const b = selection(data, methodB, methodA)
  const shared = a.selected.filter((p) => ranking(p, methodB).selected)
  const totalDelta = difference(b.loss, a.loss)
  const onlyDelta = difference(b.onlyLoss, a.onlyLoss)
  return {
    a,
    b,
    shared,
    overlap: shared.length / data.context.k,
    totalDelta,
    onlyDelta,
    reconciled: totalDelta === null || onlyDelta === null ? null : totalDelta === onlyDelta,
  }
}

export type Selection = ReturnType<typeof selection>
