import { useState } from 'react'
import { api } from '../api'
import { humanCode, num, rupees } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, IntervalBar, Loading, SectionHead } from '../ui/kit'

const REC = {
  KEEP_PROMOTING: ['Keep promoting', 'ok'], TEST_DIFFERENT_OFFER: ['Test a different offer', 'warn'],
  STOP_CAMPAIGN: ['Stop the campaign', 'bad'], NO_CAMPAIGN_NEEDED: ['No campaign needed', 'muted'],
  INSUFFICIENT_DATA: ['Not enough data', 'muted'],
}

export default function Products() {
  const { me, tick, campaignId } = useApp()
  const [view, setView] = useState('normal')
  const p = useResource(() => api.products(), [me?.merchant_id, tick])
  const res = useResource(() => api.results(campaignId), [campaignId, tick, view], { enabled: view === 'campaign' && !!campaignId })
  const items = p.data?.items || []
  return (
    <>
      <SectionHead kicker="See what is selling" title="Normal demand, and what changes in a campaign." mood="think">
        Every figure comes from invoice line items. A payment amount never tells us which products were sold.
      </SectionHead>
      <div className="pc-tabs" role="tablist">
        <button role="tab" className="pc-tab" aria-selected={view === 'normal'} onClick={() => setView('normal')}>Selling normally</button>
        <button role="tab" className="pc-tab" aria-selected={view === 'campaign'} onClick={() => setView('campaign')}>Measured in a campaign</button>
      </div>
      {view === 'normal' && (
        <Card>
          {p.loading && !p.data && <Loading />}
          <ErrorState error={p.error} onRetry={p.reload} />
          {p.data && items.length === 0 && <Empty title="No products yet">Send invoices with SKUs from your billing system.</Empty>}
          {items.length > 0 && (
            <div className="pc-table-wrap" data-lenis-prevent>
              <table className="pc-table">
                <thead><tr><th>Product</th><th>Normal units / day</th><th>Trend</th><th>Price</th><th>Margin</th><th>Stock</th><th>Next 10 days (estimate)</th><th>Flags</th></tr></thead>
                <tbody>
                  {items.map((x) => (
                    <tr key={x.sku}>
                      <td><strong>{x.name}</strong><br /><span className="pc-mono pc-muted">{x.sku}</span></td>
                      <td>{num(x.normal_units_per_day, 1)}</td>
                      <td>{humanCode(x.trend)}</td>
                      <td>{rupees(x.unit_price_paise)}</td>
                      <td>{x.unit_margin_percent === null ? <Chip tone="warn">Cost missing</Chip> : `${x.unit_margin_percent}%`}</td>
                      <td>{x.stock_units === null ? '—' : `${num(x.stock_units)} (${x.stock_cover_days ?? '—'} days)`}</td>
                      <td>
                        {x.forecast.status === 'OK' ? (
                          <span title={`Method: ${x.forecast.method}. Backtest MAE ${x.forecast.backtest.chosen.mae} vs naive ${x.forecast.backtest.naive_baseline.mae}`}>
                            ~{num(x.forecast.forecast_total_units)} units{' '}
                            <span className="pc-muted">({humanCode(x.forecast.method)}{x.forecast.backtest.beats_naive ? '' : ', no better than naive'})</span>
                          </span>
                        ) : <Chip>Not enough history</Chip>}
                      </td>
                      <td>
                        {x.restock_needed && <Chip tone="bad">Restock</Chip>} {x.needs_promotion && <Chip tone="warn">Needs support</Chip>}
                        {!x.restock_needed && !x.needs_promotion && <Chip tone="ok">Selling normally</Chip>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="pc-fine">Estimates are statistical baselines chosen by backtest; they are not guarantees and not campaign effects.</p>
        </Card>
      )}
      {view === 'campaign' && (
        <Card>
          {!campaignId && <Empty title="Pick a campaign first">Choose one in the campaign bar above.</Empty>}
          {res.loading && <Loading />}
          <ErrorState error={res.error} />
          {res.data && (
            <div className="pc-grid pc-grid--two">
              {res.data.products.map((x) => (
                <div key={x.sku} className="pc-product-impact">
                  <h3 className="pc-card__title">{x.product_name}</h3>
                  <p className="pc-muted">
                    Normally {num(x.normal_units_per_day, 1)} / day · during campaign {num(x.campaign_period_units_per_day, 1)} / day
                    {x.descriptive_change_percent !== null && ` (${x.descriptive_change_percent > 0 ? '+' : ''}${x.descriptive_change_percent}%, descriptive only)`}
                  </p>
                  <p className="pc-label">Extra units vs holdout</p>
                  {x.incremental_units ? <IntervalBar label="Extra units" estimate={x.incremental_units.estimate} low={x.incremental_units.ci95_low} high={x.incremental_units.ci95_high} format={(v) => num(v)} /> : <p className="pc-muted">No holdout comparison possible.</p>}
                  <p className="pc-label">Extra contribution vs holdout</p>
                  {x.incremental_contribution_paise ? <IntervalBar label="Extra contribution" estimate={x.incremental_contribution_paise.estimate} low={x.incremental_contribution_paise.ci95_low} high={x.incremental_contribution_paise.ci95_high} format={rupees} /> : <p className="pc-muted">Contribution unavailable — cost data missing.</p>}
                  <Chip tone={(REC[x.recommendation] || REC.INSUFFICIENT_DATA)[1]}>{(REC[x.recommendation] || REC.INSUFFICIENT_DATA)[0]}</Chip>{' '}
                  {x.flags.map((f) => <Chip key={f} tone={f === 'RESTOCK' ? 'bad' : 'muted'}>{humanCode(f)}</Chip>)}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}
    </>
  )
}
