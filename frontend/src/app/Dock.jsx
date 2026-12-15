import { useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'

const ICON = {
  home: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',
  users: 'M8 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm8 1a3 3 0 1 0 0-6M2 21c0-4 3-6 6-6s6 2 6 6m2-6c3 0 6 2 6 6',
  megaphone: 'M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1zm12-4a5 5 0 0 1 0 10M18 4a9 9 0 0 1 0 16',
  activity: 'M3 12h4l3-8 4 16 3-8h4',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  card: 'M3 6h18v12H3zM3 10h18M7 15h4',
  bulb: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
}

export const DOCK = [
  { to: '/app', label: 'Home', icon: 'home', end: true, primary: true },
  { to: '/app/customers', label: 'Customers', icon: 'users', primary: true },
  { to: '/app/campaigns', label: 'Campaigns', icon: 'megaphone', primary: true },
  { to: '/app/monitor', label: 'Monitor', icon: 'activity' },
  { to: '/app/results', label: 'Results', icon: 'chart', primary: true },
  { to: '/app/payments', label: 'Payments', icon: 'card' },
  { to: '/app/insights', label: 'Insights', icon: 'bulb' },
  { to: '/app/settings', label: 'Settings', icon: 'gear' },
]

const Icon = ({ name }) => (
  <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={ICON[name]} />
  </svg>
)

/** Bottom dock: all eight destinations on wide screens; four + "More" tray on phones. */
export default function Dock() {
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => setOpen(false), [pathname])
  useEffect(() => {
    const esc = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [])
  const secondaryActive = DOCK.some((d) => !d.primary && pathname.startsWith(d.to))
  const item = (d, extra = '') => (
    <NavLink key={d.to} to={d.to} end={d.end} className={({ isActive }) => `pa-dock__item${isActive ? ' is-active' : ''}${extra}`}>
      <Icon name={d.icon} />
      <span>{d.label}</span>
    </NavLink>
  )
  return (
    <nav className="pa-dock" aria-label="PULSE pages">
      {open && (
        <div className="pa-dock__tray" id="dock-more">
          {DOCK.filter((d) => !d.primary).map((d) => item(d))}
        </div>
      )}
      <div className="pa-dock__bar">
        {DOCK.map((d) => item(d, d.primary ? '' : ' is-secondary'))}
        <button type="button" className={`pa-dock__item pa-dock__more${open || secondaryActive ? ' is-active' : ''}`}
          aria-expanded={open} aria-controls="dock-more" onClick={() => setOpen((o) => !o)}>
          <Icon name="more" />
          <span>More</span>
        </button>
      </div>
    </nav>
  )
}
