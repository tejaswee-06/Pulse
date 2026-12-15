import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, internalToken } from '../api'
import { num, pct, rupees } from '../format'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading } from '../ui/kit'
import { BackLink } from '../ui/bits'

/** INTERNAL Paytm view (separate from merchant screens): geographic expansion, field sales, retention, levers. */
export default function PaytmInternalPage() {
  const [city, setCity] = useState('Mumbai')
  const [category, setCategory] = useState('')
  const [sel, setSel] = useState(null)
  const token = internalToken.get()
  const geo = useResource(() => api.internalGeo({ city, category }), [city, category, token], { enabled: !!token })
  const fs = useResource(() => api.internalFieldSales({ city, category }), [city, category, token], { enabled: !!token })
  const mon = useResource(() => api.internalMonetisation(), [token], { enabled: !!token })
  if (!token) return (
    <div className="pa-page"><BackLink to="/app/settings/integrations">Payments & integrations</BackLink>
      <Empty title="Internal Paytm access required">This view is for authorised Paytm staff. In the demo, open it from Settings → Payments & integrations.</Empty></div>)
  const g = geo.data
  const area = sel && g?.areas.find((a) => a.area === sel)
  return (
    <div className="pa-page">
      <BackLink to="/app/settings/integrations">Payments & integrations</BackLink>
      <header className="pa-hello"><p className="pc-head__kicker">Paytm team view · internal</p>
        <h1 className="pa-hello__title">Areas with growth potential</h1>
        <p className="pa-hello__lede">Where Paytm could add merchants, which shop types to target, and which devices fit.</p>
        <p><Chip tone="warn">{g?.data_label || 'Synthetic demonstration data'}</Chip></p></header>
      <ErrorState error={geo.error} onRetry={geo.reload} />
      <Card>
        <div className="pc-toolbar">
          <label className="pc-field is-inline"><span>City</span><select value={city} onChange={(e) => { setCity(e.target.value); setSel(null) }}>
            <option value="">All cities</option>{(g?.cities || ['Mumbai']).map((c) => <option key={c}>{c}</option>)}</select></label>
          <label className="pc-field is-inline"><span>Shop type</span><select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All types</option>{(g?.categories || []).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
        </div>
        {geo.loading && !g && <Loading />}
        {g && <GeoMap g={g} sel={sel} onSel={setSel} />}
        {area && (
          <div className="pg-area">
            <div className="pa-cardhead"><strong>{area.area}, {area.city}</strong><Chip tone="info">Opportunity {area.opportunity_score}</Chip></div>
            <p>{area.recommendation}</p>
            <ul className="pc-list is-compact">{area.top_gaps.map((t) => <li key={t.category}><span>{t.label}</span><strong>{num(t.not_yet_digital)} not yet digital · {t.suggested_products}</strong></li>)}</ul>
            <p className="pc-fine">Coverage {pct(area.coverage_share, 0)} · demand index {area.demand_index} · PULSE shops here: {area.pulse_merchants} · {area.evidence.formula}</p>
          </div>
        )}
      </Card>
      {g && (
        <div className="pc-grid pc-grid--two">
          <Card>
            <h2 className="pc-card__title">Top areas</h2>
            <ol className="pg-rank">{g.areas.slice(0, 8).map((a) => (
              <li key={a.city + a.area}><button type="button" className="pc-linkbtn" onClick={() => setSel(a.area)}>{a.area}, {a.city}</button>
                <span>{a.opportunity_score}</span><small>{a.top_gaps[0]?.label}: {num(a.top_gaps[0]?.not_yet_digital)} shops not yet digital</small></li>))}</ol>
          </Card>
          <Card>
            <h2 className="pc-card__title">Shop types with the biggest gaps</h2>
            <ul className="pc-list is-compact">{g.category_gaps.map((c) => <li key={c.category}><span>{c.label}<small> · {c.suggested_products}</small></span><strong>{num(c.not_yet_digital)} of {num(c.estimated_merchants)}</strong></li>)}</ul>
          </Card>
        </div>
      )}
      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">Field sales: who to visit first</h2>{fs.data && <Chip tone="warn">{fs.data.data_label}</Chip>}</div>
        {fs.loading && !fs.data && <Loading />}
        {fs.data && (
          <>
            <div className="pc-table-wrap" data-lenis-prevent>
              <table className="pc-table">
                <thead><tr><th>#</th><th>Prospect</th><th>Area</th><th>Priority</th><th>Lead with</th><th>Why</th></tr></thead>
                <tbody>{fs.data.visit_order.map((pid, i) => {
                  const p = fs.data.prospects.find((x) => x.prospect_id === pid)
                  return <tr key={pid}><td>{i + 1}</td><td>{p.label}<br /><span className="pc-fine pc-mono">{p.prospect_id}</span></td><td>{p.area}</td><td>{p.priority}</td><td>{p.device}</td><td className="pc-fine">{p.reasons.join(' · ')}<br />{p.cross_sell.join(' · ')}</td></tr>
                })}</tbody>
              </table>
            </div>
            <h3 className="pa-subtitle">Retention signals from PULSE shops (aggregate payment counts only)</h3>
            <ul className="pc-list is-compact">{fs.data.retention_signals.slice(0, 10).map((r) => (
              <li key={r.merchant_id}><span>{r.merchant}{r.is_synthetic ? ' (demo)' : ''}</span><strong><Chip tone={r.signal === 'AT_RISK' ? 'bad' : r.signal === 'WATCH' ? 'warn' : 'ok'}>{r.signal.toLowerCase().replace('_', ' ')}</Chip> {num(r.verified_payments_28d)} payments ({r.change_percent == null ? '—' : `${r.change_percent > 0 ? '+' : ''}${r.change_percent}%`})</strong></li>))}</ul>
            <p className="pc-fine">{fs.data.note}</p>
          </>
        )}
      </Card>
      {mon.data && (
        <Card>
          <h2 className="pc-card__title">How PULSE supports Paytm revenue</h2>
          <ul className="pc-list is-compact">{mon.data.levers.map((l) => <li key={l.lever}><span>{l.lever}</span><strong>{l.status}</strong></li>)}</ul>
          <p className="pc-fine">In this database: {num(mon.data.merchants)} shops ({num(mon.data.synthetic_merchants)} demo) · plans {Object.entries(mon.data.plans).map(([k, v]) => `${k.toLowerCase()} ${v}`).join(', ') || 'none yet'} · demo subscription value {rupees(mon.data.demo_monthly_subscription_value_paise)}/month. {mon.data.note}</p>
        </Card>
      )}
      <p className="pc-fine">{g?.limitations?.join(' ')} <Link to="/app">Back to the merchant app</Link></p>
    </div>
  )
}

function GeoMap({ g, sel, onSel }) {
  if (!g.areas.length || !g.bounds) return <Empty title="No areas for this filter" />
  const W = 640, H = 360, pad = 36
  const b = g.bounds
  const spanLat = Math.max(0.05, b.max_lat - b.min_lat), spanLng = Math.max(0.05, b.max_lng - b.min_lng)
  const sx = (W - 2 * pad) / spanLng, sy = (H - 2 * pad) / spanLat
  const s = Math.min(sx, sy)
  const ox = (W - spanLng * s) / 2, oy = (H - spanLat * s) / 2
  const xy = (a) => [ox + (a.lng - b.min_lng) * s, H - (oy + (a.lat - b.min_lat) * s)]
  const maxGap = Math.max(1, ...g.areas.map((a) => a.estimated_merchants - a.digital_merchants))
  const labelled = new Set(g.areas.slice(0, 6).map((a) => a.area))
  return (
    <figure className="pg-map">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of areas sized by shops not yet digital and coloured by opportunity">
        {[0.25, 0.5, 0.75].map((f) => <line key={f} x1={pad} x2={W - pad} y1={H * f} y2={H * f} className="pg-map__grid" />)}
        {[0.25, 0.5, 0.75].map((f) => <line key={'v' + f} y1={pad} y2={H - pad} x1={W * f} x2={W * f} className="pg-map__grid" />)}
        {g.areas.map((a) => {
          const [x, y] = xy(a)
          const gap = a.estimated_merchants - a.digital_merchants
          const r = 5 + 13 * Math.sqrt(gap / maxGap)
          return (
            <g key={a.city + a.area} className={`pg-map__pt${sel === a.area ? ' is-sel' : ''}`} onClick={() => onSel(a.area)} tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && onSel(a.area)} role="button" aria-label={`${a.area}, opportunity ${a.opportunity_score}`}>
              <circle cx={x} cy={y} r={r} style={{ '--o': (a.opportunity_score / 100).toFixed(2) }} />
              {(labelled.has(a.area) || sel === a.area) && <text x={x} y={y - r - 4} textAnchor="middle">{a.area}</text>}
              <title>{`${a.area}: opportunity ${a.opportunity_score}`}</title>
            </g>
          )
        })}
      </svg>
      <figcaption>Bubble size = shops not yet digital · colour = opportunity score · top 6 areas labelled (tap any bubble) · positions are approximate area centres.</figcaption>
    </figure>
  )
}
