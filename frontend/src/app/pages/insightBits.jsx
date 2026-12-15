import { pct, rupees } from '../format'

const fmt = (v, unit) => (unit === 'rate' ? pct(v, 2) : unit === 'paise' ? rupees(v) : v)

/** Previous vs current period and the change (blueprint "Here's what changed"). */
export function ChangeBox({ item }) {
  if (!item?.previous) return null
  const c = item.change
  const width = Math.min(100, Math.abs(c?.value || 0) * (c?.unit === 'pp' ? 4 : 1.5))
  return (
    <div className="pa-change">
      <div className="pa-change__boxes">
        <div><span>{item.previous.label}</span><strong>{fmt(item.previous.value, item.previous.unit)}</strong></div>
        <div><span>{item.current.label}</span><strong>{fmt(item.current.value, item.current.unit)}</strong></div>
      </div>
      {c && c.value != null && (
        <div className={`pa-change__diff ${c.value < 0 ? 'is-down' : 'is-up'}`}>
          <span>Here's what changed</span>
          <strong>{c.value > 0 ? '+' : c.value < 0 ? '−' : ''}{Math.abs(c.value)}{c.unit === 'pp' ? ' percentage points' : '%'}</strong>
          <span className="pa-change__bar"><i style={{ width: `${width}%` }} /></span>
        </div>
      )}
    </div>
  )
}
