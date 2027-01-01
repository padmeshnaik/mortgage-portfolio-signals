// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { PortfolioPage, PortfolioRow } from './api'
import Portfolios from './Portfolios'
import { asCents, dollarInput, methods } from './portfolioModel'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const run = 'a'.repeat(32)
const path = '/runs/' + run + '/portfolios'
const portfolio: PortfolioRow = {
  portfolio_id: 'PR_2007',
  state: 'PR',
  vintage: 2007,
  loans: 20,
  behind_loans: 2,
  balance_cents: 123456,
  behind_balance_cents: 12345,
  count_rate: 0.1,
  balance_rate: 12345 / 123456,
  unknown_loans: 0,
  unknown_balance_cents: 0,
  net_loss_cents: -124,
  coverage: 1,
  ranks: methods.map((method, i) => ({
    method,
    rank: i + 9,
    selected: i < 2,
    tied: i === 1,
    cutoff_tie: i === 1,
  })),
}
const context = {
  run_id: run,
  experiment: true,
  snapshot_month: '200912',
  outcome_start: '201001',
  outcome_end: '201012',
  vintage: 2007,
  dpd: 90,
  k: 10,
  min_active: 1,
  population: 16,
  total_net_loss_cents: 350000,
}
const list: PortfolioPage = {
  context,
  states: ['PR'],
  items: [portfolio],
  page: 1,
  page_size: 10,
  total: 16,
}
function Location() {
  const here = useLocation()
  return <output data-testid="location">{here.pathname + here.search}</output>
}
function visit(
  url: string,
  respond: (url: string, init: RequestInit) => Response,
  catalog = false,
) {
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    if (url === '/api/catalog' && !catalog) return new Response(null, { status: 403 })
    return respond(url, init)
  })
  vi.stubGlobal('fetch', fetcher)
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity, staleTime: Infinity } },
  })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Location />
        <Routes>
          <Route path="/runs/:runId/portfolios/:portfolioId?" element={<Portfolios />} />
          <Route path="/experiments/:id" element={<h1>New experiment</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return fetcher
}

it('preserves cents through the URL without floating point rounding', () => {
  expect(asCents('10.01')).toBe(1001)
  expect(asCents('0.29')).toBe(29)
  expect(asCents('1.1')).toBe(110)
  expect(dollarInput('1')).toBe('0.01')
  expect(dollarInput('0')).toBe('0.00')
  expect(() => asCents('0.001')).toThrow()
  expect(() => asCents('-1')).toThrow()
})

it('loads a detail deep link directly and returns to the same filtered page', async () => {
  const user = userEvent.setup()
  const filters = '?state=PR&min_balance_cents=29&view=outcomes&page=2&sort=loans&direction=desc'
  const fetcher = visit(path + '/PR_2007' + filters, (url) =>
    Response.json(url.endsWith('PR_2007') ? { context, portfolio } : { ...list, page: 2 }),
  )
  expect(await screen.findByText('Puerto Rico · 2007')).toBeTruthy()
  expect(fetcher.mock.calls[0][0]).toBe('/api' + path + '/PR_2007')
  expect(screen.getByText('-$1.24')).toBeTruthy()
  expect(screen.getByText('100.00%')).toBeTruthy()
  expect(screen.getAllByText('10.00%')).toHaveLength(2)
  expect(screen.getAllByText('Yes')).toHaveLength(2)
  await user.click(screen.getByText('Back to portfolios'))
  expect(await screen.findByRole('table', { name: 'Subsequent outcomes' })).toBeTruthy()
  expect(screen.getByTestId('location').textContent).toBe(path + filters)
  expect((screen.getByLabelText('Min balance ($)') as HTMLInputElement).value).toBe('0.29')
  expect(fetcher.mock.calls.at(-1)?.[0]).toBe('/api' + path + filters)
  expect(screen.queryByText('Change eligible universe')).toBeNull()
})

it('sends filters, sorting and pages to SQL while preserving original ranks and denominator', async () => {
  const user = userEvent.setup()
  const fetcher = visit(path, (url) =>
    Response.json({ ...list, page: url.includes('page=2') ? 2 : 1 }),
  )
  await user.click(await screen.findByLabelText('Selected only'))
  await user.type(screen.getByLabelText('Min balance ($)'), '1234.56')
  await user.selectOptions(screen.getByLabelText('Ranking method'), 'count_rate')
  await user.click(screen.getByText('Apply filters'))
  await screen.findByText('#9')
  expect(screen.getByText('$3,500.00')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Subsequent outcomes' }))
  await user.selectOptions(await screen.findByLabelText('Sort by'), 'unknown_loans')
  await user.click(await screen.findByLabelText('Sort descending'))
  await user.click(await screen.findByLabelText('Next page'))
  expect(await screen.findByText('Page 2 of 2')).toBeTruthy()
  const query = new URL('http://test' + fetcher.mock.calls.at(-1)?.[0]).searchParams
  expect(Object.fromEntries(query)).toMatchObject({
    min_balance_cents: '123456',
    selected_only: 'true',
    method: 'count_rate',
    page: '2',
    direction: 'desc',
    view: 'outcomes',
    sort: 'unknown_loans',
  })
  expect(fetcher.mock.calls.every(([, init]) => init.method !== 'POST')).toBe(true)
  expect(screen.getByText('#9')).toBeTruthy()
})

it('distinguishes missing outcome and rank fields from known zero', async () => {
  visit(path + '/PR_2007', () =>
    Response.json({
      context,
      portfolio: {
        ...portfolio,
        ranks: [],
        net_loss_cents: null,
        unknown_balance_cents: undefined,
        coverage: null,
      },
    }),
  )
  expect(await screen.findByText('Puerto Rico · 2007')).toBeTruthy()
  expect(screen.getAllByText('Unknown')).toHaveLength(3)
  expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0)
  expect(screen.getByText('0')).toBeTruthy()
  expect(screen.queryByText('$0.00')).toBeNull()
})

it('rejects a mismatched portfolio response', async () => {
  visit(path + '/AK_2007', () => Response.json({ context, portfolio }))
  expect((await screen.findByRole('alert')).textContent).toContain('does not match')
  expect(screen.queryByText('Puerto Rico · 2007')).toBeNull()
})

it('creates a different run only on explicit universe submission and excludes view filters', async () => {
  const user = userEvent.setup()
  const fresh = 'b'.repeat(32)
  const fetcher = visit(
    path + '?min_loans=17&state=PR',
    (url) => {
      if (url === '/api/catalog')
        return Response.json({
          default: { dataset_version: 'synthetic', horizon_months: 12 },
          vintages: [2007],
          snapshots: ['200912'],
          dataset_versions: ['synthetic'],
          horizons: [12],
          dpd_to_bucket: { 90: 3 },
          k_choices: [10],
          min_active_choices: [1, 45, 50],
        })
      if (url === '/api/experiments')
        return Response.json(
          { run_id: fresh, status_url: '/api/experiments/' + fresh },
          { status: 202 },
        )
      return Response.json(list)
    },
    true,
  )
  const change = await screen.findByRole('button', { name: 'Change eligible universe' })
  // jsdom lacks the native modal API. The browser suite exercises it in Edge.
  const dialog = document.querySelector<HTMLDialogElement>(
    'dialog[aria-labelledby="new-run-title"]',
  )!
  dialog.showModal = () => {
    dialog.open = true
  }
  await user.click(change)
  expect(screen.getByRole('dialog')).toBe(dialog)
  await user.selectOptions(screen.getByLabelText('Minimum active loans per portfolio'), '50')
  const posts = () => fetcher.mock.calls.filter(([, init]) => init.method === 'POST')
  expect(posts()).toHaveLength(0)
  await user.click(screen.getByText('Create new run'))
  await waitFor(() =>
    expect(screen.getByTestId('location').textContent).toBe('/experiments/' + fresh),
  )
  expect(posts()).toHaveLength(1)
  expect(JSON.parse(String(posts()[0][1].body))).toEqual({
    dataset_version: 'synthetic',
    horizon_months: 12,
    vintage: 2007,
    snapshot_month: '200912',
    dpd: 90,
    k: 10,
    min_active: 50,
  })
})
it('normalizes stale outcome sorts before fetching a snapshot', async () => {
  const fetcher = visit(path + '?sort=net_loss_cents&direction=desc&page=2&state=PR', () =>
    Response.json(list),
  )
  await screen.findByRole('table', { name: 'Snapshot' })
  expect(fetcher.mock.calls[0][0]).toBe('/api' + path + '?state=PR')
  expect(screen.getByTestId('location').textContent).toBe(path + '?state=PR')
  expect(screen.queryByRole('option', { name: 'Disclosed loss' })).toBeNull()
})
