import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, subscribePayments } from '../api'
import { compactRupees, humanCode, num, rupees, statusOf, when } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading, PaymentChip } from '../ui/kit'
import { DataTag, Greeting, I, Tile } from '../ui/bits'
import { DemoPay, PaytmPay, StaticQr } from '../sections/Payments'
import PaymentsGrowth from '../growth/PaymentsGrowth'

const FILTERS = [['ALL', 'All'], ['SUCCESS', 'Success'], ['PENDING', 'Pending'], ['FAILED', 'Failed'], ['REFUNDED', 'Refunded'], ['UNMATCHED', 'Unmatched']]
const QUERY = { ALL: {}, SUCCESS: { status: 'SUCCESS' }, PENDING: { status: 'PENDING' }, FAILED: { status: 'FAILED' },
  REFUNDED: { status: 'SUCCESS', limit: 300 }, UNMATCHED: { status: 'SUCCESS', linked: false } }
const PERIODS = [[1, 'Today'], [7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days']]
const STATE_TONE = { SIMULATED: 'warn', NOT_CONNECTED: 'muted', CONNECTED_TEST: 'info', CONNECTED_LIVE: 'ok' }

function DailyChart({ daily }) {
  if (!daily?.length) return null
  const W = 640, H = 200, P = 28
  const max = Math.max(...daily.map((d) => d.amount_paise), 1)
  const x = (i) => P + (i * (W - 2 * P)) / Math.max(daily.length - 1, 1)
  const y = (v) => H - P - (v / max) * (H - 2 * P)
  const line = daily.map((d, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(d.amount_paise).toFixed(1)}`).join(' ')
  const area = `${line} L${x(daily.length - 1)},${H - P} L${x(0)},${H - P} Z`
  return (
    <figure className="pa-chart" aria-label="Successful payment value per day">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img">
        {[0, 0.5, 1].map((t) => <g key={t}><line x1={P} x2={W - P} y1={y(max * t)} y2={y(max * t)} className="pa-chart__grid" />
          <text x={2} y={y(max * t) + 4} className="pa-chart__axis">{compactRupees(Math.round(max * t))}</text></g>)}
        <path d={area} className="pa-chart__area" />
        <path d={line} className="pa-chart__line" />
        {daily.map((d, i) => <circle key={d.date} cx={x(i)} cy={y(d.amount_paise)} r="2.6" className="pa-chart__dot"><title>{`${d.date}: ${rupees(d.amount_paise)} from ${d.count} payments`}</title></circle>)}
      </svg>
      <figcaption className="pa-chart__x"><span>{daily[0].date}</span><span>{daily[daily.length - 1].date}</span></figcaption>
    </figure>
  )
}

export default function PaymentsPage() {
  const { me, tick } = useApp()
  const demo = me?.data_mode === 'DEMO'
  const [days, setDays] = useState(30)
  const [filter, setFilter] = useState('ALL')
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [live, setLive] = useState('connecting')
  const [feed, setFeed] = useState([])
  const ov = useResource(() => api.paymentsOverview({ days }), [me?.merchant_id, tick, days])
  const list = useResource(() => api.payments({ limit: 40, q: search || undefined, ...QUERY[filter] }), [me?.merchant_id, tick, filter, search])
  const settings = useResource(() => api.settings(), [me?.merchant_id, tick])
  const reload = useRef(() => {})
  useEffect(() => { reload.current = () => { list.reload(); ov.reload() } }, [list.reload, ov.reload]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const stop = subscribePayments((ev) => {
      if (ev.type === 'poll') setLive((l) => (l === 'live' ? l : 'polling'))
      else setLive('live')
      if (ev.type === 'payment') {
        try { setFeed((f) => [{ at: new Date().toISOString(), ...JSON.parse(ev.data) }, ...f].slice(0, 8)) } catch { /* ignore */ }
      }
      if (ev.type !== 'open') reload.current()
    })
    return stop
  }, [])
  let items = list.data?.items || []
  if (filter === 'REFUNDED') items = items.filter((i) => ['REFUNDED', 'PARTIALLY_REFUNDED', 'REVERSED'].includes(i.display_status))
  if (filter === 'SUCCESS') items = items.filter((i) => i.display_status === 'SUCCESS')
  const o = ov.data
  return (
    <div className="pa-page">
      <div className="pa-headrow">
        <Greeting kicker="Payments" lede="All your shop payments, in one place." small={me?.display_name}>Payment Activity</Greeting>
        <label className="pc-field is-inline pa-period"><span className="sr-only">Period</span>
          <select value={days} onChange={(e) => setDays(+e.target.value)}>{PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
      {ov.loading && !o && <Loading />}
      <ErrorState error={ov.error} onRetry={ov.reload} />
      {o && (
        <div className="pa-tiles">
          <Tile icon={I.rupee} label="Total received" value={compactRupees(o.total_received_paise)} sub="Successful payments" tone="ok" />
          <Tile icon={I.check} label="Successful" value={num(o.successful)} sub="Transactions" />
          <Tile icon={I.clock} label="Pending" value={num(o.pending)} sub="Awaiting confirmation" tone={o.pending ? 'warn' : undefined} />
          <Tile icon={I.repeat} label="Refunded" value={num(o.refunded)} sub="Refund transactions" />
        </div>
      )}
      <PaymentsGrowth />
      <div className="pc-grid pc-grid--payments">
        <Card className="pc-ledger">
          <div className="pa-cardhead"><h2 className="pc-card__title">Recent transactions</h2>
            <span className="pa-inline"><DataTag /><span className={`pc-live is-${live}`}>{live === 'live' ? 'Live' : live === 'polling' ? 'Auto-refresh' : 'Connecting'}</span></span></div>
          <div className="pc-tabs is-small" role="tablist" aria-label="Filter payments">
            {FILTERS.map(([k, v]) => <button key={k} role="tab" className="pc-tab" aria-selected={filter === k} onClick={() => setFilter(k)}>{v}</button>)}
          </div>
          <form className="pc-toolbar" onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()) }}>
            <label className="pc-field is-inline"><span className="sr-only">Search</span>
              <input placeholder="Search transaction ID or customer…" value={q} maxLength={80} onChange={(e) => setQ(e.target.value)} /></label>
            <button className="pc-btn is-small">Search</button>
            {search && <button type="button" className="pc-btn is-small" onClick={() => { setQ(''); setSearch('') }}>Clear</button>}
            <button type="button" className="pc-btn is-small" onClick={() => { list.reload(); ov.reload() }}>Refresh</button>
          </form>
          {list.loading && !list.data && <Loading />}
          <ErrorState error={list.error} onRetry={list.reload} />
          {list.data && items.length === 0 && <Empty title="No payments here">{search ? 'Nothing matches that search.' : 'Payments appear when a connected provider confirms them.'}</Empty>}
          {items.length > 0 && (
            <div className="pc-table-wrap" data-lenis-prevent>
              <table className="pc-table is-payments">
                <thead><tr><th>Transaction</th><th>Customer</th><th>Amount</th><th>Status</th><th>Source</th><th>Invoice</th></tr></thead>
                <tbody>
                  {items.map((p) => (
                    <tr key={p.id}>
                      <td><span className="pc-mono">{p.order_id || p.provider_txn_id}</span><br /><span className="pc-fine">{when(p.txn_at)}</span></td>
                      <td>{p.customer_key ? <Link className="pc-mono" to={`/app/customers/${p.customer_key}`}>{p.customer_key}</Link> : <Chip tone="muted">Unmatched</Chip>}</td>
                      <td><strong>{rupees(p.amount_paise)}</strong>{p.refunded_paise > 0 && <><br /><span className="pc-fine">−{rupees(p.refunded_paise)} refunded</span></>}</td>
                      <td><PaymentChip status={p.display_status} />{p.anomaly && p.display_status === 'FAILED' && <><br /><span className="pc-fine">{p.anomaly.split(':').slice(-1)[0].trim()}</span></>}</td>
                      <td><Chip tone={p.environment_label === 'LIVE' ? 'ok' : p.environment_label === 'TEST' ? 'info' : 'warn'} title={`${p.verification_level} · ${p.data_freshness}`}>{p.environment_label === 'SYNTHETIC' ? 'Simulated' : p.environment_label}</Chip><br /><span className="pc-fine">{humanCode(p.source_channel)}</span></td>
                      <td className="pc-mono">{p.external_order_ref || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {list.data && <p className="pc-fine">Showing {items.length} of {num(list.data.total)} matching payments.</p>}
        </Card>
        <div className="pc-stack">
          {o && (
            <Card className="pa-conn">
              <h2 className="pc-card__title">Payment connection</h2>
              <div className="pa-paytm"><span className="pc-paytm">Paytm</span><small>Payment Gateway</small>
                <Chip tone={STATE_TONE[o.paytm.state] || 'muted'}>{o.paytm.state === 'SIMULATED' ? 'Demo configuration' : o.paytm.state === 'NOT_CONNECTED' ? 'Not connected' : o.paytm.state === 'CONNECTED_LIVE' ? 'Live' : 'Test (staging)'}</Chip></div>
              <ul className="pc-list is-compact">
                <li><span>Merchant account</span><strong>{o.paytm.label}</strong></li>
                <li><span>Webhook</span><strong>{o.paytm.webhook}</strong></li>
                <li><span>Payment updates</span><strong>{o.paytm.state === 'SIMULATED' ? 'Simulated' : live === 'live' ? 'Live (instant)' : 'Auto-refresh'}</strong></li>
                {o.other_connections.map((c, i) => <li key={i}><span>{humanCode(c.provider)} · {humanCode(c.channel)}</span><strong>{humanCode(c.status)} · {humanCode(c.freshness)}</strong></li>)}
              </ul>
              <h3 className="pa-subtitle">What PULSE receives</h3>
              <ul className="pa-checklist">{o.receives.map((r) => <li key={r}>{I.check} {r}</li>)}</ul>
              <Link className="pc-btn is-small" to="/app/settings/data">Manage connection →</Link>
            </Card>
          )}
          <Card>
            <h2 className="pc-card__title">Live feed</h2>
            {feed.length === 0 ? <p className="pc-muted">New or changed payments appear here as they happen.</p> : (
              <ol className="pc-feed">{feed.map((e, i) => {
                const st = e.display_status || e.status || e.verified_status
                return <li key={i} className={`is-${statusOf(st).tone}`}><time>{new Date(e.at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</time>
                  <span>{e.amount_paise ? rupees(e.amount_paise) : 'Payment'} — {statusOf(st).label}{e.simulated ? ' (simulated)' : ''}{e.customer_linked === false ? ' · unmatched customer' : ''}</span></li>
              })}</ol>
            )}
          </Card>
          {demo ? <DemoPay /> : <PaytmPay />}
          <StaticQr settings={settings.data} />
        </div>
      </div>
      {o && (
        <div className="pc-grid pc-grid--two">
          <Card>
            <div className="pa-cardhead"><h2 className="pc-card__title">Payment activity over time</h2><DataTag /></div>
            <p className="pc-muted">Successful payment value · daily</p>
            <DailyChart daily={o.daily} />
          </Card>
          <Card>
            <h2 className="pc-card__title">How this connects to Customers</h2>
            <p>Verified payments linked to a customer through an invoice or order number update that customer's history and group. <strong>{num(o.linked)}</strong> payments in this period were linked.</p>
            <p><strong>{num(o.unmatched)}</strong> verified payments had no customer reference. They count as sales, but stay <em>unmatched</em> and are never used to judge a customer or campaign. PULSE never guesses who paid.</p>
            <Link className="pc-btn is-small" to="/app/customers">Go to customers →</Link>
          </Card>
        </div>
      )}
    </div>
  )
}
