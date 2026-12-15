import { motion, useReducedMotion } from 'framer-motion'
import { statusOf, VERDICT, humanCode } from '../format'

export function Card({ children, className = '', as: Tag = 'div', ...rest }) {
  return (
    <Tag className={`pc-card ${className}`} {...rest}>
      {children}
    </Tag>
  )
}

export function Stat({ label, value, hint, tone, source }) {
  return (
    <div className={`pc-stat ${tone ? 'is-' + tone : ''}`}>
      <span className="pc-stat__label">{label}</span>
      <strong className="pc-stat__value">{value}</strong>
      {hint && <span className="pc-stat__hint">{hint}</span>}
      {source && <span className="pc-stat__source" title={source}>Source: {source}</span>}
    </div>
  )
}

export function Chip({ tone = 'muted', children, title }) {
  return (
    <span className={`pc-chip is-${tone}`} title={title}>
      {children}
    </span>
  )
}

export function PaymentChip({ status }) {
  const s = statusOf(status)
  return <Chip tone={s.tone}>{s.label}</Chip>
}

export function ModeBadge({ mode, note }) {
  if (!mode) return null
  return (
    <span className={`pc-mode is-${mode.toLowerCase()}`} title={note}>
      {mode === 'DEMO' ? 'DEMO · synthetic data' : 'REAL merchant data'}
    </span>
  )
}

export function VerdictBadge({ verdict, big = false }) {
  const v = VERDICT[verdict] || VERDICT.INCONCLUSIVE
  return <span className={`pc-verdict is-${v.tone} ${big ? 'is-big' : ''}`}>{v.label}</span>
}

export function Loading({ label = 'Loading' }) {
  return (
    <div className="pc-state" role="status" aria-live="polite">
      <span className="pc-spinner" aria-hidden="true" />
      {label}…
    </div>
  )
}

export function ErrorState({ error, onRetry }) {
  if (!error) return null
  return (
    <div className="pc-state is-error" role="alert">
      <span>{error.message || 'Something went wrong.'}</span>
      {onRetry && (
        <button type="button" className="pc-btn is-small" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }) {
  return (
    <div className="pc-empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}

export function Codes({ codes = [], tone = 'muted' }) {
  if (!codes?.length) return null
  return (
    <span className="pc-codes">
      {codes.map((c) => (
        <Chip key={c} tone={tone} title={c}>
          {humanCode(c)}
        </Chip>
      ))}
    </span>
  )
}

export function SectionHead({ kicker, title, children, mood, id }) {
  return (
    <header className="pc-head">
      <div>
        {kicker && <p className="pc-head__kicker">{kicker}</p>}
        <h2 className="pc-head__title" id={id}>
          {title}
        </h2>
        {children && <p className="pc-head__lede">{children}</p>}
      </div>
      {mood && <Asha mood={mood} className="pc-head__asha" />}
    </header>
  )
}

/** Bar with a 95% interval whisker. Values in any unit; zero line drawn when the range crosses it. */
export function IntervalBar({ estimate, low, high, format = (v) => v, label }) {
  const reduce = useReducedMotion()
  if (estimate === null || estimate === undefined) return <span className="pc-muted">Not available</span>
  const lo = Math.min(low, 0, estimate)
  const hi = Math.max(high, 0, estimate)
  const span = hi - lo || 1
  const x = (v) => ((v - lo) / span) * 100
  const tone = low > 0 ? 'ok' : high < 0 ? 'bad' : 'muted'
  return (
    <figure className={`pc-interval is-${tone}`} aria-label={`${label || 'Estimate'} ${format(estimate)}, likely between ${format(low)} and ${format(high)}`}>
      <div className="pc-interval__track">
        <span className="pc-interval__zero" style={{ left: `${x(0)}%` }} />
        <motion.span
          className="pc-interval__range"
          style={{ left: `${x(low)}%`, width: `${x(high) - x(low)}%` }}
          initial={reduce ? false : { scaleX: 0 }}
          whileInView={{ scaleX: 1 }}
          viewport={{ once: true }}
          transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
        />
        <span className="pc-interval__dot" style={{ left: `${x(estimate)}%` }} />
      </div>
      <figcaption>
        <strong>{format(estimate)}</strong> <span className="pc-muted">likely {format(low)} to {format(high)}</span>
      </figcaption>
    </figure>
  )
}

/** Two comparable bars (treatment vs holdout) for a 0..1 rate. */
export function ArmBars({ treatment, holdout, tLabel = 'Got the offer', hLabel = 'Did not get it (holdout)' }) {
  const reduce = useReducedMotion()
  const rows = [
    { k: 't', label: tLabel, v: treatment },
    { k: 'h', label: hLabel, v: holdout },
  ]
  const max = Math.max(treatment || 0, holdout || 0, 0.01)
  return (
    <div className="pc-arms">
      {rows.map((r) => (
        <div key={r.k} className={`pc-arms__row is-${r.k}`}>
          <span className="pc-arms__label">{r.label}</span>
          <span className="pc-arms__bar">
            <motion.span
              style={{ width: `${((r.v || 0) / max) * 100}%` }}
              initial={reduce ? false : { width: 0 }}
              whileInView={{ width: `${((r.v || 0) / max) * 100}%` }}
              viewport={{ once: true }}
              transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
            />
          </span>
          <strong>{r.v === null || r.v === undefined ? '—' : `${(r.v * 100).toFixed(1)}%`}</strong>
        </div>
      ))}
    </div>
  )
}

/** Asha, PULSE's original shopkeeper character. Same drawing everywhere; only the mood changes. */
export function Asha({ mood = 'wave', className = '', size = 112 }) {
  const mouth = {
    wave: 'M47 63 q7 6 14 0',
    happy: 'M45 61 q9 10 18 0',
    think: 'M48 64 h11',
    worry: 'M47 66 q7 -5 14 0',
  }[mood]
  return (
    <svg viewBox="0 0 108 132" width={size} height={size * 1.22} className={`asha is-${mood} ${className}`} role="img"
      aria-label={`Asha the shopkeeper, ${mood === 'worry' ? 'looking worried' : mood === 'think' ? 'thinking' : mood === 'happy' ? 'smiling' : 'waving'}`}>
      <ellipse cx="54" cy="127" rx="34" ry="4" fill="currentColor" opacity=".12" />
      <path d="M22 128 q2-38 32-40 q30 2 32 40z" fill="var(--olive)" />
      <path d="M37 92 l17 22 l17-22" fill="none" stroke="var(--gold)" strokeWidth="5" strokeLinecap="round" />
      <rect x="40" y="98" width="28" height="30" rx="5" fill="var(--cream)" opacity=".9" />
      <path d="M45 106 h18 M45 112 h12" stroke="var(--olive)" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="54" cy="52" r="24" fill="#c98f63" />
      <path d="M30 50 q2-28 26-27 q22 1 23 26 q-8-12-25-12 q-15 0-24 13z" fill="var(--espresso)" />
      <circle cx="74" cy="30" r="8" fill="var(--espresso)" />
      <circle cx="45" cy="52" r="2.6" fill="var(--espresso)" />
      <circle cx="63" cy="52" r="2.6" fill="var(--espresso)" />
      <circle cx="54" cy="44" r="2.2" fill="var(--terracotta)" />
      <path d={mouth} fill="none" stroke="var(--espresso)" strokeWidth="2.4" strokeLinecap="round" />
      {mood === 'wave' && (
        <g className="asha__hand">
          <path d="M84 100 q10-16 8-30" stroke="#c98f63" strokeWidth="8" strokeLinecap="round" fill="none" />
          <circle cx="92" cy="66" r="6" fill="#c98f63" />
        </g>
      )}
      {mood === 'think' && <circle cx="86" cy="22" r="9" fill="none" stroke="var(--gold)" strokeWidth="2.5" strokeDasharray="3 4" />}
      {mood === 'happy' && <path d="M84 20 l3 7 7 1 -5 5 1 7 -6-3 -6 3 1-7 -5-5 7-1z" fill="var(--gold)" />}
      {mood === 'worry' && <path d="M83 30 q4-10 0-16" stroke="var(--terracotta)" strokeWidth="3" fill="none" strokeLinecap="round" />}
    </svg>
  )
}
