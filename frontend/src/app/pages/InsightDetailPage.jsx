import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { humanCode, num, pct, rupees } from '../format'
import { useResource } from '../useResource'
import { Card, ErrorState, Loading } from '../ui/kit'
import { BackLink, DataTag } from '../ui/bits'
import { ChangeBox } from './insightBits'

function DataView({ data }) {
  const rows = []
  const walk = (obj, prefix = '') => Object.entries(obj).forEach(([k, v]) => {
    const label = prefix ? `${prefix} · ${humanCode(k)}` : humanCode(k)
    if (v && typeof v === 'object' && !Array.isArray(v)) walk(v, label)
    else rows.push([label, typeof v === 'number' ? (k.endsWith('paise') ? rupees(v) : k.includes('share') || (v > 0 && v < 1 && !Number.isInteger(v)) ? pct(v) : num(v, 2)) : String(v)])
  })
  walk(data || {})
  return <ul className="pc-list is-compact">{rows.map(([k, v]) => <li key={k}><span>{k}</span><strong>{v}</strong></li>)}</ul>
}

export default function InsightDetailPage() {
  const { id } = useParams()
  const r = useResource(() => api.insight(id), [id])
  const x = r.data
  return (
    <div className="pa-page">
      <BackLink to="/app/insights">All insights</BackLink>
      <header className="pa-hello"><p className="pc-head__kicker">Why are we seeing this?</p><h1 className="pa-hello__title">{x ? x.title : 'Insight'}</h1>
        {x && <p className="pa-hello__small">Comparing {x.periods.current} with {x.periods.previous} · <DataTag mode={x.data_mode} /></p>}</header>
      {r.loading && !x && <Loading />}
      <ErrorState error={r.error} onRetry={r.reload} />
      {x && (
        <div className="pc-grid pc-grid--two">
          <Card>
            <h2 className="pc-card__title">1. What we saw</h2>
            <p className="pa-big">{x.headline}.</p>
            <p>{x.detail}</p>
            <ChangeBox item={x} />
            <h2 className="pc-card__title">3. Why it matters</h2>
            <p>{x.why_it_matters}</p>
            <h2 className="pc-card__title">4. What you could do next</h2>
            <div className="pa-actions">{x.next_steps.map((s) => <Link key={s.to} className="pc-btn is-primary is-small" to={s.to}>{s.label} →</Link>)}</div>
          </Card>
          <Card>
            <h2 className="pc-card__title">2. The data behind it</h2>
            <p>{x.how_calculated}</p>
            <DataView data={x.data} />
            <p className="pc-fine">{x.note} Thresholds come from P1's analytics settings.</p>
          </Card>
        </div>
      )}
    </div>
  )
}
