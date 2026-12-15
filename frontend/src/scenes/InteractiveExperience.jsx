import { useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { setUI } from '../lib/store'
import { scrollToTarget } from '../lib/scroll'
import { rippleWipe } from '../animations/transitions'
import Kinetic from '../components/Kinetic'
import SceneBg from '../components/SceneBg'

/* ---------- three living mini-graphics ---------------------------------------------------- */
const ease = [0.45, 0, 0.55, 1]

function ReturnGraphic({ live }) {
  const reduce = useReducedMotion()
  const people = [0, 60, 120, 180, 240, 300]
  return (
    <svg viewBox="0 0 300 300" aria-hidden="true">
      <circle cx="150" cy="150" r="120" fill="none" stroke="var(--sage)" strokeDasharray="2 8" strokeWidth="1.4" />
      <circle cx="150" cy="150" r="70" fill="none" stroke="var(--sage)" strokeWidth="1" opacity=".6" />
      <circle cx="150" cy="150" r="30" fill="var(--olive-deep)" />
      <path d="M137 148h26l-2-7h-22z" fill="var(--gold)" />
      <rect x="139" y="148" width="22" height="14" fill="var(--cream)" />
      {people.map((a, i) => {
        const drift = i % 2 === 1
        const rr = (a * Math.PI) / 180
        const near = [150 + Math.cos(rr) * 70, 150 + Math.sin(rr) * 70]
        const far = [150 + Math.cos(rr) * 128, 150 + Math.sin(rr) * 128]
        return drift ? (
          <motion.rect
            key={i}
            width="16"
            height="16"
            x={-8}
            y={-8}
            rx="2"
            fill="var(--cream)"
            stroke="var(--terracotta)"
            strokeWidth="3"
            initial={false}
            animate={
              live && !reduce
                ? { x: [far[0] - 8, far[0] - 8, near[0] - 8, near[0] - 8, far[0] - 8], y: [far[1] - 8, far[1] - 8, near[1] - 8, near[1] - 8, far[1] - 8] }
                : { x: near[0] - 8, y: near[1] - 8 }
            }
            transition={{ duration: 5, repeat: Infinity, ease, delay: i * 0.25 }}
          />
        ) : (
          <circle key={i} cx={near[0]} cy={near[1]} r="9" fill="var(--olive)" stroke="var(--espresso)" strokeWidth="2" />
        )
      })}
      {live && !reduce && (
        <motion.g animate={{ rotate: 360 }} transition={{ duration: 5, repeat: Infinity, ease: 'linear' }} style={{ originX: '150px', originY: '150px' }}>
          <path d="M240 150 l10 -8 h18 v16 h-18 z" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="1.6" />
        </motion.g>
      )}
    </svg>
  )
}

function SalesGraphic({ live }) {
  const reduce = useReducedMotion()
  const days = [38, 46, 42, 55, 62, 92, 74]
  const labels = ['M', 'T', 'W', 'T', 'F', 'S', 'S']
  return (
    <svg viewBox="0 0 300 300" aria-hidden="true">
      <path d="M30 240 H280" stroke="var(--espresso)" strokeWidth="1.6" opacity=".5" />
      {days.map((h, i) => (
        <g key={i}>
          <motion.rect
            x={38 + i * 34}
            width="22"
            rx="4"
            fill={i === 5 ? 'var(--terracotta)' : 'var(--olive)'}
            initial={false}
            animate={live && !reduce ? { height: [h * 1.6, h * 1.95, h * 1.6], y: [240 - h * 1.6, 240 - h * 1.95, 240 - h * 1.6] } : { height: h * 1.8, y: 240 - h * 1.8 }}
            transition={{ duration: 2.6, repeat: Infinity, ease, delay: i * 0.18 }}
          />
          <text x={49 + i * 34} y="262" textAnchor="middle" className="ix-axis">
            {labels[i]}
          </text>
        </g>
      ))}
      <motion.path
        d="M20 120 H120 l8 -16 l10 32 l10 -50 l10 40 l6 -6 H290"
        fill="none"
        stroke="var(--gold)"
        strokeWidth="3"
        strokeLinejoin="round"
        strokeLinecap="round"
        initial={{ pathLength: reduce ? 1 : 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 1.6, ease, repeat: live && !reduce ? Infinity : 0, repeatDelay: 1.2 }}
      />
      <text x="213" y="48" className="ix-note">busiest day*</text>
      <path d="M232 56 L240 76" stroke="var(--terracotta)" strokeWidth="1.6" />
    </svg>
  )
}

function OffersGraphic({ live }) {
  const reduce = useReducedMotion()
  const cell = (i, x0, shape) => {
    const x = x0 + (i % 4) * 22
    const y = 220 - Math.floor(i / 4) * 22
    return shape === 'c' ? <circle key={i} cx={x} cy={y} r="8" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="1.6" /> : <rect key={i} x={x - 7} y={y - 7} width="14" height="14" fill="var(--sage)" stroke="var(--espresso)" strokeWidth="1.6" />
  }
  return (
    <svg viewBox="0 0 300 300" aria-hidden="true">
      <motion.g initial={false} animate={live && !reduce ? { y: [12, 0, 0, 12] } : { y: 0 }} transition={{ duration: 3.4, repeat: Infinity, ease }}>
        {Array.from({ length: 28 }, (_, i) => cell(i, 52, 'c'))}
      </motion.g>
      {Array.from({ length: 20 }, (_, i) => cell(i, 176, 's'))}
      <path d="M40 240 H270" stroke="var(--espresso)" strokeWidth="1.6" opacity=".5" />
      <text x="85" y="264" textAnchor="middle" className="ix-axis">offer</text>
      <text x="209" y="264" textAnchor="middle" className="ix-axis">no offer</text>
      <path d="M150 74 h10 V118 h-10" fill="none" stroke="var(--terracotta)" strokeWidth="2" />
      <text x="166" y="100" className="ix-note">the difference</text>
    </svg>
  )
}

/* ---------- content ------------------------------------------------------------------------ */
const CHOICES = [
  {
    q: "Why aren't my customers coming back?",
    short: 'Customers',
    title: 'Find the people drifting away — before they’re gone.',
    body: "See who used to visit and hasn't lately, and when they usually stopped. Then plan a gentle reason to return.",
    points: ["See who hasn't visited in a while", 'Spot repeat-purchase patterns', 'Plan a win-back offer — only if you approve it'],
    link: { label: 'See customer paths', to: 'customers' },
    Graphic: ReturnGraphic,
  },
  {
    q: "What's happening with my sales?",
    short: 'Sales',
    title: 'Your sales, in plain language.',
    body: 'Busy days, quiet days, what sells and what has changed — the patterns behind the numbers, without a spreadsheet.',
    points: ['Busiest and quietest days', 'Products that keep people returning', 'Changes worth paying attention to'],
    link: { label: 'See how it connects', to: 'how' },
    Graphic: SalesGraphic,
  },
  {
    q: 'Are my offers actually working?',
    short: 'Offers',
    title: 'Know if an offer really paid off.',
    body: "Compare customers who got the offer with a similar group who didn't, then subtract what it cost. That's the honest answer.",
    points: ['Campaign group vs comparison group', 'The difference — not just the total', "What's left after the offer's cost"],
    link: { label: 'See the comparison', to: 'results' },
    Graphic: OffersGraphic,
  },
]

const SLOTS = [
  { x: '0%', y: '0%', scale: 1, opacity: 1, rotate: 0, zIndex: 3 },
  { x: '40%', y: '-40%', scale: 0.26, opacity: 0.9, rotate: 8, zIndex: 4 },
  { x: '44%', y: '-6%', scale: 0.2, opacity: 0.8, rotate: -6, zIndex: 4 },
]

export default function InteractiveExperience() {
  const root = useRef(null)
  const [active, setActive] = useState(0)
  const order = [active, ...[0, 1, 2].filter((i) => i !== active)]
  const cur = CHOICES[active]

  useScene(root, ({ q }) => {
    rippleWipe(root.current)
    gsap.timeline({ scrollTrigger: { trigger: root.current, start: 'top 45%', toggleActions: 'play none none reverse' } })
      .fromTo(q('.ix-head .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, duration: 1.1, stagger: 0.05, ease: 'expo.out' })
      .fromTo(q('.ix-fade'), { opacity: 0, y: 26 }, { opacity: 1, y: 0, duration: 0.9, stagger: 0.08 }, 0.3)
    gsap.timeline({
      scrollTrigger: {
        trigger: root.current,
        start: 'top 40px',
        end: 'bottom 40px',
        onToggle: (s) => s.isActive && setUI({ scene: 7, theme: 'light' }),
      },
    })
  })

  const onKey = (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') setActive((a) => (a + 1) % 3)
    if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') setActive((a) => (a + 2) % 3)
  }

  return (
    <section ref={root} id="business" className="scene explore" data-theme="light" data-scene="7">
      <SceneBg>
        <div className="explore__bgdisc" />
      </SceneBg>
      <div className="explore__inner">
        <header className="explore__head">
          <p className="eyebrow ix-fade">
            <span className="eyebrow__num">07</span> For businesses like yours
          </p>
          <Kinetic className="ix-head" parts={[{ t: 'What would you like to' }, { t: 'understand', em: true }, { t: 'about your business?' }]} />
        </header>

        <div className="explore__body">
          <div className="explore__choices ix-fade" role="tablist" aria-label="Choose a question" onKeyDown={onKey}>
            {CHOICES.map((c, i) => (
              <motion.button
                key={c.q}
                role="tab"
                id={`ix-tab-${i}`}
                aria-selected={active === i}
                aria-controls="ix-panel"
                tabIndex={active === i ? 0 : -1}
                className={`choice${active === i ? ' is-active' : ''}`}
                onClick={() => setActive(i)}
                animate={{ x: active === i ? 0 : 14, opacity: active === i ? 1 : 0.62 }}
                whileHover={{ x: active === i ? 0 : 6, opacity: 1 }}
                whileTap={{ scale: 0.98 }}
                transition={{ type: 'spring', stiffness: 320, damping: 28 }}
              >
                {active === i && <motion.span layoutId="choice-bg" className="choice__bg" transition={{ type: 'spring', stiffness: 380, damping: 32 }} />}
                <span className="choice__num">0{i + 1}</span>
                <span className="choice__q">{c.q}</span>
                <span className="choice__go" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
                    <path d="M5 12h14M13 6l6 6-6 6" />
                  </svg>
                </span>
              </motion.button>
            ))}
          </div>

          <div className="explore__panel ix-fade" id="ix-panel" role="tabpanel" aria-labelledby={`ix-tab-${active}`}>
            <div className="explore__stage">
              {CHOICES.map((c, i) => {
                const slot = SLOTS[order.indexOf(i)]
                const G = c.Graphic
                return (
                  <motion.button
                    type="button"
                    key={c.short}
                    className={`gfx${active === i ? ' is-active' : ''}`}
                    onClick={() => setActive(i)}
                    tabIndex={-1}
                    aria-hidden={active !== i}
                    initial={false}
                    animate={{ x: slot.x, y: slot.y, scale: slot.scale, opacity: slot.opacity, rotate: slot.rotate }}
                    style={{ zIndex: slot.zIndex }}
                    transition={{ type: 'spring', stiffness: 140, damping: 20, mass: 0.9 }}
                  >
                    <G live={active === i} />
                  </motion.button>
                )
              })}
            </div>

            <AnimatePresence mode="wait">
              <motion.div
                key={active}
                className="explore__text"
                initial={{ opacity: 0, y: 22 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -14 }}
                transition={{ duration: 0.38, ease: [0.16, 1, 0.3, 1] }}
              >
                <p className="explore__kicker">{cur.short}</p>
                <h3>{cur.title}</h3>
                <p>{cur.body}</p>
                <ul>
                  {cur.points.map((p, k) => (
                    <motion.li key={p} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.12 + k * 0.07 }}>
                      {p}
                    </motion.li>
                  ))}
                </ul>
                <button type="button" className="text-link" onClick={() => scrollToTarget(cur.link.to)}>
                  {cur.link.label} <span aria-hidden="true">↑</span>
                </button>
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
        <p className="illustrative ix-fade">*Graphics are illustrative.</p>
      </div>
    </section>
  )
}
