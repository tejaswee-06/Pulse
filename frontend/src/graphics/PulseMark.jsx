/** Small PULSE logo: a ring (the whole business) crossed by a heartbeat line (what's happening inside it). */
export function PulseLogo({ size = 30 }) {
  return (
    <svg className="pulse-logo" viewBox="0 0 40 40" width={size} height={size} aria-hidden="true">
      <circle cx="20" cy="20" r="16" fill="none" stroke="currentColor" strokeWidth="2.6" />
      <path
        className="pulse-logo__beat"
        d="M3 21h9l3.2-7.5 5.3 14 4-10.5 2.2 4H37"
        fill="none"
        stroke="var(--gold)"
        strokeWidth="2.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function Wordmark({ className = '' }) {
  return (
    <span className={`wordmark ${className}`}>
      <PulseLogo />
      <span className="wordmark__text">PULSE</span>
    </span>
  )
}

/** The ECG heartbeat path, reused across scenes. Width 1000, baseline y=50. */
export const BEAT_PATH =
  'M0 50 H330 L352 50 L366 34 L380 50 L398 50 L414 8 L436 92 L456 22 L472 50 L500 50 L516 40 L530 50 H1000'
