import { Link } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading } from '../ui/kit'
import { ActionRow, DataTag, Greeting, I } from '../ui/bits'
import { ChangeBox } from './insightBits'
import InsightsGrowth from '../growth/InsightsGrowth'

const TONE = { attention: 'bad', watch: 'warn', good: 'ok', info: 'muted', insufficient: 'muted' }
const LABEL = { attention: 'Worth looking into', watch: 'Keep an eye on', good: 'Going well', info: 'Good to know', insufficient: 'Not enough data' }

export default function InsightsPage() {
  const { me, tick } = useApp()
  const r = useResource(() => api.insights(), [me?.merchant_id, tick])
  const x = r.data
  const main = x?.items.find((i) => i.status === 'attention') || x?.items.find((i) => i.change)
  const rest = x?.items.filter((i) => i !== main) || []
  const important = x?.items.filter((i) => i.status === 'attention').length || 0
  return (
    <div className="pa-page">
      <Greeting kicker="Let's understand your business" lede="We've noticed a few things worth your attention." small="We'll help you understand what's changing and why it matters.">
        {(n) => <>Let's understand your shop, {n}! <span aria-hidden="true">💡</span></>}
      </Greeting>
      {r.loading && !x && <Loading label="Reading your shop records" />}
      <ErrorState error={r.error} onRetry={r.reload} />
      {x && (
        <>
          <p className="pa-inline"><Chip tone={important ? 'bad' : 'ok'}>{important ? `${important} important finding${important > 1 ? 's' : ''}` : 'Nothing urgent'}</Chip>
            <span className="pc-muted">Comparing {x.periods.current} with {x.periods.previous}</span> <DataTag mode={x.data_mode} /></p>
          {main ? (
            <Card className={`pa-noticed is-${main.status}`}>
              <div className="pa-cardhead"><p className="pa-noticed__kicker">{main.status === 'attention' ? 'Something needs your attention' : 'The biggest change we see'}</p><Chip tone={TONE[main.status]}>{LABEL[main.status]}</Chip></div>
              <h2 className="pa-noticed__title">{main.headline}.</h2>
              <p>{main.detail}</p>
              <ChangeBox item={main} />
              <h3 className="pa-subtitle">Why are we showing you this?</h3>
              <p>{main.how_calculated}</p>
              <p className="pc-muted">{main.note}</p>
              <Link className="pc-btn is-small" to={`/app/insights/${main.id}`}>See the details behind this →</Link>
              <h3 className="pa-subtitle">What could this mean for your shop?</h3>
              <p>{main.why_it_matters}</p>
              <div className="pa-actions">{main.next_steps.map((s) => <Link key={s.to} className="pc-btn is-primary is-small" to={s.to}>{s.label} →</Link>)}</div>
            </Card>
          ) : <Empty title="Not enough history yet">Insights appear once there are verified purchases in two comparable periods.</Empty>}
          <InsightsGrowth />
          <Card className="pa-list">
            <h2 className="pc-card__title">More things we're keeping an eye on</h2>
            {rest.map((i) => (
              <ActionRow key={i.id} to={`/app/insights/${i.id}`} icon={i.kind === 'customers' ? I.users : i.kind === 'sales' ? I.chart : I.data}
                title={i.title} sub={i.headline} right={<Chip tone={TONE[i.status]}>{LABEL[i.status]}</Chip>} />
            ))}
            <ActionRow to="/app/insights/products" icon={I.bag} title="What is selling" sub="Normal demand, stock and what changes in a campaign" right={<span className="pa-explore">Explore</span>} />
          </Card>
          <p className="pc-fine">{I.check} Your numbers are based on shop records: verified payments, invoices and P1's customer groups. These are patterns, not proof of a cause.</p>
        </>
      )}
    </div>
  )
}
