import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { humanCode, num, rupees, SEGMENT_LABEL } from '../format'
import { refreshAll, setApp, toast, useApp } from '../store'
import { useNavigate } from 'react-router-dom'
import { Card, Chip, ErrorState, SectionHead } from '../ui/kit'

const COHORTS = ['LAPSED', 'OCCASIONAL', 'REGULAR', 'NEW_TO_OBSERVED_HISTORY', 'ALL_ELIGIBLE']
const OBJECTIVES = { WIN_BACK: 'Win back', GROW_OCCASIONAL: 'Grow occasional', RETAIN_REGULAR: 'Retain regulars', WELCOME_NEW: 'Welcome new', PRODUCT_PUSH: 'Push a product' }
const CHECK_TONE = { PASS: 'ok', WARN: 'warn', FAIL: 'bad', NEEDS_DATA: 'wait' }
const PF = { READY: ['Ready to approve', 'ok'], NOT_READY: ['Not ready', 'bad'], NEEDS_MORE_DATA: ['Needs more data', 'wait'] }

const toLocal = (iso) => {
  const d = new Date(iso)
  const ist = new Date(d.getTime() + 5.5 * 3600e3)
  return ist.toISOString().slice(0, 16)
}
const fromLocal = (v) => new Date(v + ':00+05:30').toISOString()

function defaults(me) {
  const ref = me?.reference_time ? new Date(me.reference_time) : new Date()
  const start = new Date(ref)
  if (me?.data_mode !== 'DEMO') start.setUTCDate(start.getUTCDate() + 1)
  start.setUTCHours(18, 30, 0, 0) // midnight IST
  const end = new Date(start.getTime() + 10 * 86400e3)
  return {
    name: '', objective: 'WIN_BACK', target_cohort: 'LAPSED', product_skus: '', offer_type: 'PERCENT_OFF',
    discount_percent: 10, flat_discount_paise: 0, channel: 'SIMULATED_MESSAGE', start: toLocal(start.toISOString()),
    end: toLocal(end.toISOString()), budget_rupees: 20000, fixed_cost_rupees: 1000, cost_per_message_paise: 50,
    holdout_percent: 20, min_detectable_effect_pp: 10,
  }
}

export default function Create() {
  const { me, prefill } = useApp()
  const [f, setF] = useState(() => defaults(me))
  const [camp, setCamp] = useState(null)
  const [pre, setPre] = useState(null)
  const [busy, setBusy] = useState(null)
  const [err, setErr] = useState(null)
  const [agree, setAgree] = useState(false)
  const isOwner = me?.role === 'OWNER'
  const nav = useNavigate()

  useEffect(() => setF(defaults(me)), [me?.merchant_id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!prefill) return
    setF((s) => ({
      ...s, name: prefill.objective_label, objective: prefill.campaign_objective,
      target_cohort: prefill.target_cohort, product_skus: prefill.recommended_product_ids.join(', '),
      offer_type: prefill.recommended_offer.offer_type, discount_percent: prefill.recommended_offer.discount_percent,
      holdout_percent: prefill.recommended_holdout_percent, channel: prefill.recommended_channel,
      budget_rupees: Math.round(prefill.budget_suggestion.suggested_budget_paise / 100),
      fixed_cost_rupees: Math.round((prefill.recommended_fixed_cost_paise ?? 100000) / 100),
      cost_per_message_paise: prefill.recommended_cost_per_message_paise ?? 50,
      min_detectable_effect_pp: prefill.recommended_min_detectable_effect_pp ?? 10,
    }))
    setCamp(null)
    setPre(null)
  }, [prefill])

  const body = useMemo(() => ({
    name: f.name || `${OBJECTIVES[f.objective]} campaign`, objective: f.objective, target_cohort: f.target_cohort,
    product_skus: f.product_skus.split(',').map((s) => s.trim()).filter(Boolean),
    offer_type: f.offer_type, discount_percent: +f.discount_percent, flat_discount_paise: +f.flat_discount_paise,
    channel: f.channel, start_at: fromLocal(f.start), end_at: fromLocal(f.end), budget_paise: Math.round(+f.budget_rupees * 100),
    fixed_cost_paise: Math.round(+f.fixed_cost_rupees * 100), cost_per_message_paise: +f.cost_per_message_paise,
    holdout_percent: +f.holdout_percent, min_detectable_effect_pp: +f.min_detectable_effect_pp,
    recommendation: prefill || null,
  }), [f, prefill])

  const run = async (label, fn) => {
    setBusy(label)
    setErr(null)
    try {
      await fn()
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(null)
    }
  }
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setPre(null) }

  const check = () => run('check', async () => {
    let c = camp
    if (!c) {
      const { recommendation, ...b } = body
      c = await api.createCampaign({ ...b, product_skus: b.product_skus.length ? b.product_skus : null, recommendation })
    } else {
      const { recommendation, objective, target_cohort, name, ...patch } = body // eslint-disable-line no-unused-vars
      c = await api.patchCampaign(c.campaign_id, { ...patch, name, product_skus: patch.product_skus.length ? patch.product_skus : null })
    }
    const result = await api.preflight(c.campaign_id)
    setPre(result)
    setCamp(await api.campaign(c.campaign_id)) // status moved to PREFLIGHT_READY / PREFLIGHT_BLOCKED on the server
  })
  const approve = () => run('approve', async () => {
    const c = await api.approve(camp.campaign_id)
    setCamp(c)
    toast('Approved. Customers were split into offer and holdout groups and the setup is frozen.', 'ok')
  })
  const launch = () => run('launch', async () => {
    const c = await api.launch(camp.campaign_id)
    setCamp(c)
    setApp({ campaignId: c.campaign_id })
    refreshAll()
    toast(c.receipt.note, c.receipt.simulated ? 'warn' : 'ok')
    nav(`/app/campaigns/${c.campaign_id}`)
  })

  const frozen = camp && ['APPROVED', 'RUNNING', 'COMPLETED'].includes(camp.status)
  return (
    <>
      <SectionHead kicker="Create a campaign · Check before you start" title="Plan it, check it, then approve it." mood="think">
        PULSE keeps some customers aside (the holdout) so you can see what the offer really changed.
      </SectionHead>
      <div className="pc-grid pc-grid--builder">
        <Card>
          <form onSubmit={(e) => { e.preventDefault(); check() }}>
            <fieldset disabled={frozen || !!busy} className="pc-fieldset">
              <legend className="sr-only">Campaign details</legend>
              <label className="pc-field"><span>Campaign name</span><input value={f.name} maxLength={120} placeholder="Welcome Back Offer" onChange={set('name')} /></label>
              <div className="pc-row">
                <label className="pc-field"><span>Goal</span>
                  <select value={f.objective} onChange={set('objective')}>{Object.entries(OBJECTIVES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
                <label className="pc-field"><span>Who gets it</span>
                  <select value={f.target_cohort} onChange={set('target_cohort')}>{COHORTS.map((c) => <option key={c} value={c}>{c === 'ALL_ELIGIBLE' ? 'All contactable customers' : SEGMENT_LABEL[c === 'LAPSED' ? 'LAPSED' : c]}</option>)}</select></label>
              </div>
              <label className="pc-field"><span>Products (SKUs, comma separated, optional)</span><input value={f.product_skus} placeholder="SKU_LADDOO" onChange={set('product_skus')} /></label>
              <div className="pc-row">
                <label className="pc-field"><span>Offer</span>
                  <select value={f.offer_type} onChange={set('offer_type')}><option value="PERCENT_OFF">% off</option><option value="FLAT_OFF">Flat ₹ off</option><option value="NON_PRICE">No discount (message only)</option></select></label>
                {f.offer_type === 'PERCENT_OFF' && <label className="pc-field"><span>Discount %</span><input type="number" min={0} max={90} value={f.discount_percent} onChange={set('discount_percent')} /></label>}
                {f.offer_type === 'FLAT_OFF' && <label className="pc-field"><span>Flat off (paise)</span><input type="number" min={0} value={f.flat_discount_paise} onChange={set('flat_discount_paise')} /></label>}
              </div>
              <div className="pc-row">
                <label className="pc-field"><span>Start (IST)</span><input type="datetime-local" value={f.start} onChange={set('start')} /></label>
                <label className="pc-field"><span>End (IST)</span><input type="datetime-local" value={f.end} onChange={set('end')} /></label>
              </div>
              <div className="pc-row">
                <label className="pc-field"><span>Budget ₹</span><input type="number" min={0} value={f.budget_rupees} onChange={set('budget_rupees')} /></label>
                <label className="pc-field"><span>Fixed cost ₹</span><input type="number" min={0} value={f.fixed_cost_rupees} onChange={set('fixed_cost_rupees')} /></label>
                <label className="pc-field"><span>Cost per message (paise)</span><input type="number" min={0} value={f.cost_per_message_paise} onChange={set('cost_per_message_paise')} /></label>
              </div>
              <div className="pc-row">
                <label className="pc-field"><span>Holdout % (kept aside)</span><input type="number" min={5} max={50} value={f.holdout_percent} onChange={set('holdout_percent')} /></label>
                <label className="pc-field"><span>Smallest lift worth detecting (pts)</span><input type="number" min={1} max={50} step="0.5" value={f.min_detectable_effect_pp} onChange={set('min_detectable_effect_pp')} /></label>
                <label className="pc-field"><span>Channel</span>
                  <select value={f.channel} onChange={set('channel')}><option value="SIMULATED_MESSAGE">Simulated message (nothing is sent)</option><option value="IN_STORE_MANUAL">In-store, applied by you at the counter</option></select></label>
              </div>
            </fieldset>
            {!frozen && <button className="pc-btn is-primary" disabled={!!busy}>{busy === 'check' ? 'Checking…' : camp ? 'Check again' : 'Save draft and check'}</button>}
          </form>
          <ErrorState error={err} />
        </Card>

        <Card className="pc-preflight" aria-live="polite">
          <h3 className="pc-card__title">Check before you start</h3>
          {!pre && !frozen && <p className="pc-muted">Run the check to see whether this campaign can be measured fairly.</p>}
          {pre && (
            <>
              <p><span className={`pc-verdict is-${PF[pre.status][1]}`}>{PF[pre.status][0]}</span>{' '}
                <span className="pc-muted">{num(pre.planned_split.treatment)} get the offer · {num(pre.planned_split.holdout)} kept aside</span></p>
              <ul className="pc-checks">
                {pre.checks.map((c) => (
                  <li key={c.code} className={`is-${CHECK_TONE[c.status]}`}>
                    <Chip tone={CHECK_TONE[c.status]}>{c.status === 'NEEDS_DATA' ? 'needs data' : c.status.toLowerCase()}</Chip>
                    <div><strong>{humanCode(c.code)}</strong><p>{c.detail}</p>
                      {c.code === 'STATISTICAL_POWER' && c.values.mde_pp && <p className="pc-fine">Can detect about {c.values.mde_pp} pts (target {c.values.target_mde_pp}). Baseline {Math.round(c.values.baseline_conversion * 1000) / 10}% ({humanCode(c.values.baseline_source)}).</p>}
                      {c.code === 'BUDGET' && <p className="pc-fine">Estimated spend {rupees(c.values.estimated_spend_paise)} of {rupees(c.values.budget_paise)}.</p>}
                    </div>
                  </li>
                ))}
              </ul>
              <p className="pc-fine">Decided by fixed rules, not AI. Nothing can approve a campaign that fails this check.</p>
            </>
          )}
          {camp && (
            <div className="pc-approve">
              <p className="pc-muted">Status: <strong>{humanCode(camp.status)}</strong>{camp.config_hash && <> · frozen <span className="pc-mono">{camp.config_hash.slice(0, 10)}</span></>}</p>
              {camp.status === 'PREFLIGHT_READY' && (
                isOwner ? (
                  <>
                    <label className="pc-check"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> I approve this campaign. Split my customers into offer and holdout groups and freeze the setup.</label>
                    <button className="pc-btn is-gold" disabled={!agree || !!busy} onClick={approve}>{busy === 'approve' ? 'Approving…' : 'Approve'}</button>
                  </>
                ) : <p className="pc-muted">Only the shop owner can approve.</p>
              )}
              {camp.status === 'APPROVED' && (
                <>
                  <p>{num(camp.assignment?.TREATMENT)} customers will get the offer, {num(camp.assignment?.HOLDOUT)} are kept aside.</p>
                  <button className="pc-btn is-primary" disabled={!!busy || !isOwner} onClick={launch}>{busy === 'launch' ? 'Launching…' : camp.channel === 'SIMULATED_MESSAGE' ? 'Launch (simulated send)' : 'Start campaign'}</button>
                </>
              )}
              {camp.status === 'RUNNING' && <button className="pc-btn" onClick={() => nav(`/app/campaigns/${camp.campaign_id}`)}>See how it is doing</button>}
            </div>
          )}
        </Card>
      </div>
    </>
  )
}
