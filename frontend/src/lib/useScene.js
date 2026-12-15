import { useLayoutEffect } from 'react'
import { gsap } from './gsap'

/**
 * Runs a GSAP setup function scoped to a section.
 * - Everything created inside is reverted on unmount (ScrollTriggers, tweens, pins).
 * - Animations only run when the visitor has NOT asked for reduced motion.
 *   With reduced motion the static, fully-readable layout from CSS is shown.
 * - `conditions.mobile` / `conditions.desktop` let scenes choreograph differently per screen.
 */
export function useScene(ref, setup, deps = []) {
  useLayoutEffect(() => {
    if (!ref.current) return
    const mm = gsap.matchMedia(ref.current)
    mm.add(
      {
        motion: '(prefers-reduced-motion: no-preference)',
        mobile: '(max-width: 767px), (max-width: 1100px) and (max-aspect-ratio: 4/5)',
      },
      (ctx) => {
        if (!ctx.conditions.motion) return
        const q = gsap.utils.selector(ref.current)
        return setup({ q, ...ctx.conditions })
      },
      ref.current
    )
    return () => mm.revert()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}
