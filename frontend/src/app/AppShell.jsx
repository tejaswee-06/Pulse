import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { api, loadSession } from './api'
import { setApp, useApp } from './store'
import { ModeBadge } from './ui/kit'
import Dock from './Dock'
import Onboarding from './sections/Onboarding'
import Assistant from './assistant/Assistant'
import { Wordmark } from '../graphics/PulseMark'

function Toast() {
  const { toast } = useApp()
  const [shown, setShown] = useState(null)
  useEffect(() => {
    if (!toast) return undefined
    setShown(toast)
    const t = setTimeout(() => setShown(null), 5200)
    return () => clearTimeout(t)
  }, [toast])
  return (
    <div className="pc-toast-wrap" aria-live="polite">
      <AnimatePresence>
        {shown && (
          <motion.div key={shown.id} className={`pc-toast is-${shown.tone}`} initial={{ y: 30, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 20, opacity: 0 }}>
            {shown.text}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/** Layout for every merchant page: slim brand header (no navigation links), the page, and the bottom dock. */
export default function AppShell() {
  const { me } = useApp()
  const [booting, setBooting] = useState(true)
  const { pathname } = useLocation()

  useEffect(() => {
    document.documentElement.classList.add('is-app')
    const s = loadSession()
    if (!s) setBooting(false)
    else api.me().then((m) => setApp({ me: m, language: m.language || 'en' })).catch(() => {}).finally(() => setBooting(false))
    return () => document.documentElement.classList.remove('is-app')
  }, [])
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])

  return (
    <div className="pa">
      <header className="pa-top">
        <a href="/" className="pa-top__brand" aria-label="PULSE home page"><Wordmark /></a>
        {me && (
          <div className="pa-top__shop">
            <span className="pa-top__name">{me.display_name}</span>
            <ModeBadge mode={me.data_mode} note={me.reference_time_note} />
          </div>
        )}
      </header>
      <main className="pa-main" id="main">
        {booting ? <p className="pc-state">Loading…</p> : me ? <Outlet /> : <Onboarding />}
      </main>
      {me && <Dock />}
      {me && !pathname.startsWith('/app/copilot') && <Assistant />}
      <Toast />
    </div>
  )
}
