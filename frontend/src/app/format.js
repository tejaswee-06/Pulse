/** Money is integer paise everywhere. Formatting only happens at the edge, for display. */

export function rupees(paise, { decimals = 'auto' } = {}) {
  if (paise === null || paise === undefined || Number.isNaN(paise)) return '—'
  const neg = paise < 0
  const abs = Math.abs(Math.round(paise))
  const frac = abs % 100
  const showFrac = decimals === 'always' || (decimals === 'auto' && frac !== 0 && abs < 100000)
  const whole = showFrac ? Math.floor(abs / 100) : Math.round(abs / 100) // round, never truncate, when hiding paise
  const s = String(whole)
  const grouped = s.length > 3 ? s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + s.slice(-3) : s
  return `${neg ? '−' : ''}₹${grouped}${showFrac ? '.' + String(frac).padStart(2, '0') : ''}`
}

export function compactRupees(paise) {
  if (paise === null || paise === undefined) return '—'
  const r = paise / 100
  const a = Math.abs(r)
  const sign = r < 0 ? '−' : ''
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(2)} Cr`
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(2)} L`
  if (a >= 1e3) return `${sign}₹${(a / 1e3).toFixed(1)}k`
  return rupees(paise)
}

export const pct = (rate, digits = 1) =>
  rate === null || rate === undefined ? '—' : `${(rate * 100).toFixed(digits)}%`

export const pp = (v, digits = 1) =>
  v === null || v === undefined ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)} pts`

export function num(v, digits = 0) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return Number(v).toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
}

export function when(iso, { time = true } = {}) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-IN', {
    day: 'numeric', month: 'short', year: time ? undefined : 'numeric',
    ...(time ? { hour: '2-digit', minute: '2-digit' } : {}), timeZone: 'Asia/Kolkata',
  })
}

/** Payment status shown to merchants. PENDING is never shown as success. */
export const PAYMENT_STATUS = {
  SUCCESS: { label: 'Successful', tone: 'ok' },
  PENDING: { label: 'Pending verification', tone: 'wait' },
  FAILED: { label: 'Failed', tone: 'bad' },
  UNKNOWN: { label: 'Unknown — checking', tone: 'wait' },
  REFUNDED: { label: 'Refunded', tone: 'muted' },
  PARTIALLY_REFUNDED: { label: 'Partly refunded', tone: 'muted' },
  REVERSED: { label: 'Reversed', tone: 'muted' },
}

export const statusOf = (s) => PAYMENT_STATUS[s] || { label: 'Unknown — checking', tone: 'wait' }

export const SEGMENT_LABEL = {
  REGULAR: 'Regular customers',
  OCCASIONAL: 'Occasional customers',
  LAPSED: 'Stopped visiting',
  NO_PURCHASE_HISTORY: 'Not bought yet',
  REGULAR_CUSTOMER: 'Regular',
  OCCASIONAL_CUSTOMER: 'Occasional',
  REACTIVATED: 'Came back (were lapsed)',
  NEW_TO_OBSERVED_HISTORY: 'New to your records',
  GUEST_UNMATCHED: 'Unmatched',
  OTHER: 'Other',
}

export const VERDICT = {
  KEEP: { label: 'Keep it', tone: 'ok', line: 'It earned more than it cost.' },
  CHANGE: { label: 'Change it', tone: 'warn', line: 'Customers responded, but it is not paying for itself.' },
  STOP: { label: 'Stop it', tone: 'bad', line: 'No extra customers, and it cost money.' },
  INCONCLUSIVE: { label: 'Not sure yet', tone: 'muted', line: 'The evidence is not strong enough to decide.' },
}

export const humanCode = (code) =>
  String(code || '')
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/^\w/, (c) => c.toUpperCase())
