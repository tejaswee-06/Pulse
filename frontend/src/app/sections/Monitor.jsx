import { useState } from 'react'
import { api } from '../api'
import { humanCode, num, pct, when } from '../format'
import { refreshAll, toast, useApp } from '../store'
import { useResource } from '../useResource'
import { useNavigate } from 'react-router-dom'
import { ArmBars, Card, Chip, Empty, ErrorState, Loading, SectionHead } from '../ui/kit'

const TONE = { PASS: 'ok', WARN: 'warn', FAIL: 'bad' }
const OVERALL = { OK: ['Experiment is healthy', 'ok'], WARNING: ['Watch closely', 'warn'], BROKEN: ['Experiment is broken', 'bad'] }

export default function Monitor({ campaignId: idProp }) {
  const { campaignId: stored, tick, me } = useApp()
  const campaignId = idProp || stored
  const nav = useNavigate()
  const m = useResource(() => api.monitor(campaignId), [campaignId, tick], { enabled: !!campaignId })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const x = m.data
  const finish = async () => {
    setBusy(true)
    setErr(null)
    try {
      if (me?.data_mode === 'DEMO') await api.demoAdvance(campaignId)
      else await api.complete(campaignId)
      refreshAll()
      toast('Measurement finished. The verdict is ready.', 'ok')
      nav(`/app/results/${campaignId}`)
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <SectionHead kicker="How is your campaign doing?" title="Can we still trust the experiment?" mood="think">
        Live checks on assignment, delivery, contamination, missing data and spend.
      </SectionHead>
      {!campaignId && <Empty title="No campaign yet">Create one from Campaigns.</Empty>}
      {m.loading && !x && <Loading />}
      <ErrorState error={m.error} onRetry={m.reload} />
      {x && (
        <div className="pc-grid pc-grid--two">
          <Card>
            <p><span className={`pc-verdict is-${OVERALL[x.integrity.status][1]}`}>{OVERALL[x.integrity.status][0]}</span></p>
            <p className="pc-muted">Status {humanCode(x.status)} · day {num(x.days_elapsed, 1)} of {num(x.measurement_days)} · {x.data_mode === 'DEMO' ? 'demo clock' : 'as of'} {when(x.as_of)}</p>
            {x.dispatch && (
              <p className={x.dispatch.simulated ? 'pc-warnline' : ''}>
                {x.dispatch.simulated && <Chip tone="warn">SIMULATED</Chip>} Reached {num(x.dispatch.succeeded)} of {num(x.dispatch.attempted)} customers. {x.dispatch.note}
              </p>
            )}
            {x.assignment && <p className="pc-muted">{num(x.assignment.TREATMENT)} offer · {num(x.assignment.HOLDOUT)} holdout · assigned {when(x.assignment.assigned_at)}</p>}
            <ul className="pc-checks">
              {x.integrity.checks.map((c) => (
                <li key={c.code} className={`is-${TONE[c.status]}`}>
                  <Chip tone={TONE[c.status]}>{c.status.toLowerCase()}</Chip>
                  <div><strong>{humanCode(c.code)}</strong><p>{c.detail}</p>
                    {c.code === 'MISSING_EVENTS' && c.values.gap_days?.length > 0 && <p className="pc-fine">No data on: {c.values.gap_days.join(', ')}</p>}
                    {c.code === 'BUDGET' && c.values.utilisation_percent !== null && <p className="pc-fine">{c.values.utilisation_percent}% of budget used</p>}
                    {c.code === 'CONTAMINATION' && c.values.holdout_customers_with_offer > 0 && <p className="pc-fine">{c.values.holdout_customers_with_offer} holdout customers got the offer anyway</p>}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <h3 className="pc-card__title">Early numbers</h3>
            {x.interim ? (
              <>
                <ArmBars treatment={x.interim.arms.TREATMENT.conversion_rate} holdout={x.interim.arms.HOLDOUT.conversion_rate} />
                <p className="pc-muted">{pct(x.interim.arms.TREATMENT.conversion_rate)} of offer customers bought vs {pct(x.interim.arms.HOLDOUT.conversion_rate)} of holdout.</p>
                <p className="pc-warnline">{x.interim.note}</p>
              </>
            ) : <Empty title="Nothing to show yet">Numbers appear once the campaign is running.</Empty>}
            {x.status === 'RUNNING' && (
              <>
                <button className="pc-btn is-gold" disabled={busy} onClick={finish}>
                  {busy ? 'Measuring…' : me?.data_mode === 'DEMO' ? 'Skip to end of measurement (demo)' : 'Finish measurement'}
                </button>
                {me?.data_mode !== 'DEMO' && <p className="pc-fine">Only possible after the end date.</p>}
              </>
            )}
            <ErrorState error={err} />
          </Card>
        </div>
      )}
    </>
  )
}
