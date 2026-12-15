import { Link } from 'react-router-dom'
import { useApp } from '../store'
import { Chip } from './kit'

const ARROW = <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>

/** Row that navigates to another page (blueprint "list with chevron" pattern). */
export function ActionRow({ to, icon, title, sub, right }) {
  return (
    <Link to={to} className="pa-row">
      {icon && <span className="pa-row__icon" aria-hidden="true">{icon}</span>}
      <span className="pa-row__text"><strong>{title}</strong>{sub && <small>{sub}</small>}</span>
      {right}
      <span className="pa-row__chev">{ARROW}</span>
    </Link>
  )
}

export function BackLink({ to, children }) {
  return <Link to={to} className="pa-back">← {children}</Link>
}

/** Small label shown on every figure that comes from synthetic demo data. */
export function DataTag({ mode }) {
  const { me } = useApp()
  const m = mode || me?.data_mode
  return m === 'DEMO' ? <Chip tone="warn">Demo data</Chip> : <Chip tone="ok">Your records</Chip>
}

export function Greeting({ children, kicker, lede, small }) {
  const { me } = useApp()
  return (
    <header className="pa-hello">
      {kicker && <p className="pc-head__kicker">{kicker}</p>}
      <h1 className="pa-hello__title">{typeof children === 'function' ? children(me?.display_name || 'there') : children}</h1>
      {lede && <p className="pa-hello__lede">{lede}</p>}
      {small && <p className="pa-hello__small">{small}</p>}
    </header>
  )
}

export function Tile({ icon, label, value, sub, tone }) {
  return (
    <div className={`pa-tile ${tone ? 'is-' + tone : ''}`}>
      {icon && <span className="pa-tile__icon" aria-hidden="true">{icon}</span>}
      <span className="pa-tile__label">{label}</span>
      <strong className="pa-tile__value">{value}</strong>
      {sub && <span className="pa-tile__sub">{sub}</span>}
    </div>
  )
}

export const ico = (d) => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
)
export const I = {
  rupee: ico('M6 4h12M6 9h12M14 20L7 13h3a4 4 0 0 0 0-8'),
  users: ico('M8 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm8 1a3 3 0 1 0 0-6M2 21c0-4 3-6 6-6s6 2 6 6m2-6c3 0 6 2 6 6'),
  repeat: ico('M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3'),
  bag: ico('M6 7h12l1 14H5zM9 7a3 3 0 0 1 6 0'),
  bulb: ico('M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z'),
  megaphone: ico('M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1zm12-4a5 5 0 0 1 0 10'),
  chart: ico('M4 20V10M10 20V4M16 20v-7M22 20H2'),
  clock: ico('M12 7v5l3 2M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z'),
  star: ico('M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z'),
  user: ico('M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 4-6 8-6s8 2 8 6'),
  card: ico('M3 6h18v12H3zM3 10h18M7 15h4'),
  check: ico('M5 13l4 4L19 7'),
  shield: ico('M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z'),
  scale: ico('M12 3v18M5 7h14M5 7l-3 7a4 4 0 0 0 6 0zM19 7l-3 7a4 4 0 0 0 6 0z'),
  calendar: ico('M4 6h16v15H4zM4 10h16M8 3v4M16 3v4'),
  bell: ico('M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4'),
  globe: ico('M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18'),
  lock: ico('M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4'),
  help: ico('M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7M12 17h.01'),
  info: ico('M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7h.01'),
  store: ico('M4 10l1-5h14l1 5M4 10v10h16V10M4 10h16M9 20v-5h6v5'),
  data: ico('M4 6c0-2 16-2 16 0v12c0 2-16 2-16 0zM4 6c0 2 16 2 16 0M4 12c0 2 16 2 16 0'),
  history: ico('M12 8v4l3 2M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5'),
}
