import { useEffect, useState } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { humanCode, rupees, when } from '../format'
import { setApp, toast, useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, ErrorState, Loading, ModeBadge } from '../ui/kit'
import { BackLink } from '../ui/bits'
import History from '../sections/History'
import { SECTIONS } from './SettingsPage'
import { ExpensesSection, IntegrationsSection, LoyaltySection, NetworkSection, PlanSection, ReferralSection } from '../growth/SettingsSections'

const SUGGESTED_VPA = import.meta.env?.VITE_SUGGESTED_UPI_VPA || ''

function ShopForm({ field }) {
  const { me, tick } = useApp()
  const r = useResource(() => api.settings(), [me?.merchant_id, tick])
  const [f, setF] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  useEffect(() => {
    if (r.data) setF({ display_name: r.data.display_name || '', upi_destination_vpa: r.data.upi_destination_vpa || '', language: r.data.language,
      budget: r.data.monthly_campaign_budget_paise ? r.data.monthly_campaign_budget_paise / 100 : '' })
  }, [r.data])
  if (r.loading && !r.data) return <Loading />
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />
  if (!f) return null
  const owner = me?.role === 'OWNER'
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try {
      const body = field === 'language' ? { language: f.language } : { display_name: f.display_name || null, upi_destination_vpa: f.upi_destination_vpa || null,
        monthly_campaign_budget_paise: f.budget === '' ? null : Math.round(+f.budget * 100) }
      await api.saveSettings(body)
      setApp({ language: f.language, me: { ...me, display_name: f.display_name || me.display_name, language: f.language } })
      r.reload(); toast('Saved.', 'ok')
    } catch (e2) { setErr(e2) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={save}>
      <fieldset className="pc-fieldset" disabled={!owner || busy}>
        {field === 'language' ? (
          <label className="pc-field"><span>Language for explanations</span>
            <select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}><option value="en">English</option><option value="hi">हिन्दी (Hindi)</option><option value="hinglish">Hinglish</option></select></label>
        ) : (
          <>
            <label className="pc-field"><span>Shop name</span><input value={f.display_name} maxLength={120} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></label>
            <label className="pc-field"><span>UPI ID for your QR (display only)</span><input value={f.upi_destination_vpa} maxLength={100} placeholder="name@bank" onChange={(e) => setF({ ...f, upi_destination_vpa: e.target.value })} /></label>
            {SUGGESTED_VPA && !f.upi_destination_vpa && <button type="button" className="pc-linkbtn" onClick={() => setF({ ...f, upi_destination_vpa: SUGGESTED_VPA })}>Use the configured UPI ID ({SUGGESTED_VPA})</button>}
            <label className="pc-field"><span>Monthly campaign budget ₹ (caps suggestions)</span><input type="number" min={0} value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} /></label>
            <p className="pc-fine">{r.data.upi_destination_note} Status: {r.data.upi_destination_vpa ? (r.data.upi_destination_verified ? 'verified' : 'not verified') : 'not set'}.</p>
          </>
        )}
      </fieldset>
      {owner ? <button className="pc-btn is-primary" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button> : <p className="pc-muted">Only the shop owner can change this.</p>}
      <ErrorState error={err} />
    </form>
  )
}

function ShopData() {
  const { me } = useApp()
  const o = useResource(() => api.paymentsOverview({ days: 30 }), [me?.merchant_id])
  const cfg = useResource(() => api.config(), [])
  return (
    <>
      <p><ModeBadge mode={me?.data_mode} /> {me?.reference_time_note}: {when(me?.reference_time)}</p>
      {o.data && (
        <ul className="pc-list">
          <li><span>Paytm Payment Gateway</span><strong>{o.data.paytm.label}</strong></li>
          <li><span>Payment webhook</span><strong>{o.data.paytm.webhook}</strong></li>
          {o.data.other_connections.map((c, i) => <li key={i}><span>{humanCode(c.provider)} · {humanCode(c.channel)}</span><strong>{humanCode(c.status)} · {humanCode(c.freshness)}</strong></li>)}
          <li><span>Invoices and products</span><strong>From your billing system (POS) via the sales API</strong></li>
          <li><span>Customer groups</span><strong>P1 rules over your verified history</strong></li>
          <li><span>Server environment</span><strong>{cfg.data ? `${cfg.data.environment_label} (Paytm ${cfg.data.paytm_env})` : '—'}</strong></li>
        </ul>
      )}
      <p className="pc-fine">{cfg.data?.feed_scope}</p>
      <p className="pc-fine">Connecting Paytm or a bank feed is done by your PULSE administrator with credentials from the provider (see the payment activation guide). PULSE never shows a payment connection as live unless it is.</p>
    </>
  )
}

function PaytmCsvImport() {
  const { me, tick } = useApp()
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const shopName = me?.display_name || me?.business_name || 'there'
  const upload = async (e) => {
    e.preventDefault()
    if (!file) return
    setBusy(true); setError(null); setResult(null)
    try {
      const r = await api.uploadPaytmCsv(file)
      setResult(r); setFile(null); setApp({ tick: tick + 1 })
      toast('Your Paytm statement has been imported.', 'ok')
    } catch (err) { setError(err) } finally { setBusy(false) }
  }
  return (
    <div className="pa-import-card">
      <div className="pa-import-card__icon" aria-hidden="true">↑</div>
      <p className="pc-head__kicker">A simple way to get started</p>
      <h2 className="pc-card__title">Hey {shopName}, don’t have a Paytm Business account yet?</h2>
      <p>That’s okay. Upload your Paytm payment CSV and we’ll bring the transactions into PULSE. If your file includes a customer_key, we can also link purchases to customers. If it includes customer consent details, we’ll keep those too.</p>
      <form onSubmit={upload}>
        <label className="pc-field pa-file-field"><span>Choose your Paytm statement (.csv)</span><input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setResult(null); setError(null) }} /></label>
        <button className="pc-btn is-primary" disabled={!file || busy}>{busy ? 'Importing statement…' : 'Upload CSV statement'}</button>
      </form>
      <ErrorState error={error} />
      {result && <div className="pa-import-result"><strong>Import complete!</strong><p>{result.accepted} transactions added · {result.duplicates} duplicates · {result.rejected} rows need attention.</p><small>CSV imported · Batch data, not a live Paytm connection.</small></div>}
      <p className="pc-fine">Your file is used to import payment records only. PULSE does not need your Paytm password, OTP or UPI PIN. CSV imports are labelled as batch data, not live transactions. Required columns: provider_txn_id, status, txn_at, and amount or amount_paise. For customer intelligence, include customer_key. Optional customer fields: customer_created_at, consent_status, opt_out_status, customer_status and acquisition_channel. Unknown consent stays UNKNOWN, so it is not treated as marketing permission.</p>
    </div>
  )
}

const STATIC = {
  notifications: () => (<>
    <p>Right now PULSE shows alerts inside the app: on your homepage ("Needs a look"), on Payments (live feed) and on each running campaign.</p>
    <ul className="pc-list"><li><span>In-app alerts</span><Chip tone="ok">On</Chip></li><li><span>Email updates</span><Chip>Not available yet</Chip></li><li><span>SMS / WhatsApp updates</span><Chip>Not available yet</Chip></li></ul>
    <p className="pc-fine">We will not send you messages from a channel that is not set up.</p></>),
  currency: () => (<>
    <ul className="pc-list"><li><span>Currency</span><strong>Indian Rupee (₹, INR)</strong></li><li><span>Number style</span><strong>Indian grouping — {rupees(12345678)}</strong></li><li><span>Large amounts</span><strong>Lakh / crore (e.g. ₹1.76 L)</strong></li></ul>
    <p className="pc-fine">PULSE stores every amount in whole paise so totals never drift. Other currencies are not supported.</p></>),
  privacy: () => (<>
    <h3 className="pa-subtitle">What PULSE keeps</h3>
    <ul className="pa-bullets"><li>Payments: amount, status, provider reference, time, and the invoice it belongs to.</li><li>Invoices: products, quantities, discounts, taxes and product cost if you share it.</li><li>Customers: a shop reference (like CUSTOMER_100002), consent and opt-out status.</li></ul>
    <h3 className="pa-subtitle">What PULSE never keeps</h3>
    <ul className="pa-bullets"><li>Customer names, phone numbers, emails or UPI IDs from payments.</li><li>UPI PINs, OTPs, bank passwords, card numbers or CVV.</li><li>Your Paytm secret key (only the server can read it).</li></ul>
    <p>Only customers who agreed to be contacted (and have not opted out) can receive a campaign. Demo data and real data are kept apart and always labelled. To delete your shop's data, contact your PULSE administrator.</p></>),
  security: ({ me }) => (<>
    <ul className="pc-list"><li><span>Signed in as</span><strong>{me?.actor?.replace(/^user:/, '')}</strong></li><li><span>Your role</span><strong>{humanCode(me?.role)} — {me?.role === 'OWNER' ? 'can approve campaigns and change settings' : 'cannot approve campaigns'}</strong></li>
      <li><span>Session</span><strong>Ends after 12 hours or when you sign out</strong></li><li><span>Password</span><strong>Stored scrambled (scrypt); never visible to anyone</strong></li></ul>
    <p className="pc-fine">Password change and two-step sign-in are not available yet. Sign out on shared devices.</p></>),
  help: () => (<>
    <ul className="pa-bullets"><li><strong>Your Business</strong> — quick look at sales, customers and anything unusual.</li><li><strong>Insights</strong> — what changed and why we're showing it.</li><li><strong>Campaigns</strong> — ideas, the check before you start, approval and monitoring.</li><li><strong>Results</strong> — whether a campaign actually made extra money.</li><li><strong>Payments</strong> — every payment and how sure we are about it.</li></ul>
    <p>Technical guides ship with PULSE: README, DEPLOYMENT and docs/PAYMENT_ACTIVATION.</p></>),
  about: () => (<>
    <p className="pa-big">PULSE — Know what worked. Prove what paid.</p>
    <p>PULSE helps independent shops understand customers, plan campaigns with a fair comparison group, and see whether a campaign earned more than it cost.</p>
    <ul className="pa-bullets"><li>PULSE never holds, pools or settles your money; your payment provider does.</li><li>Decisions use fixed, published rules. AI never decides for you.</li><li>Not affiliated with or endorsed by Paytm.</li></ul>
    <p className="pc-fine">Built for the Paytm Build for India AI Hackathon · Version 1.1</p></>),
}

export default function SettingsDetailPage() {
  const { section } = useParams()
  const { me } = useApp()
  const meta = SECTIONS[section]
  if (!meta) return <Navigate to="/app/settings" replace />
  const Static = STATIC[section]
  return (
    <div className="pa-page">
      <BackLink to="/app/settings">Settings</BackLink>
      <header className="pa-hello"><p className="pc-head__kicker">Settings</p><h1 className="pa-hello__title">{meta.title}</h1><p className="pa-hello__lede">{meta.sub}</p></header>
      {section === 'activity' ? <History /> : (
        <Card>
          {section === 'shop' && <ShopForm field="shop" />}
          {section === 'language' && <ShopForm field="language" />}
          {section === 'data' && <ShopData />}
          {section === 'payments' && <PaytmCsvImport />}
          {section === 'integrations' && <IntegrationsSection />}
          {section === 'plan' && <PlanSection />}
          {section === 'loyalty' && <LoyaltySection />}
          {section === 'referrals' && <ReferralSection />}
          {section === 'network' && <NetworkSection />}
          {section === 'expenses' && <ExpensesSection />}
          {Static && <Static me={me} />}
        </Card>
      )}
    </div>
  )
}
