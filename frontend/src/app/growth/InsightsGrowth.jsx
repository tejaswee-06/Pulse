import { Link } from 'react-router-dom'
import { api } from '../api'
import { rupees } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty } from '../ui/kit'
import { DataTag } from '../ui/bits'
import { askPulse } from '../assistant/store'
import { pick, Severity, State, useLang } from './bits'

/** Insights page: money advisor (AI CFO), profit leak detector (A2) and early warnings (A3). */
export default function InsightsGrowth() {
  const { me, tick } = useApp()
  const lang = useLang()
  const cfo = useResource(() => api.brief('cfo'), [me?.merchant_id, tick])
  const leaks = useResource(() => api.growthLeaks(), [me?.merchant_id, tick])
  const warn = useResource(() => api.growthWarnings(), [me?.merchant_id, tick])
  return (
    <>
      <Card className="pg-money">
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'पैसे की सलाह' : 'Your money, explained'}</h2><DataTag /></div>
        {!cfo.data && <State r={cfo} label="Adding up sales, costs and discounts" />}
        {cfo.data && <ul className="pg-facts">{cfo.data.facts.map((f) => <li key={f.key}>{lang === 'hi' ? f.hi : f.en}</li>)}</ul>}
        <div className="pa-actions">
          <Link className="pc-btn is-small" to="/app/settings/expenses">Add rent, staff & other costs →</Link>
          <button type="button" className="pc-btn is-small" onClick={() => askPulse(lang === 'hi' ? 'मेरा मुनाफ़ा क्यों कम हुआ?' : 'Why did my profit change?')}>Ask the money advisor</button>
        </div>
        {cfo.data && <p className="pc-fine">{cfo.data.note}</p>}
      </Card>

      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'मुनाफ़ा कहाँ रिस रहा है' : 'Where profit may be leaking'}</h2>
          {leaks.data && <Chip tone={leaks.data.items.length ? 'warn' : 'ok'}>{leaks.data.items.length ? `${leaks.data.items.length} found` : 'None found'}</Chip>}</div>
        {!leaks.data && <State r={leaks} />}
        {leaks.data && (
          <>
            <p className="pc-muted">{leaks.data.revenue_vs_profit[lang]}</p>
            {leaks.data.items.length === 0 && <Empty title="No profit leaks found in this period">Discounts, campaign costs and margins look in line with sales.</Empty>}
            <ul className="pg-list">{leaks.data.items.map((x) => (
              <li key={x.id}>
                <div><Severity s={x.severity} /> <strong>{pick(x, 'title', lang)}</strong>
                  <p className="pc-muted">{pick(x, 'detail', lang)}</p>
                  <p className="pg-fix">→ {pick(x, 'fix', lang)}</p></div>
                {x.amount_paise ? <span><strong>{rupees(x.amount_paise)}</strong><small>{x.amount_label}</small></span> : null}
              </li>))}</ul>
            <p className="pc-fine">{leaks.data.note}</p>
          </>
        )}
      </Card>

      {warn.data?.items?.length > 0 && (
        <Card>
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'शुरुआती चेतावनी' : 'Early warnings'}</h2></div>
          <ul className="pg-list">{warn.data.items.map((w) => (
            <li key={w.code}><div><Severity s={w.severity} /> <strong>{pick(w, 'title', lang)}</strong><p className="pc-muted">{pick(w, 'detail', lang)}</p></div>
              <Link className="pc-btn is-small" to={w.action_to}>{pick(w, 'action', lang)}</Link></li>))}</ul>
          <p className="pc-fine">{warn.data.note}</p>
        </Card>
      )}
    </>
  )
}
