import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { BookOpen, X } from 'lucide-react'
import { getCatalog, submitExperiment, type PortfolioContext, type Settings } from './api'
import { runPath, validSettings } from './experimentModel'
import { viewer } from './api'

export function FormulaDrawer({ ctx }: { ctx: PortfolioContext }) {
  const ref = useRef<HTMLDialogElement>(null)
  return (
    <>
      <button className="pf-secondary" onClick={() => ref.current?.showModal()}>
        <BookOpen size={16} />
        Score formulas
      </button>
      <dialog className="formula-drawer" aria-labelledby="formula-title" ref={ref}>
        <button className="close" aria-label="Close formulas" onClick={() => ref.current?.close()}>
          <X />
        </button>
        <h2 id="formula-title">Score formulas</h2>
        <p>
          Each portfolio groups loans by jurisdiction and origination vintage. This snapshot uses a{' '}
          {ctx.dpd}-day delinquency threshold.
        </p>
        <dl>
          <dt>Count rate · D / N</dt>
          <dd>
            D is the number of seriously delinquent loans. N counts every eligible active loan.
          </dd>
          <dt>Balance rate · U / B</dt>
          <dd>
            U is the unpaid principal on seriously delinquent loans. B is total unpaid principal.
          </dd>
          <dt>Behind balance · U</dt>
          <dd>
            Rank by affected dollars, including the full balance of each seriously delinquent loan.
          </dd>
          <dt>Total balance · B</dt>
          <dd>Rank by total dollars of exposure.</dd>
        </dl>
        <p>
          Higher scores rank first. Exact ties use alphabetical portfolio ID. A cutoff tie means
          ranks {ctx.k} and {ctx.k + 1} have equal scores. Each method selects exactly {ctx.k}{' '}
          portfolios.
        </p>
        <h3 className="mt-6">Subsequent outcomes</h3>
        <p>
          Coverage is the share of starting balance with known loss, calculated as (B − unknown
          balance) / B. Disclosed loss sums signed known amounts. Negative values indicate net
          gains.
        </p>
        <p>
          Capture uses the entire run’s disclosed net loss as its denominator. Changing the view
          leaves all scores, selections and the denominator fixed.
        </p>
      </dialog>
    </>
  )
}

export function ChangeUniverse({ ctx }: { ctx: PortfolioContext }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [minimum, setMinimum] = useState<number>()
  const lock = useRef(false)
  const key = useRef('')
  const navigate = useNavigate()
  const cache = useQueryClient()
  const { data: catalog } = useQuery({ queryKey: ['catalog'], queryFn: getCatalog })
  const mutation = useMutation({
    mutationFn: (p: Settings) => submitExperiment(p, key.current),
    retry: false,
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: ['experiments'] })
    },
    onError: () => {
      lock.current = false
    },
  })
  if (!catalog || viewer()) return null
  const choices = catalog.min_active_choices.filter((n) => n !== ctx.min_active)
  const settings = {
    ...catalog.default,
    vintage: ctx.vintage,
    snapshot_month: ctx.snapshot_month,
    dpd: ctx.dpd,
    k: ctx.k,
    min_active: minimum ?? choices[0],
  }
  if (!choices.length || !validSettings(catalog, settings)) return null
  return (
    <>
      <button className="action" onClick={() => ref.current?.showModal()}>
        Change eligible universe
      </button>
      <dialog
        ref={ref}
        aria-labelledby="new-run-title"
        onCancel={(e) => {
          if (mutation.isPending) e.preventDefault()
        }}
      >
        <button
          className="close"
          aria-label="Close"
          disabled={mutation.isPending}
          onClick={() => ref.current?.close()}
        >
          <X />
        </button>
        <h2 id="new-run-title">Change eligible universe</h2>
        <p>
          Create a new run with a different minimum loan count. The original run and all four
          rankings stay intact. View filters are excluded.
        </p>
        {!ctx.experiment && (
          <p>
            This preset uses the dashboard sample. The new run uses the separate{' '}
            {catalog.dataset_version} experiment dataset.
          </p>
        )}
        <label className="form-field my-5">
          Minimum active loans per portfolio
          <select
            value={settings.min_active}
            disabled={mutation.isPending}
            onChange={(e) => {
              setMinimum(Number(e.target.value))
              key.current = ''
              mutation.reset()
            }}
          >
            {choices.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        {mutation.error && <p role="alert">{mutation.error.message}</p>}
        <button
          className="action w-full"
          disabled={mutation.isPending}
          onClick={() => {
            if (lock.current) return
            lock.current = true
            key.current ||= crypto.randomUUID()
            mutation.mutate(settings, {
              onSuccess: (accepted) => navigate(runPath(accepted.run_id)),
            })
          }}
        >
          {mutation.isPending ? 'Submitting…' : 'Create new run'}
        </button>
      </dialog>
    </>
  )
}
