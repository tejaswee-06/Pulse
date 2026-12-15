import { useEffect } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { humanCode, num, pct, pp, rupees, SEGMENT_LABEL, VERDICT, when } from '../format'
import { setApp, useApp } from '../store'
import { useResource } from '../useResource'
import { ArmBars, Asha, Card, Chip, Empty, ErrorState, IntervalBar, Loading } from '../ui/kit'
import { DataTag, Greeting } from '../ui/bits'
import CampaignPicker from './CampaignPicker'

const MOOD = { KEEP: 'happy', CHANGE: 'think', STOP: 'worry', INCONCLUSIVE: 'think' }
const TELLS = {
  KEEP: 'More customers came back because of the offer, and it earned more than it cost.',
  CHANGE: 'The offer did bring more customers, but it cost more than the extra money it made.',
  STOP: 'Customers with the offer did not buy more than customers without it, and the offer cost money.',
  INCONCLUSIVE: 'We cannot say yet whether the offer caused the difference.',
}
const MEANING = [
  ['KEEP', 'Extra money after discounts and costs is clearly above zero.'],
  ['CHANGE', 'Customers responded, but the offer lost money. Try a smaller discount or lower cost.'],
  ['STOP', 'No measurable extra customers and the campaign cost was not recovered.'],
  ['INCONCLUSIVE', 'Too little data, missing product costs, broken data, or a result that could go either way.'],
]

export default function ResultsPage() {
  const { id } = useParams()
  const nav = useNavigate()
  const { me, tick, campaignId, language } = useApp()
  const target = id || campaignId
  useEffect(() => { if (id) setApp({ campaignId: id }) }, [id])
  const c = useResource(() => api.campaign(target), [target, tick], { enabled: !!target })
  const r = useResource(() => api.results(target), [target, tick], { enabled: !!target })
  const ex = useResource(() => api.explain(target, language), [target, tick, language], { enabled: !!r.data })
  const x = r.data
  const camp = c.data
  const v = x ? VERDICT[x.decision.verdict] : null
  const disc = x?.arms.TREATMENT.discounts_paise
  return (
    <div className="pa-page">
      <Greeting kicker="Did it work?" lede="Did it bring more customers back to your shop?" small="We'll compare the results and help you understand what really changed.">
        {(n) => <>Let's see how your campaign did, {n}! <span aria-hidden="true">👋</span></>}
      </Greeting>
      <CampaignPicker label="Campaign" onlyWithResults value={target} onChange={(v2) => nav(`/app/results/${v2}`)} />
      {!target && <Empty title="No campaign results yet">Results appear once a campaign has run. <Link to="/app/campaigns">Go to Campaigns</Link></Empty>}
      {(r.loading || c.loading) && !x && <Loading />}
      {r.error && r.error.status === 409 ? <Empty title="No results yet">This campaign has not run yet. <Link to={`/app/campaigns/${target}`}>Open the campaign</Link></Empty> : <ErrorState error={r.error} onRetry={r.reload} />}
      {x && camp && (
        <>
          <Card>
            <div className="pa-cardhead"><h2 className="pc-card__title">Your campaign</h2><span className="pa-inline"><Chip tone={x.interim ? 'warn' : 'ok'}>{x.interim ? 'Measuring' : 'Measurement complete'}</Chip><DataTag mode={x.data_mode} /></span></div>
            <p className="pa-big">{camp.name}</p>
            <p className="pc-muted">An offer for {(SEGMENT_LABEL[camp.target_cohort] || humanCode(camp.target_cohort)).toLowerCase()}: {camp.offer_type === 'PERCENT_OFF' ? `${camp.discount_percent}% off` : camp.offer_type === 'FLAT_OFF' ? `${rupees(camp.flat_discount_paise)} off` : 'a message without a discount'}{camp.product_skus?.length ? ` on ${camp.product_skus.join(', ')}` : ''}.</p>
            <ul className="pc-list is-compact">
              <li><span>Campaign period</span><strong>{when(x.window.start, { time: false })} – {when(x.window.end, { time: false })}</strong></li>
              <li><span>Measurement period</span><strong>{x.window.measurement_days} days</strong></li>
              <li><span>Customers included</span><strong>{num(x.arms.TREATMENT.assigned_customers + x.arms.HOLDOUT.assigned_customers)}</strong></li>
              <li><span>Campaign status</span><strong>{humanCode(camp.status)}</strong></li>
            </ul>
          </Card>

          <Card>
            <h2 className="pc-card__title">Let's compare the two groups</h2>
            <p className="pc-muted">Some customers received your offer. Others did not. Comparing them shows whether the offer made a difference.</p>
            <div className="pa-groups">
              <div className="is-t"><span>Received your offer</span><strong>{num(x.arms.TREATMENT.assigned_customers)}</strong><small>customers</small><strong>{pct(x.arms.TREATMENT.conversion_rate)}</strong><small>came back</small></div>
              <div className="is-h"><span>Didn't receive the offer</span><strong>{num(x.arms.HOLDOUT.assigned_customers)}</strong><small>customers</small><strong>{pct(x.arms.HOLDOUT.conversion_rate)}</strong><small>came back</small></div>
            </div>
            <ArmBars treatment={x.arms.TREATMENT.conversion_rate} holdout={x.arms.HOLDOUT.conversion_rate} />
          </Card>

          <Card>
            <h2 className="pc-card__title">So, what does this tell us?</h2>
            <p className="pa-big">{TELLS[x.decision.verdict]}</p>
            <p className="pc-label">Extra customers who came back because of the offer</p>
            {x.incremental.conversion_pp && <IntervalBar label="Difference" estimate={x.incremental.conversion_pp.estimate} low={x.incremental.conversion_pp.ci95_low} high={x.incremental.conversion_pp.ci95_high} format={(val) => pp(val)} />}
            <p className="pc-fine">The bar shows the likely range. If it crosses the zero line, the difference could be chance{x.achieved_mde_pp ? `; this test could reliably spot changes of about ${x.achieved_mde_pp} points or more` : ''}.</p>
            {x.decision.validity_grade !== 'A' && <Chip tone="warn">{x.decision.validity_grade === 'F' ? 'The data has problems' : 'We need more evidence'}</Chip>}
          </Card>

          <Card>
            <h2 className="pc-card__title">Did the campaign make extra money?</h2>
            <p className="pc-muted">Let's look beyond sales and account for the cost of the offer.</p>
            <ul className="pc-list">
              <li><span>Extra earnings from the campaign (sales, not profit)</span><strong>{rupees(x.incremental.revenue_paise.estimate)}</strong></li>
              <li><span>Discounts given to offer customers</span><strong>{rupees(disc)}</strong></li>
              <li><span>Campaign costs (messages, flyers)</span><strong>{rupees(x.campaign_cost_paise)}</strong></li>
              <li><span>What you actually gained</span><strong className={x.net_campaign_contribution_paise ? (x.net_campaign_contribution_paise.estimate >= 0 ? 'is-ok' : 'is-bad') : ''}>
                {x.net_campaign_contribution_paise ? rupees(x.net_campaign_contribution_paise.estimate) : 'Not available — product costs missing'}</strong></li>
            </ul>
            {x.net_campaign_contribution_paise && <IntervalBar label="Gain after all costs" estimate={x.net_campaign_contribution_paise.estimate} low={x.net_campaign_contribution_paise.ci95_low} high={x.net_campaign_contribution_paise.ci95_high} format={rupees} />}
            <p className="pc-fine">"What you actually gained" is the extra money after product cost and discounts, compared with the holdout group, minus campaign costs. Sales going up alone never counts as success.</p>
          </Card>

          <Card className={`pc-verdict-hero is-${v.tone}`}>
            <Asha mood={MOOD[x.decision.verdict]} size={96} />
            <div>
              <p className="pc-head__kicker">Our final take</p>
              <span className={`pc-verdict is-${v.tone} is-big`}>{v.label}</span>
              <p className="pc-verdict-hero__line">{v.line}</p>
              <p><strong>What to do next:</strong> {x.decision.next_action}</p>
              {ex.data && <ul className="pc-explain">{ex.data.lines.slice(1, -1).map((l) => <li key={l.key}>{l.text}</li>)}</ul>}
              <div className="pc-tabs is-small" role="tablist" aria-label="Language">
                <button role="tab" className="pc-tab" aria-selected={language === 'en'} onClick={() => setApp({ language: 'en' })}>English</button>
                <button role="tab" className="pc-tab" aria-selected={language === 'hinglish'} onClick={() => setApp({ language: 'hinglish' })}>Hinglish</button>
              </div>
            </div>
          </Card>

          <Card>
            <h2 className="pc-card__title">What the four decisions mean</h2>
            <ul className="pa-verdicts">{MEANING.map(([k, t]) => (
              <li key={k} className={k === x.decision.verdict ? 'is-current' : ''}><span className={`pc-verdict is-${VERDICT[k].tone}`}>{VERDICT[k].label}</span><span>{t}</span>{k === x.decision.verdict && <Chip tone="info">This campaign</Chip>}</li>
            ))}</ul>
            <p className="pc-fine">Decided by fixed rules ({x.decision.rule_version}), never by AI. Reasons: {x.decision.reason_codes.map(humanCode).join(', ')}. Evidence grade {x.decision.validity_grade}.</p>
          </Card>

          <Card>
            <details className="pc-details"><summary>For the curious: by customer group, products and formulas</summary>
              <div className="pc-table-wrap" data-lenis-prevent><table className="pc-table">
                <thead><tr><th>Group before the campaign</th><th>With offer</th><th>Holdout</th><th>Difference</th></tr></thead>
                <tbody>{Object.entries(x.cohorts).map(([k, co]) => <tr key={k}><td>{SEGMENT_LABEL[k] || k}</td><td>{pct(co.TREATMENT.conversion_rate)} of {num(co.TREATMENT.assigned)}</td><td>{pct(co.HOLDOUT.conversion_rate)} of {num(co.HOLDOUT.assigned)}</td><td>{pp(co.difference_pp)}</td></tr>)}
                  <tr className="pc-quiet-row"><td>Unmatched payments</td><td colSpan={3}>{num(x.unmatched.purchases)} — {x.unmatched.note}</td></tr></tbody>
              </table></div>
              {x.products.length > 0 && <ul>{x.products.map((p) => <li key={p.sku}><strong>{p.product_name}</strong>: {humanCode(p.recommendation)}{p.incremental_units ? ` · extra units ${num(p.incremental_units.estimate)} (likely ${num(p.incremental_units.ci95_low)} to ${num(p.incremental_units.ci95_high)})` : ''}</li>)}</ul>}
              <ul>{Object.entries(x.formulas).map(([k, f]) => <li key={k}><strong>{humanCode(k)}:</strong> {f}</li>)}</ul>
              <p>Experiment health: {humanCode(x.integrity.status)}{x.integrity.failing_checks.length ? ` — ${x.integrity.failing_checks.map(humanCode).join(', ')}` : ''}</p>
            </details>
            <Link className="pc-btn is-small" to="/app/campaigns">Ideas for your next campaign →</Link>
          </Card>
        </>
      )}
      {me && !x && !r.loading && !target && null}
    </div>
  )
}
