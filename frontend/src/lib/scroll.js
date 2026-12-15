import Lenis from 'lenis'
import { gsap, ScrollTrigger, reducedMotion } from './gsap'

let lenis = null

export function initSmoothScroll() {
  if (reducedMotion()) return () => {}
  lenis = new Lenis({ duration: 1.15, smoothWheel: true, wheelMultiplier: 0.95 })
  lenis.on('scroll', ScrollTrigger.update)
  const raf = (t) => lenis && lenis.raf(t * 1000)
  gsap.ticker.add(raf)
  gsap.ticker.lagSmoothing(0)
  return () => {
    gsap.ticker.remove(raf)
    lenis?.destroy()
    lenis = null
  }
}

// Where inside a pinned scene each nav target should land (0 = start of pin, 1 = end).
const PIN_PROGRESS = { how: 0.62, start: 0.97, customers: 0.92, results: 0.97 }

export function scrollToTarget(id) {
  let y = 0
  const st = ScrollTrigger.getById(id)
  if (st) {
    y = st.start + (st.end - st.start) * (PIN_PROGRESS[id] ?? 0)
  } else if (id !== 'top') {
    let el = document.getElementById(id)
    if (el?.parentElement?.classList.contains('pin-spacer')) el = el.parentElement
    if (el) y = el.getBoundingClientRect().top + window.scrollY
  }
  if (lenis) lenis.scrollTo(y, { duration: 1.8, easing: (t) => 1 - Math.pow(1 - t, 4) })
  else window.scrollTo({ top: y, behavior: reducedMotion() ? 'auto' : 'smooth' })
}

export const stopScroll = (stop) => (stop ? lenis?.stop() : lenis?.start())
