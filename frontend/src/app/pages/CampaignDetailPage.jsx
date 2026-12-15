import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { humanCode, num, rupees, SEGMENT_LABEL, VERDICT, when } from '../format'
import { refreshAll, toast, useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, ErrorState, Loading } from '../ui/kit'
import { BackLink, DataTag } from '../ui/bits'
import Monitor from '../sections/Monitor'

const CHECK_TONE = { PASS: 'ok', WARN: 'warn', FAIL: 'bad', NEEDS_DATA: 'wait' }
const PF = { READY: ['Ready to approve', 'ok'], NOT_READY: ['Not ready', 'bad'], NEEDS_MORE_DATA: ['Needs more data', 'wait'] }

export default function CampaignDetailPage() {
  const { id } = useParams()
  const { me, tick } = useApp()
  const c = useResource(() => api.campaign(id), [id, tick])
  const audit = useResource(() => api.audit(), [id, tick])
  const [busy, setBusy] = useState(null)
  const [err, setErr] = useState(null)
  const [agree, setAgree] = useState(false)
  const x = c.data
  const owner = me?.role === 'OWNER'
  const act = (label, fn, msg) => async () => {
    setBusy(label); setErr(null)
    try { const r = await fn(); if (msg) toast(typeof msg === 'function' ? msg(r) : msg, 'ok'); refreshAll() } catch (e) { setErr(e) } finally { setBusy(null) }
  }
  const pre = x?.preflight
  const history = (audit.data?.items || []).filter((a) => a.entity_id === id)
  return (
    <div className="pa-page">
      <BackLink to="/app/campaigns">Campaigns</BackLink>
      {c.loading && !x && <Loading />}
      <ErrorState error={c.error} onRetry={c.reload} />
      {x && (
        <>
          <header className="pa-hello">
            <p className="pc-head__kicker">Campaign</p>
            <h1 className="pa-hello__title">{x.name}</h1>
            <p className="pa-hello__small">{SEGMENT_LABEL[x.target_cohort] || humanCode(x.target_cohort)} · {x.offer_type === 'PERCENT_OFF' ? `${x.discount_percent}% off` : x.offer_type === 'FLAT_OFF' ? `${rupees(x.flat_discount_paise)} off` : 'No discount'} · {when(x.start_at, { time: false })} – {when(x.end_at, { time: false })} · {x.holdout_percent}% kept aside · <DataTag mode={x.data_mode} /></p>
            <p className="pa-inline"><Chip tone="info">{humanCode(x.status)}</Chip>{x.verdict && <Chip tone={VERDICT[x.verdict].tone}>{VERDICT[x.verdict].label}</Chip>}
              {x.config_hash && <span className="pc-fine">Setup frozen · <span className="pc-mono">{x.config_hash.slice(0, 10)}</span></span>}</p>
          </header>

          {['DRAFT', 'PREFLIGHT_READY', 'PREFLIGHT_BLOCKED', 'APPROVED'].includes(x.status) && (
            <Card className="pc-preflight">
              <h2 className="pc-card__title">Check before you start</h2>
              {pre ? (
                <>
                  <p><span className={`pc-verdict is-${PF[pre.status][1]}`}>{PF[pre.status][0]}</span> <span className="pc-muted">{num(pre.planned_split.treatment)} get the offer · {num(pre.planned_split.holdout)} kept aside · checked {when(pre.evaluated_at)}</span></p>
                  <ul className="pc-checks">{pre.checks.map((ch) => (
                    <li key={ch.code} className={`is-${CHECK_TONE[ch.status]}`}><Chip tone={CHECK_TONE[ch.status]}>{ch.status === 'NEEDS_DATA' ? 'needs data' : ch.status.toLowerCase()}</Chip><div><strong>{humanCode(ch.code)}</strong><p>{ch.detail}</p></div></li>
                  ))}</ul>
                </>
              ) : <p className="pc-muted">Not checked yet.</p>}
              {x.status !== 'APPROVED' && <button className="pc-btn" disabled={!!busy} onClick={act('check', () => api.preflight(id))}>{busy === 'check' ? 'Checking…' : pre ? 'Check again' : 'Run the check'}</button>}
              {x.status === 'PREFLIGHT_READY' && (owner ? (
                <div className="pc-approve">
                  <label className="pc-check"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> I approve this campaign. Split my customers into offer and holdout groups and freeze the setup.</label>
                  <button className="pc-btn is-gold" disabled={!agree || !!busy} onClick={act('approve', () => api.approve(id), 'Approved. Customers were split and the setup is frozen.')}>{busy === 'approve' ? 'Approving…' : 'Approve'}</button>
                </div>) : <p className="pc-muted">Only the shop owner can approve.</p>)}
              {x.status === 'PREFLIGHT_BLOCKED' && <p className="pc-warnline">This campaign cannot be approved until the check passes. Create a new campaign with different settings from <Link to="/app/campaigns/new">the builder</Link>.</p>}
              {x.status === 'APPROVED' && (
                <div className="pc-approve">
                  <p>{num(x.assignment?.TREATMENT)} customers will get the offer, {num(x.assignment?.HOLDOUT)} are kept aside.</p>
                  <button className="pc-btn is-primary" disabled={!owner || !!busy} onClick={act('launch', () => api.launch(id), (r) => r.receipt.note)}>{busy === 'launch' ? 'Starting…' : x.channel === 'SIMULATED_MESSAGE' ? 'Launch (simulated send)' : 'Start campaign'}</button>
                </div>
              )}
              <ErrorState error={err} />
            </Card>
          )}

          {['RUNNING', 'COMPLETED'].includes(x.status) && (
            <>
              <Monitor campaignId={id} />
              {x.status === 'COMPLETED' && <Link className="pc-btn is-primary" to={`/app/results/${id}`}>Did it work? See the result →</Link>}
            </>
          )}

          <Card>
            <h2 className="pc-card__title">What happened?</h2>
            {history.length === 0 ? <p className="pc-muted">No recorded actions yet.</p> : (
              <ol className="pc-timeline">{history.map((a, i) => (
                <li key={i}><time>{when(a.at)}</time><strong>{humanCode(a.action)}</strong>
                  <span className="pc-muted">{a.actor}{a.detail?.status ? ` · ${humanCode(a.detail.status)}` : ''}{a.detail?.verdict ? ` · ${humanCode(a.detail.verdict)}` : ''}{a.detail?.simulated ? ' · simulated send' : ''}</span></li>
              ))}</ol>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
