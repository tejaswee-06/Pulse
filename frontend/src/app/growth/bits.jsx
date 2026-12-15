import { Link } from 'react-router-dom'
import { isPlanLocked } from '../api'
import { useApp } from '../store'
import { Chip, ErrorState, Loading } from '../ui/kit'

/** 'hi' when the merchant chose Hindi, otherwise 'en'. Server text carries both. */
export function useLang() {
  const { language } = useApp()
  return language === 'hi' ? 'hi' : 'en'
}

/** Pick the Hindi field (key_hi / hi) when the app is in Hindi. */
export const pick = (obj, key, lang) => (obj ? (lang === 'hi' ? obj[`${key}_hi`] ?? obj[key] : obj[key]) : '')

const PLAN_NAME = { STARTER: 'Starter', GROWTH: 'Growth', PRO: 'Pro' }

/** Loading / error / "part of another plan" states for a growth card. */
export function State({ r, label }) {
  if (r.loading && !r.data) return <Loading label={label} />
  if (isPlanLocked(r.error)) return <Locked detail={r.error.detail} />
  return <ErrorState error={r.error} onRetry={r.reload} />
}

export function Locked({ detail }) {
  return (
    <div className="pg-locked">
      <strong>{detail?.message || 'This is part of a bigger plan.'}</strong>
      <span className="pc-muted">Your current plan does not include it. Nothing is charged in this demo build.</span>
      <Link className="pc-btn is-small" to="/app/settings/plan">See {PLAN_NAME[detail?.required_plan] || ''} plan →</Link>
    </div>
  )
}

export function Reliability({ r }) {
  if (!r) return null
  const tone = r.level === 'HIGH' ? 'ok' : r.level === 'MEDIUM' ? 'info' : 'warn'
  return <Chip tone={tone} title={`Based on ${r.n} records`}>How reliable: {r.level === 'HIGH' ? 'reliable' : r.level === 'MEDIUM' ? 'fairly reliable' : 'early signal'}</Chip>
}

export function ScoreRing({ score, tone = 'info', size = 116, label }) {
  const r = 46
  const c = 2 * Math.PI * r
  const v = score == null ? 0 : Math.max(0, Math.min(100, score))
  return (
    <svg className={`pg-ring is-${tone}`} viewBox="0 0 108 108" width={size} height={size} role="img"
      aria-label={score == null ? 'Score not available yet' : `${label || 'Score'} ${score} out of 100`}>
      <circle cx="54" cy="54" r={r} className="pg-ring__track" />
      <circle cx="54" cy="54" r={r} className="pg-ring__value" strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90 54 54)" />
      <text x="54" y="52" textAnchor="middle" className="pg-ring__num">{score == null ? '—' : score}</text>
      <text x="54" y="70" textAnchor="middle" className="pg-ring__of">out of 100</text>
    </svg>
  )
}

/** Tiny bar chart. values: numbers; highlight: index to emphasise. */
export function Bars({ values = [], labels = [], height = 70, format = (v) => v, highlight }) {
  const max = Math.max(1, ...values)
  const w = 100 / Math.max(1, values.length)
  return (
    <figure className="pg-bars">
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" role="img" aria-label={labels.map((l, i) => `${l}: ${format(values[i])}`).join(', ')}>
        {values.map((v, i) => (
          <rect key={i} x={i * w + w * 0.12} width={w * 0.76} y={height - (v / max) * (height - 4)} height={(v / max) * (height - 4)}
            className={i === highlight ? 'is-hi' : ''} rx="0.8"><title>{`${labels[i] ?? ''}: ${format(v)}`}</title></rect>
        ))}
      </svg>
      {labels.length > 0 && labels.length <= 14 && <figcaption>{labels.map((l, i) => <span key={i}>{l}</span>)}</figcaption>}
    </figure>
  )
}

/** Weekday × hour heatmap (average bills per hour). */
export function Heat({ grid, days, hours }) {
  const max = Math.max(0.01, ...grid.flat())
  return (
    <div className="pg-heat" role="table" aria-label="Average bills by day and hour">
      <div className="pg-heat__row is-head" role="row"><span role="columnheader" />{hours.map((h) => <span key={h} role="columnheader">{h}</span>)}</div>
      {grid.map((row, d) => (
        <div className="pg-heat__row" role="row" key={d}>
          <span role="rowheader">{days[d]}</span>
          {hours.map((h) => (
            <span key={h} role="cell" className="pg-heat__cell" style={{ '--a': (row[h] / max).toFixed(3) }} title={`${days[d]} ${h}:00 — ${row[h]} bills/hour`} />
          ))}
        </div>
      ))}
    </div>
  )
}

export function Severity({ s }) {
  const map = { HIGH: ['bad', 'Important'], MEDIUM: ['warn', 'Worth a look'], LOW: ['muted', 'Good to know'] }
  const [tone, text] = map[s] || map.LOW
  return <Chip tone={tone}>{text}</Chip>
}
