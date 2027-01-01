import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { FlaskConical } from 'lucide-react'
import {
  getCatalog,
  getExperiment,
  getExperiments,
  getPresets,
  retryStatusRead,
  statusRetryDelay,
  type Catalog,
  type Experiment,
} from './api'
import { Navigation } from './Dashboard'
import Simulator from './Simulator'
import { RunList, RunDetails, Results } from './RunViews'
import { active, pollDelay, presetPreview, runPath } from './experimentModel'
import { month } from './format'
import './experiments.css'
import { viewer } from './api'

type Page = 'simulate' | 'list' | 'detail'

function Notice({ query }: { query: { error: Error | null; refetch: () => unknown } }) {
  return query.error ? (
    <div className="panel notice" role="alert">
      {query.error.message}
      <button className="text-link" onClick={() => query.refetch()}>
        Try again
      </button>
      <Link className="text-link" to="/experiments">
        All experiments
      </Link>
    </div>
  ) : (
    <div className="panel notice" role="status">
      Loading experiment workspace…
    </div>
  )
}

// Allow the server's three-minute deadline plus a sweep and network margin.
function usePollingWindow() {
  const [until, setUntil] = useState(() => Date.now() + 210000)
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setPaused(true), Math.max(0, until - Date.now()))
    return () => clearTimeout(timer)
  }, [until])
  return {
    paused,
    open: () => Date.now() < until,
    resume: () => {
      setUntil(Date.now() + 210000)
      setPaused(false)
    },
  }
}

function Paused({ resume }: { resume: () => void }) {
  return (
    <div className="panel notice" role="status">
      Automatic updates paused. The last status may be out of date.{' '}
      <button className="text-link" onClick={resume}>
        Refresh status
      </button>
    </div>
  )
}

function SessionList() {
  const window = usePollingWindow()
  const list = useQuery({
    queryKey: ['experiments'],
    queryFn: getExperiments,
    staleTime: 0,
    retry: retryStatusRead,
    retryDelay: (n, error) => statusRetryDelay(error, pollDelay(n + 1)),
    refetchInterval: ({ state }) =>
      window.open() && !state.error && state.data?.some((run) => active(run.status))
        ? pollDelay(state.dataUpdateCount)
        : false,
  })
  if (!list.data || list.error) return <Notice query={list} />
  return (
    <>
      {window.paused && list.data.some((r) => active(r.status)) && (
        <Paused
          resume={() => {
            window.resume()
            void list.refetch()
          }}
        />
      )}
      <RunList runs={list.data} />
    </>
  )
}

function useRun(id: string) {
  const window = usePollingWindow()
  const query = useQuery({
    queryKey: ['experiment', id],
    queryFn: () => getExperiment(id),
    retry: retryStatusRead,
    retryDelay: (n, error) => statusRetryDelay(error, pollDelay(n + 1)),
    staleTime: ({ state }) => (state.data && !active(state.data.status) ? Infinity : 0),
    refetchInterval: ({ state }) =>
      window.open() && !state.error && state.data && active(state.data.status)
        ? pollDelay(state.dataUpdateCount)
        : false,
  })
  return {
    ...query,
    paused: window.paused && query.data && active(query.data.status),
    resume: () => {
      window.resume()
      void query.refetch()
    },
  }
}

function Comparison({ id, run }: { id: string; run: Experiment }) {
  const other = useRun(id)
  if (!other.data || other.error)
    return (
      <>
        <Notice query={other} />
        <Results run={run} />
      </>
    )
  return (
    <>
      {other.paused && <Paused resume={other.resume} />}
      <Results run={run} other={other.data} />
    </>
  )
}

function SessionRun({ id, clone }: { id: string; clone?: Catalog }) {
  const [search] = useSearchParams()
  const query = useRun(id)
  if (!query.data || query.error) return <Notice query={query} />
  const run = query.data
  if (clone) return <Simulator key={id} source={run} catalog={clone} />
  const other = search.get('compare')
  return (
    <>
      {query.paused && <Paused resume={query.resume} />}
      <RunDetails run={run} />
      {run.status === 'completed' &&
        (other && other !== id ? <Comparison id={other} run={run} /> : <Results run={run} />)}
    </>
  )
}

function PublicRuns({ page, id }: { page: Page; id?: string }) {
  const query = useQuery({ queryKey: ['presets'], queryFn: getPresets })
  const [search, setSearch] = useSearchParams()
  if (!query.data || query.error) return <Notice query={query} />
  const presets = query.data
  if (page === 'list') return <RunList runs={presets.map((p) => presetPreview(p, p.k))} readOnly />
  const selectedId = page === 'detail' ? id : search.get('preset')
  const preset = selectedId ? presets.find((p) => p.run_id === selectedId) : presets[0]
  if (!preset)
    return (
      <p className="panel notice">
        No matching preset is available.{' '}
        <Link className="text-link" to="/experiments">
          View presets
        </Link>
      </p>
    )
  const limit = Object.keys(preset.portfolios).length
  const requested = Number(search.get('k'))
  const k =
    Number.isInteger(requested) && requested >= 1 && requested <= limit ? requested : preset.k
  const run = presetPreview(preset, k)
  const other = presets.find((p) => p.run_id === search.get('compare') && p !== preset)
  return (
    <>
      {page === 'simulate' ? (
        <div className="intro">
          <div>
            <h1>Explore a preset</h1>
            <p>Preview the review budget on a completed synthetic run.</p>
          </div>
          <Link className="text-link" to={runPath(run.run_id) + '?k=' + k}>
            View run details →
          </Link>
        </div>
      ) : (
        <RunDetails run={presetPreview(preset, preset.k)} readOnly />
      )}
      <section className="panel preview">
        {page === 'simulate' && (
          <label className="form-field">
            Preset snapshot
            <select value={run.run_id} onChange={(e) => setSearch({ preset: e.target.value })}>
              {presets.map((p) => (
                <option key={p.run_id} value={p.run_id}>
                  {month(p.snapshot_month)} · {p.vintage} vintage · {p.dpd} DPD
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="budget">
          <label htmlFor="budget">
            Review budget (K){' '}
            <strong>
              {k} of {limit}
            </strong>
          </label>
          <input
            type="range"
            min={1}
            max={limit}
            value={k}
            id="budget"
            onChange={(e) => {
              search.set('k', e.target.value)
              setSearch(search, { replace: true })
            }}
          />
        </div>
        <p className="subtle">
          This local preview uses the saved ranking order. The preset stays at K = {preset.k}. No
          job is submitted.
        </p>
      </section>
      <Results run={run} other={other && presetPreview(other, other.k)} preview={k !== preset.k} />
    </>
  )
}

function Session({ page, id, catalog }: { page: Page; id?: string; catalog: Catalog }) {
  const [search] = useSearchParams()
  const clone = search.get('clone')
  if (page === 'simulate' && viewer())
    return (
      <p className="panel notice">
        Analyst access is required to submit experiments.{' '}
        <Link className="text-link" to="/experiments">
          View history
        </Link>
      </p>
    )
  if (page === 'simulate')
    return clone ? (
      <SessionRun key={clone} id={clone} clone={catalog} />
    ) : (
      <Simulator catalog={catalog} />
    )
  if (id) return <SessionRun key={id} id={id} />
  return <SessionList />
}

export default function ExperimentWorkspace({ page }: { page: Page }) {
  const { runId } = useParams()
  const { hash } = useLocation()
  const content = useRef<HTMLElement>(null)
  useEffect(() => {
    if (hash) return
    content.current?.focus({ preventScroll: true })
    content.current?.scrollIntoView?.({ block: 'start' })
  }, [page, runId, hash])
  const catalog = useQuery({ queryKey: ['catalog'], queryFn: getCatalog })
  return (
    <div className="experiments">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">
              {{ simulate: 'Simulator', list: 'Experiments', detail: 'Run details' }[page]}
            </span>
            <span className="badge">
              <FlaskConical size={14} /> Synthetic demo
            </span>
          </div>
          <div className="context">
            {catalog.data === null
              ? 'Read-only presets'
              : catalog.data && 'Session history · Last 50 runs'}
          </div>
        </header>
        <main id="content" tabIndex={-1} ref={content}>
          {catalog.isPending || catalog.isError ? (
            <Notice query={catalog} />
          ) : catalog.data === null ? (
            <PublicRuns page={page} id={runId} />
          ) : (
            <Session page={page} id={runId} catalog={catalog.data} />
          )}
        </main>
      </div>
    </div>
  )
}
