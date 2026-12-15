import { Link } from 'react-router-dom'
import { api } from '../api'
import { compactRupees, num, pct, rupees } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty } from '../ui/kit'
import { DataTag, I } from '../ui/bits'
import { askPulse } from '../assistant/store'
import { pick, Reliability, State, useLang } from './bits'

/** Customers page: most valuable customers (RFM groups), new/repeat/lost, customer value (D10), cohorts, loyalty. */
export default function CustomersGrowth() {
  const { me, tick } = useApp()
  const lang = useLang()
  const an = useResource(() => api.customerAnalytics(), [me?.merchant_id, tick])
  const clv = useResource(() => api.clv(), [me?.merchant_id, tick])
  const loy = useResource(() => api.loyalty(), [me?.merchant_id, tick])
  const a = an.data
  const v = clv.data
  const l = loy.data
  return (
    <>
      <div className="pc-grid pc-grid--two">
        <Card>
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'आपके सबसे कीमती ग्राहक' : 'Your most valuable customers'}</h2><DataTag /></div>
          {!a && <State r={an} />}
          {a && a.clusters.items.length === 0 && <Empty title="Not enough purchases yet">Groups appear once customers have bought in the last 90 days.</Empty>}
          {a && a.clusters.items.length > 0 && (
            <ul className="pg-groups">
              {a.clusters.items.map((c) => (
                <li key={c.key} className={`is-${c.key.toLowerCase()}`}>
                  <span className="pg-groups__bar" style={{ width: `${Math.max(4, (c.share || 0) * 100)}%` }} aria-hidden="true" />
                  <strong>{pick(c, 'label', lang)}</strong>
                  <span>{num(c.customers)} · {pct(c.share, 0)}</span>
                  <small>{c.description} · {compactRupees(c.net_revenue_90d_paise)} in 90 days</small>
                </li>
              ))}
            </ul>
          )}
          {a && <details className="pc-details"><summary>View details</summary><p>{a.clusters.technical_name}. {a.clusters.note}</p></details>}
        </Card>
        <Card>
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'नए, लौटने वाले और छूटे ग्राहक' : 'New, returning and lost customers'}</h2></div>
          {a && (
            <>
              <div className="pg-flow">
                {['current', 'previous'].map((k) => (
                  <div key={k} className={`pg-flow__col is-${k}`}>
                    <small>{a.flow[k].label}</small>
                    <span className="is-ok">+{num(a.flow[k].new)} <em>new</em></span>
                    <span className="is-info">{num(a.flow[k].repeat)} <em>returning</em></span>
                    <span className="is-bad">−{num(a.flow[k].lost)} <em>lost</em></span>
                  </div>
                ))}
              </div>
              <details className="pc-details"><summary>What do these mean?</summary><ul>{Object.entries(a.flow.definitions).map(([k, d]) => <li key={k}><strong>{k}:</strong> {d}</li>)}</ul></details>
            </>
          )}
          {a?.cohorts?.locked ? (
            <p className="pc-fine">{I.lock} Month-by-month cohorts are part of the Pro plan. <Link to="/app/settings/plan">See plans</Link></p>
          ) : a?.cohorts?.cohorts?.length > 0 && (
            <details className="pc-details"><summary>Month-by-month: do new customers come back?</summary>
              <div className="pc-table-wrap" data-lenis-prevent>
                <table className="pc-table pg-cohorts">
                  <thead><tr><th>First bought</th><th>Customers</th>{a.cohorts.cohorts[0].retention.map((r, i) => <th key={i}>+{i + 1} mo</th>)}</tr></thead>
                  <tbody>{a.cohorts.cohorts.map((c) => (
                    <tr key={c.cohort}><td>{c.cohort}</td><td>{num(c.customers)}</td>
                      {c.retention.map((r) => <td key={r.month} style={{ '--a': r.rate }} className="pg-cohorts__cell">{pct(r.rate, 0)}</td>)}</tr>
                  ))}</tbody>
                </table>
              </div>
              <p className="pc-fine">{a.cohorts.note}</p>
            </details>
          )}
        </Card>
      </div>

      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'ग्राहक का मूल्य: किन पर ध्यान दें' : 'Customer value: who to focus on'}</h2>
          {v?.reliability && <Reliability r={v.reliability} />}</div>
        {!v && <State r={clv} />}
        {v && v.status !== 'OK' && <Empty title="Not enough history yet">Customer value needs more customers with purchases.</Empty>}
        {v?.status === 'OK' && (
          <>
            <div className="pa-tiles">
              {v.groups.map((g) => (
                <div key={g.key} className={`pa-tile pg-clv is-${g.key.toLowerCase()}`}>
                  <span className="pa-tile__label">{pick(g, 'label', lang)}</span>
                  <strong className="pa-tile__value">{num(g.customers)}</strong>
                  <span className="pa-tile__sub">{g.description}</span>
                  {g.key === 'AT_RISK' && g.customers > 0 && <button type="button" className="pc-linkbtn" onClick={() => askPulse('Bring back customers who may not return')}>Plan a win-back →</button>}
                  {g.key === 'POTENTIAL_REPEAT' && g.customers > 0 && <button type="button" className="pc-linkbtn" onClick={() => askPulse('Create a loyalty offer for new customers')}>Reward a second visit →</button>}
                </div>
              ))}
            </div>
            <p className="pc-muted">{v.likely_to_respond.note}</p>
            <details className="pc-details"><summary>View details</summary>
              <p>{v.method}</p>
              <ul>{v.limitations.map((x) => <li key={x}>{x}</li>)}</ul>
              {v.groups.filter((g) => g.examples.length).slice(0, 2).map((g) => (
                <div key={g.key}><strong>{g.label} — examples</strong>
                  <ul>{g.examples.slice(0, 5).map((e) => <li key={e.customer_key}><Link to={`/app/customers/${e.customer_key}`} className="pc-mono">{e.customer_key}</Link> · expected {rupees(e.expected_value_paise)} in 90 days · usually every {Math.round(e.usual_gap_days)} days</li>)}</ul></div>
              ))}
            </details>
          </>
        )}
      </Card>

      <Card className="pa-list">
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'लॉयल्टी और रिवॉर्ड' : 'Loyalty & rewards'}</h2>{l && <Chip tone={l.program.enabled ? 'ok' : 'muted'}>{l.program.enabled ? 'On' : 'Off'}</Chip>}</div>
        {!l && <State r={loy} />}
        {l && (
          <>
            <div className="pa-tiles">
              <div className="pa-tile"><span className="pa-tile__label">Members</span><strong className="pa-tile__value">{num(l.members)}</strong><span className="pa-tile__sub">{num(l.active_members_90d)} earned in 90 days</span></div>
              <div className="pa-tile"><span className="pa-tile__label">Points given</span><strong className="pa-tile__value">{num(l.points_issued)}</strong><span className="pa-tile__sub">{num(l.points_redeemed)} redeemed</span></div>
              <div className="pa-tile"><span className="pa-tile__label">Unused rewards you may owe</span><strong className="pa-tile__value">{rupees(l.liability_paise)}</strong><span className="pa-tile__sub">{num(l.points_outstanding)} points</span></div>
            </div>
            <p className="pc-muted">{pick(l.program, 'plain', lang)}</p>
            <p className="pc-fine">{l.effectiveness_note}</p>
          </>
        )}
        <Link className="pc-btn is-small" to="/app/settings/loyalty">Manage loyalty & rewards →</Link>
      </Card>
    </>
  )
}
