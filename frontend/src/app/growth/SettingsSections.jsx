import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, internalToken } from '../api'
import { num, pct, rupees, when } from '../format'
import { refreshAll, toast, useApp } from '../store'
import { useResource } from '../useResource'
import { Chip, Empty } from '../ui/kit'
import { pick, State, useLang } from './bits'

const owner = (me) => me?.role === 'OWNER'

/* ------------------------------------------------------------------------------------------ plan */
export function PlanSection() {
  const { me, tick } = useApp()
  const lang = useLang()
  const r = useResource(() => api.subscription(), [me?.merchant_id, tick])
  const [busy, setBusy] = useState(null)
  const x = r.data
  if (!x) return <State r={r} />
  const change = async (plan) => {
    setBusy(plan)
    try { await api.changePlan(plan); toast(plan === x.plan ? 'Plan kept.' : 'Plan updated.', 'ok'); r.reload(); refreshAll() } catch (e) { toast(e.message, 'bad') } finally { setBusy(null) }
  }
  const order = ['STARTER', 'GROWTH', 'PRO']
  return (
    <>
      <p><Chip tone={x.status === 'TRIAL' ? 'info' : 'ok'}>{x.plan_name} · {x.status === 'TRIAL' ? 'trial' : x.status.toLowerCase()}</Chip>{' '}
        {x.cancel_at_period_end ? `Ends on ${when(x.current_period_end, { time: false })}` : `Renews on ${when(x.current_period_end, { time: false })}`}
        {x.pending_plan && <> · changes to {x.pending_plan.toLowerCase()} then</>}</p>
      <p className="pc-fine">{x.billing_note}</p>
      <div className="pg-plans">
        {x.plans.map((p) => (
          <div key={p.id} className={`pg-plan${p.id === x.plan ? ' is-current' : ''}`}>
            <strong>{pick(p, 'name', lang)}</strong>
            <span className="pg-plan__price">{p.price_paise ? `${rupees(p.price_paise)}/month` : 'Free'}</span>
            <small>{pick(p, 'tagline', lang)}</small>
            <ul>{p.feature_names.slice(p.id === 'STARTER' ? 0 : p.id === 'GROWTH' ? 9 : 19).map((f) => <li key={f}>{f}</li>)}</ul>
            {p.id !== 'STARTER' && <small className="pc-fine">Everything in {p.id === 'GROWTH' ? 'Starter' : 'Growth'}, plus the above.</small>}
            <small className="pc-fine">{num(p.limits.assistant_messages)} assistant questions / month</small>
            {owner(me) ? (
              <button className={`pc-btn is-small${p.id === x.plan ? '' : ' is-primary'}`} disabled={busy || (p.id === x.plan && !x.pending_plan && !x.cancel_at_period_end)} onClick={() => change(p.id)}>
                {p.id === x.plan ? (x.pending_plan || x.cancel_at_period_end ? 'Keep this plan' : 'Current plan') : order.indexOf(p.id) > order.indexOf(x.plan) ? `Upgrade to ${p.name}` : `Move to ${p.name}`}
              </button>) : null}
          </div>
        ))}
      </div>
      <h3 className="pa-subtitle">This month's use</h3>
      <ul className="pc-list is-compact">{Object.entries(x.limits).map(([k, lim]) => (
        <li key={k}><span>{k.replace(/_/g, ' ')}</span><strong>{num(x.usage[k])} of {num(lim)}</strong></li>))}</ul>
      {owner(me) && x.plan !== 'STARTER' && (
        <button className="pc-btn is-small" onClick={async () => { await api.cancelPlan(x.cancel_at_period_end); r.reload() }}>
          {x.cancel_at_period_end ? 'Keep my subscription' : 'Cancel at the end of this period'}</button>)}
      <details className="pc-details"><summary>Billing history</summary>
        <ul>{x.history.map((h, i) => <li key={i}>{when(h.at)} · {h.type.toLowerCase().replace(/_/g, ' ')} {h.to ? `→ ${h.to.toLowerCase()}` : ''} {h.amount_paise ? `· ${rupees(h.amount_paise)} (${h.billing_mode.toLowerCase()})` : ''}</li>)}</ul></details>
      {!owner(me) && <p className="pc-muted">Only the shop owner can change the plan.</p>}
    </>
  )
}

/* ------------------------------------------------------------------------------------- referrals */
export function ReferralSection() {
  const { me, tick } = useApp()
  const lang = useLang()
  const r = useResource(() => api.referrals(), [me?.merchant_id, tick])
  const x = r.data
  if (!x) return <State r={r} />
  return (
    <>
      <div className="pg-refcode">
        <span>Your code</span><strong className="pc-mono">{x.code}</strong>
        <button className="pc-btn is-small" onClick={() => { navigator.clipboard?.writeText(x.link); toast('Invite link copied.', 'ok') }}>Copy invite link</button>
      </div>
      <p className="pc-fine pc-mono">{x.link}</p>
      <div className="pa-tiles">
        <div className="pa-tile"><span className="pa-tile__label">Shops invited</span><strong className="pa-tile__value">{num(x.analytics.invited)}</strong><span className="pa-tile__sub">{x.analytics.conversion_rate == null ? '' : `${pct(x.analytics.conversion_rate, 0)} qualified`}</span></div>
        <div className="pa-tile"><span className="pa-tile__label">Rewards earned</span><strong className="pa-tile__value">{rupees(x.analytics.rewards_earned_paise)}</strong><span className="pa-tile__sub">{rupees(x.analytics.rewards_pending_paise)} ready to approve</span></div>
      </div>
      {x.items.length === 0 ? <Empty title="No referrals yet">Share your link with another shop owner.</Empty> : (
        <ul className="pg-list">{x.items.map((i) => (
          <li key={i.id}><div><strong>{i.shop}</strong><p className="pc-muted">{i.status_text}{i.reject_reason ? ` (${i.reject_reason.toLowerCase().replace(/_/g, ' ')})` : ''} · {when(i.created_at, { time: false })}</p></div>
            {i.status === 'QUALIFIED' && owner(me) && <button className="pc-btn is-small is-primary" onClick={async () => { try { await api.approveReferral(i.id); r.reload(); toast('Reward approved.', 'ok') } catch (e) { toast(e.message, 'bad') } }}>Approve reward</button>}</li>))}</ul>
      )}
      <ul className="pa-bullets">{(lang === 'hi' ? x.rules_hi : x.rules).map((t) => <li key={t}>{t}</li>)}</ul>
    </>
  )
}

/* --------------------------------------------------------------------------------------- loyalty */
export function LoyaltySection() {
  const { me, tick } = useApp()
  const lang = useLang()
  const r = useResource(() => api.loyalty(), [me?.merchant_id, tick])
  const [busy, setBusy] = useState(false)
  const [lookup, setLookup] = useState('')
  const [cust, setCust] = useState(null)
  const x = r.data
  if (!x) return <State r={r} label="Updating points from verified payments" />
  const prog = x.program
  const draft = async (s) => {
    setBusy(true)
    try { await api.createRewardOffer({ name: lang === 'hi' ? s.name_hi : s.name, audience: s.audience, reward_type: s.reward_type, value: s.value, points_cost: s.points_cost }); toast('Saved as a draft.', 'ok'); r.reload() }
    catch (e) { toast(e.message, 'bad') } finally { setBusy(false) }
  }
  const status = async (o, s) => { try { await api.setRewardStatus(o.id, s); r.reload() } catch (e) { toast(e.message, 'bad') } }
  const find = async (e) => { e.preventDefault(); setCust(null); try { setCust(await api.loyaltyCustomer(lookup.trim())) } catch (e2) { setCust({ error: e2.message }) } }
  return (
    <>
      <p className="pa-big">{pick(prog, 'plain', lang)}</p>
      <div className="pa-tiles">
        <div className="pa-tile"><span className="pa-tile__label">Members</span><strong className="pa-tile__value">{num(x.members)}</strong></div>
        <div className="pa-tile"><span className="pa-tile__label">Points issued / redeemed</span><strong className="pa-tile__value">{num(x.points_issued)}</strong><span className="pa-tile__sub">{num(x.points_redeemed)} redeemed · {num(x.points_expired)} expired · {num(x.points_reversed)} reversed after refunds</span></div>
        <div className="pa-tile"><span className="pa-tile__label">Reward liability</span><strong className="pa-tile__value">{rupees(x.liability_paise)}</strong><span className="pa-tile__sub">{x.liability_note}</span></div>
      </div>
      <h3 className="pa-subtitle">Tiers</h3>
      <ul className="pc-list is-compact">{prog.tiers.map((t) => <li key={t.name}><span>{lang === 'hi' ? t.name_hi : t.name} — from {rupees(t.min_spend_90d_paise)} in 90 days</span><strong>×{t.multiplier} points · {num(x.tiers[t.name] || 0)} members</strong></li>)}</ul>
      <h3 className="pa-subtitle">Rewards</h3>
      {x.offers.length === 0 && <p className="pc-muted">No rewards yet. Start from a suggestion below.</p>}
      <ul className="pg-list">{x.offers.map((o) => (
        <li key={o.id}><div><strong>{o.name}</strong><p className="pc-muted">{o.audience.toLowerCase().replace('_', ' ')} · {o.reward_type.toLowerCase().replace('_', ' ')} {o.value}{o.points_cost ? ` · costs ${o.points_cost} points` : ''} · used {o.times_used}× {o.source === 'COPILOT_DRAFT' ? '· drafted by PULSE' : ''}</p></div>
          <span><Chip tone={o.status === 'ACTIVE' ? 'ok' : o.status === 'DRAFT' ? 'info' : 'muted'}>{o.status.toLowerCase()}</Chip>
            {owner(me) && o.status !== 'ENDED' && (o.status === 'ACTIVE' ? <button className="pc-btn is-small" onClick={() => status(o, 'PAUSED')}>Pause</button>
              : <button className="pc-btn is-small is-primary" onClick={() => status(o, 'ACTIVE')}>{o.status === 'DRAFT' ? 'Approve & switch on' : 'Resume'}</button>)}</span></li>))}</ul>
      {x.suggestions.length > 0 && (
        <details className="pc-details" open={x.offers.length === 0}><summary>Smart reward ideas for each type of customer</summary>
          <ul className="pg-list">{x.suggestions.map((s) => (
            <li key={s.audience}><div><strong>{lang === 'hi' ? s.name_hi : s.name}</strong><p className="pc-muted">{s.why} · {num(s.customers)} customers</p></div>
              <button className="pc-btn is-small" disabled={busy} onClick={() => draft(s)}>Save as draft</button></li>))}</ul></details>
      )}
      {!x.advanced && <p className="pc-fine">Smart reward ideas are part of the Growth plan. <Link to="/app/settings/plan">See plans</Link></p>}
      <h3 className="pa-subtitle">Look up a customer's points</h3>
      <form className="pc-toolbar" onSubmit={find}>
        <label className="pc-field is-inline"><span className="sr-only">Customer reference</span><input value={lookup} maxLength={64} placeholder="e.g. CUSTOMER_100001" onChange={(e) => setLookup(e.target.value)} /></label>
        <button className="pc-btn is-small">Find</button>
      </form>
      {x.top_members.length > 0 && <p className="pc-fine">Top balances: {x.top_members.slice(0, 5).map((m) => <button key={m.customer_key} type="button" className="pc-linkbtn pc-mono" onClick={() => { setLookup(m.customer_key) }}>{m.customer_key}</button>)}</p>}
      {cust?.error && <p className="pg-bad">{cust.error}</p>}
      {cust && !cust.error && <PointsCard data={cust} onChange={() => { r.reload(); api.loyaltyCustomer(cust.customer_key).then(setCust) }} />}
      <p className="pc-fine">{x.effectiveness_note} Engine {x.engine}. Points come only from verified payments; refunds reverse them; each redemption is processed once.</p>
    </>
  )
}

export function PointsCard({ data, onChange }) {
  const { me } = useApp()
  const [pts, setPts] = useState(data.min_redeem_points)
  const [busy, setBusy] = useState(false)
  const can = me?.role === 'OWNER' || me?.role === 'STAFF'
  const redeem = async (offer) => {
    setBusy(true)
    try {
      const key = 'ui_' + (crypto.randomUUID?.() || String(Date.now()))
      await api.redeemPoints({ customer_key: data.customer_key, points: offer ? 0 : +pts, offer_id: offer?.id, idempotency_key: key })
      toast('Points redeemed.', 'ok'); onChange?.()
    } catch (e) { toast(e.message, 'bad') } finally { setBusy(false) }
  }
  return (
    <div className="pg-points">
      <div className="pa-cardhead"><strong className="pc-mono">{data.customer_key}</strong><Chip tone="info">{data.tier?.name} tier</Chip></div>
      <p><strong className="pa-big">{num(data.balance)}</strong> points (worth {rupees(data.value_paise)}) · earned {num(data.earned)} · redeemed {num(data.redeemed)}</p>
      {can && data.balance >= data.min_redeem_points && (
        <form className="pc-toolbar" onSubmit={(e) => { e.preventDefault(); redeem(null) }}>
          <label className="pc-field is-inline"><span>Redeem points</span><input type="number" min={data.min_redeem_points} max={data.balance} value={pts} onChange={(e) => setPts(e.target.value)} /></label>
          <button className="pc-btn is-small is-primary" disabled={busy}>Redeem at the counter</button>
        </form>)}
      {can && data.can_redeem.map((o) => <button key={o.id} className="pc-btn is-small" disabled={busy} onClick={() => redeem(o)}>Use “{o.name}” ({o.points_cost} pts)</button>)}
      <details className="pc-details"><summary>Points history</summary><ul>{data.history.map((h, i) => <li key={i}>{when(h.at)} · {h.points > 0 ? '+' : ''}{h.points} · {h.reason}</li>)}</ul></details>
    </div>
  )
}

/* -------------------------------------------------------------------------------------- expenses */
const CATS = [['RENT', 'Rent'], ['STAFF', 'Staff salaries'], ['UTILITIES', 'Electricity, water, internet'], ['PAYMENT_CHARGES', 'Payment charges (MDR / fees)'], ['MARKETING', 'Marketing (outside PULSE)'], ['OTHER', 'Other costs']]

export function ExpensesSection() {
  const { me, tick } = useApp()
  const lang = useLang()
  const [month, setMonth] = useState(null)
  const r = useResource(() => api.margin(month || undefined), [me?.merchant_id, tick, month])
  const [vals, setVals] = useState({})
  const [busy, setBusy] = useState(false)
  const x = r.data
  useEffect(() => { if (x) setVals(Object.fromEntries(x.expenses.map((e) => [e.category, String(e.amount_paise / 100)]))) }, [x])
  if (!x) return <State r={r} label="Adding up this month" />
  const save = async (e) => {
    e.preventDefault(); setBusy(true)
    try {
      await api.saveExpenses({ month: x.month, items: CATS.map(([k]) => ({ category: k, amount_paise: Math.round((+vals[k] || 0) * 100) })) })
      toast('Expenses saved.', 'ok'); r.reload()
    } catch (e2) { toast(e2.message, 'bad') } finally { setBusy(false) }
  }
  return (
    <>
      <div className="pc-tabs is-small" role="tablist" aria-label="Month">{x.months.map((m) => <button key={m} role="tab" className="pc-tab" aria-selected={m === x.month} onClick={() => setMonth(m)}>{m}</button>)}</div>
      <p className="pc-muted">{x.explain[lang]}</p>
      <ul className="pg-pnl">{x.lines.map((l) => (
        <li key={l.key} className={`${l.key === 'gross_margin' || l.key === 'revenue' ? 'is-sub' : ''}${l.memo ? ' is-memo' : ''}`}>
          <span>{pick(l, 'label', lang)}{l.note && <small>{l.note}</small>}</span><strong>{l.paise == null ? 'Unknown' : rupees(l.paise)}</strong></li>))}
        <li className="is-total"><span>Operating profit {x.partial_month ? '(month so far)' : ''}</span><strong>{x.operating_profit_paise == null ? 'Not available yet' : rupees(x.operating_profit_paise)}</strong></li>
      </ul>
      <p className="pc-fine">{x.note}</p>
      {x.rising_costs.length > 0 && <p className="pg-bad">Rising: {x.rising_costs.map((c) => `${c.category.toLowerCase()} +${c.change_percent}%`).join(', ')}</p>}
      <form onSubmit={save}>
        <fieldset className="pc-fieldset" disabled={!owner(me) || busy}>
          <h3 className="pa-subtitle">Your costs for {x.month}</h3>
          <div className="pg-expense-grid">{CATS.map(([k, label]) => (
            <label key={k} className="pc-field"><span>{label} ₹</span><input type="number" min={0} value={vals[k] ?? ''} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></label>))}</div>
        </fieldset>
        {owner(me) ? <button className="pc-btn is-primary" disabled={busy}>{busy ? 'Saving…' : 'Save costs'}</button> : <p className="pc-muted">Only the shop owner can enter expenses.</p>}
      </form>
    </>
  )
}

/* --------------------------------------------------------------------------------------- network */
export function NetworkSection() {
  const { me, tick } = useApp()
  const lang = useLang()
  const r = useResource(() => api.network(), [me?.merchant_id, tick])
  const [offer, setOffer] = useState('Show this code at either shop for 10% off')
  const [busy, setBusy] = useState(false)
  const x = r.data
  if (!x) return <State r={r} />
  const join = async (opted) => { setBusy(true); try { await api.saveNetworkProfile({ opted_in: opted, city: x.city }); r.reload() } catch (e) { toast(e.message, 'bad') } finally { setBusy(false) } }
  const propose = async (p) => { setBusy(true); try { await api.proposePartnership({ partner_profile_id: p.id, offer_text: offer, proposer_share_percent: 50 }); toast('Partnership proposed.', 'ok'); r.reload() } catch (e) { toast(e.message, 'bad') } finally { setBusy(false) } }
  const joined = x.my_profile?.opted_in
  return (
    <>
      <p>{lang === 'hi' ? x.privacy_hi : x.privacy}</p>
      {owner(me) && <button className={`pc-btn is-small${joined ? '' : ' is-primary'}`} disabled={busy} onClick={() => join(!joined)}>{joined ? 'Leave the partner network' : 'Join the partner network'}</button>}
      <p className="pc-muted">Good partners for a {x.category.toLowerCase().replace(/_/g, ' ')}: {x.suggested_categories.join(', ')}.</p>
      {joined && <label className="pc-field"><span>Joint offer to propose</span><input value={offer} maxLength={300} onChange={(e) => setOffer(e.target.value)} /></label>}
      {x.partners.length === 0 ? <Empty title="No partner shops nearby yet">Partners appear here when complementary shops join.</Empty> : (
        <ul className="pg-list">{x.partners.map((p) => (
          <li key={p.id}><div><strong>{p.display_name}</strong> {p.is_synthetic && <Chip tone="warn">Demo partner</Chip>}<p className="pc-muted">{p.category_label} · {p.area}, {p.city} · {p.match} · {p.why}</p></div>
            {joined && owner(me) && <button className="pc-btn is-small" disabled={busy || offer.length < 5} onClick={() => propose(p)}>Propose joint offer</button>}</li>))}</ul>
      )}
      {x.partnerships.length > 0 && (
        <><h3 className="pa-subtitle">Your partnerships</h3>
          <ul className="pg-list">{x.partnerships.map((p) => (
            <li key={p.id}><div><strong>{p.partner?.display_name}</strong> <Chip tone={p.status === 'ACTIVE' || p.status === 'ACCEPTED' ? 'ok' : 'muted'}>{p.status.toLowerCase()}</Chip>{p.is_simulated && <Chip tone="warn">Simulated acceptance</Chip>}
              <p className="pc-muted">“{p.offer_text}” · code <span className="pc-mono">{p.code}</span> · redeemed {p.redemptions.at_your_shop} here, {p.redemptions.at_partner} at partner</p></div>
              {p.status === 'ACCEPTED' && owner(me) && <button className="pc-btn is-small is-primary" onClick={async () => { await api.setPartnershipStatus(p.id, 'ACTIVE'); r.reload() }}>Start</button>}</li>))}</ul></>
      )}
    </>
  )
}

/* ---------------------------------------------------------------------------------- integrations */
export function IntegrationsSection() {
  const { me } = useApp()
  const nav = useNavigate()
  const r = useResource(() => api.capabilities(), [me?.merchant_id])
  const cfg = useResource(() => api.config(), [])
  const x = r.data
  const TONE = { NATIVE: 'ok', SIMULATED: 'info', CODE_READY_NEEDS_CREDENTIALS: 'warn', NOT_CONNECTED: 'muted' }
  const LABEL = { NATIVE: 'Built into PULSE', SIMULATED: 'Simulated', CODE_READY_NEEDS_CREDENTIALS: 'Needs credentials', NOT_CONNECTED: 'Not connected' }
  const openInternal = async () => {
    try { const t = await api.internalSession(); internalToken.set(t.internal_token); nav('/app/paytm') } catch (e) { toast(e.message, 'bad') }
  }
  if (!x) return <State r={r} />
  return (
    <>
      <p><strong>{x.statement}</strong></p>
      <ul className="pg-list">{x.items.map((c) => (
        <li key={c.id}><div><strong>{c.group_name}</strong> <Chip tone={TONE[c.connector]}>{LABEL[c.connector]}</Chip>
          <p className="pc-muted">{c.pulse_native}</p><p className="pc-fine">{c.connector_note}</p></div>
          {c.where[0]?.startsWith('/app') && c.where[0] !== '/app/paytm' && <Link className="pc-btn is-small" to={c.where[0]}>Open</Link>}</li>))}</ul>
      <p className="pc-fine">Assistant: {cfg.data?.assistant?.gemini ? 'Gemini connected on the server' : 'Gemini not configured — answers use PULSE’s own wording'} · Voice: {cfg.data?.assistant?.voice_tts === 'ELEVENLABS' ? 'ElevenLabs' : 'browser voice'}.</p>
      {cfg.data?.demo_enabled && (
        <div className="pg-internal-link">
          <strong>Paytm team view (internal)</strong>
          <p className="pc-muted">Where Paytm could grow its merchant network, field-sales priorities and retention signals. Demo access only; the data is synthetic.</p>
          <button className="pc-btn is-small" onClick={openInternal}>Open internal demo view</button>
        </div>
      )}
    </>
  )
}
