/*
 * Abstract independent storefront — not a specific trade. Shelves hold a mix of
 * jars, loaves, folded cloth and cups so grocers, bakers, boutiques and cafés all see themselves.
 * Drawn around (0,0); ~360 wide × 330 tall.
 */
const S = { stroke: 'var(--espresso)', strokeWidth: 2.4, strokeLinejoin: 'round' }

export default function Storefront({ awning = ['var(--olive)', 'var(--cream)'], className = '' }) {
  const stripes = Array.from({ length: 8 }, (_, i) => i)
  const sw = 340 / 8
  return (
    <g className={`storefront ${className}`}>
      <ellipse className="sf-ground" cx="0" cy="134" rx="230" ry="14" fill="var(--espresso)" opacity=".14" />
      <path className="sf-ground-line" d="M-230 132 H230" stroke="var(--espresso)" strokeWidth="2.4" strokeLinecap="round" />
      {/* facade */}
      <g className="sf-facade">
        <rect x="-170" y="-142" width="340" height="274" fill="var(--cream)" {...S} />
        <rect x="-170" y="108" width="340" height="24" fill="var(--olive-deep)" {...S} />
      </g>
      {/* sign */}
      <g className="sf-sign">
        <rect x="-150" y="-182" width="300" height="42" rx="4" fill="var(--olive-deep)" {...S} />
        <circle cx="-120" cy="-161" r="6" fill="var(--gold)" />
        <rect x="-102" y="-166" width="150" height="10" rx="5" fill="var(--cream)" opacity=".9" />
        <rect x="58" y="-166" width="70" height="10" rx="5" fill="var(--sage)" opacity=".8" />
      </g>
      {/* awning */}
      <g className="sf-awning">
        {stripes.map((i) => (
          <path
            key={i}
            className="sf-stripe"
            d={`M${-170 + i * sw} -140 H${-170 + (i + 1) * sw} V-104 A${sw / 2} ${sw / 2.4} 0 0 1 ${-170 + i * sw} -104 Z`}
            fill={awning[i % 2]}
            {...S}
          />
        ))}
      </g>
      {/* arched window with shelves */}
      <g className="sf-window">
        <path d="M-150 96 V6 A60 60 0 0 1 -30 6 V96 Z" fill="var(--beige)" {...S} />
        <path d="M-150 40 H-30 M-150 72 H-30" stroke="var(--espresso)" strokeWidth="2" />
        <g className="sf-goods">
          <rect x="-138" y="18" width="14" height="22" rx="3" fill="var(--terracotta)" />
          <rect x="-120" y="24" width="14" height="16" rx="3" fill="var(--gold)" />
          <path d="M-100 40 C-102 28 -86 24 -80 28 C-72 24 -62 30 -64 40 Z" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="1.4" />
          <rect x="-56" y="20" width="16" height="20" rx="2" fill="var(--olive)" />
          <path d="M-140 72 L-130 56 L-118 72 Z" fill="var(--sage)" />
          <rect x="-112" y="54" width="22" height="18" rx="2" fill="var(--cream)" stroke="var(--espresso)" strokeWidth="1.4" />
          <rect x="-84" y="58" width="16" height="14" rx="7" fill="var(--terracotta)" />
          <rect x="-62" y="50" width="20" height="22" rx="3" fill="var(--olive-deep)" />
        </g>
      </g>
      {/* door */}
      <g className="sf-door">
        <path d="M2 108 V-8 A38 38 0 0 1 78 -8 V108 Z" fill="var(--olive)" {...S} />
        <path d="M14 96 V-4 A26 26 0 0 1 66 -4 V30 H14" fill="var(--sage)" opacity=".55" />
        <circle cx="66" cy="56" r="3.6" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="1.4" />
        <g className="sf-open">
          <path d="M28 4 L40 -12 L52 4" fill="none" stroke="var(--espresso)" strokeWidth="1.4" />
          <rect x="22" y="4" width="36" height="16" rx="3" fill="var(--gold)" stroke="var(--espresso)" strokeWidth="1.6" />
          <rect x="28" y="10" width="24" height="4" rx="2" fill="var(--espresso)" opacity=".7" />
        </g>
      </g>
      {/* side window + plant */}
      <g className="sf-side">
        <rect x="96" y="-6" width="58" height="62" rx="4" fill="var(--beige)" {...S} />
        <path d="M125 -6 V56 M96 25 H154" stroke="var(--espresso)" strokeWidth="1.8" />
        <path d="M104 108 L108 82 H142 L146 108 Z" fill="var(--terracotta)" {...S} />
        <path d="M125 82 C112 70 108 58 114 50 C122 58 126 68 125 82 C126 66 134 56 142 54 C144 66 136 76 125 82" fill="var(--olive)" stroke="var(--espresso)" strokeWidth="1.8" />
      </g>
    </g>
  )
}
