import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { humanCode, num, rupees, SEGMENT_LABEL, VERDICT, when } from '../format'
import { setApp, useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Codes, Empty, ErrorState, Loading } from '../ui/kit'
import { Greeting, I } from '../ui/bits'
import CampaignPlanner from '../growth/CampaignPlanner'

const STATUS = { DRAFT: ['Draft', 'muted'], PREFLIGHT_READY: ['Ready to approve', 'ok'], PREFLIGHT_BLOCKED: ['Needs changes', 'warn'],
  APPROVED: ['Approved, not started', 'info'], RUNNING: ['Running', 'ok'], COMPLETED: ['Finished', 'muted'], CANCELLED: ['Cancelled', 'muted'] }

const WHY = {
  SEGMENT_LAPSED: 'Some of your past customers have stopped visiting.',
  SEGMENT_OCCASIONAL: 'Many customers buy only now and then.',
  SEGMENT_REGULAR: 'Some regular customers are visiting less.',
  SEGMENT_NO_PURCHASE_HISTORY: 'Some registered customers have never bought.',
  HIGH_PAST_VALUE: 'Many of them used to spend well with you.',
  WAS_REPEAT_CUSTOMER: 'Most of them bought more than once before.',
  RECENTLY_LAPSED: 'They stopped recently, so they are easier to win back.',
  CLOSE_TO_REGULAR_FREQUENCY: 'Some are close to becoming regulars.',
  REGULARS_BUY_ANYWAY_AVOID_DISCOUNT: 'Regulars buy anyway, so no discount is suggested.',
  PAST_TEST_KEEP: 'A similar campaign worked before.',
  PAST_TEST_STOPPED: 'A similar campaign did not work before, so this idea ranks lower.',
  PAST_TEST_UNPROFITABLE_LOWER_DISCOUNT: 'A similar offer cost too much, so the discount is lower.',
}
const explain = (codes) => codes.map((c) => WHY[c]).filter(Boolean)

export default function CampaignsPage() {
  const { me, tick } = useApp()
  const nav = useNavigate()
  const recs = useResource(() => api.recommendations(), [me?.merchant_id, tick])
  const camps = useResource(() => api.campaigns(), [me?.merchant_id, tick])
  const ideas = recs.data?.recommendations || []
  const top = ideas[0]
  const use = (rec) => { setApp({ prefill: rec }); nav('/app/campaigns/new') }
  return (
    <div className="pa-page">
      <Greeting kicker="Ideas to bring customers back" lede="Here are some ideas to help your shop grow." small="We'll help you plan a campaign, check everything and let you decide before it starts.">
        {(n) => <>Let's bring your customers back, {n}! <span aria-hidden="true">👋</span></>}
      </Greeting>
      {recs.loading && !recs.data && <Loading label="Looking at your customers and products" />}
      <ErrorState error={recs.error} onRetry={recs.reload} />
      {recs.data && !top && <Empty title="No idea is strong enough yet">PULSE needs enough contactable customers to run a test that can be measured. You can still create your own campaign.</Empty>}
      {top && (
        <Card className="pa-idea">
          <div className="pa-cardhead"><h2 className="pc-card__title">An idea for your shop</h2><Chip tone="ok">Suggested</Chip></div>
          <div className="pa-idea__banner">{I.megaphone}<strong>{top.objective_label}</strong><span>Opportunity score {top.opportunity_score} / 100 — a ranking, not a guarantee</span></div>
          <h3 className="pa-subtitle">Why are we suggesting this?</h3>
          <ul className="pa-bullets">{explain(top.reason_codes).map((t) => <li key={t}>{t}</li>)}</ul>
          <h3 className="pa-subtitle">Who could receive this?</h3>
          <p>{I.users} <strong>{SEGMENT_LABEL[top.target_cohort] || top.target_cohort}</strong> — {num(top.audience.eligible)} customers we're allowed to contact. {num(top.audience.holdout)} of them would be kept aside for comparison.</p>
          <h3 className="pa-subtitle">What could you offer?</h3>
          <p>{top.recommended_offer.description}{top.recommended_product_ids.length > 0 && <> on {top.recommended_product_ids.map((s) => s.replace('SKU_', '').toLowerCase()).join(', ')}</>}. Suggested budget {rupees(top.budget_suggestion.suggested_budget_paise)} for {top.recommended_duration_days} days.</p>
          <button className="pc-btn is-primary pa-wide" onClick={() => use(top)}>Review this campaign idea →</button>
          <details className="pc-details"><summary>The evidence behind this idea</summary>
            <Codes codes={top.reason_codes} /><ul>{top.evidence_refs.map((e) => <li key={e} className="pc-mono">{e}</li>)}</ul><ul>{top.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
          <p className="pc-fine">Nothing has been sent. This is an idea until you check and approve it.</p>
        </Card>
      )}
      {ideas.length > 1 && (
        <div className="pc-grid pc-grid--two">
          {ideas.slice(1).map((x) => (
            <Card key={x.campaign_objective} className="pa-idea is-small">
              <h3 className="pc-card__title">{x.objective_label}</h3>
              <p className="pc-muted">{SEGMENT_LABEL[x.target_cohort]} · {num(x.audience.eligible)} customers · {x.recommended_offer.description}</p>
              <ul className="pa-bullets">{explain(x.reason_codes).slice(0, 2).map((t) => <li key={t}>{t}</li>)}</ul>
              <button className="pc-btn is-small" onClick={() => use(x)}>Review this idea →</button>
            </Card>
          ))}
        </div>
      )}
      <CampaignPlanner />
      <Card className="pa-list">
        <h2 className="pc-card__title">Before your campaign starts…</h2>
        <p className="pc-muted">We'll walk you through a few important checks so you can make a confident decision.</p>
        <ol className="pa-steps">
          <li>{I.users}<div><strong>Choose who receives it</strong><small>Make sure the offer reaches the right customers — only people who agreed to hear from you.</small></div></li>
          <li>{I.rupee}<div><strong>Set how much you want to spend</strong><small>Decide your maximum campaign budget. PULSE checks the offer will not cost more than your products earn.</small></div></li>
          <li>{I.scale}<div><strong>Keep a comparison group</strong><small>Some customers won't receive the offer. This helps us understand whether the campaign actually made a difference.</small></div></li>
          <li>{I.calendar}<div><strong>Choose when to measure results</strong><small>Decide how long we'll wait before checking whether it worked (10 days by default).</small></div></li>
        </ol>
        <Link className="pc-btn is-primary" to="/app/campaigns/new" onClick={() => setApp({ prefill: null })}>Create your own campaign</Link>
      </Card>
      <Card>
        <h2 className="pc-card__title">Your campaigns</h2>
        {camps.loading && !camps.data && <Loading />}
        {camps.data && camps.data.items.length === 0 && <Empty title="No campaigns yet">Start from an idea above or create your own.</Empty>}
        {camps.data && camps.data.items.length > 0 && (
          <ul className="pa-camps">
            {camps.data.items.map((c) => (
              <li key={c.campaign_id}>
                <Link to={`/app/campaigns/${c.campaign_id}`}>
                  <strong>{c.name}</strong>
                  <span className="pc-muted">{SEGMENT_LABEL[c.target_cohort] || humanCode(c.target_cohort)} · {when(c.start_at, { time: false })} – {when(c.end_at, { time: false })}</span>
                  <span className="pa-camps__chips"><Chip tone={STATUS[c.status]?.[1]}>{STATUS[c.status]?.[0] || c.status}</Chip>{c.verdict && <Chip tone={VERDICT[c.verdict].tone}>{VERDICT[c.verdict].label}</Chip>}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        <p className="pc-fine">Campaigns never start on their own. The shop owner must approve each one after its check passes.</p>
      </Card>
    </div>
  )
}
