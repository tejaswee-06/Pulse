import { Link } from 'react-router-dom'
import { api } from '../api'
import { compactRupees, num, pct, pp, rupees } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, ErrorState, Loading } from '../ui/kit'
import { ActionRow, DataTag, Greeting, I, Tile } from '../ui/bits'
import HomeGrowth from '../growth/HomeGrowth'

export default function HomePage() {
  const { me, tick } = useApp()
  const d = useResource(() => api.dashboard({ days: 30 }), [me?.merchant_id, tick])
  const mv = useResource(() => api.movement(), [me?.merchant_id, tick])
  const ins = useResource(() => api.insights(), [me?.merchant_id, tick])
  const x = d.data
  const cb = mv.data?.came_back_rate
  const noticed = ins.data?.items.find((i) => i.status === 'attention') || ins.data?.items.find((i) => i.status !== 'insufficient')
  return (
    <div className="pa-page">
      <Greeting kicker="Your business" lede="Let's see how your shop is doing today." small="Here's a quick look at your business.">
        {(n) => <>Hi {n}! <span aria-hidden="true">👋</span></>}
      </Greeting>
      {d.loading && !x && <Loading />}
      <ErrorState error={d.error} onRetry={d.reload} />
      {x && (
        <>
          <div className="pa-tiles">
            <Tile icon={I.rupee} label="Your sales" value={compactRupees(x.payments.verified_sales_paise)} sub={<><DataTag /> · last 30 days, verified</>} />
            <Tile icon={I.users} label="Customers who visited" value={num(x.customers.buying_customers)} sub={<DataTag />} />
            <Tile icon={I.repeat} label="Customers who came back" value={cb?.current == null ? '—' : pct(cb.current, 2)}
              tone={cb?.current != null && cb?.previous != null && cb.current < cb.previous ? 'warn' : undefined}
              sub={cb?.current != null && cb?.previous != null ? `${cb.current < cb.previous ? 'Down' : 'Up'} ${pp(Math.abs((cb.current - cb.previous) * 100), 2).replace(/^[+−]/, '')} vs last period` : 'Not enough history yet'} />
            <Tile icon={I.bag} label="Average amount spent" value={rupees(x.sales.average_order_value_paise)} sub={<DataTag />} />
          </div>

          <HomeGrowth />

          {noticed && (
            <Card className={`pa-noticed is-${noticed.status}`}>
              <p className="pa-noticed__kicker">{I.bulb} Something we noticed</p>
              <h2 className="pa-noticed__title">{noticed.headline}.</h2>
              <p>{noticed.detail}</p>
              <p className="pc-muted">Let's understand why this might be happening.</p>
              {noticed.status === 'attention' && <Chip tone="warn">Worth looking into</Chip>}
              <Link className="pc-btn is-primary pa-wide" to={`/app/insights/${noticed.id}`}>See what's happening →</Link>
            </Card>
          )}

          {x.alerts.length > 0 && (
            <Card className="pc-alerts">
              <strong>Needs a look</strong>
              <ul>{x.alerts.map((a, i) => <li key={i}><Chip tone={a.severity === 'HIGH' ? 'bad' : a.severity === 'MEDIUM' ? 'warn' : 'muted'}>{a.severity.toLowerCase()}</Chip> {a.text}</li>)}</ul>
            </Card>
          )}

          <Card className="pa-list">
            <h2 className="pc-card__title">What would you like to do?</h2>
            <ActionRow to="/app/customers" icon={I.users} title="Understand my customers" />
            <ActionRow to="/app/campaigns" icon={I.megaphone} title="Find ways to bring customers back" />
            <ActionRow to="/app/results" icon={I.chart} title="See how my campaigns are doing" />
            <ActionRow to="/app/insights" icon={I.rupee} title="Check where my profit goes" />
          </Card>
          <p className="pc-fine">{me?.data_mode === 'DEMO' ? 'Demo shop: synthetic data. ' : ''}Sales are payments confirmed by the provider; pending and failed payments are never counted.</p>
        </>
      )}
    </div>
  )
}
