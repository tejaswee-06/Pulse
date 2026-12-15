import { useEffect, useRef } from 'react'
import { gsap, reducedMotion } from '../lib/gsap'

/** Soft follower ring for mouse users; grows over anything interactive. */
export default function Cursor() {
  const ring = useRef(null)
  const dot = useRef(null)

  useEffect(() => {
    if (!window.matchMedia('(pointer: fine)').matches || reducedMotion()) return
    document.documentElement.classList.add('has-cursor')
    const rx = gsap.quickTo(ring.current, 'x', { duration: 0.45, ease: 'power3' })
    const ry = gsap.quickTo(ring.current, 'y', { duration: 0.45, ease: 'power3' })
    const dx = gsap.quickTo(dot.current, 'x', { duration: 0.08 })
    const dy = gsap.quickTo(dot.current, 'y', { duration: 0.08 })
    let shown = false
    const move = (e) => {
      if (!shown) {
        shown = true
        gsap.set([ring.current, dot.current], { x: e.clientX, y: e.clientY })
        gsap.to([ring.current, dot.current], { opacity: 1, duration: 0.3 })
      }
      rx(e.clientX)
      ry(e.clientY)
      dx(e.clientX)
      dy(e.clientY)
      const hot = e.target.closest?.('a, button, [data-cursor]')
      ring.current.classList.toggle('is-hot', !!hot)
    }
    const out = () => gsap.to([ring.current, dot.current], { opacity: 0, duration: 0.3 })
    const over = () => gsap.to([ring.current, dot.current], { opacity: 1, duration: 0.3 })
    window.addEventListener('pointermove', move)
    document.addEventListener('pointerleave', out)
    document.addEventListener('pointerenter', over)
    return () => {
      window.removeEventListener('pointermove', move)
      document.removeEventListener('pointerleave', out)
      document.removeEventListener('pointerenter', over)
      document.documentElement.classList.remove('has-cursor')
    }
  }, [])

  return (
    <>
      <div ref={ring} className="cursor" aria-hidden="true" />
      <div ref={dot} className="cursor-dot" aria-hidden="true" />
    </>
  )
}
