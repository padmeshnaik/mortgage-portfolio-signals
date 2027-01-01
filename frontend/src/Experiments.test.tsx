// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import ExperimentWorkspace from './ExperimentWorkspace'
import { active, pollDelay, presetPreview, validSettings } from './experimentModel'
import type { Catalog, Experiment, Preset } from './api'

vi.mock('./Bars', () => ({ default: () => null }))

const first = 'a'.repeat(32)
const next = 'b'.repeat(32)
const settings = {
  dataset_version: 'test-v1',
  vintage: 2007,
  snapshot_month: '200912',
  horizon_months: 12,
  dpd: 90,
  k: 1,
  min_active: 1,
}
const catalog: Catalog = {
  mode: 'bounded_demo',
  dataset_version: settings.dataset_version,
  release: 'release-v1',
  dataset_versions: [settings.dataset_version],
  vintages: [2007],
  horizons: [12],
  dpd_to_bucket: { 60: 2, 90: 3, 120: 4 },
  k_choices: [1, 2],
  min_active_choices: [1, 45],
  snapshots: ['200912', '201012'],
  unavailable_snapshots: { 201112: '201301' },
  cutoff_month: '201212',
  disclosure_buffer_months: 1,
  methods: ['count_rate', 'balance_rate', 'behind_balance', 'total_balance'],
  default: settings,
}
const preset: Preset = {
  run_id: first,
  release: catalog.release,
  result_hash: 'f'.repeat(64),
  created_at: '2026-01-02T10:00:00Z',
  finished_at: '2026-01-02T10:01:00Z',
  ...settings,
  orders: {
    count_rate: ['A', 'B'],
    balance_rate: ['B', 'A'],
    behind_balance: ['B', 'A'],
    total_balance: ['A', 'B'],
  },
  portfolios: {
    A: { balance_cents: 10000, net_loss_cents: 100, unknown_balance_cents: 0, unknown_loans: 0 },
    B: { balance_cents: 30000, net_loss_cents: 300, unknown_balance_cents: 1000, unknown_loans: 1 },
  },
}
const run: Experiment = { ...presetPreview(preset, 1), parameters: settings, attempts: 1 }
const accepted = { run_id: next, status_url: '/api/experiments/' + next }

function open(
  path: string,
  respond: (url: string, init: RequestInit) => Response | Promise<Response>,
  publicMode = false,
) {
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    if (url === '/api/catalog')
      return publicMode ? new Response(null, { status: 403 }) : Response.json(catalog)
    return respond(url, init)
  })
  vi.stubGlobal('fetch', fetcher)
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity, gcTime: Infinity } },
  })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/simulate" element={<ExperimentWorkspace page="simulate" />} />
          <Route path="/experiments" element={<ExperimentWorkspace page="list" />} />
          <Route path="/experiments/:runId" element={<ExperimentWorkspace page="detail" />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return fetcher
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('uses catalog choices and locks a pending submission across double clicks', async () => {
  const user = userEvent.setup()
  let finish!: (res: Response) => void
  const pending = new Promise<Response>((resolve) => {
    finish = resolve
  })
  const requests = open('/simulate', (_url, init) =>
    init.method === 'POST' ? pending : Response.json({ ...run, run_id: next }),
  )
  const select = await screen.findByRole('combobox', { name: /Snapshot/ })
  expect((within(select).getByText(/Insufficient follow-up/) as HTMLOptionElement).disabled).toBe(
    true,
  )
  expect(screen.getByText(/need data through Jan 2013/)).toBeTruthy()
  expect(validSettings(catalog, { ...settings, snapshot_month: '201112' })).toBe(false)
  await user.selectOptions(select, '201012')
  await user.click(screen.getByRole('radio', { name: '120 DPD' }))
  await user.click(screen.getByRole('radio', { name: '45' }))
  await user.click(screen.getByRole('radio', { name: '2' }))
  expect(screen.getByText(/Jan 2011/)).toBeTruthy()
  await user.dblClick(screen.getByRole('button', { name: 'Run experiment' }))
  const posts = requests.mock.calls.filter(([, init]) => init.method === 'POST')
  expect(posts).toHaveLength(1)
  expect(posts[0][0]).toBe('/api/experiments')
  expect(JSON.parse(String(posts[0][1].body))).toEqual({
    ...settings,
    snapshot_month: '201012',
    dpd: 120,
    min_active: 45,
    k: 2,
  })
  expect(new Headers(posts[0][1].headers).get('Idempotency-Key')).toBeTruthy()
  finish(Response.json(accepted, { status: 202 }))
  expect(await screen.findByText(next)).toBeTruthy()
})

it('reuses a key for uncertain retries and creates a fresh key for an explicit clone', async () => {
  const user = userEvent.setup()
  const keys: string[] = []
  open('/simulate', (url, init) => {
    if (init.method === 'POST') {
      keys.push(new Headers(init.headers).get('Idempotency-Key')!)
      if (keys.length === 1) return new Response(null, { status: 503 })
      return Response.json(
        keys.length === 2 ? { run_id: first, status_url: '/api/experiments/' + first } : accepted,
        { status: 202 },
      )
    }
    return Response.json(url === accepted.status_url ? { ...run, run_id: next } : run)
  })
  await user.click(await screen.findByText('Run experiment'))
  await user.click(await screen.findByText('Retry submission'))
  await user.click(await screen.findByText('Clone settings'))
  expect(await screen.findByText(/Submitting creates a new run/)).toBeTruthy()
  expect((screen.getByRole('radio', { name: '90 DPD' }) as HTMLInputElement).checked).toBe(true)
  expect(keys).toHaveLength(2)
  await user.click(screen.getByText('Run experiment'))
  expect(await screen.findByText(next)).toBeTruthy()
  expect(keys[0]).toBe(keys[1])
  expect(keys[2]).not.toBe(keys[1])
  expect(run.run_id).toBe(first)
})

it('follows a run from history and compares results by method', async () => {
  const user = userEvent.setup()
  const second = {
    ...run,
    run_id: next,
    summaries: presetPreview(preset, 2).summaries.reverse(),
    parameters: { ...settings, k: 2 },
  }
  const calls = open('/experiments', (url) =>
    Response.json(
      url.includes('/history-comparison')
        ? {
            changes: [{ field: 'Review budget (K)', a: '2', b: '1' }],
            warnings: ['Review budgets differ.'],
            overlap: [
              {
                method_a: 'balance_rate',
                method_b: 'balance_rate',
                shared: 1,
                share_a_pct: 50,
                share_b_pct: 100,
              },
            ],
            denominator_a_cents: 400,
            denominator_b_cents: 400,
          }
        : url === '/api/experiments'
          ? [run, second]
          : url === accepted.status_url
            ? second
            : run,
    ),
  )
  expect(((await screen.findByLabelText('Run A')) as HTMLSelectElement).value).toBe(next)
  expect((screen.getByLabelText('Run B') as HTMLSelectElement).value).toBe(first)
  await user.click(await screen.findByText('Compare runs'))
  expect(await screen.findByText(/Captured · aaaaaaaa/)).toBeTruthy()
  expect(await screen.findByText('Review budgets differ.')).toBeTruthy()
  expect(screen.getByText('Review budget (K)')).toBeTruthy()
  expect(screen.getByText('Export both runs')).toBeTruthy()
  expect(
    calls.mock.calls.some(
      ([url]) => url === '/api/runs/' + next + '/history-comparison?compare=' + first,
    ),
  ).toBe(true)
  const row = within(screen.getByRole('table', { name: 'Method comparison' }))
    .getByText('Balance rate')
    .closest('tr')!
  expect(within(row).getByText('100.00%')).toBeTruthy()
  expect(within(row).getByText('75.00%')).toBeTruthy()
  await user.click(screen.getByText('All experiments'))
  await user.click(await screen.findByText('Run aaaaaaaa'))
  expect(await screen.findByText(first)).toBeTruthy()
  expect(screen.getByText(run.result_hash!)).toBeTruthy()
})

it('backs off during active phases and stops after a failure', async () => {
  expect([1, 2, 3, 4, 5].map(pollDelay)).toEqual([1000, 2000, 4000, 8000, 8000])
  expect(
    ['completed', 'cancelled', 'failed'].map((s) => active(s as Experiment['status'])),
  ).toEqual([false, false, false])
  vi.useFakeTimers()
  let calls = 0
  open('/experiments/' + first, () => {
    calls++
    return Response.json({
      ...run,
      status: calls === 1 ? 'queued' : calls === 2 ? 'running' : 'failed',
      progress: { cohort: calls > 1 ? 100 : 0 },
      failure: calls === 3 ? 'worker_interrupted' : null,
      summaries: [],
      result_hash: null,
    })
  })
  async function advance(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }
  await advance(10)
  await advance(10)
  expect(screen.getByText('queued')).toBeTruthy()
  await advance(1050)
  expect(screen.getByText('running')).toBeTruthy()
  expect(screen.getByText('100%')).toBeTruthy()
  await advance(1500)
  expect(calls).toBe(2)
  await advance(600)
  expect(screen.getByRole('alert').textContent).toContain('worker stopped')
  await advance(30000)
  expect(calls).toBe(3)
})

it('previews only saved orders in public mode without any worker requests', async () => {
  const calls = open('/simulate', () => Response.json([preset]), true)
  const slider = await screen.findByRole('slider')
  expect(screen.queryByText('Run experiment')).toBeNull()
  expect(screen.getAllByText('25.00%')).toHaveLength(2)
  expect(screen.getByText('Printable PDF')).toBeTruthy()
  fireEvent.change(slider, { target: { value: '2' } })
  expect(screen.queryByText('Printable PDF')).toBeNull()
  expect(screen.getAllByText('100.00%')).toHaveLength(4)
  expect(screen.getAllByText('2.50%')).toHaveLength(4)
  fireEvent.click(screen.getByText(/View run details/))
  expect(await screen.findByText(first)).toBeTruthy()
  expect(screen.queryByText('Clone settings')).toBeNull()
  expect(calls.mock.calls.map(([url]) => url)).toEqual(['/api/catalog', '/api/demo/presets'])
  expect(
    presetPreview(
      {
        ...preset,
        portfolios: { ...preset.portfolios, A: { ...preset.portfolios.A, net_loss_cents: null } },
      },
      1,
    ).summaries,
  ).toEqual([])
})

it('shows a session error for a missing run without enabling a fresh submission', async () => {
  open('/simulate?clone=' + first, () => new Response(null, { status: 404 }))
  expect((await screen.findByRole('alert')).textContent).toContain('unavailable in this session')
  expect(screen.queryByText('Run experiment')).toBeNull()
})

it('leaves an active run, returns from session history and stops on cancellation', async () => {
  const user = userEvent.setup()
  const running = { ...run, status: 'running', result_hash: null, finished_at: null, summaries: [] }
  let reads = 0
  const calls = open('/experiments/' + first, (url) => {
    if (url === '/api/experiments') return Response.json([running])
    reads++
    return Response.json(
      reads === 1 ? running : { ...running, status: 'cancelled', finished_at: run.finished_at },
    )
  })
  await user.click(await screen.findByText('All experiments'))
  await user.click(await screen.findByText('Run aaaaaaaa'))
  expect(await screen.findByText(/cancelled before publication/)).toBeTruthy()
  expect(screen.queryByRole('table')).toBeNull()
  expect(calls.mock.calls.every(([, init]) => init.method !== 'POST')).toBe(true)
})

it('keeps preset capture undefined for a nonpositive denominator', () => {
  const preview = presetPreview(
    {
      ...preset,
      portfolios: { ...preset.portfolios, A: { ...preset.portfolios.A, net_loss_cents: -300 } },
    },
    1,
  )
  expect(preview.summaries.every((s) => s.capture_pct === null)).toBe(true)
  expect(preview.summaries[0].selected_net_loss_cents).toBe(-300)
})
it('waits for Retry-After before polling again', async () => {
  vi.useFakeTimers()
  let calls = 0
  open('/experiments/' + first, () =>
    ++calls === 1
      ? new Response(null, { status: 429, headers: { 'Retry-After': '7' } })
      : Response.json(run),
  )
  await act(async () => {
    await vi.advanceTimersByTimeAsync(6900)
  })
  expect(calls).toBe(1)
  await act(async () => {
    await vi.advanceTimersByTimeAsync(200)
  })
  expect(calls).toBe(2)
})

it.each(['list', 'detail'])(
  'stops polling a stuck %s without inventing a terminal result',
  async (page) => {
    vi.useFakeTimers()
    let calls = 0
    const pending = { ...run, status: 'running', finished_at: null, summaries: [] }
    open(page === 'list' ? '/experiments' : '/experiments/' + first, () => {
      calls++
      return Response.json(page === 'list' ? [pending] : pending)
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300000)
    })
    const stopped = calls
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60000)
    })
    expect(calls).toBe(stopped)
    expect(screen.getByText(/Automatic updates paused/)).toBeTruthy()
  },
)
