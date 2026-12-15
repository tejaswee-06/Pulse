import { useRef } from 'react'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { scrollToTarget } from '../lib/scroll'
import Kinetic from '../components/Kinetic'
import Button from '../components/Button'
import Storefront from '../graphics/Storefront'
import { SHAPES } from '../graphics/Objects'
import { BEAT_PATH } from '../graphics/PulseMark'

// Floating objects around the hero disc: [shape, x, y, rotation, scale, depth, enter-from dx, dy, showOnMobile]
const FLOATERS = [
  ['receipt', 168, 236, -14, 1.15, 1.4, -300, -120, true],
  ['coin', 612, 168, 0, 1, 1.8, 200, -260, true],
  ['coin', 676, 228, 0, 0.72, 2.2, 260, -180, false],
  ['bag', 664, 630, 8, 1.15, 1.2, 320, 160, true],
  ['tag', 116, 470, -18, 1.1, 1.6, -320, 40, true],
  ['loaf', 236, 706, 6, 1, 1.1, -200, 260, false],
  ['jar', 718, 430, 10, 1, 1.9, 300, 0, false],
  ['cup', 520, 744, -6, 1, 1.5, 120, 300, true],
  ['garment', 370, 96, 4, 0.95, 1.3, 0, -300, false],
]

export default function Hero() {
  const root = useRef(null)

  useScene(root, ({ q, mobile }) => {
    // ---- 1. Opening choreography -------------------------------------------------
    const intro = gsap.timeline({ defaults: { ease: 'expo.out' }, delay: 0.15 })
    intro
      .from(q('.hero__eyebrow'), { y: 20, opacity: 0, duration: 0.9 })
      .fromTo(q('.hero__title .wi'), { yPercent: 118, rotate: 5 }, { yPercent: 0, rotate: 0, duration: 1.4, stagger: 0.08 }, 0.1)
      .from(q('.hd-disc'), { scale: 0, transformOrigin: '50% 50%', duration: 1.6, ease: 'expo.out' }, 0.2)
      .fromTo(q('.hd-ring'), { drawSVG: '50% 50%' }, { drawSVG: '0% 100%', duration: 2, stagger: 0.12, ease: 'power2.inOut' }, 0.3)
      .from(q('.hd-arc'), { scale: 0.2, opacity: 0, transformOrigin: '50% 100%', duration: 1.4 }, 0.5)
      .from(q('.sf-facade'), { scaleY: 0, transformOrigin: '50% 100%', duration: 1.1, ease: 'power4.out' }, 0.55)
      .from(q('.sf-stripe'), { yPercent: -120, opacity: 0, stagger: 0.05, duration: 0.8, ease: 'back.out(2)' }, 0.85)
      .from(q('.sf-sign'), { y: -40, opacity: 0, duration: 0.8, ease: 'back.out(2)' }, 1.0)
      .from(q('.sf-window, .sf-door, .sf-side'), { scale: 0.6, opacity: 0, transformOrigin: '50% 100%', stagger: 0.08, duration: 0.8, ease: 'back.out(1.6)' }, 1.05)
      .from(q('.sf-goods > *'), { y: -12, opacity: 0, stagger: 0.03, duration: 0.5 }, 1.3)
      .from(q('.hd-float-enter'), {
        x: (i, el) => +el.dataset.dx,
        y: (i, el) => +el.dataset.dy,
        rotation: (i) => (i % 2 ? 60 : -60),
        opacity: 0,
        duration: 1.6,
        stagger: 0.07,
        ease: 'expo.out',
      }, 0.9)
      .fromTo(q('.hero__beat path'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 1.8, ease: 'power2.inOut' }, 1.1)
      .from(q('.hero__body, .hero__ctas > *'), { y: 24, opacity: 0, stagger: 0.08, duration: 1 }, 1.0)
      .from(q('.hero__band'), { yPercent: 100, duration: 1.1, ease: 'power4.out' }, 1.3)
      .from(q('.hero__scroll'), { opacity: 0, y: 10, duration: 0.8 }, 1.7)

    // ---- 2. Idle life ---------------------------------------------------------------
    q('.hd-float').forEach((el, i) => {
      gsap.to(el, {
        y: gsap.utils.random(-14, 14),
        rotation: gsap.utils.random(-6, 6),
        duration: gsap.utils.random(2.6, 4.2),
        ease: 'sine.inOut',
        repeat: -1,
        yoyo: true,
        delay: i * 0.17,
      })
    })
    const beat = gsap.timeline({ repeat: -1, repeatDelay: 1.6, delay: 3 })
    beat.fromTo(q('.hd-beat-dot'), { opacity: 0, scale: 0.6, transformOrigin: '50% 50%' }, { opacity: 1, scale: 1, duration: 0.2 })
      .to(q('.hd-pulse'), { attr: { r: 340 }, opacity: 0, duration: 1.8, ease: 'power2.out', stagger: 0.35 }, 0)
      .set(q('.hd-pulse'), { attr: { r: 300 }, opacity: 0.55 })

    // ---- 3. Mouse parallax (desktop) -----------------------------------------------
    let onMove
    if (!mobile) {
      const layers = q('.hd-par').map((el) => ({
        x: gsap.quickTo(el, 'x', { duration: 1.1, ease: 'power3' }),
        y: gsap.quickTo(el, 'y', { duration: 1.1, ease: 'power3' }),
        d: +el.dataset.depth || 1,
      }))
      onMove = (e) => {
        const nx = e.clientX / window.innerWidth - 0.5
        const ny = e.clientY / window.innerHeight - 0.5
        layers.forEach((l) => {
          l.x(nx * 26 * l.d)
          l.y(ny * 20 * l.d)
        })
      }
      root.current.addEventListener('pointermove', onMove)
    }

    // ---- 4. Scroll begins the next transformation ----------------------------------
    // Desktop: the hero stays pinned while scene 02 slides OVER it, so the dark ripple
    // visibly spreads across the hero instead of a hard cut.
    let restoreNext
    if (!mobile) {
      const next = document.getElementById('reality')
      if (next) {
        next.style.marginTop = '-100vh'
        next.style.background = 'transparent'
        restoreNext = () => {
          next.style.marginTop = ''
          next.style.background = ''
        }
      }
    }
    const out = gsap.timeline({
      scrollTrigger: mobile
        ? { trigger: root.current, start: 'top top', end: 'bottom 30%', scrub: 0.8 }
        : { trigger: root.current, start: 'top top', end: '+=190%', scrub: 0.8, pin: true, anticipatePin: 1 },
      defaults: { ease: 'none' },
    })
    out
      .to(q('.hero__copy'), { yPercent: -18, opacity: 0, duration: 1 }, 0)
      .to(q('.hero__title .wi'), { yPercent: -60, stagger: 0.02, duration: 1 }, 0)
      .to(q('.hd-stage'), { scale: mobile ? 1.5 : 1.35, y: mobile ? -40 : 20, duration: 1 }, 0)
      .to(q('.hd-out'), {
        x: (i, el) => +el.dataset.dx * 1.4,
        y: (i, el) => +el.dataset.dy * 1.4,
        rotation: (i) => (i % 2 ? 90 : -90),
        duration: 1,
      }, 0)
      .to(q('.hd-ring'), { scale: 1.25, opacity: 0.2, transformOrigin: '50% 50%', duration: 1 }, 0)
      .to(q('.hd-float-enter'), { opacity: 0, duration: 0.4 }, 0.6)
      .to(q('.hero__band-track'), { xPercent: -18, duration: 1 }, 0)
      .to(q('.hero__scroll'), { opacity: 0, duration: 0.2 }, 0)
    // desktop: hold the finished pose while scene 02 ripples over the top
    if (!mobile) out.to({}, { duration: 1.1 })

    return () => {
      restoreNext?.()
      if (onMove) root.current?.removeEventListener('pointermove', onMove)
    }
  })

  return (
    <section ref={root} id="top" className="scene hero" data-theme="light" data-scene="1">
      <div className="scene-bg hero__bg" aria-hidden="true">
        <div className="hero__dots" />
      </div>

      <div className="hero__visual" aria-hidden="true">
        <svg className="hd-stage" viewBox="0 0 800 820" preserveAspectRatio="xMidYMid meet">
          <defs>
            <pattern id="hd-hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
              <path d="M0 0 V10" stroke="var(--olive-deep)" strokeWidth="2" opacity=".25" />
            </pattern>
          </defs>
          <circle className="hd-ring hd-ring--a" cx="400" cy="430" r="372" fill="none" stroke="var(--olive-deep)" strokeWidth="1.4" opacity=".55" />
          <g className="hd-spin">
            <circle className="hd-ring hd-ring--b" cx="400" cy="430" r="340" fill="none" stroke="var(--gold)" strokeWidth="1.6" strokeLinecap="round" />
            <circle cx="400" cy="90" r="6" fill="var(--gold)" />
          </g>
          <circle className="hd-disc" cx="400" cy="430" r="300" fill="var(--olive)" />
          <circle className="hd-pulse" cx="400" cy="430" r="300" fill="none" stroke="var(--olive)" strokeWidth="2" opacity=".55" />
          <circle className="hd-pulse" cx="400" cy="430" r="300" fill="none" stroke="var(--gold)" strokeWidth="1.5" opacity=".55" />
          <g className="hd-arc">
            <path d="M190 560 A210 210 0 0 1 610 560 Z" fill="var(--olive-deep)" opacity=".5" />
            <path d="M240 560 A160 160 0 0 1 560 560" fill="none" stroke="var(--gold)" strokeWidth="2" strokeDasharray="1 9" strokeLinecap="round" />
          </g>
          <circle cx="400" cy="430" r="300" fill="url(#hd-hatch)" opacity=".5" clipPath="inset(60% 0 0 0)" />
          <g className="hd-par" data-depth="0.4">
            <g transform="translate(400 470) scale(.9)">
              <Storefront />
            </g>
          </g>
          <g className="hd-orbit">
            <circle cx="400" cy="58" r="7" fill="var(--terracotta)" />
            <circle cx="772" cy="430" r="5" fill="var(--olive-deep)" />
            <circle cx="28" cy="430" r="5" fill="var(--gold)" />
          </g>
          {FLOATERS.map(([shape, x, y, r, s, depth, dx, dy, onMobile], i) => {
            const Shape = SHAPES[shape]
            return (
              <g key={i} className={`hd-out${onMobile ? '' : ' hide-mobile'}`} data-dx={dx} data-dy={dy}>
                <g className="hd-par" data-depth={depth}>
                  <g className="hd-float">
                    <g className="hd-float-enter" data-dx={dx} data-dy={dy}>
                      <g transform={`translate(${x} ${y}) rotate(${r}) scale(${s})`}>
                        <Shape />
                      </g>
                    </g>
                  </g>
                </g>
              </g>
            )
          })}
          <circle className="hd-beat-dot" cx="400" cy="430" r="0" />
        </svg>
      </div>

      <div className="hero__copy">
        <p className="eyebrow hero__eyebrow">
          <span className="eyebrow__dot" />
          Campaign intelligence for independent merchants
        </p>
        <Kinetic
          as="h1"
          className="hero__title"
          parts={[{ t: 'Every business' }, { br: true }, { t: 'has a' }, { t: 'story.', em: true }]}
        />
        <svg className="hero__beat" viewBox="0 0 1000 100" aria-hidden="true">
          <path d={BEAT_PATH} fill="none" stroke="var(--terracotta)" strokeWidth="5" strokeLinejoin="round" strokeLinecap="round" />
        </svg>
        <p className="hero__body">
          Every sale, every returning customer, every offer — they all tell you something. <strong>PULSE helps you see the bigger picture.</strong>
        </p>
        <div className="hero__ctas">
          <Button variant="solid" onClick={() => scrollToTarget('how')}>
            Explore PULSE
          </Button>
          <Button variant="ghost" onClick={() => scrollToTarget('reality')}>
            See how it works
          </Button>
        </div>
      </div>

      <div className="hero__scroll" aria-hidden="true">
        <span className="hero__scroll-line" />
        Scroll to see the bigger picture
      </div>

      <div className="hero__band" aria-label="Built for grocers, bakeries, sweet shops, boutiques, cafés and every independent business">
        <div className="hero__band-track" aria-hidden="true">
          {Array.from({ length: 3 }).map((_, k) => (
            <span key={k}>
              Grocers <i>✺</i> Bakeries <i>✺</i> Sweet shops <i>✺</i> Boutiques <i>✺</i> Cafés <i>✺</i> Corner stores <i>✺</i> Florists <i>✺</i> Every independent business <i>✺</i>
            </span>
          ))}
        </div>
      </div>
    </section>
  )
}
