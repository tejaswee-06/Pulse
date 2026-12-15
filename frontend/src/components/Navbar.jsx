import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { useUI } from '../lib/store'
import { scrollToTarget, stopScroll } from '../lib/scroll'
import { Wordmark } from '../graphics/PulseMark'

const LINKS = [
  { label: 'Home', to: 'top' },
  { label: 'How it works', to: 'how' },
  { label: 'For businesses', to: 'business' },
  { label: 'Your shop', to: 'app' },
]

export default function Navbar() {
  const { theme } = useUI()
  const [open, setOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 40)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])

  useEffect(() => {
    stopScroll(open)
    document.body.style.overflow = open ? 'hidden' : ''
    const esc = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open])

  const go = (to) => (e) => {
    if (to === 'app') return // real navigation to the merchant application (/app), same tab
    e.preventDefault()
    setOpen(false)
    // let the sheet close before travelling
    setTimeout(() => scrollToTarget(to), open ? 260 : 0)
  }

  const t = open ? 'dark' : theme
  return (
    <header className={`nav nav--${t}${scrolled ? ' is-scrolled' : ''}`}>
      <a href="#top" className="nav__logo" onClick={go('top')} aria-label="PULSE home">
        <Wordmark />
      </a>

      <nav className="nav__links" aria-label="Primary">
        {LINKS.map((l) => (
          <a key={l.to} href={l.to === 'app' ? '/app' : `#${l.to}`} onClick={go(l.to)} className="nav__link">
            <span data-text={l.label}>{l.label}</span>
          </a>
        ))}
        <a href="/app" onClick={go('app')} className="nav__cta">
          Open PULSE
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </a>
      </nav>

      <button
        className={`nav__burger${open ? ' is-open' : ''}`}
        aria-expanded={open}
        aria-controls="mobile-menu"
        aria-label={open ? 'Close menu' : 'Open menu'}
        onClick={() => setOpen((o) => !o)}
      >
        <span />
        <span />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            id="mobile-menu"
            className="nav__sheet"
            initial={{ clipPath: 'circle(0% at 92% 4%)' }}
            animate={{ clipPath: 'circle(150% at 92% 4%)' }}
            exit={{ clipPath: 'circle(0% at 92% 4%)' }}
            transition={{ duration: 0.6, ease: [0.7, 0, 0.2, 1] }}
          >
            <nav aria-label="Mobile">
              {[...LINKS, { label: 'Open PULSE', to: 'app' }].map((l, i) => (
                <motion.a
                  key={l.label}
                  href={l.to === 'app' ? '/app' : `#${l.to}`}
                  onClick={go(l.to)}
                  initial={{ y: 40, opacity: 0 }}
                  animate={{ y: 0, opacity: 1 }}
                  transition={{ delay: 0.18 + i * 0.07, duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
                >
                  <small>0{i + 1}</small>
                  {l.label}
                </motion.a>
              ))}
            </nav>
            <p className="nav__sheet-foot">Understand your business. Make smarter moves. Know what really works.</p>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  )
}
