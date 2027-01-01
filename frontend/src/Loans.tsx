import { TimingNotice } from './Availability'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, FlaskConical } from 'lucide-react'
import { Navigation } from './Dashboard'
import { getLoan, getLoanOptions, type LoanHistory } from './api'
import { money, month, stateNames, releaseLabel } from './format'
import { portfoliosPath } from './portfolioModel'
import './loans.css'

const descriptions: Record<string, string> = {
  normal_payoff: 'Normal payoff',
  qualifying_missing_loss: 'Qualifying exit with no reported amount',
  incomplete_followup: 'Incomplete follow-up',
  disclosure_unavailable: 'Disclosure unavailable at the information cutoff',
  inconsistent_exit_evidence: 'Inconsistent exit evidence',
  observed_no_qualifying_exit: 'Final month observed without a qualifying exit',
  disclosed_loss: 'Reported disposition amount',
  other_exit: 'Other exit',
}

export function LoanPicker({ runId, portfolioId }: { runId: string; portfolioId: string }) {
  const { search } = useLocation()
  const [selected, choose] = useState('')
  const options = useQuery({
    queryKey: ['loan-options', runId, portfolioId],
    queryFn: () => getLoanOptions(runId, portfolioId),
    staleTime: 0,
    gcTime: 0,
  })
  const id = selected || options.data?.[0]?.loan_id
  return (
    <section className="panel pf-section loan-picker">
      <h2>Synthetic loan histories</h2>
      {options.isPending ? (
        <p role="status">Loading demo loans…</p>
      ) : options.error ? (
        <p role="alert">{options.error.message}</p>
      ) : id ? (
        <div>
          <select aria-label="Synthetic loan" value={id} onChange={(e) => choose(e.target.value)}>
            {options.data.map((item) => (
              <option key={item.loan_id} value={item.loan_id}>
                {item.loan_id} · {descriptions[item.reason] ?? 'Unavailable'}
              </option>
            ))}
          </select>
          <Link className="pf-secondary" to={'/runs/' + runId + '/loans/' + id + search}>
            View loan history <ArrowRight size={15} />
          </Link>
        </div>
      ) : (
        <p>No histories available.</p>
      )}
    </section>
  )
}

type Points = LoanHistory['through_snapshot']
function Timeline({
  points,
  title,
  effective,
}: {
  points: Points
  title: string
  effective?: string | null
}) {
  return (
    <table className="loan-months" aria-label={title}>
      <thead>
        <tr>
          <th>Month</th>
          <th>Principal</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        {points.map((point) => {
          const special = point.status === 'RA' || point.status === 'XX'
          const gap = point.source === 'gap' || point.source === 'after_exit'
          return (
            <tr key={point.month} className={'loan-' + point.source}>
              <th scope="row">
                {month(point.month)}
                {point.source === 'illustration' && <small>Illustrative</small>}
                {point.source === 'snapshot' && <small>Snapshot</small>}
                {point.source === 'observation' && <small>Observed</small>}
                {point.month === effective && <small>Exit effective</small>}
              </th>
              {gap ? (
                <td colSpan={2}>
                  {point.source === 'gap' ? 'Gap · no observation' : 'After exit'}
                </td>
              ) : (
                <>
                  <td>
                    {point.principal_cents == null ? 'Unavailable' : money(point.principal_cents)}
                  </td>
                  <td>
                    {special ? (
                      <strong>
                        {point.status}
                        <small>Excluded</small>
                      </strong>
                    ) : (
                      (point.status ?? 'Unavailable')
                    )}
                  </td>
                </>
              )}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function History({ loan }: { loan: LoanHistory }) {
  const c = loan.contribution
  const signed = loan.known_loss_cents
  const reason = descriptions[loan.reason] ?? 'Unavailable'
  return (
    <>
      <div className="intro">
        <div>
          <h1>{loan.loan_id}</h1>
          <p>
            {stateNames[loan.state] ?? loan.state} · {loan.portfolio_id} · {releaseLabel(loan.release)}
          </p>
        </div>
      </div>
      <div className="loan-grid">
        <section className="panel pf-section">
          <p className="loan-kicker">At the snapshot</p>
          <h2>Score contribution · {month(loan.snapshot_month)}</h2>
          <dl className="pf-metrics">
            <div>
              <dt>Loans · N</dt>
              <dd>{c.loans}</dd>
            </div>
            <div>
              <dt>Seriously behind · D</dt>
              <dd>{c.behind_loans}</dd>
            </div>
            <div>
              <dt>Principal · B</dt>
              <dd>{money(c.balance_cents)}</dd>
            </div>
            <div>
              <dt>Affected balance · U</dt>
              <dd>{money(c.behind_balance_cents)}</dd>
            </div>
          </dl>
          <p className="subtle">
            {c.behind_loans ? 'This loan meets' : 'This loan falls below'} the bucket{' '}
            {loan.serious_bucket} threshold. Portfolio rates use D/N and U/B.
          </p>
          <h3>Outstanding principal and status</h3>
          <Timeline title="History through snapshot" points={loan.through_snapshot} />
          <p className="subtle">
            The five earlier months are fictional examples. Only the snapshot row enters the score.
            RA and XX are special statuses excluded from eligibility.
          </p>
          <h3>Original attributes</h3>
          <p>
            {stateNames[loan.state] ?? loan.state} ({loan.state}) · Vintage {loan.vintage}
          </p>
          <p className="subtle">
            Original balance, interest rate and modification history are unavailable in this
            release.
          </p>
        </section>
        <section className="panel pf-section">
          <p className="loan-kicker">Subsequent performance</p>
          <TimingNotice policy={loan.availability} />
          <h2>
            {month(loan.outcome_start)} – {month(loan.outcome_end)}
          </h2>
          <dl className="pf-metrics">
            <div>
              <dt>Signed net loss</dt>
              <dd>
                {money(signed)}
                {signed !== null && signed < 0 && ' (gain)'}
              </dd>
            </div>
            <div>
              <dt>Final month observed</dt>
              <dd>{loan.seen_at_end ? 'Yes' : 'No'}</dd>
            </div>
            <div>
              <dt>Exit code</dt>
              <dd>{loan.exit_code ?? 'None reported'}</dd>
            </div>
            <div>
              <dt>Effective month</dt>
              <dd>{loan.effective_month ? month(loan.effective_month) : 'Unavailable'}</dd>
            </div>
            <div>
              <dt>Exit reported</dt>
              <dd>{loan.reporting_month ? month(loan.reporting_month) : 'Unavailable'}</dd>
            </div>
            <div>
              <dt>Loss disclosed</dt>
              <dd>{loan.disclosure_month ? month(loan.disclosure_month) : 'Unavailable'}</dd>
            </div>
          </dl>
          <p className={signed === null ? 'loan-unknown' : 'score'}>
            {signed === null ? 'Unknown amount · ' : ''}
            {reason}
          </p>
          <h3>Monthly follow-up</h3>
          <Timeline
            title="Outcome window"
            points={loan.follow_up}
            effective={loan.effective_month}
          />
          <p className="subtle">
            A gap means no monthly record. An observed month can still lack principal or status. A
            final observation alone cannot establish continuous coverage.
          </p>
        </section>
      </div>
    </>
  )
}

export function LoanPage() {
  const { runId = '', loanId = '' } = useParams()
  const { search } = useLocation()
  const result = useQuery({
    queryKey: ['loan', runId, loanId],
    queryFn: () => getLoan(runId, loanId),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })
  useEffect(() => {
    document.getElementById('content')?.focus()
  }, [runId, loanId])
  const loan = result.data
  return (
    <div className="experiments pf loan-page">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <Navigation />
      <div className="workspace">
        <header>
          <div className="flex items-center gap-3">
            <span className="page-name">Loan history</span>
            <span className="badge">
              <FlaskConical size={14} />
              Synthetic demo
            </span>
          </div>
          {loan && (
            <div className="context">
              <div>
                Vintage <b>{loan.vintage}</b>
              </div>
              <div>
                Snapshot <b>{month(loan.snapshot_month)}</b>
              </div>
              <div>
                Threshold <b>{loan.serious_bucket * 30} DPD</b>
              </div>
            </div>
          )}
        </header>
        <main id="content" tabIndex={-1}>
          <Link
            className="text-link back"
            to={loan ? portfoliosPath(runId, loan.portfolio_id) + search : '/'}
          >
            <ArrowLeft size={15} />
            {loan ? 'Back to ' + loan.portfolio_id : 'Back to dashboard'}
          </Link>
          {result.isPending ? (
            <p className="panel notice" role="status">
              Loading loan history…
            </p>
          ) : result.error ? (
            <div className="panel notice" role="alert">
              {result.error.message}{' '}
              <button className="text-link" onClick={() => result.refetch()}>
                Try again
              </button>
            </div>
          ) : (
            <History loan={result.data} />
          )}
        </main>
      </div>
    </div>
  )
}
