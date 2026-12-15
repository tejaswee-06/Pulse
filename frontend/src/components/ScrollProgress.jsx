import { useLayoutEffect, useRef } from 'react'
import { gsap, ScrollTrigger } from '../lib/gsap'
import { useUI } from '../lib/store'

const SCENES = ['Story', 'Reality', 'PULSE', 'Customers', 'Campaigns', 'Results', 'Explore', 'Begin']

/** Gold progress line on top + an editorial scene counter on the right edge (desktop). */
export default function ScrollProgress() {
  const bar = useRef(null)
  const { scene, theme } = useUI()

  useLayoutEffect(() => {
    const st = ScrollTrigger.create({
      start: 0,
      end: 'max',
      onUpdate: (s) => gsap.set(bar.current, { scaleX: s.progress }),
    })
    return () => st.kill()
  }, [])

  return (
    <>
      <div className="progress" aria-hidden="true">
        <div ref={bar} className="progress__bar" />
      </div>
      <div className={`ticker ticker--${theme}`} aria-hidden="true">
        <span className="ticker__num">
          <span key={scene} className="ticker__digit">
            {String(scene).padStart(2, '0')}
          </span>
        </span>
        <span className="ticker__line">
          <span style={{ transform: `scaleY(${scene / SCENES.length})` }} />
        </span>
        <span className="ticker__label" key={`l${scene}`}>
          {SCENES[scene - 1]}
        </span>
      </div>
    </>
  )
}
