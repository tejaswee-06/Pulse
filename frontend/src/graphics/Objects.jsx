/*
 * Flat, print-style business objects. Every shape is drawn around (0,0) so it can be
 * moved / rotated / scaled from its own centre. A soft offset "riso" shadow gives depth
 * without any 3D.
 */
const S = { stroke: 'var(--espresso)', strokeWidth: 2.2, strokeLinejoin: 'round', strokeLinecap: 'round' }

const Shadow = ({ d, dx = 5, dy = 6 }) => <path d={d} transform={`translate(${dx} ${dy})`} fill="var(--espresso)" opacity="0.16" />

const RECEIPT = 'M-28 -40 H28 V36 L21 42 14 36 7 42 0 36 -7 42 -14 36 -21 42 -28 36 Z'
export const Receipt = () => (
  <g className="o-receipt">
    <Shadow d={RECEIPT} />
    <path d={RECEIPT} fill="var(--cream)" {...S} />
    <path d="M-17 -27 H17 M-17 -16 H6 M-17 -5 H13 M-17 6 H2" stroke="var(--sage)" strokeWidth="3.4" strokeLinecap="round" />
    <path d="M-17 21 H17" stroke="var(--terracotta)" strokeWidth="3.4" strokeLinecap="round" />
  </g>
)

const BAG = 'M-25 -12 H25 L30 40 H-30 Z'
export const Bag = ({ fill = 'var(--terracotta)' }) => (
  <g className="o-bag">
    <Shadow d={BAG} />
    <path d="M-12 -12 V-20 A12 12 0 0 1 12 -20 V-12" fill="none" {...S} strokeWidth="3" />
    <path d={BAG} fill={fill} {...S} />
    <path d="M-25.4 -6 H25.6" stroke="var(--espresso)" strokeWidth="1.6" opacity=".35" />
    <circle cx="0" cy="14" r="7.5" fill="var(--cream)" {...S} strokeWidth="1.8" />
  </g>
)

export const Coin = ({ r = 18 }) => (
  <g className="o-coin">
    <circle cx="4" cy="5" r={r} fill="var(--espresso)" opacity=".16" />
    <circle r={r} fill="var(--gold)" {...S} />
    <circle r={r * 0.66} fill="none" stroke="var(--espresso)" strokeWidth="1.6" opacity=".45" />
    <path d={`M0 ${-r * 0.36} V${r * 0.36}`} stroke="var(--espresso)" strokeWidth="2.6" strokeLinecap="round" opacity=".6" />
  </g>
)

const BODY = 'M-18 24 V4 A18 18 0 0 1 18 4 V24 Z'
export const Person = ({ fill = 'var(--olive)', head = 'var(--sage)' }) => (
  <g className="o-person">
    <Shadow d={BODY} dx={4} dy={4} />
    <path d={BODY} fill={fill} {...S} />
    <circle cx="0" cy="-17" r="10" fill={head} {...S} />
  </g>
)

const BOX = 'M-22 -18 H22 V20 H-22 Z'
export const Box = () => (
  <g className="o-box">
    <Shadow d={BOX} />
    <path d={BOX} fill="var(--sage)" {...S} />
    <path d="M-22 -18 L-14 -27 H30 L22 -18 M22 20 L30 11 V-27" fill="var(--beige)" {...S} />
    <path d="M-6 -18 V-4 L0 -8 L6 -4 V-18" fill="var(--cream)" {...S} strokeWidth="1.6" />
  </g>
)

const TAG = 'M-26 -15 H14 L28 0 L14 15 H-26 Z'
export const Tag = ({ fill = 'var(--olive)' }) => (
  <g className="o-tag">
    <Shadow d={TAG} />
    <path d={TAG} fill={fill} {...S} />
    <circle cx="13" cy="0" r="3.6" fill="var(--cream)" {...S} strokeWidth="1.6" />
    <path d="M-17 -4 H2 M-17 5 H-4" stroke="var(--cream)" strokeWidth="3" strokeLinecap="round" />
  </g>
)

const JAR = 'M-17 -14 H17 V22 A6 6 0 0 1 11 28 H-11 A6 6 0 0 1 -17 22 Z'
export const Jar = () => (
  <g className="o-jar">
    <Shadow d={JAR} />
    <path d={JAR} fill="var(--terracotta)" {...S} />
    <rect x="-13" y="-25" width="26" height="11" rx="3" fill="var(--olive-deep)" {...S} />
    <rect x="-11" y="0" width="22" height="13" rx="2" fill="var(--cream)" {...S} strokeWidth="1.6" />
  </g>
)

const LOAF = 'M-32 10 C-34 -14 -14 -22 0 -22 C14 -22 34 -14 32 10 C32 16 28 18 24 18 H-24 C-28 18 -32 16 -32 10 Z'
export const Loaf = () => (
  <g className="o-loaf">
    <Shadow d={LOAF} />
    <path d={LOAF} fill="var(--gold)" {...S} />
    <path d="M-16 -8 L-10 4 M-2 -12 L4 2 M12 -10 L17 1" stroke="var(--espresso)" strokeWidth="2" strokeLinecap="round" opacity=".55" />
  </g>
)

/** Hanger + folded garment for boutiques */
export const Garment = () => (
  <g className="o-garment">
    <Shadow d="M-22 -6 L0 -16 L22 -6 L18 26 H-18 Z" />
    <path d="M0 -24 A5 5 0 1 1 4 -20 V-16" fill="none" {...S} strokeWidth="1.8" />
    <path d="M-22 -6 L0 -16 L22 -6 L18 26 H-18 Z" fill="var(--sage)" {...S} />
    <path d="M-8 -12 L0 -2 L8 -12" fill="none" {...S} strokeWidth="1.8" />
  </g>
)

/** Coffee cup for cafés */
export const Cup = () => (
  <g className="o-cup">
    <Shadow d="M-18 -12 H18 L14 22 H-14 Z" />
    <path d="M18 -4 C30 -4 30 14 16 12" fill="none" {...S} strokeWidth="3" />
    <path d="M-18 -12 H18 L14 22 H-14 Z" fill="var(--cream)" {...S} />
    <path d="M-17 0 H17" stroke="var(--olive)" strokeWidth="5" />
    <path d="M-6 -20 C-9 -25 -3 -27 -6 -32 M4 -20 C1 -25 7 -27 4 -32" fill="none" stroke="var(--espresso)" strokeWidth="1.8" strokeLinecap="round" opacity=".5" />
  </g>
)

export const SHAPES = { receipt: Receipt, bag: Bag, coin: Coin, person: Person, box: Box, tag: Tag, jar: Jar, loaf: Loaf, garment: Garment, cup: Cup }
