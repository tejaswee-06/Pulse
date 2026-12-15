/** Section background that ripples in (see animations/transitions.js → rippleWipe). */
export default function SceneBg({ children }) {
  return (
    <>
      <div className="scene-bg" aria-hidden="true">
        {children}
      </div>
      <svg className="wipe-rings" aria-hidden="true">
        <circle className="wipe-ring" cx="50%" cy="0" r="0" />
        <circle className="wipe-ring wipe-ring--2" cx="50%" cy="0" r="0" />
      </svg>
    </>
  )
}
