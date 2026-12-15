import { useState } from 'react'
import { api } from '../api'
import { compactRupees, num, pct, rupees } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Empty } from '../ui/kit'
import { DataTag } from '../ui/bits'
import { askPulse } from '../assistant/store'
import { Bars, pick, State, useLang } from './bits'

/** Payments page: payment analytics — success / failure, sources, methods, refunds, trend, plain advice. */
export default function PaymentsGrowth() {
  const { me, tick } = useApp()
  const lang = useLang()
  const [days, setDays] = useState(30)
  const r = useResource(() => api.paymentAnalytics({ days }), [me?.merchant_id, tick, days])
  const x = r.data
  return (
    <Card className="pg-payan">
      <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'भुगतान की जानकारी' : 'Payment insights'}</h2>
        <div className="pc-tabs is-small" role="tablist" aria-label="Period">
          {[7, 30, 90].map((d) => <button key={d} role="tab" className="pc-tab" aria-selected={days === d} onClick={() => setDays(d)}>{d} days</button>)}
        </div></div>
      {!x && <State r={r} />}
      {x && (
        <>
          <p className="pc-muted">{x.period} · <DataTag mode={x.data_mode} /></p>
          <div className="pa-tiles">
            <div className="pa-tile"><span className="pa-tile__label">Payments that went through</span><strong className="pa-tile__value">{x.summary.success_rate == null ? '—' : pct(x.summary.success_rate, 1)}</strong><span className="pa-tile__sub">{num(x.summary.successful)} successful · {num(x.summary.failed)} failed</span></div>
            <div className="pa-tile"><span className="pa-tile__label">Money received</span><strong className="pa-tile__value">{compactRupees(x.summary.collected_paise)}</strong><span className="pa-tile__sub">{x.change.collected_percent == null ? 'No earlier period to compare' : `${x.change.collected_percent > 0 ? '+' : ''}${x.change.collected_percent}% vs before`}</span></div>
            <div className="pa-tile"><span className="pa-tile__label">Waiting for confirmation</span><strong className="pa-tile__value">{num(x.summary.pending)}</strong><span className="pa-tile__sub">Not counted as sales yet</span></div>
            <div className="pa-tile"><span className="pa-tile__label">Refunds</span><strong className="pa-tile__value">{rupees(x.summary.refunded_paise)}</strong><span className="pa-tile__sub">{num(x.summary.refund_count)} payment(s)</span></div>
          </div>
          <ul className="pg-advice">{x.recommendations.map((t, i) => <li key={i}>{pick(t, 'text', lang)}</li>)}</ul>
          {x.trend.length > 1 && (
            <>
              <h3 className="pa-subtitle">Daily payments</h3>
              <Bars values={x.trend.map((d) => d.successful)} labels={x.trend.map((d) => d.date.slice(5))} format={(v) => `${v} payments`} />
            </>
          )}
          <details className="pc-details"><summary>View details: where payments come from</summary>
            <div className="pc-grid pc-grid--two">
              <div><strong>By payment source</strong>
                <ul className="pc-list is-compact">{x.by_channel.map((c) => <li key={c.key}><span>{c.key}</span><strong>{pct(c.share_of_collections, 0)} · {c.success_rate == null ? '—' : pct(c.success_rate, 1)} ok</strong></li>)}</ul></div>
              <div><strong>By payment method</strong>
                <ul className="pc-list is-compact">{x.by_mode.map((c) => <li key={c.key}><span>{c.key}</span><strong>{pct(c.share_of_collections, 0)} · {num(c.failed)} failed</strong></li>)}</ul></div>
            </div>
            {x.failure_reasons.length > 0 ? (
              <><strong>Why payments failed</strong><ul className="pc-list is-compact">{x.failure_reasons.map((f) => <li key={f.reason}><span>{f.reason}</span><strong>{f.count}</strong></li>)}</ul></>
            ) : <Empty title="No failed payments in this period" />}
            <p className="pc-fine">{x.note} {num(x.summary.unmatched_successful)} successful payment(s) are not linked to a customer.</p>
          </details>
          <button type="button" className="pc-linkbtn" onClick={() => askPulse(lang === 'hi' ? 'मेरे भुगतान कैसे चल रहे हैं?' : 'How are my payments doing?')}>Ask PULSE about payments →</button>
        </>
      )}
    </Card>
  )
}
