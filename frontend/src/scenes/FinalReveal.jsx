import { useMemo, useRef } from 'react'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { useOrientation, seeded } from '../lib/useOrientation'
import { setUI } from '../lib/store'
import { scrollToTarget } from '../lib/scroll'
import { rippleWipe } from '../animations/transitions'
import Kinetic from '../components/Kinetic'
import Button from '../components/Button'
import SceneBg from '../components/SceneBg'
import { SHAPES } from '../graphics/Objects'
import { BEAT_PATH, PulseLogo } from '../graphics/PulseMark'
import { CTA_LINKS } from '../config'

/*
 * SCENE 08 — Everything from the story comes home.
 * Receipts, coins, bags, customer shapes and comparison markers fly in from the edges,
 * settle onto the rings of the PULSE mark and the heartbeat line draws through the middle.
 */
const LAY = {
  landscape: { w: 1600, h: 900, c: [800, 300], s: 1 },
  portrait: { w: 900, h: 1600, c: [450, 470], s: 1 },
}
const RINGS = [70, 124, 176]
const PIECES = ['receipt', 'coin', 'bag', 'person', 'tag', 'coin', 'receipt', 'cup', 'person', 'box', 'loaf', 'garment', 'jar', 'coin']
const MARKS = ['c', 'd', 's', 'c', 's', 'd', 'c', 'c', 's', 'd', 'c', 's', 'd', 'c', 's', 'c']

export default function FinalReveal() {
  const root = useRef(null)
  const orientation = useOrientation()
  const L = LAY[orientation]
  const [cx, cy] = L.c

  const items = useMemo(() => {
    const r = seeded(orientation === 'portrait' ? 5 : 11)
    const all = [...PIECES.map((p) => ({ kind: 'shape', p })), ...MARKS.map((m) => ({ kind: 'mark', p: m }))]
    return all.map((it, i) => {
      const a = (i / all.length) * 360 + r() * 10
      const ring = RINGS[(i % 3)] + (it.kind === 'mark' ? 0 : 0)
      const ra = (a * Math.PI) / 180
      const edge = Math.max(L.w, L.h) * (0.62 + r() * 0.2)
      return {
        ...it,
        to: [cx + Math.cos(ra) * ring, cy + Math.sin(ra) * ring],
        from: [cx + Math.cos(ra + 0.5) * edge, cy + Math.sin(ra + 0.5) * edge * 0.8],
        rot: r() * 300 - 150,
      }
    })
  }, [orientation, cx, cy, L.w, L.h])

  useScene(
    root,
    ({ q, mobile }) => {
      rippleWipe(root.current)
      const loops = []
      const tl = gsap.timeline({
        defaults: { ease: 'none' },
        scrollTrigger: {
          id: 'start',
          trigger: root.current,
          start: 'top top',
          end: mobile ? '+=220%' : '+=200%',
          scrub: 0.9,
          pin: true,
          anticipatePin: 1,
          onUpdate: () => setUI({ scene: 8, theme: 'dark' }),
          onToggle: (s) => loops.forEach((l) => (s.isActive ? l.play() : l.pause())),
        },
      })

      q('.fr-item').forEach((el, i) => {
        const it = items[i]
        tl.fromTo(
          el,
          { x: it.from[0] - it.to[0], y: it.from[1] - it.to[1], rotation: it.rot, scale: it.kind === 'shape' ? 1.6 : 1, opacity: 1 },
          { x: 0, y: 0, rotation: 0, scale: it.kind === 'shape' ? 0.42 : 1, duration: 1.6, ease: 'power3.inOut' },
          (i % 10) * 0.07
        )
      })
      tl.fromTo(q('.fr-ring'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1.2, stagger: 0.15, ease: 'power2.inOut' }, 1.0)
        .fromTo(q('.fr-spoke'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 0.6, stagger: 0.05 }, 1.4)
        .fromTo(q('.fr-core'), { scale: 0, transformOrigin: '50% 50%' }, { scale: 1, duration: 0.6, ease: 'back.out(2)' }, 1.6)
        .fromTo(q('.fr-beat'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1, ease: 'power2.inOut' }, 1.8)
        .fromTo(q('.fr-word .ch'), { yPercent: 110, opacity: 0 }, { yPercent: 0, opacity: 1, duration: 0.5, stagger: 0.07, ease: 'back.out(2)' }, 2.2)
        .fromTo(q('.fr-head .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, duration: 0.7, stagger: 0.05, ease: 'expo.out' }, 2.4)
        .fromTo(q('.fr-fade'), { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.5, stagger: 0.12 }, 2.9)
        .to({}, { duration: 0.6 }, 3.6)

      const ripple = gsap.timeline({ repeat: -1, paused: true })
      ripple.fromTo(q('.fr-ripple'), { attr: { r: 64 }, opacity: 0.6 }, { attr: { r: 420 }, opacity: 0, duration: 3.6, stagger: 1.2, ease: 'power1.out' })
      loops.push(ripple)
      loops.push(gsap.to(q('.fr-spin'), { rotation: 360, svgOrigin: `${cx} ${cy}`, duration: 80, repeat: -1, ease: 'none', paused: true }))
    },
    [orientation]
  )

  return (
    <section ref={root} id="start" className="scene final" data-theme="dark" data-scene="8">
      <SceneBg>
        <div className="final__glow" />
      </SceneBg>
      <svg className="final__svg" viewBox={`0 0 ${L.w} ${L.h}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <circle key={i} className="fr-ripple" cx={cx} cy={cy} r="64" fill="none" stroke="var(--gold)" strokeWidth="1.2" opacity="0" />
        ))}
        <g className="fr-spin">
          {RINGS.map((r, i) => (
            <circle key={r} className="fr-ring" cx={cx} cy={cy} r={r} fill="none" stroke={i === 2 ? 'var(--gold)' : 'var(--sage)'} strokeWidth={i === 2 ? 2 : 1.4} opacity={i === 2 ? 1 : 0.6} strokeDasharray={i === 1 ? '2 7' : undefined} />
          ))}
          {[0, 90, 180, 270].map((a) => {
            const ra = (a * Math.PI) / 180
            return <path key={a} className="fr-spoke" d={`M${cx + Math.cos(ra) * 70} ${cy + Math.sin(ra) * 70} L${cx + Math.cos(ra) * 176} ${cy + Math.sin(ra) * 176}`} stroke="var(--gold)" strokeWidth="1.6" opacity=".7" />
          })}
        </g>
        {items.map((it, i) => {
          const Shape = SHAPES[it.p]
          return (
            <g key={i} transform={`translate(${it.to[0].toFixed(1)} ${it.to[1].toFixed(1)})`}>
              <g className="fr-item" transform={it.kind === 'shape' ? 'scale(.42)' : undefined}>
                {it.kind === 'shape' ? (
                  <Shape />
                ) : it.p === 'c' ? (
                  <circle r="7" fill="var(--olive)" stroke="var(--cream)" strokeWidth="1.6" />
                ) : it.p === 'd' ? (
                  <rect x="-6" y="-6" width="12" height="12" transform="rotate(45)" fill="var(--sage)" stroke="var(--espresso)" strokeWidth="1.6" />
                ) : (
                  <rect x="-6" y="-6" width="12" height="12" fill="var(--cream)" stroke="var(--terracotta)" strokeWidth="2.6" />
                )}
              </g>
            </g>
          )
        })}
        <g className="fr-core">
          <circle cx={cx} cy={cy} r="46" fill="var(--cream)" stroke="var(--espresso)" strokeWidth="2.4" />
        </g>
        <g transform={`translate(${cx - 200} ${cy - 20}) scale(.4 .4)`}>
          <path className="fr-beat" d={BEAT_PATH} fill="none" stroke="var(--terracotta)" strokeWidth="9" strokeLinejoin="round" strokeLinecap="round" />
        </g>
      </svg>

      <div className="final__copy">
        <p className="fr-word" aria-label="PULSE">
          {[...'PULSE'].map((c, i) => (
            <span key={i} className="ch" aria-hidden="true">
              {c}
            </span>
          ))}
        </p>
        <Kinetic className="fr-head" parts={[{ t: 'Your business deserves more than' }, { t: 'guesswork.', em: true }]} />
        <p className="copy__body fr-fade">See the bigger picture with PULSE.</p>
        <div className="final__ctas fr-fade">
          <Button variant="gold" href={CTA_LINKS.getStarted || undefined} onClick={CTA_LINKS.getStarted ? undefined : () => scrollToTarget('business')}>
            Get started
          </Button>
          <Button variant="ghost-light" href={CTA_LINKS.demo || undefined} onClick={CTA_LINKS.demo ? undefined : () => scrollToTarget('business')}>
            Explore the demo
          </Button>
        </div>
        <p className="final__tagline fr-fade">
          <PulseLogo size={22} /> PULSE — <em>See the bigger picture.</em>
        </p>
      </div>
    </section>
  )
}
