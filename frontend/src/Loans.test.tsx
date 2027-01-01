// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { LoanPage } from './Loans'
import type { LoanHistory } from './api'

vi.mock('./Bars', () => ({ default: () => null }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
const run = 'a'.repeat(64)
const key = 'SYN-PR-0000'
const example: LoanHistory = {
  run_id: run,
  loan_id: key,
  release: 'risklens-synthetic-v1',
  portfolio_id: 'PR_2007',
  state: 'PR',
  vintage: 2007,
  snapshot_month: '200912',
  serious_bucket: 3,
  through_snapshot: [
    { month: '200910', source: 'illustration', status: 'RA', principal_cents: 134569 },
    { month: '200911', source: 'illustration', status: 'XX', principal_cents: 129000 },
    { month: '200912', source: 'snapshot', status: '4', principal_cents: 123456 },
  ],
  contribution: { loans: 1, behind_loans: 1, balance_cents: 123456, behind_balance_cents: 123456 },
  outcome_start: '201001',
  outcome_end: '201012',
  follow_up: [
    { month: '201001', source: 'gap' },
    { month: '201002', source: 'observation' },
    { month: '201003', source: 'after_exit' },
  ],
  exit_code: '09',
  effective_month: '201002',
  reason: 'disclosed_loss',
  known_loss_cents: -110,
  seen_at_end: false,
}
function visit(response: Response, id = key) {
  const fetcher = vi.fn(async () => response)
  vi.stubGlobal('fetch', fetcher)
  const client = new QueryClient()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/runs/' + run + '/loans/' + id + '?state=PR']}>
        <Routes>
          <Route path="/runs/:runId/loans/:loanId" element={<LoanPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return fetcher
}

it('scopes a loan deep link and keeps gains and gaps separate from the snapshot', async () => {
  const request = visit(Response.json(example))
  const prior = await screen.findByRole('table', { name: 'History through snapshot' })
  expect(request).toHaveBeenCalledWith('/api/runs/' + run + '/loans/' + key, expect.anything())
  expect(within(prior).getByText('RA')).toBeTruthy()
  expect(within(prior).getByText('XX')).toBeTruthy()
  expect(within(prior).getByText('$1,234.56')).toBeTruthy()
  expect(prior.closest('section')?.textContent).not.toContain('gain')
  expect(screen.getByText('-$1.10 (gain)')).toBeTruthy()
  expect(screen.getByText('09')).toBeTruthy()
  expect(screen.getByText('Gap · no observation')).toBeTruthy()
  expect(screen.getByText('After exit')).toBeTruthy()
  expect(screen.getByText(/modification history are unavailable/)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Back to PR_2007' }).getAttribute('href')).toBe(
    '/runs/' + run + '/portfolios/PR_2007?state=PR',
  )
})
it.each([
  ['normal_payoff', 0, '$0.00', 'Normal payoff'],
  ['qualifying_missing_loss', null, 'Unknown', 'Qualifying exit with no reported amount'],
  ['incomplete_followup', null, 'Unknown', 'Incomplete follow-up'],
] as const)('displays %s without substituting zero', async (reason, value, display, label) => {
  visit(Response.json({ ...example, reason, known_loss_cents: value }))
  expect(await screen.findByText(display)).toBeTruthy()
  expect(screen.getByText(label, { exact: false })).toBeTruthy()
  if (value === null) expect(screen.queryByText('$0.00')).toBeNull()
})
it('blocks a non-synthetic identifier before making a request', async () => {
  const request = visit(Response.json(example), 'unsupported')
  await screen.findByRole('alert')
  expect(request).not.toHaveBeenCalled()
})
it('rejects a history returned for a different run', async () => {
  visit(Response.json({ ...example, run_id: 'b'.repeat(64) }))
  expect((await screen.findByRole('alert')).textContent).toContain('does not match')
  expect(screen.queryByRole('table')).toBeNull()
})
it('shows an unavailable state without reflecting server details', async () => {
  visit(new Response('internal details', { status: 404 }))
  expect((await screen.findByRole('alert')).textContent).toContain('unavailable')
  expect(screen.queryByText(/internal details/)).toBeNull()
})
