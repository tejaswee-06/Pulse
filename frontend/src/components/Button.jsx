import { useRef } from 'react'
import { gsap } from '../lib/gsap'

const Arrow = () => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 12h15M13 6l6 6-6 6" />
  </svg>
)

/** Magnetic pill button with a looping arrow on hover. */
export default function Button({ children, variant = 'solid', href, onClick, className = '', ...rest }) {
  const ref = useRef(null)
  const move = (e) => {
    if (!window.matchMedia('(pointer: fine)').matches) return
    const r = ref.current.getBoundingClientRect()
    const x = (e.clientX - (r.left + r.width / 2)) * 0.22
    const y = (e.clientY - (r.top + r.height / 2)) * 0.3
    gsap.to(ref.current, { x, y, duration: 0.5, ease: 'power3.out' })
  }
  const leave = () => gsap.to(ref.current, { x: 0, y: 0, duration: 0.8, ease: 'elastic.out(1, 0.4)' })
  const Tag = href ? 'a' : 'button'
  return (
    <Tag
      ref={ref}
      href={href}
      onClick={onClick}
      onMouseMove={move}
      onMouseLeave={leave}
      className={`btn btn--${variant} ${className}`}
      {...(Tag === 'button' ? { type: 'button' } : {})}
      {...rest}
    >
      <span className="btn__label">{children}</span>
      <span className="btn__icon" aria-hidden="true">
        <span className="btn__arrow">
          <Arrow />
        </span>
        <span className="btn__arrow btn__arrow--next">
          <Arrow />
        </span>
      </span>
    </Tag>
  )
}
