import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { num, pct, pp, rupees, SEGMENT_LABEL, VERDICT } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading } from '../ui/kit'
import { ActionRow, DataTag, Greeting, I, Tile } from '../ui/bits'
import CustomersGrowth from '../growth/CustomersGrowth'

const STATUS_TONE = { Regular: 'ok', Returning: 'info', New: 'info', 'At risk': 'bad', 'Not seen lately': 'warn', 'Not bought yet': 'muted' }
const share = (n, of) => (of ? `${((n / of) * 100).toFixed(1)}% of customer base` : '')
const delta = (a, b) => (a == null || b == null ? null : a - b)

export default function CustomersPage() {
  const { me, tick } = useApp()
  const [params, setParams] = useSearchParams()
  const cohort = params.get('cohort') || ''
  const status = params.get('status') || ''
  const [q, setQ] = useState(params.get('q') || '')
  const page = +(params.get('page') || 1)
  const nav = useNavigate()
  const mv = useResource(() => api.movement(), [me?.merchant_id, tick])
  const imp = useResource(() => api.campaignImpact(), [me?.merchant_id, tick])
  const list = useResource(() => api.customers({ cohort, status, q: params.get('q') || '', page, page_size: 12 }), [me?.merchant_id, tick, params.toString()])
  const set = (patch) => {
    const next = new URLSearchParams(params)
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    if (!('page' in patch)) next.delete('page')
    setParams(next)
  }
  const m = mv.data
  const segNow = m?.segments.now || {}
  const segPrev = m?.segments.previous || {}
  const base = m ? Object.values(segNow).reduce((a, b) => a + b, 0) : 0
  const reg = segNow.REGULAR || 0
  const lapsed = segNow.LAPSED || 0
  const cb = m?.came_back_rate
  const x = list.data
  const pages = x ? Math.max(1, Math.ceil(x.total / x.page_size)) : 1
  const im = imp.data

  return (
    <div className="pa-page">
      <Greeting kicker="Get to know your customers" lede="Let's see who's shopping with you and how your campaigns are changing them."
        small={m ? <>Comparing {m.periods.current} with {m.periods.previous} · <DataTag /></> : null}>
        {(n) => <>Your customers, {n}! <span aria-hidden="true">👋</span></>}
      </Greeting>
      {mv.loading && !m && <Loading />}
      <ErrorState error={mv.error} onRetry={mv.reload} />
      {m && (
        <>
          <div className="pa-tiles">
            <Tile label="Customers in records" value={num(m.customers_in_records)}
              sub={`${num(m.customers_with_purchases.current)} have bought (${m.customers_with_purchases.current - m.customers_with_purchases.previous >= 0 ? '+' : ''}${num(m.customers_with_purchases.current - m.customers_with_purchases.previous)} this period)`} />
            <Tile label="Customers who came back" value={cb.current == null ? '—' : pct(cb.current, 2)}
              sub={cb.current != null && cb.previous != null ? `${pp((cb.current - cb.previous) * 100)} vs previous period` : 'Not enough history yet'} />
            <Tile label="Regular customers" tone="gold" value={num(reg)} sub={`${share(reg, base)}${delta(reg, segPrev.REGULAR) != null ? ` · ${delta(reg, segPrev.REGULAR) >= 0 ? '+' : ''}${delta(reg, segPrev.REGULAR)} vs before` : ''}`} />
            <Tile label="Not seen lately" tone="warn" value={num(lapsed)} sub={share(lapsed, base)} />
          </div>
          <div className="pc-grid pc-grid--two">
            <Card className="pa-list">
              <h2 className="pc-card__title">Get to know your customers</h2>
              <p className="pc-muted">Every customer has a different shopping habit.</p>
              <ActionRow to="/app/customers?cohort=REGULAR" icon={I.users} title="Your regulars" sub="Customers who shop with you often" right={<strong>{num(reg)}</strong>} />
              <ActionRow to="/app/customers?cohort=LAPSED" icon={I.clock} title="Customers we miss" sub="People who haven't visited in a while" right={<strong>{num(lapsed)}</strong>} />
              <ActionRow to="/app/customers?status=New" icon={I.user} title="New faces" sub="People who recently started shopping" right={<strong>{num(m.movement.new)}</strong>} />
            </Card>
            <Card>
              <div className="pa-cardhead"><h2 className="pc-card__title">Customer movement</h2><Chip tone="ok">Overview</Chip></div>
              <p className="pc-muted">How your customer base is changing</p>
              <div className="pa-move">
                <div><strong>{num(m.customers_with_purchases.previous)}</strong><span>Previous period</span></div>
                <span aria-hidden="true">→</span>
                <div><strong>{num(m.customers_with_purchases.current)}</strong><span>Customers with purchases now</span></div>
              </div>
              <ul className="pc-list">
                <li title={m.definitions.new}><span>New customers</span><strong className="is-ok">+{num(m.movement.new)}</strong></li>
                <li title={m.definitions.reactivated}><span>Reactivated</span><strong className="is-ok">+{num(m.movement.reactivated)}</strong></li>
                <li title={m.definitions.retained}><span>Retained / returning</span><strong className="is-gold">{num(m.movement.retained)}</strong></li>
                <li title={m.definitions.at_risk}><span>At risk</span><strong className="is-bad">{num(m.movement.at_risk)}</strong></li>
              </ul>
              <details className="pc-details"><summary>What do these mean?</summary><ul>{Object.entries(m.definitions).map(([k, v]) => <li key={k}><strong>{k.replace('_', ' ')}:</strong> {v}</li>)}</ul></details>
            </Card>
          </div>
        </>
      )}

      <CustomersGrowth />

      <Card className="pa-impact">
        <div className="pa-cardhead"><h2 className="pc-card__title">Campaign impact on customers</h2>{im?.campaign && <Chip tone={VERDICT[im.campaign.verdict].tone}>{VERDICT[im.campaign.verdict].label}</Chip>}</div>
        <p className="pc-muted">See how a campaign changed your customer base.{im?.campaign && <> · <strong>{im.campaign.name}</strong></>}</p>
        {imp.loading && <Loading />}
        {im && !im.campaign && <Empty title="No finished campaign yet">After a campaign's measurement period ends, you will see who it brought in here.</Empty>}
        {im?.campaign && (
          <>
            <div className="pa-tiles is-five">
              <Tile label="New" value={num(im.new)} sub="First-time buyers" tone="ok" />
              <Tile label="Reactivated" value={num(im.reactivated)} sub="Previously inactive" />
              <Tile label="Retained" value={num(im.retained)} sub="Existing buyers" tone="gold" />
              <Tile label="At risk" value={num(im.at_risk)} sub="Lower activity" tone="warn" />
              <Tile label="Estimated lift" value={im.estimated_extra_customers ? `${im.estimated_extra_customers.estimate >= 0 ? '+' : ''}${num(im.estimated_extra_customers.estimate)}` : '—'}
                sub={im.estimated_extra_customers ? `vs holdout (likely ${num(im.estimated_extra_customers.ci95_low)} to ${num(im.estimated_extra_customers.ci95_high)})` : 'vs holdout'} tone="ok" />
            </div>
            <p className="pc-fine">Counts are offer customers who bought. "Estimated lift" is the extra buyers compared with the holdout group, which did not get the offer. <Link to={`/app/results/${im.campaign.campaign_id}`}>View campaign report →</Link></p>
          </>
        )}
      </Card>

      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">Let's find a customer</h2><DataTag /></div>
        <p className="pc-muted">Search and explore individual customer activity.</p>
        <form className="pc-toolbar" onSubmit={(e) => { e.preventDefault(); set({ q }) }}>
          <label className="pc-field is-inline"><span className="sr-only">Search by customer ID</span>
            <input placeholder="Search by customer ID…" value={q} maxLength={64} onChange={(e) => setQ(e.target.value)} /></label>
          <button className="pc-btn is-small">Search</button>
        </form>
        <div className="pc-tabs is-small" role="tablist" aria-label="Customer group">
          {[['', 'All'], ['REGULAR', 'Regulars'], ['OCCASIONAL', 'Occasional'], ['LAPSED', 'We miss'], ['NO_PURCHASE_HISTORY', 'Not bought yet']].map(([k, v]) => (
            <button key={k} role="tab" className="pc-tab" aria-selected={cohort === k && !status} onClick={() => set({ cohort: k, status: '' })}>{v}</button>
          ))}
          {status && <button role="tab" className="pc-tab" aria-selected="true" onClick={() => set({ status: '' })}>{status} ×</button>}
        </div>
        {list.loading && !x && <Loading />}
        <ErrorState error={list.error} onRetry={list.reload} />
        {x && x.items.length === 0 && <Empty title="No customers match">Try another search or group.</Empty>}
        {x && x.items.length > 0 && (
          <div className="pc-table-wrap" data-lenis-prevent>
            <table className="pc-table is-clickable">
              <thead><tr><th>Customer</th><th>Last visit</th><th>Status</th><th>Payments</th><th>Total spend</th></tr></thead>
              <tbody>
                {x.items.map((c) => (
                  <tr key={c.customer_key} tabIndex={0} onClick={() => nav(`/app/customers/${c.customer_key}`)}
                    onKeyDown={(e) => e.key === 'Enter' && nav(`/app/customers/${c.customer_key}`)}>
                    <td><Link to={`/app/customers/${c.customer_key}`} className="pc-mono" onClick={(e) => e.stopPropagation()}>{c.customer_key}</Link><br /><span className="pc-fine">{SEGMENT_LABEL[c.segment_key]}</span></td>
                    <td>{c.recency_days == null ? 'Never' : c.recency_days === 0 ? 'Today' : `${c.recency_days} day${c.recency_days === 1 ? '' : 's'} ago`}</td>
                    <td><Chip tone={STATUS_TONE[c.status]}>{c.status}</Chip></td>
                    <td>{num(c.payments)}</td>
                    <td>{rupees(c.net_revenue_paise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {x && <div className="pc-pager">
          <span className="pc-muted">{num(x.total)} customers</span>
          <button className="pc-btn is-small" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>Previous</button>
          <span>Page {page} of {pages}</span>
          <button className="pc-btn is-small" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>Next</button>
        </div>}
        <p className="pc-fine">PULSE does not store customer names, phone numbers or UPI IDs; customers appear by their shop reference.</p>
      </Card>
    </div>
  )
}
