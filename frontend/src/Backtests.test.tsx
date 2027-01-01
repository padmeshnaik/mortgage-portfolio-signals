// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { BacktestReport } from './api'
import { methods } from './portfolioModel'
import Backtests from './Backtests'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const id = 'a'.repeat(32)
const row: BacktestReport['development']['years'][number] = {
  run_id: id,
  snapshot: '200812',
  first_vintage: 2003,
  last_vintage: 2007,
  window_start: '200901',
  horizon_end: '200912',
  required_through: '201001',
  exclusion: null,
  population: 2,
  loans: 30,
  trivial: false,
  input_digest: 'abc',
  total_loss_cents: 300,
  unknown_balance_cents: 50,
  coverage_pct: 90,
  difference_cents: -125,
  overlap_pct: 0,
  methods: methods.map((method, i) => ({
    ranking: {
      method,
      ordered: i ? ['TX_2007', 'AK_2004'] : ['AK_2004', 'TX_2007'],
      selected: [i ? 'TX_2007' : 'AK_2004'],
      cutoff_tie: false,
    },
    selected_loss_cents: i ? 0 : 125,
    capture_pct: i ? 0 : 125 / 3,
    stability_pct: null,
  })),
}
const data: BacktestReport = {
  run_id: id,
  plan: {
    cohort: 'preceding_five',
    first_year: 2007,
    last_year: 2009,
    first_vintage: null,
    last_vintage: null,
    holdout_start: 2009,
    k: 1,
    min_active: 1,
    dpd: 90,
    method_a: 'count_rate',
    method_b: 'balance_rate',
  },
  revision: 'v1',
  created_at: '2026-12-30',
  frozen_at: null,
  evaluated_at: null,
  protocol_hash: '123',
  policy: {
    dataset: 'annual',
    release: 'v1',
    cutoff: '201212',
    delay_months: 1,
    horizon_months: 12,
    seed: 42,
    retrospective: true,
  },
  development: {
    years: [
      {
        ...row,
        snapshot: '200712',
        methods: [],
        exclusion: 'Missing December snapshot coverage',
        total_loss_cents: null,
        coverage_pct: null,
      },
      row,
    ],
    included: ['200812'],
    pooled_total_cents: 300,
    summaries: methods.map((method, i) => ({
      method,
      mean_capture_pct: i ? 0 : 125 / 3,
      pooled_capture_pct: i ? 0 : 125 / 3,
      pooled_selected_cents: i ? 0 : 125,
    })),
  },
  holdout: null,
}
function setup(key = id, local = true) {
  const posts: string[] = []
  let report = local
    ? data
    : { ...data, run_id: 'preview', created_at: null, plan: { ...data.plan, holdout_start: null } }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (path: string, init: RequestInit) => {
      if (path === '/api/catalog') return Response.json({}, { status: local ? 200 : 403 })
      if (init.method === 'POST') {
        posts.push(path)
        if (path.endsWith('/freeze')) report = { ...report, frozen_at: '2026-12-31' }
        if (path.endsWith('/holdout'))
          report = {
            ...report,
            holdout: {
              ...data.development,
              included: ['200912'],
              years: [{ ...row, snapshot: '200912' }],
            },
          }
      } else if (path === '/api/backtests') return Response.json([report])
      return Response.json(report)
    }),
  )
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={['/backtests?run=' + key]}>
        <Backtests />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return posts
}
it('shows signed differences, zero, exclusions and unavailable prior-year stability', async () => {
  setup()
  const table = within(await screen.findByRole('table', { name: 'Development annual capture' }))
  expect(table.getByText('-$1.25')).toBeTruthy()
  expect(table.getAllByText('0.00%')).toHaveLength(4)
  expect(table.getByText(/Excluded · Missing December/)).toBeTruthy()
  expect(screen.getAllByText(/Stability Unavailable/)).toHaveLength(4)
})
it('requires a distinct freeze action before requesting the saved holdout', async () => {
  const posts = setup()
  const user = userEvent.setup()
  const button = await screen.findByRole('button', { name: 'Freeze protocol' })
  expect(screen.queryByText('Evaluate holdout')).toBeNull()
  expect(posts).toEqual([])
  await user.click(button)
  await user.click(await screen.findByRole('button', { name: 'Evaluate holdout' }))
  expect(await screen.findByRole('table', { name: 'Holdout annual capture' })).toBeTruthy()
  expect(posts).toEqual(['/api/backtests/' + id + '/freeze', '/api/backtests/' + id + '/holdout'])
})
it('keeps the retrospective public preview read-only', async () => {
  const posts = setup('preview', false)
  expect(await screen.findByText('Read-only preset')).toBeTruthy()
  expect(screen.queryByText('New protocol')).toBeNull()
  expect(screen.queryByText('Freeze protocol')).toBeNull()
  expect(posts).toEqual([])
})
it('validates fixed vintage endpoints before saving', async () => {
  const posts = setup()
  const user = userEvent.setup()
  await user.click(await screen.findByText('New protocol'))
  await user.selectOptions(screen.getByLabelText('Cohort'), 'fixed')
  await user.selectOptions(screen.getByLabelText('First vintage'), '2006')
  expect(screen.getByRole('alert').textContent).toContain('ordered vintage range')
  await user.click(screen.getByText('Save and run development'))
  expect(posts).toEqual([])
})
