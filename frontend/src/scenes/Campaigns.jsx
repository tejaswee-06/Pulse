import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { gsap } from '../lib/gsap'
import { useScene } from '../lib/useScene'
import { setUI } from '../lib/store'
import { rippleWipe } from '../animations/transitions'
import Kinetic from '../components/Kinetic'
import SceneBg from '../components/SceneBg'

/*
 * SCENE 05 — From insight to campaign.
 * The drifting group lassoed in scene 04 becomes the target. Paper layers stack into a campaign:
 * who → offer → message → preview → YOUR approval. Approval is a real, working interaction and
 * nothing is ever "sent" — PULSE is approval-first and this page is a simulation.
 */
const STEPS = ['Choose who', 'Shape the offer', 'Write the message', 'Preview it', 'Your approval']
const MESSAGE = "Hi! We've missed you at the shop. Here's 10% off your next visit — valid all week."

function Approval() {
  const [state, setState] = useState('pending')
  return (
    <div className={`paper paper--approve is-${state}`} data-cursor>
      <p className="paper__kicker">Step 05 · Your call</p>
      <p className="approve__title">
        Nothing starts without <em>your approval.</em>
      </p>
      <div className="approve__actions">
        <button type="button" className="approve__btn approve__btn--yes" onClick={() => setState('approved')} aria-pressed={state === 'approved'}>
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          </svg>
          Approve
        </button>
        <button type="button" className="approve__btn approve__btn--no" onClick={() => setState('declined')} aria-pressed={state === 'declined'}>
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
          Not now
        </button>
      </div>
      <p className="approve__status" aria-live="polite">
        {state === 'pending' && (
          <>
            <span className="approve__pulse" /> Waiting for you to decide
          </>
        )}
        {state === 'approved' && 'Approved by you. (Demo only — nothing is actually sent.)'}
        {state === 'declined' && 'Kept as a draft. You can change it any time.'}
        {state !== 'pending' && (
          <button type="button" className="approve__reset" onClick={() => setState('pending')}>
            Review again
          </button>
        )}
      </p>
      <AnimatePresence>
        {state !== 'pending' && (
          <motion.div
            key={state}
            className={`stamp stamp--${state}`}
            initial={{ scale: 2.4, opacity: 0, rotate: -24 }}
            animate={{ scale: 1, opacity: 1, rotate: -12 }}
            exit={{ scale: 0.6, opacity: 0 }}
            transition={{ type: 'spring', stiffness: 520, damping: 22 }}
            aria-hidden="true"
          >
            {state === 'approved' ? 'Approved by you' : 'Not now'}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function Campaigns() {
  const root = useRef(null)

  useScene(root, ({ q, mobile }) => {
    rippleWipe(root.current)
    const papers = q('.paper')
    const tl = gsap.timeline({
      defaults: { ease: 'none' },
      scrollTrigger: {
        trigger: root.current,
        start: 'top top',
        end: mobile ? '+=320%' : '+=300%',
        scrub: 0.8,
        pin: true,
        anticipatePin: 1,
        onUpdate: (s) => {
          root.current.dataset.step = Math.min(5, Math.max(1, Math.ceil(s.progress * 6.2 - 0.3)))
          setUI({ scene: 5, theme: 'dark' })
        },
      },
    })
    gsap.timeline({ scrollTrigger: { trigger: root.current, start: 'top 40%', toggleActions: 'play none none reverse' } })
      .fromTo(q('.cp-head .wi'), { yPercent: 115, rotate: 4 }, { yPercent: 0, rotate: 0, duration: 1.1, stagger: 0.05, ease: 'expo.out' })
      .fromTo(q('.cp-fade'), { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.8, stagger: 0.1 }, 0.3)
    tl.fromTo(q('.cp-thread'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 4.4 }, 0.6)

    papers.forEach((p, i) => {
      const at = 0.4 + i * 1
      tl.fromTo(
        p,
        { yPercent: 70 + i * 6, xPercent: i % 2 ? 30 : -30, rotation: i % 2 ? 16 : -16, opacity: 0 },
        { yPercent: 0, xPercent: 0, rotation: 0, opacity: 1, duration: 0.9, ease: 'power3.out' },
        at
      )
      if (mobile && i < papers.length - 1) tl.to(p, { scale: 0.94, y: -10, duration: 0.5, ease: 'power2.out' }, at + 1)
    })
    // the target group gathers into a cluster
    tl.fromTo(q('.tg-sq'), { x: (i) => (i % 3) * 40 - 40, y: (i) => (i % 2 ? 50 : -40), opacity: 0 }, { x: 0, y: 0, opacity: 1, stagger: 0.04, duration: 0.6, ease: 'power3.out' }, 0.7)
      .fromTo(q('.tg-lasso'), { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 0.6 }, 1.0)
      // the offer stamps its seal
      .fromTo(q('.offer__seal'), { scale: 2, rotation: -40, opacity: 0 }, { scale: 1, rotation: 0, opacity: 1, duration: 0.4, ease: 'back.out(2)' }, 1.9)
      // the message types itself
      .fromTo(q('.msg__ch'), { opacity: 0 }, { opacity: 1, stagger: 0.012, duration: 0.01 }, 2.6)
      .fromTo(q('.msg__caret'), { opacity: 1 }, { opacity: 0, duration: 0.1 }, 3.7)
      // preview rows tick in
      .fromTo(q('.pv-row'), { opacity: 0, x: -14 }, { opacity: 1, x: 0, stagger: 0.12, duration: 0.3 }, 3.7)
      .to({}, { duration: 0.8 }, 5.2)
  })

  return (
    <section ref={root} id="campaigns" className="scene campaigns" data-theme="dark" data-scene="5" data-step="5">
      <SceneBg>
        <svg className="campaigns__pattern" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
          <circle cx="1240" cy="470" r="420" fill="none" stroke="var(--sage)" strokeWidth="1" opacity=".22" />
          <circle cx="1240" cy="470" r="300" fill="none" stroke="var(--sage)" strokeWidth="1" opacity=".18" strokeDasharray="2 10" />
          <circle cx="160" cy="900" r="260" fill="var(--olive-deep)" opacity=".35" />
        </svg>
      </SceneBg>

      <div className="campaigns__inner">
        <div className="campaigns__copy">
          <p className="eyebrow cp-fade">
            <span className="eyebrow__num">05</span> From insight to campaign
          </p>
          <Kinetic className="cp-head" parts={[{ t: 'Turn what you learn into your' }, { t: 'next move.', em: true }]} />
          <p className="copy__body cp-fade">Find an opportunity. Plan an offer. Reach the customers who matter.</p>
          <ol className="cp-rail cp-fade" aria-label="Campaign steps">
            {STEPS.map((s, i) => (
              <li key={s} className={`cp-rail__item cp-rail__item--${i + 1}`}>
                <span>0{i + 1}</span>
                {s}
              </li>
            ))}
          </ol>
        </div>

        <div className="campaigns__stage">
          <svg className="cp-thread-svg" viewBox="0 0 600 640" preserveAspectRatio="none" aria-hidden="true">
            <path className="cp-thread" d="M90 90 C300 40 420 60 470 120 C520 200 200 220 140 300 C90 380 470 300 470 390 C470 470 240 470 260 560" fill="none" stroke="var(--gold)" strokeWidth="2" strokeLinecap="round" strokeDasharray="1 0" />
          </svg>

          <div className="paper paper--target">
            <p className="paper__kicker">Step 01 · Who</p>
            <svg viewBox="0 0 220 110" className="target__art" aria-hidden="true">
              <path className="tg-lasso" d="M40 55 C40 18 180 10 186 52 C192 96 60 104 40 55 Z" fill="none" stroke="var(--terracotta)" strokeWidth="2.4" strokeDasharray="5 6" />
              {[[70, 42], [96, 36], [124, 44], [150, 40], [82, 66], [110, 64], [138, 70], [160, 62], [100, 86]].map(([x, y], i) => (
                <rect key={i} className="tg-sq" x={x - 8} y={y - 8} width="16" height="16" rx="2" fill="var(--cream)" stroke="var(--terracotta)" strokeWidth="3" />
              ))}
            </svg>
            <p className="paper__title">Drifting customers</p>
            <p className="paper__meta">42 people · last visit 6+ weeks ago*</p>
          </div>

          <div className="paper paper--offer">
            <p className="paper__kicker">Step 02 · Offer</p>
            <p className="offer__big">
              10<span>%</span>
            </p>
            <p className="offer__small">off your next visit</p>
            <div className="offer__seal" aria-hidden="true">
              <span>7 days</span>
            </div>
          </div>

          <div className="paper paper--message">
            <p className="paper__kicker">Step 03 · Message</p>
            <p className="msg__bubble" aria-label={MESSAGE}>
              <span aria-hidden="true">
                {[...MESSAGE].map((c, i) => (
                  <span key={i} className="msg__ch">
                    {c}
                  </span>
                ))}
                <span className="msg__caret" />
              </span>
            </p>
          </div>

          <div className="paper paper--preview">
            <p className="paper__kicker">Step 04 · Preview</p>
            <dl>
              <div className="pv-row"><dt>Who</dt><dd>Drifting customers*</dd></div>
              <div className="pv-row"><dt>Offer</dt><dd>10% off next visit</dd></div>
              <div className="pv-row"><dt>Runs</dt><dd>7 days</dd></div>
              <div className="pv-row"><dt>Compare with</dt><dd>A similar group that gets no offer</dd></div>
            </dl>
          </div>

          <Approval />
        </div>
      </div>
      <p className="illustrative illustrative--dark">*Illustrative example. Campaigns on this page are simulated — nothing is sent.</p>
    </section>
  )
}
