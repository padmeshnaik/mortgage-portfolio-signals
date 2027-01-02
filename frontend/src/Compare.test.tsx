// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { RunComparison } from './api'
import { methods } from './portfolioModel'
import { fetchArtifact } from './api'
import Compare from './Compare'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const runId = 'a'.repeat(64)
const example: RunComparison = {
  context: {
    run_id: runId,
    experiment: false,
    snapshot_month: '200912',
    outcome_start: '201001',
    outcome_end: '201012',
    vintage: 2007,
    dpd: 90,
    k: 1,
    min_active: 1,
    population: 2,
    total_net_loss_cents: 200,
  },
  capture_unavailable_reason: null,
  qualifying_events: 4,
  disclosed_events: 3,
  disclosure_pct: 75,
  methods: methods.map((method, i) => ({
    method,
    curve: [
      {
        k: 1,
        selected_balance_cents: 100000,
        selected_net_loss_cents: i % 2 ? 300 : -100,
        capture_pct: i % 2 ? 150 : -50,
        unknown_balance_cents: 100,
        unknown_share_pct: 0.1,
        qualifying_events: 2,
        disclosed_events: 1,
        disclosure_pct: 50,
      },
      {
        k: 2,
        selected_balance_cents: 200000,
        selected_net_loss_cents: 200,
        capture_pct: 100,
        unknown_balance_cents: 100,
        unknown_share_pct: 0.05,
        qualifying_events: 4,
        disclosed_events: 3,
        disclosure_pct: 75,
      },
    ],
  })),
}

function visit(data: RunComparison) {
  const mock = vi.fn(async () => Response.json(data))
  vi.stubGlobal('fetch', mock)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/runs/' + runId + '/compare']}>
        <Routes>
          <Route path="/runs/:runId/compare" element={<Compare />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return mock
}

it('opens a deep link, displays signed values and keeps the run frozen while inspecting K', async () => {
  const user = userEvent.setup()
  const calls = visit(example)
  const table = await screen.findByRole('table', { name: 'Selected results at K = 1 of 2' })
  expect(calls).toHaveBeenCalledWith('/api/runs/' + runId + '/compare', expect.anything())
  expect(within(table).getAllByText('-50.00%')).toHaveLength(2)
  expect(within(table).getAllByText('150.00%')).toHaveLength(2)
  expect(within(table).getAllByText('1 of 2 · 50.00%')).toHaveLength(4)
  expect(screen.getByText('3 of 4 · 75.00%')).toBeTruthy()
  expect(within(table).getAllByText('0.10%')).toHaveLength(4)
  await user.click(screen.getByRole('button', { name: 'Signed capture formula' }))
  expect(screen.getByRole('tooltip').textContent).toContain('universe net loss')
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('tooltip')).toBeNull()
  fireEvent.change(screen.getByRole('slider'), { target: { value: '2' } })
  expect(screen.getByText('Inspect K = 2')).toBeTruthy()
  await user.click(screen.getByText('Review budget table', { exact: false }))
  const curve = screen.getByRole('table', { name: /Cumulative loss/ })
  expect(within(curve).getAllByText('$2.00 · 100.00%')).toHaveLength(4)
  expect(within(curve).getByText('1 · Current')).toBeTruthy()
  expect(within(table).getAllByText('-$1.00')).toHaveLength(2)
  expect(calls).toHaveBeenCalledTimes(1)
})

it('keeps a nonpositive denominator distinct from zero capture in the UI', async () => {
  const data = structuredClone(example)
  data.context.total_net_loss_cents = 0
  data.capture_unavailable_reason = 'Total disclosed net loss is zero or negative.'
  for (const m of data.methods) {
    for (const p of m.curve) p.capture_pct = null
    m.curve[1].selected_net_loss_cents = 0
  }
  visit(data)
  await screen.findByText(/Capture unavailable/)
  const table = screen.getByRole('table', { name: /Selected results/ })
  expect(within(table).getAllByText('Unavailable')).toHaveLength(4)
  expect(screen.getByText(/Cumulative signed loss/)).toBeTruthy()
})

it('uses the opaque download endpoint and refuses arbitrary artifact paths', async () => {
  const id = 'd'.repeat(32)
  const mock = vi
    .fn()
    .mockResolvedValueOnce(Response.json([{ kind: 'csv', artifact_id: id, size_bytes: 4 }]))
    .mockResolvedValueOnce(new Response('data', { headers: { 'Content-Type': 'text/csv; charset=utf-8' } }))
    .mockResolvedValueOnce(Response.json([{ kind: 'csv', artifact_id: '../private' }]))
  vi.stubGlobal('fetch', mock)
  expect((await fetchArtifact(runId, 'csv')).size).toBe(4)
  expect(mock.mock.calls[1][0]).toBe('/api/artifacts/' + id)
  await expect(fetchArtifact(runId, 'csv')).rejects.toThrow('No authorized export')
  expect(mock).toHaveBeenCalledTimes(3)
})

it('rejects a comparison from a different run', async () => {
  visit({ ...example, context: { ...example.context, run_id: 'b'.repeat(64) } })
  expect((await screen.findByRole('alert')).textContent).toContain('does not match')
  expect(screen.queryByRole('table')).toBeNull()
})
