import { useRef } from 'react'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { setUI } from '../lib/store'
import Kinetic from '../components/Kinetic'

/*
 * SCENE 04 — Customer paths.
 * Regulars loop back to the shop (olive • solid circles), new customers arrive along
 * incoming paths (sage • diamonds), drifting customers spiral away (terracotta • hollow squares).
 * Shape AND colour AND motion distinguish each group, so it never relies on colour alone.
 */
const C = [400, 400]
const rad = (d) => (d * Math.PI) / 180
const P = (r, a) => [C[0] + Math.cos(rad(a)) * r, C[1] + Math.sin(rad(a)) * r]
const f = (p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`

const petal = (a, d, w = 15) => {
  const c1 = P(d * 1.32, a - w)
  const c2 = P(d * 1.32, a + w)
  return { d: `M${f(C)} C${f(c1)} ${f(c2)} ${f(C)}`, mid: [0.25 * C[0] + 0.375 * (c1[0] + c2[0]), 0.25 * C[1] + 0.375 * (c1[1] + c2[1])] }
}
const incoming = (a) => {
  const s = P(398, a)
  const c = P(240, a + 28)
  const e = P(58, a + 6)
  return { d: `M${f(s)} Q${f(c)} ${f(e)}`, mid: [0.25 * s[0] + 0.5 * c[0] + 0.25 * e[0], 0.25 * s[1] + 0.5 * c[1] + 0.25 * e[1]] }
}
const outgoing = (a) => {
  const s = P(64, a)
  const c = P(250, a - 24)
  const e = P(400, a + 14)
  return { d: `M${f(s)} Q${f(c)} ${f(e)}`, mid: [0.15 * s[0] + 0.4 * c[0] + 0.45 * e[0], 0.15 * s[1] + 0.4 * c[1] + 0.45 * e[1]] }
}

const REGULAR = [-146, -118, -90, -62, -34].map((a) => petal(a, 232))
const NEW = [150, 178, 206].map(incoming)
const DRIFT = [22, 52, 82].map(outgoing)

const Dot = ({ x = 0, y = 0, className }) => <circle className={className} cx={x} cy={y} r="10" fill="var(--olive)" stroke="var(--espresso)" strokeWidth="2" />
const Diamond = ({ x = 0, y = 0, className }) => (
  <rect className={className} x={x - 9} y={y - 9} width="18" height="18" transform={`rotate(45 ${x} ${y})`} fill="var(--sage)" stroke="var(--espresso)" strokeWidth="2" />
)
const Square = ({ x = 0, y = 0, className }) => (
  <rect className={className} x={x - 9} y={y - 9} width="18" height="18" rx="2" fill="var(--cream)" stroke="var(--terracotta)" strokeWidth="3.4" />
)

const STEPS = [
  { key: 'regular', Icon: Dot, title: 'Regulars', body: 'The people you see week after week — and what keeps them coming back.' },
  { key: 'new', Icon: Diamond, title: 'New faces', body: 'First visits worth turning into second ones.' },
  { key: 'drift', Icon: Square, title: 'Drifting away', body: "Customers you haven't seen in a while. They might just need a reason to return." },
]

export default function CustomerIntelligence() {
  const root = useRef(null)

  useScene(root, ({ q }) => {
    const loops = []
    // continuous movement along the paths
    q('.cu-move.is-regular').forEach((el, i) => {
      const path = q('.cu-path.is-regular')[i % REGULAR.length]
      loops.push(gsap.to(el, { motionPath: { path, align: path, alignOrigin: [0.5, 0.5] }, duration: 4.2, ease: 'none', repeat: -1, delay: -(i * 1.9), paused: true }))
    })
    q('.cu-move.is-new').forEach((el, i) => {
      const path = q('.cu-path.is-new')[i]
      const t = gsap.timeline({ repeat: -1, delay: i * 1.3, paused: true })
      t.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.6 }, 0)
        .to(el, { motionPath: { path, align: path, alignOrigin: [0.5, 0.5] }, duration: 4.6, ease: 'power1.inOut' }, 0)
        .to(el, { opacity: 0, scale: 0.4, transformOrigin: '50% 50%', duration: 0.6 }, 4.0)
      loops.push(t)
    })
    q('.cu-move.is-drift').forEach((el, i) => {
      const path = q('.cu-path.is-drift')[i]
      const t = gsap.timeline({ repeat: -1, delay: i * 1.7, paused: true })
      t.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.8 }, 0)
        .to(el, { motionPath: { path, align: path, alignOrigin: [0.5, 0.5] }, duration: 7, ease: 'power1.in' }, 0)
        .to(el, { opacity: 0, duration: 1.4 }, 5.6)
      loops.push(t)
    })
    loops.push(gsap.to(q('.cu-shop-ring'), { attr: { r: 110 }, opacity: 0, duration: 2.4, repeat: -1, ease: 'power1.out', stagger: 1.2, paused: true }))

    const steps = [0.17, 0.4, 0.62, 0.86]
    const tl = gsap.timeline({
      defaults: { ease: 'none' },
      scrollTrigger: {
        id: 'customers',
        trigger: root.current,
        start: 'top top',
        end: '+=270%',
        scrub: 0.8,
        pin: true,
        anticipatePin: 1,
        onUpdate: (s) => {
          const p = s.progress
          const step = p < steps[0] ? 0 : p < steps[1] ? 1 : p < steps[2] ? 2 : p < steps[3] ? 3 : 4
          root.current.dataset.step = step
          setUI({ scene: 4, theme: 'light' })
        },
        onToggle: (s) => loops.forEach((l) => (s.isActive ? l.play() : l.pause())),
      },
    })
    if (tl.scrollTrigger.isActive) loops.forEach((l) => l.play())

    // arrival: plays as the scene rises out of the cream "Customers" hub
    gsap.timeline({ scrollTrigger: { trigger: root.current, start: 'top 98%', toggleActions: 'play none none reverse' } })
      .fromTo(q('.cu-head .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, stagger: 0.05, duration: 1.1, ease: 'expo.out' }, 0)
      .fromTo(q('.cu-fade'), { opacity: 0, y: 18 }, { opacity: 1, y: 0, stagger: 0.07, duration: 0.8 }, 0.25)
      .fromTo(q('.cu-shop'), { scale: 0, transformOrigin: '50% 50%' }, { scale: 1, duration: 0.8, ease: 'back.out(2)' }, 0.1)
      .fromTo(q('.cu-path'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1.4, stagger: 0.06, ease: 'power2.inOut' }, 0.3)
      .fromTo(q('.cu-group-label'), { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.6, stagger: 0.12 }, 1.0)

    tl.to({}, { duration: 1 }, 0)
      // the drifting group gets lassoed: this group becomes the campaign target in the next scene
      .fromTo(q('.cu-lasso'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 0.9, ease: 'power2.inOut' }, 3.0)
      .fromTo(q('.cu-lasso-tag'), { scale: 0, transformOrigin: '0% 50%' }, { scale: 1, duration: 0.4, ease: 'back.out(2)' }, 3.6)
      .to({}, { duration: 0.6 }, 4.1)
  })

  return (
    <section ref={root} id="customers" className="scene customers" data-theme="light" data-scene="4" data-step="4">
      <div className="customers__bg" aria-hidden="true" />
      <div className="customers__inner">
        <div className="customers__copy">
          <p className="eyebrow cu-fade">
            <span className="eyebrow__num">04</span> Understand your customers
          </p>
          <Kinetic className="cu-head" parts={[{ t: "Know who's coming back." }, { t: "And who's drifting away.", em: true }]} />
          <p className="copy__body cu-fade">See who shops regularly, who is new and who you haven&apos;t seen in a while.</p>
          <ol className="cu-steps">
            {STEPS.map(({ key, Icon, title, body }, i) => (
              <li key={key} className={`cu-step cu-step--${i + 1} cu-fade`}>
                <svg viewBox="-14 -14 28 28" width="28" height="28" aria-hidden="true">
                  <Icon />
                </svg>
                <div>
                  <strong>{title}</strong>
                  <span>{body}</span>
                </div>
              </li>
            ))}
          </ol>
        </div>

        <div className="customers__visual">
          <svg viewBox="30 30 740 740" role="img" aria-label="Illustration: regular customers loop back to the shop, new customers arrive, and some customers drift away.">
            <circle cx="400" cy="400" r="392" fill="none" stroke="var(--sage)" strokeWidth="1.2" strokeDasharray="2 10" opacity=".9" />
            <circle cx="400" cy="400" r="250" fill="none" stroke="var(--sage)" strokeWidth="1" opacity=".5" />

            <g className="cu-group g-regular">
              {REGULAR.map((p, i) => (
                <path key={i} className="cu-path is-regular" d={p.d} fill="none" stroke="var(--olive)" strokeWidth="2.6" strokeLinecap="round" />
              ))}
              {REGULAR.map((p, i) => (
                <Dot key={`s${i}`} className="cu-ghost cu-static" x={p.mid[0]} y={p.mid[1]} />
              ))}
              {REGULAR.concat(REGULAR).map((_, i) => (
                <Dot key={`m${i}`} className="cu-move is-regular" />
              ))}
              <g className="cu-group-label">
                <text className="cu-label" x="400" y="62" textAnchor="middle">Regulars</text>
                <text className="cu-label-sub" x="400" y="86" textAnchor="middle">3rd visit this month*</text>
              </g>
            </g>

            <g className="cu-group g-new">
              {NEW.map((p, i) => (
                <path key={i} className="cu-path is-new" d={p.d} fill="none" stroke="var(--olive-deep)" strokeWidth="2" strokeDasharray="1 7" strokeLinecap="round" opacity=".8" />
              ))}
              {NEW.map((p, i) => (
                <Diamond key={`s${i}`} className="cu-ghost cu-static" x={p.mid[0]} y={p.mid[1]} />
              ))}
              {NEW.map((_, i) => (
                <Diamond key={`m${i}`} className="cu-move is-new" />
              ))}
              <g className="cu-group-label">
                <text className="cu-label" x="40" y="292">New faces</text>
                <text className="cu-label-sub" x="40" y="316">First visit: Saturday*</text>
              </g>
            </g>

            <g className="cu-group g-drift">
              {DRIFT.map((p, i) => (
                <path key={i} className="cu-path is-drift" d={p.d} fill="none" stroke="var(--terracotta)" strokeWidth="2.2" strokeDasharray="6 8" strokeLinecap="round" />
              ))}
              {DRIFT.map((p, i) => (
                <Square key={`s${i}`} className="cu-ghost cu-static" x={p.mid[0]} y={p.mid[1]} />
              ))}
              {DRIFT.map((_, i) => (
                <Square key={`m${i}`} className="cu-move is-drift" />
              ))}
              <path className="cu-lasso" d="M620 470 C720 500 760 640 690 720 C620 790 470 770 440 690 C410 610 520 440 620 470 Z" fill="none" stroke="var(--terracotta)" strokeWidth="2.2" strokeDasharray="0" />
              <g className="cu-lasso-tag" transform="translate(470 760)">
                <rect x="0" y="-18" width="270" height="36" rx="18" fill="var(--terracotta)" />
                <text className="cu-tag-text" x="135" y="6" textAnchor="middle">Might need a reason to return</text>
              </g>
              <g className="cu-group-label">
                <text className="cu-label" x="770" y="350" textAnchor="end">Drifting away</text>
                <text className="cu-label-sub" x="770" y="374" textAnchor="end">Last visit: 7 weeks ago*</text>
              </g>
            </g>

            <g className="cu-shop">
              <circle className="cu-shop-ring" cx="400" cy="400" r="54" fill="none" stroke="var(--olive)" strokeWidth="1.6" />
              <circle className="cu-shop-ring" cx="400" cy="400" r="54" fill="none" stroke="var(--gold)" strokeWidth="1.4" />
              <circle cx="400" cy="400" r="54" fill="var(--olive-deep)" stroke="var(--espresso)" strokeWidth="2.4" />
              <path d="M372 386 h56 l-4 -14 h-48 z" fill="var(--gold)" stroke="var(--cream)" strokeWidth="1.6" strokeLinejoin="round" />
              <rect x="376" y="386" width="48" height="34" fill="var(--cream)" />
              <rect x="394" y="398" width="12" height="22" fill="var(--olive)" />
              <text className="cu-shop-label" x="400" y="482" textAnchor="middle">Your shop</text>
            </g>
          </svg>
          <p className="illustrative">*Illustrative customer patterns, not real data.</p>
        </div>
      </div>
    </section>
  )
}
