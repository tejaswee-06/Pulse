import { useMemo, useRef } from 'react'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { seeded } from '../lib/useOrientation'
import { setUI } from '../lib/store'
import { rippleWipe } from '../animations/transitions'
import Kinetic from '../components/Kinetic'
import SceneBg from '../components/SceneBg'

/*
 * SCENE 06 — Know what really works.
 * One group of customers splits in two: those who got the offer and a comparison group who didn't.
 * We compare both, look at the difference, then subtract what the offer cost.
 * Every number here is illustrative.
 */
const COLS = 8
const ROWS = 6
const N = COLS * ROWS
const GAP = 26
const GRID_A = [62, 86]
const GRID_B = [432, 86]
const BOUGHT_A = new Set([0, 3, 5, 8, 10, 13, 15, 18, 20, 22, 25, 27, 30, 33, 35, 38, 41, 43, 46]) // 19 of 48
const BOUGHT_B = new Set([1, 4, 9, 12, 17, 19, 24, 28, 31, 36, 39, 42, 44, 47]) // 14 of 48

// weekly sales index (illustrative)
const WEEKS = 7
const A_LINE = [40, 42, 41, 58, 66, 70, 72]
const B_LINE = [40, 41, 43, 47, 50, 51, 53]
const CH = { x0: 70, x1: 700, y0: 520, y1: 330, max: 80, min: 30 }
const px = (i) => CH.x0 + (i / (WEEKS - 1)) * (CH.x1 - CH.x0)
const py = (v) => CH.y0 - ((v - CH.min) / (CH.max - CH.min)) * (CH.y0 - CH.y1)
const line = (arr) => arr.map((v, i) => `${i ? 'L' : 'M'}${px(i).toFixed(1)} ${py(v).toFixed(1)}`).join(' ')
const gapArea = `${line(A_LINE)} ${B_LINE.map((v, i) => `L${px(WEEKS - 1 - i).toFixed(1)} ${py(B_LINE[WEEKS - 1 - i]).toFixed(1)}`).join(' ')} Z`

const EQUATION = [
  { label: 'Extra margin from the difference', value: 14200, tone: 'gold' },
  { op: '−' },
  { label: 'Cost of the offer (discounts given)', value: 6100, tone: 'terracotta' },
  { op: '=' },
  { label: 'Additional contribution after costs', value: 8100, tone: 'cream', big: true },
]
const fmt = (n) => '₹' + Math.round(n).toLocaleString('en-IN')

export default function Results() {
  const root = useRef(null)
  const scatter = useMemo(() => {
    const r = seeded(29)
    return Array.from({ length: N * 2 }, () => {
      const a = r() * Math.PI * 2
      const d = Math.sqrt(r()) * 84
      return [380 + Math.cos(a) * d, 170 + Math.sin(a) * d]
    })
  }, [])

  useScene(root, ({ q, mobile }) => {
    rippleWipe(root.current)
    const dots = q('.rs-dot')
    gsap.set(q('.rs-fill'), { scale: 0 })
    const tl = gsap.timeline({
      defaults: { ease: 'none' },
      scrollTrigger: {
        id: 'results',
        trigger: root.current,
        start: 'top top',
        end: mobile ? '+=320%' : '+=300%',
        scrub: 0.8,
        pin: true,
        anticipatePin: 1,
        onUpdate: (s) => {
          const p = s.progress
          root.current.dataset.step = p < 0.42 ? 1 : p < 0.68 ? 2 : 3
          setUI({ scene: 6, theme: 'dark' })
        },
      },
    })
    gsap.timeline({ scrollTrigger: { trigger: root.current, start: 'top 40%', toggleActions: 'play none none reverse' } })
      .fromTo(q('.rs-head .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, duration: 1.1, stagger: 0.05, ease: 'expo.out' })
      .fromTo(q('.rs-fade'), { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.8, stagger: 0.1 }, 0.3)
    tl.to({}, { duration: 0.3 }, 0)

    // one group splits into two
    dots.forEach((d, i) => {
      const [fx, fy] = [+d.dataset.x, +d.dataset.y]
      tl.fromTo(d, { x: scatter[i][0] - fx, y: scatter[i][1] - fy }, { x: 0, y: 0, duration: 1, ease: 'power3.inOut' }, 0.3 + (i % 12) * 0.012)
    })
    tl.fromTo(q('.rs-split'), { drawSVG: '50% 50%', opacity: 1 }, { drawSVG: '0% 100%', duration: 0.6 }, 0.9)
      .fromTo(q('.rs-glabel, .rs-count'), { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.4, stagger: 0.15 }, 1.1)

    // purchases light up
    tl.to(q('.rs-dot.is-bought .rs-fill'), { scale: 1, duration: 0.25, stagger: 0.035, ease: 'back.out(3)' }, 1.6)
    const counts = { a: 0, b: 0 }
    tl.to(counts, {
      a: BOUGHT_A.size,
      b: BOUGHT_B.size,
      duration: 1.2,
      onUpdate: () => {
        q('.rs-count-a')[0].textContent = Math.round(counts.a)
        q('.rs-count-b')[0].textContent = Math.round(counts.b)
      },
    }, 1.6)

    // the comparison over time
    tl.fromTo(q('.rs-axis'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 0.5 }, 2.8)
      .fromTo(q('.rs-line-a'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1 }, 3.0)
      .fromTo(q('.rs-line-b'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1 }, 3.0)
      .fromTo(q('.rs-pts > *'), { opacity: 0 }, { opacity: 1, duration: 0.1, stagger: 0.07 }, 3.0)
      .fromTo(q('.rs-marker'), { opacity: 0, y: -10 }, { opacity: 1, y: 0, duration: 0.3 }, 3.2)
      .fromTo(q('.rs-gap'), { opacity: 0 }, { opacity: 1, duration: 0.5 }, 3.8)
      .fromTo(q('.rs-brace'), { drawSVG: '50% 50%' }, { drawSVG: '0% 100%', duration: 0.4 }, 4.0)
      .fromTo(q('.rs-brace-label'), { opacity: 0, x: -10 }, { opacity: 1, x: 0, duration: 0.3 }, 4.2)

    // account for costs
    q('.eq__item').forEach((el, i) => {
      tl.fromTo(el, { opacity: 0, y: 30, scale: 0.94 }, { opacity: 1, y: 0, scale: 1, duration: 0.4, ease: 'back.out(1.6)' }, 4.5 + i * 0.2)
    })
    q('.eq__value').forEach((el) => {
      const o = { v: 0 }
      const target = +el.dataset.value
      tl.to(o, { v: target, duration: 0.8, onUpdate: () => (el.textContent = fmt(o.v)) }, 4.6)
    })
    tl.fromTo(q('.rs-caution'), { opacity: 0 }, { opacity: 1, duration: 0.4 }, 5.4).to({}, { duration: 0.6 }, 5.8)
  })

  const dotEls = []
  ;[GRID_A, GRID_B].forEach(([gx, gy], g) => {
    for (let i = 0; i < N; i++) {
      const x = gx + (i % COLS) * GAP + GAP / 2
      const y = gy + Math.floor(i / COLS) * GAP + GAP / 2
      const bought = (g ? BOUGHT_B : BOUGHT_A).has(i)
      dotEls.push(
        <g key={`${g}-${i}`} className={`rs-dot${bought ? ' is-bought' : ''}`} data-x={x} data-y={y}>
          {g === 0 ? (
            <>
              <circle cx={x} cy={y} r="8" fill="none" stroke="var(--gold)" strokeWidth="1.6" opacity=".55" />
              {bought && <circle className="rs-fill" cx={x} cy={y} r="8" fill="var(--gold)" style={{ transformOrigin: `${x}px ${y}px` }} />}
            </>
          ) : (
            <>
              <rect x={x - 7} y={y - 7} width="14" height="14" fill="none" stroke="var(--sage)" strokeWidth="1.6" opacity=".55" />
              {bought && <rect className="rs-fill" x={x - 7} y={y - 7} width="14" height="14" fill="var(--sage)" style={{ transformOrigin: `${x}px ${y}px` }} />}
            </>
          )}
        </g>
      )
    }
  })

  return (
    <section ref={root} id="results" className="scene results" data-theme="dark" data-scene="6" data-step="3">
      <SceneBg />
      <div className="results__inner">
        <div className="results__copy">
          <p className="eyebrow rs-fade">
            <span className="eyebrow__num">06</span> Know what really works
          </p>
          <Kinetic className="rs-head" parts={[{ t: "More sales don't always mean a" }, { t: 'better campaign.', em: true }]} />
          <p className="copy__body rs-fade">Understand whether your offer actually made a difference.</p>
          <ol className="rs-steps rs-fade">
            <li className="rs-step rs-step--1">
              <span>01</span>Compare both groups.
            </li>
            <li className="rs-step rs-step--2">
              <span>02</span>Understand the difference.
            </li>
            <li className="rs-step rs-step--3">
              <span>03</span>Account for costs.
            </li>
          </ol>
          <p className="rs-caution">
            A rise in sales on its own doesn&apos;t prove the offer caused it. The group that got no offer shows what would probably have happened anyway.
          </p>
        </div>

        <div className="results__visual">
          <svg viewBox="0 0 760 560" role="img" aria-label="Illustrative example: 19 of 48 customers who got the offer came back, compared with 14 of 48 who did not get it. Over seven weeks, sales for the offer group rose more than for the comparison group.">
            <defs>
              <pattern id="rs-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <path d="M0 0 V8" stroke="var(--gold)" strokeWidth="2.2" opacity=".55" />
              </pattern>
            </defs>
            <text className="rs-glabel rs-glabel--a" x={GRID_A[0] + 4} y="52">
              Got the offer
            </text>
            <text className="rs-glabel rs-glabel--b" x={GRID_B[0] + 4} y="52">
              Didn&apos;t get the offer
            </text>
            <path className="rs-split" d="M380 70 V250" stroke="var(--cream)" strokeWidth="1.4" strokeDasharray="3 6" opacity=".5" />
            {dotEls}
            <text className="rs-count" x={GRID_A[0] + 4} y="268">
              <tspan className="rs-count-a">{BOUGHT_A.size}</tspan> of {N} came back*
            </text>
            <text className="rs-count rs-count--b" x={GRID_B[0] + 4} y="268">
              <tspan className="rs-count-b">{BOUGHT_B.size}</tspan> of {N} came back*
            </text>

            <path className="rs-axis" d={`M${CH.x0} ${CH.y1 - 20} V${CH.y0} H${CH.x1 + 20}`} fill="none" stroke="var(--cream)" strokeWidth="1.4" opacity=".45" />
            <path className="rs-gap" d={gapArea} fill="url(#rs-hatch)" />
            <path className="rs-line-b" d={line(B_LINE)} fill="none" stroke="var(--sage)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
            <path className="rs-line-a" d={line(A_LINE)} fill="none" stroke="var(--gold)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
            <g className="rs-pts">
              {B_LINE.map((v, i) => (
                <rect key={`b${i}`} x={px(i) - 5} y={py(v) - 5} width="10" height="10" fill="var(--espresso)" stroke="var(--sage)" strokeWidth="2" />
              ))}
              {A_LINE.map((v, i) => (
                <circle key={`a${i}`} cx={px(i)} cy={py(v)} r="6" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="2" />
              ))}
            </g>
            <g className="rs-marker">
              <path d={`M${px(2)} ${CH.y1 - 10} V${CH.y0}`} stroke="var(--terracotta)" strokeWidth="1.6" strokeDasharray="4 5" />
              <text className="rs-mlabel" x={px(2) + 8} y={CH.y1 - 2}>
                Offer starts
              </text>
            </g>
            <path className="rs-brace" d={`M${CH.x1 + 14} ${py(A_LINE[6])} h10 V${py(B_LINE[6])} h-10`} fill="none" stroke="var(--cream)" strokeWidth="1.6" />
            <text className="rs-brace-label" x={CH.x1 + 30} y={(py(A_LINE[6]) + py(B_LINE[6])) / 2 + 5}>
              difference
            </text>
            <text className="rs-legend" x={CH.x0 + 8} y={CH.y0 + 30}>
              <tspan fill="var(--gold)">● got the offer</tspan>
              <tspan dx="18" fill="var(--sage)">■ no offer</tspan>
              <tspan dx="18" opacity=".6">weekly sales, 7 weeks*</tspan>
            </text>
          </svg>
        </div>
      </div>

      <div className="equation" aria-label="Illustrative: extra margin from the difference ₹14,200 minus cost of the offer ₹6,100 equals additional contribution after costs ₹8,100.">
        {EQUATION.map((e, i) =>
          e.op ? (
            <span key={i} className="eq__item eq__op" aria-hidden="true">
              {e.op}
            </span>
          ) : (
            <div key={i} className={`eq__item eq__card eq--${e.tone}${e.big ? ' eq--big' : ''}`} aria-hidden="true">
              <span className="eq__value" data-value={e.value}>
                {fmt(e.value)}
              </span>
              <span className="eq__label">{e.label}</span>
            </div>
          )
        )}
        <span className="eq__note" aria-hidden="true">
          *Illustrative numbers
        </span>
      </div>
    </section>
  )
}
