// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Dashboard from './Dashboard'
import { money, rate, percent } from './format'
import type { Run, History } from './api'

vi.mock('./Bars', () => ({ default: () => null }))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('displays signed cents, zero and missing amounts distinctly', () => {
  expect(money(-123456)).toBe('-$1,234.56')
  expect(money(1)).toBe('$0.01')
  expect(money(0)).toBe('$0.00')
  expect(money(null)).toBe('Unknown')
  expect(money(123456789, true)).toBe('$1.23M')
  expect(money(-123456, true)).toBe('-$1.23K')
  expect(() => money(1.2)).toThrow()
})

it('scales fractions only and preserves zero capture', () => {
  expect(rate(0.25)).toBe('25.00%')
  expect(percent(0.25)).toBe('0.25%')
  expect(percent(0)).toBe('0.00%')
  expect(percent(null)).toBe('Unavailable')
})

const run: Run = {
  run_id: 'demo',
  vintage: 2007,
  snapshot: '200912',
  outcome_start: '201001',
  outcome_end: '201012',
  k: 2,
  serious_bucket: 3,
  portfolios: ['AL_2007', 'CA_2007', 'AZ_2007'].map((portfolio_id) => ({
    portfolio_id,
    state: portfolio_id.split('_')[0],
    vintage: 2007,
    behind_loans: 1,
    loans: 4,
    balance_cents: 10000,
    behind_balance_cents: 5000,
    count_rate: 0.25,
    balance_rate: 0.5,
  })),
  selections: (['count_rate', 'balance_rate', 'behind_balance', 'total_balance'] as const).map(
    (method) => ({
      method,
      selected: ['AL_2007', 'CA_2007'],
      cutoff_tie: true,
      exposure_cents: 20000,
    }),
  ),
}
const history: History = {
  run_id: run.run_id,
  total_net_loss_cents: 0,
  portfolio_loss_cents: { AL_2007: 0, CA_2007: null, AZ_2007: 0 },
  portfolio_unknown_balance_cents: { AL_2007: 0, CA_2007: 10000, AZ_2007: 0 },
  methods: run.selections.map(({ method }) => ({
    method,
    capture_pct: null,
    capture_unavailable_reason: 'Total loss is zero.',
    selected_net_loss_cents: 0,
    selected_unknown_balance_pct: 50,
    selected_unknown_balance_cents: 10000,
    selected_unknown_loans: 4,
  })),
}

function view() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return userEvent.setup()
}

it('reveals outcomes only on request and preserves the frozen selection through toggles', async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json([run]))
    .mockResolvedValueOnce(Response.json(history))
  vi.stubGlobal('fetch', fetcher)
  const user = view()
  await screen.findByText('Which 2 portfolios would you review?')
  const review = within(screen.getByRole('region', { name: 'Ranked portfolios' }))
  const names = () => review.getAllByRole('rowheader').map((th) => th.textContent)
  const order = names()
  expect(order).toHaveLength(2)
  expect(fetcher).toHaveBeenCalledTimes(1)
  expect(screen.queryByText('Unknown exposure')).toBeNull()
  const reveal = () =>
    user.click(screen.getByRole('button', { name: 'Reveal historical outcomes' }))
  await reveal()
  await screen.findByText('Unknown exposure')
  expect(review.getByText('Unknown')).toBeTruthy()
  expect(review.getByText('$0.00')).toBeTruthy()
  expect(names()).toEqual(order)
  await user.click(screen.getByRole('button', { name: 'Hide historical outcomes' }))
  expect(review.queryByText('Unknown')).toBeNull()
  await reveal()
  expect(names()).toEqual(order)
  expect(fetcher.mock.calls.map((call) => call[0])).toEqual([
    '/api/demo/runs',
    '/api/demo/runs/demo/outcomes',
  ])
})

it('warns before revealing the legacy preset with incomplete disclosure time', async () => {
  const archived = {
    ...run,
    snapshot: '201112',
    outcome_start: '201201',
    outcome_end: '201212',
    availability: {
      mode: 'retrospective_compatibility',
      legacy_exception: true,
      performance_cutoff: '201212',
      outcome_end: '201212',
      required_through: '201301',
      information_cutoff: null,
      disclosure_eligible: false,
    },
  }
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json([archived])))
  view()
  const notice = await screen.findByText(/Legacy exception/)
  expect(notice.textContent).toContain('Jan 2013')
  expect(notice.textContent).toContain('Dec 2012')
  expect(screen.queryByText('Strongest observed')).toBeNull()
})

it('handles a failed initial load and an empty retry', async () => {
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json([])),
  )
  const user = view()
  expect(screen.getByRole('status')).toBeTruthy()
  await screen.findByRole('alert')
  await user.click(screen.getByText('Retry'))
  await screen.findByText('No eligible portfolios for review.')
})
