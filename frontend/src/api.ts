import type { components, paths } from './schema'

type Schemas = components['schemas']
let session: Schemas['SessionInfo'] | undefined
export const currentRole = () => session?.role
export const canResearch = () => session?.role === 'analyst' || session?.role === 'admin'
export const viewer = () => session?.role === 'viewer'
export async function readSession(signal?: AbortSignal) {
  const result = await startup('/api/auth/session', signal)
  if (typeof result?.private !== 'boolean') throw new Error('Invalid session response.')
  if (session?.private && result.csrf !== session.csrf) window.location.reload()
  session = result
  return result
}
export async function signOut() {
  await request<void>('/api/auth/logout', '', { method: 'POST' })
  window.location.replace('/')
}
export type Run = Schemas['DemoRun']
export type History = Schemas['History']
export type Method = Schemas['Selection']['method']
export type Portfolio = Schemas['Portfolio']
export type Catalog = Schemas['Catalog']
export type Settings = Schemas['Configuration']
export type Experiment = Schemas['Experiment']
export type Preset = Schemas['Preset']
export type PortfolioRow = Schemas['PortfolioRow']
export type PortfolioContext = Schemas['PortfolioContext']
export type PortfolioPage = Schemas['PortfolioPage']
export type LoanHistory = Schemas['LoanHistory']
export type RunComparison = Schemas['RunComparison']
export type BudgetPoint = Schemas['BudgetPoint']
export type QualityReport = Schemas['QualityReport']
export type QualityCheck = Schemas['Check']
export type BacktestReport = Schemas['BacktestReport']
export type Artifact = Schemas['Artifact']
export type BacktestPlan = Schemas['ProtocolRequest']
export type PortfolioFilters = NonNullable<
  paths['/api/runs/{run_id}/portfolios']['get']['parameters']['query']
>

type GetPath = {
  [P in keyof paths]: paths[P] extends { get: { responses: { 200: unknown } } } ? P : never
}[keyof paths]

type Payload<P extends GetPath> = paths[P]['get']['responses'][200]['content']['application/json']

class ApiError extends Error {
  status: number
  retryMs: number
  constructor(status: number, retryAfter: string | null = null) {
    const seconds = Number(retryAfter)
    const retryMs = Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds * 1000) : 60000
    const reasons: Record<number, string> = {
      401: 'Session expired. Reload to start a new session.',
      403: 'Execution is disabled.',
      404: 'This run is unavailable in this session.',
      409: 'This request conflicts with an existing run.',
      422: 'These settings are no longer supported. Reload the catalog.',
      429: 'Request limit reached. Retry in ' + Math.ceil(retryMs / 1000) + ' seconds.',
    }
    super(reasons[status] ?? 'Request failed (' + status + ')')
    this.status = status
    this.retryMs = retryMs
  }
}

export function retryStatusRead(attempt: number, error: Error) {
  return (
    attempt < 2 &&
    (error instanceof ApiError
      ? error.status >= 500 || error.status === 429
      : error instanceof TypeError || error.name === 'TimeoutError')
  )
}

export function statusRetryDelay(error: Error, fallback: number) {
  return error instanceof ApiError && error.status === 429
    ? Math.max(fallback, error.retryMs)
    : fallback
}

// Only static public builds retry these two idempotent reads. Each attempt has
// its own timeout and the entire sequence (including waits) has a hard deadline.
class WakingUp extends Error {}

function waitForRetry(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel)
      resolve()
    }, ms)
    function cancel() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', cancel, { once: true })
  })
}

async function startup<P extends '/api/auth/session' | '/api/demo/runs'>(
  path: P,
  signal?: AbortSignal,
): Promise<Payload<P>> {
  if (import.meta.env.VITE_PUBLIC_MODE !== 'true' || session?.private)
    return get(path)
  const deadline = AbortSignal.timeout(95000)
  const active = signal ? AbortSignal.any([signal, deadline]) : deadline
  const delays = [2000, 4000, 8000, 16000, 24000, 24000]
  await Promise.resolve()
  for (let attempt = 0; ; attempt++) {
    active.throwIfAborted()
    try {
      return await request<Payload<P>>(path, '', { signal: active })
    } catch (error) {
      const transient =
        error instanceof WakingUp ||
        error instanceof TypeError ||
        (typeof error === 'object' && error !== null && 'name' in error && error.name === 'TimeoutError') ||
        (error instanceof ApiError && [408, 502, 503, 504].includes(error.status))
      if (!transient || attempt >= delays.length || active.aborted) throw error
      await waitForRetry(delays[attempt], active)
    }
  }
}

function mime(res: Response) {
  return res.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()
}

async function request<T>(
  path: keyof paths,
  runId = '',
  init?: RequestInit,
  suffix = '',
  resourceId = '',
): Promise<T> {
  const url = path
    .replace('{run_id}', encodeURIComponent(runId))
    .replace('{portfolio_id}', encodeURIComponent(resourceId))
    .replace('{loan_id}', encodeURIComponent(resourceId))
  const res = await fetch(url + suffix, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...init?.headers,
      ...(init?.method === 'POST' && session?.csrf ? { 'X-CSRF-Token': session.csrf } : {}),
    },
    signal: init?.signal
      ? AbortSignal.any([init.signal, AbortSignal.timeout(15000)])
      : AbortSignal.timeout(15000),
  })
  if (!res.ok) {
    if (res.status === 429 && res.headers.has('Retry-After'))
      throw new ApiError(429, res.headers.get('Retry-After'))
    if (res.status === 401 && session?.private) window.location.reload()
    if (path.startsWith('/api/backtests')) {
      if (res.status === 409)
        throw new Error(
          'Check the freeze state and release. If the engine changed, save a new protocol.',
        )
      if (res.status === 422)
        throw new Error('Check the annual range, holdout, vintages and thresholds.')
      if (res.status === 429) throw new Error('This session has reached its saved protocol limit.')
    }
    if (path.endsWith('/quality') && res.status === 404)
      throw new Error('Quality report unavailable for this run or session.')
    if (path.endsWith('/compare') && res.status === 404)
      throw new Error('Comparison unavailable for this run or session.')
    if (path.endsWith('/compare') && res.status === 409)
      throw new Error('Published results do not reconcile. Comparison unavailable.')
    if (path.includes('/loans') && res.status === 404)
      throw new Error('Loan history is unavailable for this run.')
    if (path.startsWith('/api/runs/') && res.status === 422)
      throw new Error('Invalid filters. Reset the view and check the ranges.')
    if (path.startsWith('/api/runs/') && res.status === 404)
      throw new Error('Run or portfolio unavailable in this session.')
    throw new ApiError(res.status)
  }
  if (res.status === 204) {
    if (init?.method !== 'POST') throw new Error('Missing API response.')
    return undefined as T
  }
  const type = mime(res)
  if (type === 'text/html') throw new WakingUp('Unexpected page from the API.')
  if (type !== 'application/json') throw new Error('Unexpected API response format.')
  try {
    return await res.json()
  } catch (error) {
    if (error instanceof SyntaxError) throw new Error('Invalid JSON response.', { cause: error })
    throw error
  }
}

function get<P extends GetPath>(path: P, runId = '') {
  return request<Payload<P>>(path, runId)
}

export async function getCatalog(): Promise<Catalog | null> {
  if (import.meta.env.VITE_PUBLIC_MODE === 'true') return null
  try {
    return await get('/api/catalog')
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) return null
    throw e
  }
}
export const getPresets = () => get('/api/demo/presets')
function reportScope(run: string, other?: string) {
  const valid = /^(?:[a-f0-9]{32}|[a-f0-9]{64})$/
  if (!valid.test(run) || (other !== undefined && (!valid.test(other) || other === run)))
    throw new Error('Choose valid, distinct completed runs.')
  return other ? '?compare=' + other : ''
}
export function historyComparison(run: string, other: string) {
  return request<Schemas['HistoryComparison']>(
    '/api/runs/{run_id}/history-comparison',
    run,
    undefined,
    reportScope(run, other),
  )
}
export async function fetchArtifact(run: string, kind: Artifact['kind'], other?: string) {
  const files = await request<Artifact[]>(
    '/api/runs/{run_id}/exports',
    run,
    { method: run.length === 32 && canResearch() ? 'POST' : 'GET' },
    reportScope(run, other),
  )
  const file = files.find((f) => f.kind === kind)
  if (!file || !/^[a-f0-9]{32}$/.test(file.artifact_id))
    throw new Error('No authorized export is available.')
  const path: keyof paths = '/api/artifacts/{artifact_id}'
  const response = await fetch(path.replace('{artifact_id}', file.artifact_id), {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
  })
  if (!response.ok) throw new ApiError(response.status, response.headers.get('Retry-After'))
  const media = { csv: 'text/csv', json: 'application/json', pdf: 'application/pdf' }
  if (mime(response) !== media[kind]) throw new Error('Unexpected report format.')
  const content = await response.blob()
  if (content.size !== file.size_bytes) throw new Error('Incomplete download. Please retry.')
  return content
}
export const listBacktests = () => get('/api/backtests')
export function getBacktest(key: string) {
  if (key === 'preview' || key === 'pilot')
    return request<BacktestReport>(
      '/api/backtests/preset',
      '',
      undefined,
      '?pilot=' + String(key === 'pilot'),
    )
  if (!/^[a-f0-9]{32}$/.test(key)) throw new Error('Invalid backtest link.')
  return get('/api/backtests/{run_id}', key)
}
export function saveBacktest(plan: BacktestPlan) {
  return request<BacktestReport>('/api/backtests', '', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(plan),
  })
}
export function advanceBacktest(key: string, step: 'freeze' | 'holdout') {
  return request<BacktestReport>(
    step === 'freeze' ? '/api/backtests/{run_id}/freeze' : '/api/backtests/{run_id}/holdout',
    key,
    { method: 'POST' },
  )
}
export const runQualityExample = () => get('/api/quality/synthetic-example')
export async function getQuality(runId: string) {
  if (!/^(?:[a-f0-9]{32}|[a-f0-9]{64})$/.test(runId)) throw new Error('Invalid run link.')
  const data = await get('/api/runs/{run_id}/quality', runId)
  if (
    data.run_id !== runId ||
    (data.context && data.context.run_id !== runId) ||
    data.checks.some((c) => c.run_id !== runId || c.snapshot_month !== data.snapshot_month)
  )
    throw new Error('Validation evidence does not match this run.')
  return data
}
export async function getComparison(runId: string) {
  if (!/^(?:[a-f0-9]{32}|[a-f0-9]{64})$/.test(runId)) throw new Error('Invalid run link.')
  const data = await get('/api/runs/{run_id}/compare', runId)
  const ctx = data.context
  if (
    ctx.run_id !== runId ||
    ctx.total_net_loss_cents == null ||
    ctx.k < 1 ||
    ctx.k > ctx.population ||
    data.methods.length !== 4 ||
    new Set(data.methods.map((row) => row.method)).size !== 4 ||
    data.methods.some(
      ({ curve }) =>
        curve.length !== ctx.population || curve.some((point, index) => point.k !== index + 1),
    )
  )
    throw new Error('Comparison does not match this run.')
  return data
}
const loanScope = (runId: string) =>
  /^[a-f0-9]{64}$/.test(runId) || (canResearch() && /^[a-f0-9]{32}$/.test(runId))
const syntheticId = /^SYN-[A-Z]{2}-[0-9]{4}$/

export async function getLoanOptions(runId: string, portfolioId: string) {
  if (!loanScope(runId) || !/^[A-Z]{2}_[0-9]{4}$/.test(portfolioId))
    throw new Error('Invalid demo portfolio.')
  const options = await request<Schemas['LoanOption'][]>(
    '/api/runs/{run_id}/portfolios/{portfolio_id}/loans',
    runId,
    undefined,
    '',
    portfolioId,
  )
  if (
    options.some(
      (item) =>
        !syntheticId.test(item.loan_id) || item.loan_id.slice(4, 6) !== portfolioId.slice(0, 2),
    )
  )
    throw new Error('Invalid synthetic loan list.')
  return options
}

export async function getLoan(runId: string, loanId: string) {
  if (!loanScope(runId) || !syntheticId.test(loanId))
    throw new Error('Only synthetic demo loan links are supported.')
  const data = await request<LoanHistory>(
    '/api/runs/{run_id}/loans/{loan_id}',
    runId,
    undefined,
    '',
    loanId,
  )
  if (data.run_id !== runId || data.loan_id !== loanId || data.release !== 'risklens-synthetic-v1')
    throw new Error('History does not match this demo loan.')
  return data
}
export async function getPortfolioView(
  runId: string,
  portfolioId: string | undefined,
  query: string,
) {
  if (!/^[a-zA-Z0-9_-]+$/.test(runId) || (portfolioId && !/^[a-zA-Z0-9_-]+$/.test(portfolioId)))
    throw new Error('Invalid portfolio link.')
  const result = portfolioId
    ? await request<Schemas['PortfolioDetail']>(
        '/api/runs/{run_id}/portfolios/{portfolio_id}',
        runId,
        undefined,
        '',
        portfolioId,
      )
    : await request<PortfolioPage>(
        '/api/runs/{run_id}/portfolios',
        runId,
        undefined,
        query ? '?' + query : '',
      )
  if (
    result.context?.run_id !== runId ||
    ('portfolio' in result && result.portfolio?.portfolio_id !== portfolioId)
  )
    throw new Error('The response does not match this run.')
  return result
}
export const getExperiments = () => get('/api/experiments')
export async function getExperiment(id: string) {
  if (!/^[a-f0-9]{32}$/.test(id)) throw new ApiError(404)
  const result = await get('/api/experiments/{run_id}', id)
  if (result.run_id !== id) throw new Error('Unexpected experiment ID.')
  return result
}
export async function submitExperiment(settings: Settings, key: string) {
  const accepted = await request<Schemas['Accepted']>('/api/experiments', '', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
    body: JSON.stringify(settings),
  })
  if (
    !/^[a-f0-9]{32}$/.test(accepted.run_id) ||
    accepted.status_url !== '/api/experiments/' + accepted.run_id
  )
    throw new Error('Invalid submission response.')
  return accepted
}

export const getRuns = (signal?: AbortSignal) => startup('/api/demo/runs', signal)
export async function getHistory(run: Run) {
  const history = await get('/api/demo/runs/{run_id}/outcomes', run.run_id)
  if (
    history.run_id !== run.run_id ||
    run.selections.some((s) => !history.methods.some((m) => m.method === s.method)) ||
    run.portfolios.some((p) => !Object.hasOwn(history.portfolio_loss_cents, p.portfolio_id))
  ) {
    throw new Error('Outcomes do not match this snapshot')
  }
  return history
}
