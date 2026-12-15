import { useState } from 'react'
import { api } from '../api'
import { num, pct, rupees } from '../format'
import { toast, useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty } from '../ui/kit'
import { DataTag } from '../ui/bits'
import { pick, Reliability, State, useLang } from './bits'

const TABS = [['advisor', 'Marketing advisor', 'मार्केटिंग सलाह'], ['whatif', 'What if…?', 'अगर…?'], ['budget', 'Budget', 'बजट'],
  ['anyway', 'Would buy anyway', 'वैसे भी ख़रीदते'], ['message', 'Message writer', 'संदेश लेखक']]
const STRATEGIES = [['WIN_BACK', 'Bring back lost customers'], ['REPEAT_PURCHASE', 'More visits from occasional buyers'],
  ['NEW_CUSTOMERS', 'Welcome new customers'], ['BASKET_SIZE', 'Bigger bills'], ['LOYALTY', 'Points loyalty'], ['PROMO_OFFER', 'Shop-wide offer']]
const round = (p) => (p == null ? null : Math.round(p / 100) * 100)

/** Campaigns page: AI CMO, What-If simulator (B4), budget allocator (B5), cannibalisation (B6), message writer. */
export default function CampaignPlanner() {
  const lang = useLang()
  const [tab, setTab] = useState(() => (window.location.hash === '#whatif' ? 'whatif' : 'advisor'))
  return (
    <Card className="pg-planner" id="whatif">
      <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'ख़र्च से पहले योजना' : 'Plan before you spend'}</h2><DataTag /></div>
      <div className="pc-tabs is-small" role="tablist" aria-label="Planning tools">
        {TABS.map(([k, en, hi]) => <button key={k} role="tab" className="pc-tab" aria-selected={tab === k} onClick={() => setTab(k)}>{lang === 'hi' ? hi : en}</button>)}
      </div>
      {tab === 'advisor' && <Advisor lang={lang} />}
      {tab === 'whatif' && <WhatIf lang={lang} />}
      {tab === 'budget' && <Budget lang={lang} />}
      {tab === 'anyway' && <Anyway lang={lang} />}
      {tab === 'message' && <Writer lang={lang} />}
    </Card>
  )
}

function Advisor({ lang }) {
  const { me, tick } = useApp()
  const r = useResource(() => api.brief('cmo'), [me?.merchant_id, tick])
  const x = r.data
  if (!x) return <State r={r} label="Reading your customers and campaigns" />
  return (
    <>
      <ul className="pg-facts">{x.facts.map((f) => <li key={f.key}>{lang === 'hi' ? f.hi : f.en}</li>)}</ul>
      <h3 className="pa-subtitle">Where to send it</h3>
      <p className="pc-muted">{pick(x.channels, 'why', lang)} ({num(x.channels.contactable_customers)} of {num(x.channels.customers)} customers agreed to be contacted.)</p>
      <ul className="pg-channels">{x.channels.channels.map((c) => (
        <li key={c.id} className={c.id === x.channels.recommended ? 'is-rec' : ''}><strong>{pick(c, 'label', lang)}</strong>
          <Chip tone={c.state === 'AVAILABLE' ? 'ok' : c.state === 'SIMULATED' ? 'info' : 'muted'}>{c.state === 'NOT_CONNECTED' ? 'Not connected' : c.state === 'SIMULATED' ? 'Simulated' : 'Available'}</Chip>
          <small>{c.note}</small></li>))}</ul>
      <p className="pc-fine">{x.note}</p>
    </>
  )
}

function WhatIf({ lang }) {
  const { me } = useApp()
  const [q, setQ] = useState({ strategy: 'WIN_BACK', discount_percent: 10, duration_days: 10 })
  const [run, setRun] = useState(0)
  const one = useResource(() => api.simulate(q), [me?.merchant_id, run])
  const all = useResource(() => api.simulateCompare({ duration_days: q.duration_days }), [me?.merchant_id, run])
  const x = one.data
  return (
    <>
      <form className="pg-sim" onSubmit={(e) => { e.preventDefault(); setRun((n) => n + 1) }}>
        <label className="pc-field"><span>Strategy</span>
          <select value={q.strategy} onChange={(e) => setQ({ ...q, strategy: e.target.value })}>{STRATEGIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="pc-field"><span>Discount or reward: {q.discount_percent}%</span>
          <input type="range" min={0} max={40} step={1} value={q.discount_percent} onChange={(e) => setQ({ ...q, discount_percent: +e.target.value })} /></label>
        <label className="pc-field"><span>Days: {q.duration_days}</span>
          <input type="range" min={3} max={30} value={q.duration_days} onChange={(e) => setQ({ ...q, duration_days: +e.target.value })} /></label>
        <button className="pc-btn is-primary is-small">Estimate</button>
      </form>
      {!x && <State r={one} label="Working out the numbers" />}
      {x && x.blocked.length > 0 && <Empty title="Not enough data to estimate this">{x.blocked.map((b) => b.toLowerCase().replace(/_/g, ' ')).join(' · ')}</Empty>}
      {x && x.scenarios.length > 0 && (
        <>
          <p className="pc-muted">{pick(x, 'label', lang)} · {num(x.audience.treatment)} customers get it, {num(x.audience.holdout)} don't (so the real effect can be measured) · usual buying {pct(x.baseline.usual_conversion, 1)} · average bill {rupees(x.baseline.average_bill_paise)}</p>
          <div className="pg-cases">
            {x.scenarios.map((s) => (
              <div key={s.case} className={`pg-case is-${s.case}`}>
                <small>{s.case === 'likely' ? (x.lift_source === 'MEASURED_PAST_CAMPAIGN' ? 'Likely (from your past test)' : 'Likely') : s.case === 'low' ? 'If it goes badly' : 'If it goes well'}</small>
                <strong className={s.net_after_costs_paise == null ? '' : s.net_after_costs_paise >= 0 ? 'is-ok' : 'is-bad'}>
                  {s.net_after_costs_paise == null ? `+${rupees(round(s.extra_sales_paise))} sales` : rupees(round(s.net_after_costs_paise))}</strong>
                <span>{s.net_after_costs_paise == null ? 'profit unknown (no product costs)' : 'left after all costs'}</span>
                <span>+{s.extra_conversion_pp} in 100 buy · costs {rupees(round(s.total_cost_paise))}</span>
              </div>
            ))}
          </div>
          {x.break_even && <p className={x.break_even.possible ? '' : 'pg-bad'}><strong>Break-even:</strong> {x.break_even.plain || x.break_even.reason}</p>}
          <p className="pc-muted">{x.measurable.plain} {x.over_budget && <Chip tone="warn">Above your budget</Chip>} <Reliability r={x.reliability} /></p>
          <details className="pc-details"><summary>View details: assumptions</summary><ul>{x.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
          <p className="pc-fine">{x.disclaimer}</p>
        </>
      )}
      {all.data && (
        <details className="pc-details"><summary>Compare all strategies</summary>
          <ul className="pc-list is-compact">{all.data.items.map((i) => (
            <li key={i.strategy}><span>{pick(i, 'label', lang)}</span><strong>{i.scenarios[1]?.net_after_costs_paise != null ? rupees(round(i.scenarios[1].net_after_costs_paise)) : '—'}</strong></li>))}</ul>
          <p className="pc-fine">{all.data.note}</p>
        </details>
      )}
    </>
  )
}

function Budget({ lang }) {
  const { me, tick } = useApp()
  const [amt, setAmt] = useState('')
  const [run, setRun] = useState(0)
  const r = useResource(() => api.budgetPlan(amt ? { budget_paise: Math.round(+amt * 100) } : {}), [me?.merchant_id, tick, run])
  const x = r.data
  return (
    <>
      <form className="pc-toolbar" onSubmit={(e) => { e.preventDefault(); setRun((n) => n + 1) }}>
        <label className="pc-field is-inline"><span>Monthly budget ₹</span><input type="number" min={0} value={amt} placeholder={x ? String(x.budget_paise / 100) : ''} onChange={(e) => setAmt(e.target.value)} /></label>
        <button className="pc-btn is-small">Plan</button>
      </form>
      {!x && <State r={r} label="Planning your budget" />}
      {x && (
        <>
          <p className="pc-muted">{pick(x, 'principle', lang)} · Budget {rupees(x.budget_paise)}{x.budget_source === 'DEFAULT' ? ' (example — set yours in Settings → Shop details)' : ''}</p>
          {x.allocations.length === 0 && <Empty title="No option is likely to pay back right now">Keep the money until you have better evidence. Try a smaller, measured test.</Empty>}
          <ul className="pg-alloc">{x.allocations.map((a) => (
            <li key={a.strategy}><div><strong>{pick(a, 'label', lang)}</strong><small>{pick(a, 'bucket', lang)} · {a.why}</small></div>
              <span>{rupees(a.amount_paise)}{a.test_first && <Chip tone="info">Test first</Chip>}</span></li>))}
            <li className="is-reserve"><div><strong>Keep in reserve</strong><small>Until results arrive</small></div><span>{rupees(x.keep_in_reserve_paise)}</span></li>
          </ul>
          <p className="pc-fine">{pick(x.sponsored, 'reason', lang)}</p>
          <details className="pc-details"><summary>View details: every option</summary><ul>{x.options.map((o) => (
            <li key={o.strategy}><strong>{o.label}</strong>: {o.eligible ? `likely ${rupees(round(o.likely_net_paise))} after costs, ${o.return_per_rupee} back per ₹1` : o.reason}{o.verified_past ? ` · measured before: ${o.verified_past.verdict}` : ''}</li>))}</ul></details>
          <p className="pc-fine">{x.note}</p>
        </>
      )}
    </>
  )
}

function Anyway({ lang }) {
  const { me, tick } = useApp()
  const r = useResource(() => api.cannibalisation(), [me?.merchant_id, tick])
  const x = r.data
  if (!x) return <State r={r} />
  return (
    <>
      <p className="pa-big">{pick(x, 'advice', lang)}</p>
      {x.measured.length > 0 && (
        <>
          <h3 className="pa-subtitle">Measured in your campaigns</h3>
          <ul className="pg-list">{x.measured.map((m) => (
            <li key={m.campaign_id}><div><strong>{m.name}</strong><p className="pc-muted">{m.plain}</p></div>
              <span>{rupees(m.discount_on_would_buy_anyway_paise)} <small>discount on buyers who'd buy anyway</small></span></li>))}</ul>
        </>
      )}
      <h3 className="pa-subtitle">Customers likely to buy anyway (a ranking, not proof)</h3>
      <ul className="pc-list is-compact">{x.likely_to_buy_anyway.map((g) => <li key={g.segment_key}><span>{g.segment_key.toLowerCase()}</span><strong>{num(g.likely_to_buy_anyway)} of {num(g.customers)}</strong></li>)}</ul>
      <details className="pc-details"><summary>How to read this</summary><p>{x.how_to_read.likely}</p><p>{x.how_to_read.measured}</p></details>
    </>
  )
}

function Writer({ lang }) {
  const [f, setF] = useState({ objective: 'WIN_BACK', discount_percent: 10, products: '', tone: 'friendly' })
  const [out, setOut] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const go = async (e) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try {
      setOut(await api.adCopy({ ...f, products: f.products.split(',').map((s) => s.trim()).filter(Boolean).slice(0, 5) }))
    } catch (e2) { setErr(e2) } finally { setBusy(false) }
  }
  return (
    <>
      <form className="pg-sim" onSubmit={go}>
        <label className="pc-field"><span>Goal</span><select value={f.objective} onChange={(e) => setF({ ...f, objective: e.target.value })}>
          <option value="WIN_BACK">Bring customers back</option><option value="GROW_OCCASIONAL">More visits</option><option value="RETAIN_REGULAR">Thank regulars (no discount)</option>
          <option value="WELCOME_NEW">Welcome new customers</option><option value="PRODUCT_PUSH">Promote products</option></select></label>
        <label className="pc-field"><span>Discount %</span><input type="number" min={0} max={60} value={f.discount_percent} onChange={(e) => setF({ ...f, discount_percent: +e.target.value })} /></label>
        <label className="pc-field"><span>Products (comma separated)</span><input value={f.products} maxLength={200} onChange={(e) => setF({ ...f, products: e.target.value })} placeholder="Kaju Katli, Laddoo" /></label>
        <button className="pc-btn is-primary is-small" disabled={busy}>{busy ? 'Writing…' : 'Write messages'}</button>
      </form>
      {err && <p className="pg-bad">{err.message}</p>}
      {out && (
        <>
          <ul className="pg-copy">{out.drafts.map((d, i) => (
            <li key={i}><Chip tone={d.source === 'GEMINI' ? 'info' : 'muted'}>{d.language === 'hi' ? 'हिन्दी' : 'English'} · {d.source === 'GEMINI' ? 'Gemini' : 'Template'}</Chip>
              <p>{d.text}</p>
              <button type="button" className="pc-linkbtn" onClick={() => { navigator.clipboard?.writeText(d.text); toast('Copied.', 'ok') }}>Copy</button></li>))}</ul>
          <ul className="pc-fine">{out.rules.map((x) => <li key={x}>{x}</li>)}</ul>
          <p className="pc-fine">{out.creative_note}</p>
        </>
      )}
      {lang === 'hi' && !out && <p className="pc-fine">हिंदी और अंग्रेज़ी दोनों संदेश बनेंगे।</p>}
    </>
  )
}
