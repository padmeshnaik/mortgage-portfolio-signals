// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import Geography from './Geography'
import type { Run, History } from './api'
import { aggregateStates, displayValue, mapScale } from './mapMetrics'
import states from './assets/us-states.json'

afterEach(cleanup)

const run: Run = {
  run_id: 'synthetic',
  vintage: 2007,
  snapshot: '200912',
  outcome_start: '201001',
  outcome_end: '201012',
  serious_bucket: 3,
  k: 1,
  selections: [
    { method: 'balance_rate', exposure_cents: 10000, selected: ['CA_2007'], cutoff_tie: false },
  ],
  portfolios: [
    {
      state: 'CA',
      vintage: 2008,
      portfolio_id: 'CA_2008',
      loans: 90,
      behind_loans: 9,
      balance_cents: 30000,
      behind_balance_cents: 3000,
      count_rate: 0.1,
      balance_rate: 0.1,
    },
    {
      state: 'CA',
      vintage: 2007,
      portfolio_id: 'CA_2007',
      loans: 10,
      behind_loans: 5,
      balance_cents: 10000,
      behind_balance_cents: 5000,
      count_rate: 0.5,
      balance_rate: 0.5,
    },
    {
      state: 'PR',
      vintage: 2007,
      portfolio_id: 'PR_2007',
      loans: 10,
      behind_loans: 0,
      balance_cents: 40000,
      behind_balance_cents: 0,
      count_rate: 0,
      balance_rate: 0,
    },
    {
      state: 'HI',
      vintage: 2007,
      portfolio_id: 'HI_2007',
      loans: 8,
      behind_loans: 1,
      balance_cents: 40000,
      behind_balance_cents: 3000,
      count_rate: 0.125,
      balance_rate: 0.075,
    },
  ],
}
const history: History = {
  run_id: run.run_id,
  total_net_loss_cents: -500,
  methods: [],
  portfolio_loss_cents: { CA_2008: -600, CA_2007: 100, PR_2007: 0, HI_2007: null },
  portfolio_unknown_balance_cents: { CA_2008: 0, CA_2007: 5000, PR_2007: 0, HI_2007: 40000 },
}

it('tracks frozen review membership independently of the metric and inspected state', async () => {
  const user = userEvent.setup()
  const panel: Run = {
    ...run,
    selections: [
      ...run.selections,
      { method: 'count_rate', selected: ['HI_2007'], exposure_cents: 40000, cutoff_tie: false },
    ],
  }
  const map = (data: Run, active: 'balance_rate' | 'count_rate') => (
    <MemoryRouter>
      <Geography
        run={data}
        history={history}
        code="HI"
        active={active}
        metric="net_loss"
        choose={vi.fn()}
        changeMetric={vi.fn()}
        large={false}
      />
    </MemoryRouter>
  )
  const { container, rerender } = render(map(panel, 'balance_rate'))
  const state = (code: string) => container.querySelector('[data-code="' + code + '"]')!
  const selected = () =>
    Array.from(container.querySelectorAll('[data-review="selected"]'), (el) =>
      el.getAttribute('data-code'),
    ).sort()
  const strokes = () =>
    Array.from(container.querySelectorAll('.geo-selected use'), (el) =>
      el.getAttribute('href')?.slice(-2),
    ).sort()
  const fills = () =>
    Array.from(container.querySelectorAll('.geo-state'), (el) => el.getAttribute('fill'))
  const original = fills()
  expect(selected()).toEqual(['CA'])
  expect(strokes()).toEqual(['CA'])
  expect(state('HI').getAttribute('data-review')).toBe('unselected')
  expect(state('DC').getAttribute('data-review')).toBe('excluded')
  expect(screen.getByText('Selected for review')).toBeTruthy()
  expect(screen.getByText('Eligible, unselected')).toBeTruthy()
  await user.hover(state('CA'))
  expect(screen.getByRole('tooltip').textContent).toContain('Selected for review')
  expect(container.querySelector('.geo-hover')?.getAttribute('href')).toMatch(/-CA$/)
  expect(strokes()).toEqual(['CA'])
  await user.unhover(state('CA'))
  expect(container.querySelector('.geo-hover')).toBeNull()
  rerender(map(panel, 'count_rate'))
  expect(strokes()).toEqual(['HI'])
  expect(fills()).toEqual(original)
  const expanded = {
    ...panel,
    k: 3,
    selections: [{ ...panel.selections[1], selected: ['HI_2007', 'PR_2007', 'CA_2008'] }],
  }
  rerender(map(expanded, 'count_rate'))
  expect(selected()).toEqual(['CA', 'HI', 'PR'])
  expect(strokes()).toEqual(['CA', 'HI'])
  expect(screen.getByText('Count rate · Top 3')).toBeTruthy()
  expect(fills()).toEqual(original)
  rerender(
    map(
      {
        ...expanded,
        snapshot: '201012',
        selections: [{ ...expanded.selections[0], selected: ['CA_2008', 'CA_2007', 'PR_2007'] }],
      },
      'count_rate',
    ),
  )
  expect(selected()).toEqual(['CA', 'PR'])
  expect(strokes()).toEqual(['CA'])
})

it('weights two unequal vintages by their distinct count and balance denominators', () => {
  const regions = aggregateStates(run.portfolios, history)
  expect(regions.size).toBe(3)
  expect(regions.has('CA_2007')).toBe(false)
  const ca = regions.get('CA')!
  expect(ca.values).toEqual({
    count_rate: 14,
    balance_rate: 20,
    behind_balance: 8000,
    total_balance: 40000,
    net_loss: -500,
    unknown_pct: 12.5,
  })
  expect(ca.loans).toBe(100)
  expect(ca.portfolios.map((p) => p.portfolio_id)).toEqual(['CA_2007', 'CA_2008'])
  expect(run.portfolios[0].portfolio_id).toBe('CA_2008')
  expect(aggregateStates(run.portfolios).get('CA')!.values.net_loss).toBeNull()
  expect(
    aggregateStates(run.portfolios, { ...history, portfolio_loss_cents: { CA_2008: 0 } }).get('CA')!
      .values.net_loss,
  ).toBeNull()
})

it('separates gains, zero, loss, excluded and missing on the signed scale', () => {
  const states = aggregateStates(run.portfolios, history)
  const { fill, legend } = mapScale('net_loss', states)
  expect(new Set([-500, 0, 500, undefined, null].map(fill)).size).toBe(5)
  expect(displayValue('net_loss', states.get('CA')!.values.net_loss)).toBe('-$5.00 net gain')
  expect(displayValue('net_loss', states.get('PR')!.values.net_loss)).toBe('$0.00')
  expect(displayValue('net_loss', states.get('HI')!.values.net_loss)).toBe('Unknown')
  expect(displayValue('net_loss', states.get('DC')?.values.net_loss)).toBe('Excluded')
  expect(legend.some((entry) => entry.label.includes('$'))).toBe(true)
  expect(mapScale('balance_rate', states).legend.some((entry) => entry.label.includes('%'))).toBe(
    true,
  )
})

it('bundles 50 states and DC and keeps each ranked vintage link distinct', async () => {
  expect(new Set(states.map((g) => g.code)).size).toBe(51)
  for (const code of ['AK', 'HI', 'DC'])
    expect(states.find((g) => g.code === code)?.path).toMatch(/^M/)
  const choose = vi.fn()
  const user = userEvent.setup()
  render(
    <MemoryRouter>
      <Geography
        code="CA"
        active="balance_rate"
        metric="net_loss"
        run={run}
        history={history}
        choose={choose}
        changeMetric={vi.fn()}
        large
      />
    </MemoryRouter>,
  )
  const side = within(screen.getByRole('region', { name: 'Selected region' }))
  expect(side.getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual([
    '/runs/synthetic/portfolios/CA_2007?method=balance_rate',
    '/runs/synthetic/portfolios/CA_2008?method=balance_rate',
  ])
  expect(side.getByText('Selected · #1')).toBeTruthy()
  expect(side.getByText('Outside top 1')).toBeTruthy()
  const district = screen.getByRole('button', { name: /^District of Columbia ·/ })
  await user.click(district)
  expect(screen.getByRole('tooltip').textContent).toContain('Excluded')
  expect(choose).toHaveBeenCalledWith('DC')
  await user.click(screen.getByRole('button', { name: 'Show region table' }))
  const table = within(screen.getByRole('table', { name: 'US states and territories' }))
  for (const code of ['AS', 'GU', 'MP', 'VI', 'PR'])
    expect(table.getByText(new RegExp('\\(' + code + '\\)'))).toBeTruthy()
  const territory = table.getByRole('button', { name: 'Puerto Rico (PR)' })
  territory.focus()
  await user.keyboard('{Enter}')
  expect(choose).toHaveBeenLastCalledWith('PR')
  expect(table.getByText('-$5.00 net gain')).toBeTruthy()
})
