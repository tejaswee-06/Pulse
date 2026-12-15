import { api } from '../api'
import { num } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty } from '../ui/kit'
import { DataTag } from '../ui/bits'
import { Bars, Heat, pick, State, useLang } from './bits'

/** Products page: demand & stock forecast (C7) and the busy-hour / staffing planner (C8). */
export default function ProductsGrowth() {
  const { me, tick } = useApp()
  const lang = useLang()
  const d = useResource(() => api.demand({ horizon: 7 }), [me?.merchant_id, tick])
  const ph = useResource(() => api.peakHours(), [me?.merchant_id, tick])
  const x = d.data
  const p = ph.data
  return (
    <>
      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'अगले 7 दिनों की माँग और स्टॉक' : 'Demand & stock for the next 7 days'}</h2><DataTag /></div>
        {!x && <State r={d} label="Forecasting demand" />}
        {x && x.items.length === 0 && <Empty title="No products yet">Demand appears once invoices with products arrive.</Empty>}
        {x && x.items.length > 0 && (
          <>
            <div className="pc-table-wrap" data-lenis-prevent>
              <table className="pc-table">
                <thead><tr><th>Product</th><th>Expected sales</th><th>In stock</th><th>What to do</th></tr></thead>
                <tbody>{x.items.map((i) => (
                  <tr key={i.sku}>
                    <td><strong>{i.name}</strong><br /><span className="pc-fine">{i.peak_day ? `Busiest on ${pick(i.peak_day, 'weekday', lang)}` : ''}</span></td>
                    <td>{i.forecast_units == null ? 'Not enough history' : `~${num(i.forecast_units, 1)} units`}<br /><span className="pc-fine">{i.forecast_reliability}</span></td>
                    <td>{i.stock_units == null ? '—' : `${num(i.stock_units)} (${i.stock_cover_days ?? '—'} days)`}</td>
                    <td>{i.restock_needed && <Chip tone="bad">Reorder now</Chip>} {i.promote && <Chip tone="info">Worth promoting</Chip>}
                      {i.reorder && <><br /><span className="pc-fine">{i.reorder.plain}</span></>}</td>
                  </tr>))}</tbody>
              </table>
            </div>
            {x.ml_forecast?.available && <p className="pc-fine">Machine-learning SKU forecast (synthetic demo dataset, not production): {x.ml_forecast.top_demand_skus?.slice(0, 3).map((s) => `${s.product_name} ~${s.forecast_units_next_7d}`).join(', ')}.</p>}
            <p className="pc-fine">{x.note} {x.reorder_assumption || ''} {x.expansion}</p>
          </>
        )}
      </Card>

      <Card>
        <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'व्यस्त और शांत समय' : 'Busy and quiet hours'}</h2></div>
        {!p && <State r={ph} label="Looking at your bills by hour" />}
        {p?.status === 'INSUFFICIENT_DATA' && <Empty title="Not enough bills yet">{p.note}</Empty>}
        {p?.status === 'OK' && (
          <>
            <ul className="pg-advice">{p.recommendations.map((r, i) => <li key={i}>{pick(r, 'text', lang)}</li>)}</ul>
            <h3 className="pa-subtitle">Bills per day of week (weekly average)</h3>
            <Bars values={p.by_day} labels={lang === 'hi' ? p.weekdays_hi : p.weekdays} highlight={p.by_day.indexOf(Math.max(...p.by_day))} format={(v) => `${v} bills`} />
            <details className="pc-details"><summary>View details: hour by hour</summary>
              <Heat grid={p.grid_avg_per_week} days={lang === 'hi' ? p.weekdays_hi : p.weekdays} hours={p.open_hours} />
              <p className="pc-fine">{p.note} Shop time: {p.timezone}. Based on {num(p.purchases)} bills in {p.weeks} weeks.</p>
            </details>
          </>
        )}
      </Card>
    </>
  )
}
