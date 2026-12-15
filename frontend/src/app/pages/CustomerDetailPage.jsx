import { useParams } from 'react-router-dom'
import { api } from '../api'
import { humanCode, num, rupees, SEGMENT_LABEL, when } from '../format'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading } from '../ui/kit'
import { BackLink, DataTag, Tile } from '../ui/bits'
import { PointsCard } from '../growth/SettingsSections'
import { State } from '../growth/bits'

export default function CustomerDetailPage() {
  const { key } = useParams()
  const r = useResource(() => api.customerProfile(key), [key])
  const pts = useResource(() => api.loyaltyCustomer(key), [key])
  const x = r.data
  return (
    <div className="pa-page">
      <BackLink to="/app/customers">All customers</BackLink>
      <header className="pa-hello"><p className="pc-head__kicker">Customer</p><h1 className="pa-hello__title pc-mono-title">{key}</h1>
        {x && <p className="pa-hello__small">{SEGMENT_LABEL[x.segment_key]} · <Chip>{x.status}</Chip> · <DataTag mode={x.data_mode} /></p>}</header>
      {r.loading && !x && <Loading />}
      <ErrorState error={r.error} onRetry={r.reload} />
      {x && (
        <>
          <div className="pa-tiles">
            <Tile label="Total spend" value={rupees(x.net_spend_paise)} sub={`${num(x.total_purchases)} purchases`} />
            <Tile label="Last visit" value={x.recency_days == null ? 'Never' : `${x.recency_days} day${x.recency_days === 1 ? '' : 's'} ago`} sub={x.last_purchase ? `on ${x.last_purchase}` : ''} />
            <Tile label="Purchases in 90 days" value={num(x.purchases_90d)} sub={`Trend: ${humanCode(x.activity_trend)}`} />
            <Tile label="Average purchase" value={rupees(x.avg_transaction_value_paise)} sub={`First seen ${x.first_purchase || '—'}`} />
          </div>
          <div className="pc-grid pc-grid--two">
            <Card>
              <h2 className="pc-card__title">Recent activity</h2>
              {x.activity.length === 0 ? <Empty title="No purchases yet" /> : (
                <ol className="pc-timeline">
                  {x.activity.map((a, i) => (
                    <li key={i}>
                      <time>{when(a.at)}</time>
                      <strong>{rupees(a.net_paise)}{a.discount_paise > 0 && <span className="pc-muted"> (−{rupees(a.discount_paise)} offer)</span>}</strong>
                      <span className="pc-muted">{a.items.length ? a.items.map((it) => `${it.units}× ${it.sku.replace('SKU_', '').toLowerCase()}`).join(', ') : 'Payment only — products unknown'}
                        {a.campaign_id && ' · campaign'}{a.verified_payment ? '' : ' · payment not verified'}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
            <Card>
              <h2 className="pc-card__title">Campaigns</h2>
              {x.campaigns.length === 0 ? <p className="pc-muted">Not part of any campaign yet.</p> : (
                <ul className="pc-list">{x.campaigns.map((c) => <li key={c.campaign_id}><span className="pc-mono">{c.campaign_id}</span><strong>{c.arm === 'HOLDOUT' ? 'Kept aside (holdout)' : 'Got the offer'}</strong></li>)}</ul>
              )}
              <h2 className="pc-card__title" style={{ marginTop: 18 }}>Can we contact them?</h2>
              <p>{x.eligibility === 'ELIGIBLE' ? <Chip tone="ok">Yes</Chip> : <Chip tone="muted">No</Chip>} <span className="pc-muted">{x.eligibility === 'ELIGIBLE' ? 'Consent given and not opted out.' : humanCode(String(x.eligibility_reasons).replace(/EXCL_/g, '').replace(/;/g, ', '))}</span></p>
              <p className="pc-fine">{x.note}</p>
            </Card>
          </div>
          <Card>
            <h2 className="pc-card__title">Loyalty points</h2>
            {pts.data ? <PointsCard data={pts.data} onChange={pts.reload} /> : <State r={pts} />}
          </Card>
        </>
      )}
    </div>
  )
}
