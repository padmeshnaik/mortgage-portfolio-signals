import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  CalendarDays,
  Check,
  ChevronDown,
  CircleHelp,
  Database,
  Play,
  SlidersHorizontal,
} from 'lucide-react'
import { submitExperiment, type Catalog, type Settings, type Experiment, type Method } from './api'
import { labels, month, releaseLabel } from './format'
import { runPath, validSettings } from './experimentModel'

function Choice({
  label,
  values,
  value,
  update,
  unit = '',
}: {
  label: string
  values: number[]
  value: number
  update: (n: number) => void
  unit?: string
}) {
  return (
    <fieldset>
      <legend>{label}</legend>
      <div className="segments">
        {values.map((n) => (
          <label key={n}>
            <input
              type="radio"
              name={label}
              value={n}
              checked={value === n}
              onChange={() => update(n)}
            />
            <span>
              {n}
              {unit}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function Field({
  label,
  options,
  value,
  update,
  format = String,
  unavailable = {},
}: {
  label: string
  options: (string | number)[]
  value: string | number
  update: (v: string) => void
  format?: (n: string) => string
  unavailable?: Record<string, string>
}) {
  return (
    <label className="form-field">
      {label}
      <span className="picker">
        <select required value={value} onChange={(e) => update(e.target.value)}>
          {options.map((v) => (
            <option key={v} value={v}>
              {format(String(v))}
            </option>
          ))}
          {Object.keys(unavailable).map((v) => (
            <option key={v} value={v} disabled>
              {month(v)} · Insufficient follow-up
            </option>
          ))}
        </select>
        <ChevronDown size={15} />
      </span>
    </label>
  )
}

export default function Simulator({
  catalog: c,
  source,
}: {
  catalog: Catalog
  source?: Experiment
}) {
  const [p, set] = useState<Settings>(source?.parameters ?? c.default)
  const navigate = useNavigate()
  const cache = useQueryClient()
  const locked = useRef(false)
  const key = useRef('')
  const submission = useMutation({
    mutationFn: ({ settings, id }: { settings: Settings; id: string }) =>
      submitExperiment(settings, id),
    retry: false,
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: ['experiments'] })
    },
    onError: () => {
      locked.current = false
    },
  })
  function change(patch: Partial<Settings>) {
    if (locked.current) return
    set({ ...p, ...patch })
    key.current = ''
    submission.reset()
  }
  const valid = validSettings(c, p)
  const start = Number(p.snapshot_month.slice(0, 4)) * 12 + Number(p.snapshot_month.slice(-2))
  function horizonMonth(i: number) {
    return month(String(Math.floor(i / 12)) + String((i % 12) + 1).padStart(2, '0'))
  }
  return (
    <>
      <div className="intro">
        <div>
          <h1>{source ? 'Clone settings' : 'New simulation'}</h1>
          <p>Compare how four ranking methods allocate the same review budget.</p>
        </div>
        <Link className="text-link" to="/experiments">
          View experiments →
        </Link>
      </div>
      {source && (
        <p className="note clone-note">
          Based on <Link to={runPath(source.run_id)}>run {source.run_id.slice(0, 8)}</Link>.
          Submitting creates a new run and keeps the original intact.
        </p>
      )}
      <form
        className="sim-grid"
        onSubmit={(e) => {
          e.preventDefault()
          if (!valid || locked.current) return
          locked.current = true
          key.current ||= crypto.randomUUID()
          submission.mutate(
            { settings: p, id: key.current },
            { onSuccess: (result) => navigate(runPath(result.run_id)) },
          )
        }}
      >
        <fieldset disabled={submission.isPending} className="panel form-panel">
          <div className="form-section">
            <h2>
              <Database />
              Portfolio cohort
            </h2>
            <div className="form-fields">
              <Field
                label="Dataset"
                options={c.dataset_versions}
                value={p.dataset_version}
                update={(v) => change({ dataset_version: v })}
              />
              <Field
                label="Origination vintage"
                options={c.vintages}
                value={p.vintage}
                update={(v) => change({ vintage: Number(v) })}
              />
              <Field
                label="Snapshot"
                options={c.snapshots}
                value={p.snapshot_month}
                format={month}
                unavailable={c.unavailable_snapshots}
                update={(v) => change({ snapshot_month: v })}
              />
              <Field
                label="Outcome horizon"
                options={c.horizons}
                value={p.horizon_months}
                format={(s) => s + ' months'}
                update={(v) => change({ horizon_months: Number(v) })}
              />
            </div>
            {Object.entries(c.unavailable_snapshots).map(([date, required]) => (
              <p className="date-note" key={date}>
                <CircleHelp size={16} />
                {month(date)} is unavailable. The outcome window and {c.disclosure_buffer_months}
                -month disclosure buffer need data through {month(required)}. Data ends{' '}
                {month(c.cutoff_month)}.
              </p>
            ))}
          </div>
          <div className="form-section">
            <h2>
              <SlidersHorizontal />
              Review rules
            </h2>
            <div className="form-fields">
              <Choice
                label="Delinquency threshold"
                values={Object.keys(c.dpd_to_bucket).map(Number)}
                value={p.dpd}
                update={(dpd) => change({ dpd })}
                unit=" DPD"
              />
              <Choice
                label="Minimum active loans"
                values={c.min_active_choices}
                value={p.min_active}
                update={(min_active) => change({ min_active })}
              />
              <Choice
                label="Review budget (K)"
                values={c.k_choices}
                value={p.k}
                update={(k) => change({ k })}
              />
              <p className="rule-help">
                Review the {p.k === 1 ? 'top portfolio' : 'top ' + p.k + ' portfolios'} per method.
                Require at least {p.min_active} active {p.min_active === 1 ? 'loan' : 'loans'} per
                portfolio.
              </p>
            </div>
          </div>
        </fieldset>
        <section className="panel plan">
          <h2>Experiment summary</h2>
          <div className="plan-dates">
            <CalendarDays size={18} />
            <div>
              Outcome period
              <strong>
                {horizonMonth(start)} – {horizonMonth(start + p.horizon_months - 1)}
              </strong>
            </div>
          </div>
          <dl>
            <dt>Release</dt>
            <dd>{releaseLabel(c.release)}</dd>
            <dt>Ranking methods</dt>
          </dl>
          <ul>
            {c.methods.map((m) => (
              <li key={m}>
                <Check size={16} />
                {labels[m as Method] ?? m}
              </li>
            ))}
          </ul>
          <p className="subtle">
            The same loans and cutoff apply to all methods. Rankings freeze before outcomes are
            measured.
          </p>
          {!valid && <p role="alert">Choose settings supported by this catalog.</p>}
          {submission.isError && (
            <p role="alert">
              {submission.error.message} Retry without changing settings to reuse the request key.
            </p>
          )}
          <button type="submit" disabled={!valid || submission.isPending} className="action">
            <Play size={16} />
            {submission.isPending
              ? 'Submitting…'
              : submission.isError
                ? 'Retry submission'
                : 'Run experiment'}
          </button>
        </section>
      </form>
    </>
  )
}
