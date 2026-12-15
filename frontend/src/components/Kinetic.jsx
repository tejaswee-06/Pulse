/**
 * Kinetic headline. Each word is wrapped in a mask so GSAP can slide it up from below.
 * `parts`: [{ t: 'Every business' }, { br: true }, { t: 'story.', em: true }]
 * em parts are set in the editorial italic serif. Screen readers get the plain sentence.
 */
export default function Kinetic({ as: Tag = 'h2', parts, className = '', chars = false, ...rest }) {
  const label = parts
    .filter((p) => !p.br)
    .map((p) => p.t)
    .join(' ')
  let i = 0
  const out = []
  parts.forEach((p, pi) => {
    if (p.br) {
      out.push(<br key={`br${pi}`} />)
      return
    }
    p.t.split(' ').forEach((w, wi) => {
      out.push(
        <span key={`${pi}-${wi}`} className={`wm${p.em ? ' is-em' : ''}${p.accent ? ' is-accent' : ''}`} aria-hidden="true">
          <span className="wi" style={{ '--i': i++ }}>
            {chars
              ? [...w].map((c, k) => (
                  <span key={k} className="ch">
                    {c}
                  </span>
                ))
              : w}
          </span>
        </span>
      )
      out.push(' ')
    })
  })
  return (
    <Tag className={`kinetic ${className}`} aria-label={label} {...rest}>
      {out}
    </Tag>
  )
}
