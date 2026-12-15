import { gsap } from '../lib/gsap'

/**
 * "Pulse ripple" scene transition.
 * The incoming section's colour grows as a circle from its top edge, led by two thin gold
 * ripple rings — like a heartbeat spreading across the page. Scrubbed to scroll.
 */
export function rippleWipe(section) {
  const bg = section.querySelector(':scope > .scene-bg, :scope .scene-bg')
  const rings = section.querySelectorAll('.wipe-ring')
  if (!bg) return
  const radius = () => Math.hypot(window.innerWidth / 2, Math.max(section.offsetHeight, window.innerHeight)) * 1.04
  const st = { trigger: section, start: 'top bottom', end: 'top 8%', scrub: 0.6, invalidateOnRefresh: true }

  gsap.fromTo(
    bg,
    { clipPath: 'circle(0px at 50% 0%)' },
    { clipPath: () => `circle(${radius()}px at 50% 0%)`, ease: 'power1.in', scrollTrigger: st }
  )
  rings.forEach((ring, i) => {
    gsap.fromTo(
      ring,
      { attr: { r: 0 }, opacity: 1 },
      {
        attr: { r: () => radius() * (1.08 + i * 0.1) },
        opacity: 0,
        ease: 'power1.in',
        scrollTrigger: { ...st, end: `top ${-4 - i * 6}%` },
      }
    )
  })
}

/** Masked word reveal (words built by <Kinetic/>). */
export function revealWords(target, vars = {}) {
  return gsap.fromTo(
    target,
    { yPercent: 115, rotate: 4 },
    { yPercent: 0, rotate: 0, duration: 1.1, ease: 'expo.out', stagger: 0.055, ...vars }
  )
}

export function hideWords(target, vars = {}) {
  return gsap.to(target, { yPercent: -115, rotate: -3, duration: 0.7, ease: 'power3.in', stagger: 0.03, ...vars })
}
