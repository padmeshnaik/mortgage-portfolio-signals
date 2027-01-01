// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Method, PortfolioContext, PortfolioRow } from './api'
import { methods } from './portfolioModel'
import { average, disagreements, getFrozenUniverse, validateUniverse } from './disagreementModel'
import Compare from './Compare'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
const runId = 'd'.repeat(64)
const context: PortfolioContext = {
  run_id: runId,
  experiment: false,
  snapshot_month: '200912',
  outcome_start: '201001',
  outcome_end: '201012',
  vintage: 2007,
  dpd: 90,
  k: 2,
  min_active: 1,
  population: 4,
  total_net_loss_cents: 250,
}

function fixture(k = 2) {
  // Synthetic count order, affected balance order and size order deliberately disagree.
  const ranks: Record<Method, number[]> = {
    count_rate: [1, 2, 3, 4],
    balance_rate: [1, 3, 2, 4],
    behind_balance: [2, 3, 1, 4],
    total_balance: [4, 3, 2, 1],
  }
  const rows: PortfolioRow[] = ['AK', 'CA', 'HI', 'PR'].map((state, i) => {
    const balance = (i + 1) * 10000
    const affected = [6000, 4000, 15000, 0][i]
    const behind = [4, 3, 2, 0][i]
    const unknown = [0, 10000, 3000, 0][i]
    return {
      portfolio_id: state + '_2007',
      state,
      vintage: 2007,
      loans: 10,
      behind_loans: behind,
      balance_cents: balance,
      behind_balance_cents: affected,
      count_rate: behind / 10,
      balance_rate: affected / balance,
      net_loss_cents: [100, -250, 400, 0][i],
      unknown_loans: unknown ? 1 : 0,
      unknown_balance_cents: unknown,
      coverage: 1 - unknown / balance,
      ranks: methods.map((method) => ({
        method,
        rank: ranks[method][i],
        selected: ranks[method][i] <= k,
        tied: false,
        cutoff_tie: k === 4 ? null : false,
      })),
    }
  })
  return { context: { ...context, k }, rows }
}

it('reconciles one swap including a gain and uses weighted selected coverage', () => {
  const data = fixture()
  validateUniverse(data)
  const result = disagreements(data, 'count_rate', 'balance_rate')
  expect(result.shared.map((p) => p.state)).toEqual(['AK'])
  expect(result.a.only.map((p) => p.state)).toEqual(['CA'])
  expect(result.b.only.map((p) => p.state)).toEqual(['HI'])
  expect(result.overlap).toBe(0.5)
  expect(result.a.loss).toBe(-150)
  expect(result.b.loss).toBe(500)
  expect(result.a.coverage).toBeCloseTo(2 / 3)
  expect(result.b.coverage).toBe(0.925)
  expect(result.totalDelta).toBe(650)
  expect(result.onlyDelta).toBe(650)
  expect(result.reconciled).toBe(true)
  expect(disagreements(data, 'balance_rate', 'count_rate').totalDelta).toBe(-650)
})

it('reconciles multiple swaps in frozen order including a known zero', () => {
  const data = fixture()
  data.rows.reverse()
  const result = disagreements(data, 'count_rate', 'total_balance')
  expect(result.shared).toHaveLength(0)
  expect(result.a.only.map((p) => p.state)).toEqual(['AK', 'CA'])
  expect(result.b.only.map((p) => p.state)).toEqual(['PR', 'HI'])
  expect(result.totalDelta).toBe(550)
  expect(result.onlyDelta).toBe(550)
  expect(result.reconciled).toBe(true)
})

it('handles identical picks in different orders and the full population', () => {
  const result = disagreements(fixture(), 'balance_rate', 'behind_balance')
  expect(result.overlap).toBe(1)
  expect(result.a.only).toEqual([])
  expect(result.b.only).toEqual([])
  expect(result.totalDelta).toBe(0)
  expect(result.onlyDelta).toBe(0)
  expect(disagreements(fixture(4), 'count_rate', 'total_balance').b.next).toBeUndefined()
})

it('keeps a missing exclusive or shared loss distinct from zero', () => {
  const data = fixture()
  data.rows[1].net_loss_cents = null
  const missing = disagreements(data, 'count_rate', 'balance_rate')
  expect(missing.totalDelta).toBeNull()
  expect(missing.onlyDelta).toBeNull()
  expect(missing.reconciled).toBeNull()
  const other = fixture()
  other.rows[0].net_loss_cents = null
  const shared = disagreements(other, 'count_rate', 'balance_rate')
  expect(shared.totalDelta).toBeNull()
  expect(shared.onlyDelta).toBe(650)
  expect(shared.reconciled).toBeNull()
})

it('rounds averages in cents and leaves zero affected count undefined', () => {
  expect(average(101, 2)).toBe(51)
  expect(average(100, 3)).toBe(33)
  expect(average(0, 0)).toBeNull()
})

it('collects every page and rejects duplicate ranks or incorrect membership', async () => {
  const data = fixture()
  const fetcher = vi.fn(async (url: string) => {
    const page = Number(new URL(url, 'http://localhost').searchParams.get('page'))
    return Response.json({
      context: data.context,
      items: data.rows.slice(2 * (page - 1), 2 * page),
      total: 4,
      page,
      page_size: 2,
    })
  })
  vi.stubGlobal('fetch', fetcher)
  expect(await getFrozenUniverse(runId)).toEqual(data)
  expect(fetcher).toHaveBeenCalledTimes(2)
  data.rows[0].ranks[0].selected = false
  expect(() => validateUniverse(data)).toThrow(/selection/)
  data.rows[0].ranks[0].selected = true
  data.rows[0].ranks[0].rank = 2
  expect(() => validateUniverse(data)).toThrow(/selection/)
})

function visit(data = fixture(), search = '') {
  const fetcher = vi.fn(async () =>
    Response.json({ context: data.context, items: data.rows, total: 4, page: 1, page_size: 100 }),
  )
  vi.stubGlobal('fetch', fetcher)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/runs/' + runId + '/disagreements' + search]}>
        <Routes>
          <Route path="/runs/:runId/disagreements" element={<Compare showDisagreements />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return fetcher
}

it('reverses direction without refetching, shows scores and handles identical picks', async () => {
  const user = userEvent.setup()
  const fetcher = visit()
  await screen.findByText(/Reconciled ·/)
  const table = screen.getByRole('table', { name: 'Signed loss reconciliation' })
  expect(within(table).getAllByText('+$6.50')).toHaveLength(2)
  const changed = within(screen.getByRole('article', { name: 'A-only CA_2007' }))
  expect(changed.getByText('#2 · 30.00%')).toBeTruthy()
  expect(changed.getByText('#3 · 20.00%')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Reverse methods' }))
  expect(within(table).getAllByText('-$6.50')).toHaveLength(2)
  await user.selectOptions(screen.getByLabelText('Method B'), 'behind_balance')
  expect(screen.getByText(/Identical picks/)).toBeTruthy()
  await user.selectOptions(screen.getByLabelText('Method B'), 'total_balance')
  expect(screen.getByText('N/A · D = 0')).toBeTruthy()
  expect(fetcher).toHaveBeenCalledTimes(1)
})

it('shows published cutoff ties and an unavailable reconciliation on a deep link', async () => {
  const data = fixture()
  data.rows[2].behind_loans = 3
  data.rows[2].count_rate = 0.3
  data.rows.forEach((p, i) => {
    p.ranks[0].tied = i === 1 || i === 2
    p.ranks[0].cutoff_tie = true
  })
  data.rows[1].net_loss_cents = null
  visit(data, '?a=total_balance&b=count_rate')
  await screen.findByText(/Exact tie at the cutoff/)
  expect(screen.getByText(/Reconciliation unavailable/)).toBeTruthy()
  expect(screen.queryByText(/Reconciled ·/)).toBeNull()
  expect(screen.getByText('#2 · 30.00% · Tied')).toBeTruthy()
})
