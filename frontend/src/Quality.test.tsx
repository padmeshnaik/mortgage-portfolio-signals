// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { QualityReport, QualityCheck, PortfolioRow } from './api'
import { methods } from './portfolioModel'
import Quality from './Quality'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const run = 'a'.repeat(32)
const evidence: QualityCheck = {
  name: 'unknown_balance',
  severity: 'info',
  phase: 'outcomes',
  rule_version: '1.0',
  run_id: run,
  snapshot_month: '200912',
  explanation: 'Starting principal',
  unit: 'cents',
  status: 'passed',
  passed: true,
  count: 0,
  numerator: 0,
  denominator: 125000,
}
const report: QualityReport = {
  run_id: run,
  snapshot_month: '200912',
  origin: 'publication',
  release: 'risklens-synthetic-v1',
  cutoff_month: '201012',
  schema_version: 1,
  source_revision: 'sha256:' + 'a'.repeat(64),
  input_digest: 'b'.repeat(64),
  checks: [
    evidence,
    {
      ...evidence,
      name: 'cutoff_ties',
      status: 'skipped',
      passed: null,
      count: null,
      numerator: null,
      denominator: null,
    },
    {
      ...evidence,
      name: 'modification_history',
      status: 'unavailable',
      passed: null,
      count: null,
      numerator: null,
      denominator: null,
    },
    { ...evidence, name: 'defects', severity: 'warning', status: 'failed', passed: false },
  ],
  context: {
    run_id: run,
    experiment: true,
    snapshot_month: '200912',
    outcome_start: '201001',
    outcome_end: '201012',
    vintage: 2007,
    dpd: 90,
    k: 1,
    min_active: 1,
    population: 1,
    total_net_loss_cents: 0,
  },
}
const portfolio: PortfolioRow = {
  portfolio_id: 'AK_2007',
  state: 'AK',
  vintage: 2007,
  loans: 2,
  behind_loans: 1,
  balance_cents: 125000,
  behind_balance_cents: 25000,
  count_rate: 0.5,
  balance_rate: 0.2,
  net_loss_cents: 0,
  unknown_loans: 0,
  unknown_balance_cents: 0,
  coverage: 1,
  ranks: methods.map((method) => ({
    method,
    rank: 1,
    cutoff_tie: null,
    selected: true,
    tied: false,
  })),
}
function visit(data: QualityReport) {
  const calls = vi.fn(async (url: string) => {
    if (url.endsWith('/quality')) return Response.json(data)
    if (url.includes('/portfolios?'))
      return Response.json({ context: data.context, page: 1, total: 1, items: [portfolio] })
    if (url.endsWith('/synthetic-example'))
      return Response.json([
        {
          ...evidence,
          status: 'failed',
          severity: 'blocking',
          name: 'counts',
          explanation: 'Behind exceeds active',
        },
      ])
    return new Response(null, { status: 404 })
  })
  vi.stubGlobal('fetch', calls)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/runs/' + run + '/quality']}>
        <Routes>
          <Route path="/runs/:runId/quality" element={<Quality />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}
it('distinguishes executed checks, failures, missing evidence and a measured zero', async () => {
  const user = userEvent.setup()
  const calls = visit(report)
  const registry = within(await screen.findByRole('table', { name: 'Validation registry' }))
  expect(screen.getByText('2 of 4')).toBeTruthy()
  expect(registry.getByText('Skipped')).toBeTruthy()
  expect(registry.getByText('Unavailable')).toBeTruthy()
  expect(registry.getAllByText('$0.00')).toHaveLength(2)
  await user.selectOptions(screen.getByLabelText('Check status'), 'failed')
  expect(registry.getAllByRole('row')).toHaveLength(2)
  expect(registry.getByText('Failed')).toBeTruthy()
  expect(screen.getByText(/U \/ B = 20.00%/)).toBeTruthy()
  await user.selectOptions(screen.getByLabelText('Ranking method'), 'count_rate')
  expect(screen.getByText(/D \/ N = 50.00%/)).toBeTruthy()
  expect(calls.mock.calls.some(([url]) => url.includes('/loans'))).toBe(false)
  await user.click(screen.getByText('Run invalid example'))
  expect(await screen.findByText(/Publication blocked · synthetic example/)).toBeTruthy()
  expect(registry.getAllByRole('row')).toHaveLength(2)
})

it('does not request ranks or loans for a rejected run', async () => {
  const calls = visit({ ...report, context: null, origin: 'rejected' })
  await screen.findByText(/Publication blocked/)
  expect(screen.queryByText('Trace a frozen rank')).toBeNull()
  expect(calls).toHaveBeenCalledTimes(1)
})

it('rejects evidence for another snapshot before displaying checks', async () => {
  visit({ ...report, checks: [{ ...evidence, snapshot_month: '201012' }] })
  expect((await screen.findByRole('alert')).textContent).toContain('does not match')
  expect(screen.queryByRole('table')).toBeNull()
})
