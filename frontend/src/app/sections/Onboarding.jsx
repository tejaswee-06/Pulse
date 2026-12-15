import { useState } from 'react'
import { api, setSession } from '../api'
import { setApp, toast } from '../store'
import { useResource } from '../useResource'
import { Asha, Card, Chip, ErrorState, Loading } from '../ui/kit'
import { VERDICT } from '../format'

const EXPECTED = (e) =>
  e.map((x) => VERDICT[x]?.label || x.replace('PAYMENT_', 'Payment ').replace(/_/g, ' ').toLowerCase()).join(' / ')

export default function Onboarding() {
  const cfg = useResource(() => api.config(), [])
  const demoOn = cfg.data?.demo_enabled
  const scenarios = useResource(() => api.demoScenarios(), [demoOn], { enabled: !!demoOn })
  const [tab, setTab] = useState(null)
  const [busy, setBusy] = useState(null)
  const refFromUrl = (() => { try { return (new URLSearchParams(window.location.search).get('ref') || '').replace(/[^A-Za-z0-9]/g, '').slice(0, 16) } catch { return '' } })()
  const [form, setForm] = useState({ business_name: '', email: '', password: '', paytm_mid: '', paytm_environment: 'staging', referral_code: refFromUrl })
  const [showPaytm, setShowPaytm] = useState(false)
  const [err, setErr] = useState(null)
  const active = tab || (refFromUrl ? 'register' : demoOn ? 'demo' : 'signin')

  const enter = async (fn, label) => {
    setBusy(label)
    setErr(null)
    try {
      const r = await fn()
      setSession({ token: r.session_token })
      const me = await api.me()
      setApp({ me, language: me.language || 'en', campaignId: null })
      toast(me.data_mode === 'DEMO' ? 'Demo merchant loaded. All data is synthetic.' : 'Signed in.', 'ok')
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="pc-onboard">
      <div className="pc-onboard__intro">
        <Asha mood="wave" size={120} />
        <div>
          <p className="pc-head__kicker">Your shop, in PULSE</p>
          <h2 className="pc-head__title">Open your business.</h2>
          <p className="pc-head__lede">
            Try a ready-made demo shop to see every step, or sign in to work with your own data. Demo and real data are
            never mixed.
          </p>
        </div>
      </div>

      {cfg.loading && <Loading label="Connecting to PULSE" />}
      {cfg.error && (
        <ErrorState
          error={{ message: `${cfg.error.message} Start the backend (see README) and refresh.` }}
          onRetry={cfg.reload}
        />
      )}

      {cfg.data && (
        <>
          <div className="pc-tabs" role="tablist" aria-label="How do you want to start?">
            {demoOn && (
              <button role="tab" aria-selected={active === 'demo'} className="pc-tab" onClick={() => setTab('demo')}>
                Try a demo shop
              </button>
            )}
            <button role="tab" aria-selected={active === 'signin'} className="pc-tab" onClick={() => setTab('signin')}>
              Sign in
            </button>
            <button role="tab" aria-selected={active === 'register'} className="pc-tab" onClick={() => setTab('register')}>
              Create account
            </button>
          </div>
          <ErrorState error={err} />

          {active === 'demo' && (
            <div className="pc-grid pc-grid--scenarios">
              {scenarios.loading && <Loading label="Loading demo shops" />}
              <ErrorState error={scenarios.error} onRetry={scenarios.reload} />
              {scenarios.data?.items.map((s) => (
                <Card key={s.key} as="button" type="button" className="pc-scenario" disabled={!!busy}
                  onClick={() => enter(() => api.demoSession(s.key), s.key)}>
                  <span className="pc-scenario__key">{s.key}</span>
                  <strong>{s.title}</strong>
                  <p>{s.story}</p>
                  <Chip tone="muted">Expected: {EXPECTED(s.expected)}</Chip>
                  {busy === s.key && <span className="pc-muted">Building shop…</span>}
                </Card>
              ))}
              {scenarios.data && (
                <p className="pc-fine">{scenarios.data.label}. Expected outcomes are what the scenario was designed to
                  test; the verdict you see is computed live by the assurance engine.</p>
              )}
            </div>
          )}

          {active !== 'demo' && (
            <Card className="pc-form-card">
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  enter(() => (active === 'register' ? api.register({ ...form, referral_code: form.referral_code || undefined }) : api.login({ email: form.email, password: form.password })), 'form')
                }}
              >
                {active === 'register' && (
                  <label className="pc-field">
                    <span>Business name</span>
                    <input required minLength={2} maxLength={120} value={form.business_name} autoComplete="organization"
                      onChange={(e) => setForm({ ...form, business_name: e.target.value })} />
                  </label>
                )}
                {active === 'register' && (
                  <section className="pc-field" style={{ marginTop: 18, padding: 16, border: '1px solid var(--pc-border, #d9dee8)', borderRadius: 12 }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
                      <input type="checkbox" checked={showPaytm} onChange={(e) => setShowPaytm(e.target.checked)} />
                      <strong>Add Paytm Business account</strong>
                      <span className="pc-fine">(Optional)</span>
                    </label>
                    {showPaytm && (
                      <div style={{ marginTop: 14 }}>
                        <p className="pc-fine">Already have Paytm Business? Add your Merchant ID now. We will finish the secure credential setup after your PULSE account is created.</p>
                        <label className="pc-field">
                          <span>Paytm Merchant ID (MID)</span>
                          <input maxLength={64} value={form.paytm_mid} placeholder="Enter your Paytm MID" onChange={(e) => setForm({ ...form, paytm_mid: e.target.value })} />
                        </label>
                        <label className="pc-field">
                          <span>Paytm environment</span>
                          <select value={form.paytm_environment} onChange={(e) => setForm({ ...form, paytm_environment: e.target.value })}>
                            <option value="staging">Staging / Testing</option>
                            <option value="production">Production / Live</option>
                          </select>
                        </label>
                        <p className="pc-fine">Your Merchant Key is not collected on this registration form. It must be added through the secure server-side connection setup; never paste it into an ordinary browser form.</p>
                      </div>
                    )}
                  </section>
                )}
                {active === 'register' && (
                  <label className="pc-field">
                    <span>Referral code <small>(optional — from the shop that invited you)</small></span>
                    <input value={form.referral_code} maxLength={16} placeholder="PL…" onChange={(e) => setForm({ ...form, referral_code: e.target.value.replace(/[^A-Za-z0-9]/g, '').toUpperCase() })} />
                  </label>
                )}
                <label className="pc-field">
                  <span>Email</span>
                  <input required type="email" value={form.email} autoComplete="email"
                    onChange={(e) => setForm({ ...form, email: e.target.value })} />
                </label>
                <label className="pc-field">
                  <span>Password {active === 'register' && <small>(at least 10 characters)</small>}</span>
                  <input required type="password" minLength={active === 'register' ? 10 : 1} value={form.password}
                    autoComplete={active === 'register' ? 'new-password' : 'current-password'}
                    onChange={(e) => setForm({ ...form, password: e.target.value })} />
                </label>
                <button className="pc-btn is-primary" disabled={!!busy}>
                  {busy ? 'Please wait…' : active === 'register' ? 'Create my shop' : 'Sign in'}
                </button>
                <p className="pc-fine">A new account starts empty (REAL mode). Connect Paytm or import statements and
                  invoices to see your own numbers.</p>
              </form>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
