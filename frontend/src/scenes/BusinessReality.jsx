import { useMemo, useRef } from 'react'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { useOrientation, seeded } from '../lib/useOrientation'
import { setUI } from '../lib/store'
import { rippleWipe } from '../animations/transitions'
import Kinetic from '../components/Kinetic'
import SceneBg from '../components/SceneBg'
import Storefront from '../graphics/Storefront'
import { SHAPES, Coin, Person, Tag } from '../graphics/Objects'

/*
 * SCENES 02 + 03 share one pinned stage, so the same objects can travel:
 *   02  A busy shop — customers, bags, receipts, coins, scribbled transaction lines, loose questions.
 *   03  PULSE connects the dots — receipts stretch into the four spokes of the network,
 *       every other object glides onto an orbit and becomes a data node around the PULSE core.
 *   →   The "Customers" hub grows and floods the screen in cream: the next scene begins inside it.
 */

const LAYOUTS = {
  landscape: { w: 1600, h: 900, c: [1090, 450], R: 285, rIn: 168, chaos: [190, 430, 1.25, 0.86], labels: 'radial', minX: 700 },
  portrait: { w: 900, h: 1600, c: [450, 1060], R: 262, rIn: 158, chaos: [150, 340, 1.05, 1.1], labels: 'below', minX: 70, minY: 700 },
}

const HUBS = [
  { key: 'sales', label: 'Sales', sub: 'What sells, and when', a: -150, fill: 'var(--gold)' },
  { key: 'customers', label: 'Customers', sub: 'Who keeps coming back', a: -30, fill: 'var(--cream)' },
  { key: 'insights', label: 'Insights', sub: 'Patterns worth knowing', a: 30, fill: 'var(--sage)' },
  { key: 'campaigns', label: 'Campaigns', sub: 'Your next move', a: 150, fill: 'var(--terracotta)' },
]

const OBJECTS = [
  ['coin', 'sales'], ['box', 'sales'], ['coin', 'sales'], ['box', 'sales'],
  ['person', 'customers'], ['person', 'customers'], ['person', 'customers'], ['person', 'customers'],
  ['loaf', 'insights'], ['jar', 'insights'], ['cup', 'insights'],
  ['tag', 'campaigns'], ['bag', 'campaigns'], ['tag', 'campaigns'], ['bag', 'campaigns'],
]

const NOTES = ['Tuesday rush?', 'Who was that?', 'Did the offer work?', 'Best seller?', 'Running low…', 'Not seen her in weeks']

const rad = (d) => (d * Math.PI) / 180
const polar = ([cx, cy], r, a) => [cx + Math.cos(rad(a)) * r, cy + Math.sin(rad(a)) * r]

function useStageLayout(orientation) {
  return useMemo(() => {
    const L = LAYOUTS[orientation]
    const rand = seeded(orientation === 'portrait' ? 41 : 17)
    const [rMin, rMax, sx, sy] = L.chaos
    const chaosAt = (i, n) => {
      const a = (i / n) * 360 + rand() * 28 - 14
      const r = rMin + rand() * (rMax - rMin)
      let x = L.c[0] + Math.cos(rad(a)) * r * sx
      let y = L.c[1] + Math.sin(rad(a)) * r * sy
      if (x < L.minX) x = L.minX + rand() * 80
      if (L.minY && y < L.minY) y = L.minY + rand() * 60
      return [x, y]
    }
    const hubs = HUBS.map((h) => ({ ...h, pos: polar(L.c, L.R, h.a) }))
    const counts = {}
    const objects = OBJECTS.map(([shape, hub], i) => {
      const group = OBJECTS.filter((o) => o[1] === hub)
      const k = (counts[hub] = (counts[hub] ?? -1) + 1)
      const h = HUBS.find((x) => x.key === hub)
      const slotA = h.a + (k - (group.length - 1) / 2) * 18
      return {
        shape,
        hub,
        chaos: chaosAt(i, OBJECTS.length),
        order: polar(L.c, L.rIn, slotA),
        rot: rand() * 60 - 30,
        jit: [rand() * 80 - 40, rand() * 60 - 30, rand() * 70 - 35],
        walk: shape === 'person' ? (i % 2 ? 1 : -1) * 900 : 0,
      }
    })
    const receipts = hubs.map((h, i) => {
      const chaos = chaosAt(i * 4 + 2, 16)
      const mid = polar(L.c, L.R / 2, h.a)
      return { chaos, mid, angle: h.a + 90, len: L.R - 60, rot: rand() * 50 - 25 }
    })
    const scribbles = Array.from({ length: 7 }, (_, i) => {
      const a = objects[(i * 5) % objects.length].chaos
      const b = objects[(i * 3 + 7) % objects.length].chaos
      const mx = (a[0] + b[0]) / 2 + (rand() * 260 - 130)
      const my = (a[1] + b[1]) / 2 + (rand() * 200 - 100)
      return `M${a[0].toFixed(0)} ${a[1].toFixed(0)} Q${mx.toFixed(0)} ${my.toFixed(0)} ${b[0].toFixed(0)} ${b[1].toFixed(0)}`
    })
    const notes = NOTES.map((t, i) => {
      const [x, y] = chaosAt(i * 2.6 + 1, 16)
      const half = (t.length * 5.2 + 14) * (orientation === 'portrait' ? 1.4 : 1)
      return { t, x: Math.min(Math.max(x, L.minX + half), L.w - half - 10), y: y - 40, r: rand() * 16 - 8 }
    })
    return { L, hubs, objects, receipts, scribbles, notes }
  }, [orientation])
}

const HubIcon = ({ k }) => {
  if (k === 'sales') return <g transform="scale(.9)"><Coin /></g>
  if (k === 'customers') return <g transform="translate(0 4) scale(.8)"><Person /></g>
  if (k === 'campaigns') return <g transform="scale(.85)"><Tag fill="var(--olive-deep)" /></g>
  return (
    <g>
      <path d="M-20 14 H22" stroke="var(--espresso)" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M-18 8 L-8 -2 L2 4 L18 -14" fill="none" stroke="var(--olive-deep)" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="18" cy="-14" r="4.4" fill="var(--terracotta)" stroke="var(--espresso)" strokeWidth="1.8" />
    </g>
  )
}

export default function BusinessReality() {
  const root = useRef(null)
  const orientation = useOrientation()
  const { L, hubs, objects, receipts, scribbles, notes } = useStageLayout(orientation)
  const [cx, cy] = L.c

  useScene(
    root,
    ({ q, mobile }) => {
      const loops = []
      rippleWipe(root.current)

      // ---- Starting state: the busy shop ------------------------------------------
      q('.st-mover').forEach((el, i) => gsap.set(el, { x: objects[i].chaos[0], y: objects[i].chaos[1] }))
      q('.st-shape').forEach((el, i) =>
        gsap.set(el, { scale: objects[i].walk ? 1 : 0, x: objects[i].walk, rotation: objects[i].rot, transformOrigin: '50% 50%' })
      )
      gsap.set(q('.st-node'), { scale: 0, transformOrigin: '50% 50%' })
      q('.st-receipt').forEach((el, i) => gsap.set(el, { x: receipts[i].chaos[0], y: receipts[i].chaos[1] }))
      q('.st-receipt-shape').forEach((el, i) => gsap.set(el, { scale: 0, opacity: 1, rotation: receipts[i].rot, transformOrigin: '50% 50%' }))
      gsap.set(q('.st-spoke-path'), { drawSVG: '0% 0%' })
      gsap.set(q('.st-orbit'), { drawSVG: '0% 0%' })
      gsap.set(q('.st-hub'), { scale: 0, transformOrigin: '50% 50%' })
      gsap.set(q('.st-hub-label'), { opacity: 0, y: 14 })
      gsap.set(q('.st-core'), { scale: 0, transformOrigin: '50% 50%' })
      gsap.set(q('.st-flow'), { opacity: 0 })
      gsap.set(q('.st-scribble'), { drawSVG: '0% 0%' })
      gsap.set(q('.st-note'), { scale: 0, transformOrigin: '50% 50%' })
      gsap.set(q('.st-flood'), { attr: { r: 0 } })
      gsap.set(q('.copy-b .wi'), { yPercent: 115 })
      gsap.set(q('.copy-b .copy__fade'), { opacity: 0, y: 16 })
      gsap.set(q('.st-store'), { scale: 0.85, opacity: 0, transformOrigin: '50% 60%' })

      // Copy for scene 02 plays as the stage arrives
      const intro = gsap.timeline({ paused: true })
      intro
        .fromTo(q('.copy-a .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, duration: 1.1, ease: 'expo.out', stagger: 0.05 })
        .fromTo(q('.copy-a .copy__fade'), { opacity: 0, y: 16 }, { opacity: 1, y: 0, stagger: 0.1, duration: 0.8 }, 0.35)
      gsap.timeline({
        scrollTrigger: {
          trigger: root.current,
          start: 'top 55%',
          onEnter: () => intro.play(),
          onLeaveBack: () => intro.reverse(),
        },
      })

      // ---- Main scroll choreography -------------------------------------------------
      const tl = gsap.timeline({
        defaults: { ease: 'none' },
        scrollTrigger: {
          id: 'how',
          trigger: root.current,
          start: 'top top',
          end: mobile ? '+=400%' : '+=480%',
          scrub: 1,
          pin: true,
          anticipatePin: 1,
          onUpdate: (s) => setUI({ scene: s.progress < 0.38 ? 2 : 3, theme: s.progress > 0.9 ? 'light' : 'dark' }),
          onToggle: (s) => loops.forEach((l) => (s.isActive ? l.play() : l.pause())),
        },
      })

      // A. The shop fills up
      tl.to(q('.st-store'), { scale: 1, opacity: 1, duration: 0.8, ease: 'power2.out' }, 0)
        .to(q('.st-shape:not(.is-walker)'), { scale: 1, duration: 0.6, ease: 'back.out(2.2)', stagger: 0.11 }, 0.3)
        .to(q('.st-shape.is-walker'), { x: 0, duration: 1.6, ease: 'power1.out', stagger: 0.25 }, 0.2)
        .to(q('.st-receipt-shape'), { scale: 1, duration: 0.6, ease: 'back.out(2)', stagger: 0.18 }, 0.8)
        .to(q('.st-scribble'), { drawSVG: '0% 100%', duration: 0.9, stagger: 0.16, ease: 'power1.inOut' }, 1.3)
        .to(q('.st-note'), { scale: 1, duration: 0.5, ease: 'back.out(2.4)', stagger: 0.17 }, 1.5)

      // B. It gets fragmented
      q('.st-mover').forEach((el, i) => {
        tl.to(el, { x: `+=${objects[i].jit[0]}`, y: `+=${objects[i].jit[1]}`, duration: 1, ease: 'sine.inOut' }, 2.6)
      })
      q('.st-shape').forEach((el, i) => tl.to(el, { rotation: objects[i].rot + objects[i].jit[2], duration: 1, ease: 'sine.inOut' }, 2.6))
      tl.to(q('.st-note'), { rotation: (i) => (i % 2 ? 14 : -12), y: (i) => (i % 2 ? -18 : 14), duration: 1, ease: 'sine.inOut' }, 2.6)
        .to(q('.st-store'), { rotation: -2.5, duration: 1, ease: 'sine.inOut' }, 2.6)

      // C. Chaos → order. Background deepens, the store folds into the PULSE core.
      // (the arrival reveal owns the words; the scrub only moves the whole block, so they never fight)
      tl.to(q('.copy-a'), { yPercent: -18, opacity: 0, duration: 0.5, ease: 'power2.in' }, 3.5)
        .to(q('.scene-bg'), { backgroundColor: '#343B25', duration: 0.8 }, 3.6)
        .to(q('.st-scribble'), { drawSVG: '100% 100%', duration: 0.6, stagger: 0.04 }, 3.6)
        .to(q('.st-note'), { scale: 0, y: '-=40', duration: 0.5, stagger: 0.04, ease: 'power2.in' }, 3.6)
        .to(q('.st-store'), { scale: 0.18, opacity: 0, rotation: 0, duration: 0.8, ease: 'power2.in' }, 3.8)
        .to(q('.st-core'), { scale: 1, duration: 0.7, ease: 'back.out(1.8)' }, 4.3)
        .to(q('.st-orbit'), { drawSVG: '0% 100%', duration: 1.2, stagger: 0.15, ease: 'power2.inOut' }, 4.3)

      // Receipts stretch into the four spokes of the network
      q('.st-receipt').forEach((el, i) => {
        const r = receipts[i]
        tl.to(el, { x: r.mid[0], y: r.mid[1], duration: 0.7, ease: 'power3.inOut' }, 4.2 + i * 0.08)
        tl.to(q('.st-receipt-shape')[i], { rotation: r.angle, duration: 0.7, ease: 'power3.inOut' }, 4.2 + i * 0.08)
        tl.to(q('.st-receipt-shape')[i], { scaleX: 0.05, scaleY: r.len / 82, duration: 0.45, ease: 'power3.in' }, 4.85 + i * 0.08)
        tl.to(q('.st-receipt-shape')[i], { opacity: 0, duration: 0.15 }, 5.25 + i * 0.08)
        tl.to(q('.st-spoke-path')[i], { drawSVG: '0% 100%', duration: 0.4, ease: 'power2.out' }, 5.15 + i * 0.08)
      })

      // Everything else glides onto the orbit and becomes a node
      q('.st-mover').forEach((el, i) => {
        tl.to(el, { x: objects[i].order[0], y: objects[i].order[1], duration: 1.2, ease: 'power3.inOut' }, 4.4 + (i % 6) * 0.06)
      })
      tl.to(q('.st-shape'), { rotation: 0, scale: 0.5, duration: 1.2, ease: 'power3.inOut' }, 4.4)
        .to(q('.st-node'), { scale: 1, duration: 0.6, ease: 'back.out(2)', stagger: 0.03 }, 5.2)
        .to(q('.st-hub'), { scale: 1, duration: 0.7, ease: 'back.out(1.8)', stagger: 0.12 }, 5.4)
        .to(q('.st-hub-label'), { opacity: 1, y: 0, duration: 0.5, stagger: 0.12 }, 5.7)
        .to(q('.st-flow'), { opacity: 1, duration: 0.4 }, 5.9)
        .to(q('.copy-b .wi'), { yPercent: 0, duration: 0.8, stagger: 0.04, ease: 'expo.out' }, 5.2)
        .to(q('.copy-b .copy__fade'), { opacity: 1, y: 0, duration: 0.6, stagger: 0.1 }, 5.7)

      // D. Zoom into "Customers" — it floods the screen and becomes the next scene
      tl.to(q('.st-hub:not(.is-customers), .st-hub-label:not(.is-customers), .st-mover, .st-orbit, .st-spoke, .st-core'), { opacity: 0.25, duration: 0.5 }, 7.7)
        .to(q('.st-hub.is-customers'), { scale: 1.25, duration: 0.5, ease: 'power2.out' }, 7.7)
        .to(q('.copy-b'), { opacity: 0, y: -30, duration: 0.6 }, 7.9)
        .to(q('.st-flood'), { attr: { r: 2300 }, duration: 1.3, ease: 'power2.in' }, 8.1)

      // ---- Always-on life inside the network (paused when off-screen) --------------
      const ripple = gsap.timeline({ repeat: -1, paused: true })
      ripple.fromTo(q('.st-ripple'), { attr: { r: 58 }, opacity: 0.7 }, { attr: { r: L.R + 40 }, opacity: 0, duration: 3.2, ease: 'power1.out', stagger: 1.05 })
      loops.push(ripple)
      q('.st-flow').forEach((dot, i) => {
        const spoke = q('.st-spoke-path')[i % 4]
        loops.push(
          gsap.to(dot, {
            motionPath: { path: spoke, align: spoke, alignOrigin: [0.5, 0.5], start: i < 4 ? 0 : 1, end: i < 4 ? 1 : 0 },
            duration: 2.4,
            ease: 'sine.inOut',
            repeat: -1,
            delay: i * 0.45,
            paused: true,
          })
        )
      })
      const spin = gsap.to(q('.st-orbit-spin'), { rotation: 360, svgOrigin: `${cx} ${cy}`, duration: 60, ease: 'none', repeat: -1, paused: true })
      loops.push(spin)
      if (tl.scrollTrigger.isActive) loops.forEach((l) => l.play())
    },
    [orientation]
  )

  return (
    <section ref={root} id="reality" className="scene stage" data-theme="dark" data-scene="2" data-o={orientation}>
      <SceneBg>
        <div className="stage__grid" />
      </SceneBg>

      <svg className="stage__svg" viewBox={`0 0 ${L.w} ${L.h}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
        {/* network skeleton */}
        <g className="st-orbit-spin">
          <circle className="st-orbit" cx={cx} cy={cy} r={L.rIn} fill="none" stroke="var(--sage)" strokeWidth="1.4" strokeDasharray="3 9" opacity=".7" />
        </g>
        <circle className="st-orbit" cx={cx} cy={cy} r={L.R} fill="none" stroke="var(--sage)" strokeWidth="1.2" opacity=".35" />
        {hubs.map((h) => (
          <g key={h.key} className="st-spoke">
            <path className="st-spoke-path" d={`M${cx} ${cy} L${h.pos[0].toFixed(1)} ${h.pos[1].toFixed(1)}`} stroke="var(--gold)" strokeWidth="2.4" strokeLinecap="round" fill="none" />
          </g>
        ))}
        {[0, 1, 2].map((i) => (
          <circle key={i} className="st-ripple" cx={cx} cy={cy} r={L.R} fill="none" stroke="var(--gold)" strokeWidth="1.3" opacity="0" />
        ))}

        {/* scene 02: the busy shop */}
        <g className="st-store" transform={`translate(${cx} ${cy + 10}) scale(${orientation === 'portrait' ? 0.82 : 1})`}>
          <Storefront />
        </g>
        {scribbles.map((d, i) => (
          <path key={i} className="st-scribble" d={d} fill="none" stroke={i % 2 ? 'var(--gold)' : 'var(--sage)'} strokeWidth="2" strokeLinecap="round" opacity=".85" />
        ))}
        {receipts.map((r, i) => (
          <g key={i} className="st-receipt" transform={`translate(${r.mid[0]} ${r.mid[1]})`}>
            <g className="st-receipt-shape" opacity="0">
              {SHAPES.receipt()}
            </g>
          </g>
        ))}
        {objects.map((o, i) => {
          const Shape = SHAPES[o.shape]
          return (
            <g key={i} className={`st-mover is-${o.hub}`} transform={`translate(${o.order[0].toFixed(1)} ${o.order[1].toFixed(1)})`}>
              <circle className="st-node" r="25" fill="var(--olive)" stroke="var(--sage)" strokeWidth="1.4" />
              <g className={`st-shape${o.walk ? ' is-walker' : ''}`} transform="scale(.5)">
                <Shape />
              </g>
            </g>
          )
        })}
        {notes.map((n, i) => (
          <g key={i} transform={`translate(${n.x.toFixed(0)} ${n.y.toFixed(0)}) rotate(${n.r.toFixed(1)}) scale(${orientation === 'portrait' ? 1.4 : 1})`}>
            <g className="st-note">
              <rect x={-n.t.length * 5.2 - 14} y="-20" width={n.t.length * 10.4 + 28} height="40" rx="20" fill="var(--cream)" stroke="var(--espresso)" strokeWidth="2" />
              <text className="st-note-text" textAnchor="middle" y="7">
                {n.t}
              </text>
            </g>
          </g>
        ))}

        {/* scene 03: PULSE core + hubs */}
        <g className="st-core">
          <circle cx={cx} cy={cy} r="74" fill="var(--espresso)" stroke="var(--gold)" strokeWidth="2.4" />
          <circle cx={cx} cy={cy} r="58" fill="none" stroke="var(--cream)" strokeWidth="2.6" />
          <path d={`M${cx - 46} ${cy} h24 l6 -12 l8 28 l8 -40 l8 34 l5 -10 h37`} fill="none" stroke="var(--gold)" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round" />
          <text className="st-core-word" x={cx} y={cy + 106} textAnchor="middle">
            PULSE
          </text>
        </g>
        {hubs.map((h) => {
          const [hx, hy] = h.pos
          const right = Math.cos(rad(h.a)) > 0
          const below = L.labels === 'below' || !right
          const lx = below ? hx : hx + (right ? 70 : -70)
          const ly = below ? hy + (Math.sin(rad(h.a)) < 0 ? -104 : 94) : hy - 4
          const anchor = below ? 'middle' : right ? 'start' : 'end'
          return (
            <g key={h.key}>
              <g className={`st-hub is-${h.key}`}>
                <circle cx={hx} cy={hy} r="50" fill={h.fill} stroke="var(--espresso)" strokeWidth="2.4" />
                <circle cx={hx} cy={hy} r="60" fill="none" stroke={h.fill} strokeWidth="1.2" opacity=".6" />
                <g transform={`translate(${hx} ${hy})`}>
                  <HubIcon k={h.key} />
                </g>
              </g>
              <g className={`st-hub-label is-${h.key}`}>
                <text className="st-hub-title" x={lx} y={ly} textAnchor={anchor}>
                  {h.label}
                </text>
                <text className="st-hub-sub" x={lx} y={ly + 26} textAnchor={anchor}>
                  {h.sub}
                </text>
              </g>
            </g>
          )
        })}
        {Array.from({ length: 8 }).map((_, i) => (
          <circle key={i} className="st-flow" r={i < 4 ? 5 : 3.5} fill={i < 4 ? 'var(--gold)' : 'var(--cream)'} cx="0" cy="0" />
        ))}
        <circle className="st-flood" cx={hubs[1].pos[0]} cy={hubs[1].pos[1]} r="0" fill="var(--cream)" />
      </svg>

      <div className="stage__copy">
        <div className="copy copy-a">
          <p className="eyebrow copy__fade">
            <span className="eyebrow__num">02</span> The reality of running a business
          </p>
          <Kinetic parts={[{ t: 'A lot happens' }, { t: 'behind every sale.', em: true }]} />
          <p className="copy__body copy__fade">
            Customers walk in. Products move. Sales happen. Offers go out. But connecting everything isn&apos;t always easy.
          </p>
        </div>
        <div className="copy copy-b" id="how">
          <p className="eyebrow copy__fade">
            <span className="eyebrow__num">03</span> Meet PULSE
          </p>
          <Kinetic parts={[{ t: 'Everything starts making sense when you' }, { t: 'connect the dots.', em: true }]} />
          <p className="copy__body copy__fade">
            PULSE brings your sales, customers, insights and campaigns into one connected picture — so the patterns that matter come to the surface.
          </p>
        </div>
      </div>
    </section>
  )
}
