/**
 * Typed-by-convention API client for the PULSE FastAPI backend.
 * The backend is the source of truth for every number; this client never computes business figures.
 */
const BASE = (import.meta.env?.VITE_API_URL ?? '').replace(/\/$/, '')

let session = null // { token?: string, apiKey?: string }
const KEY = 'pulse.session'

function storage() {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

export function loadSession() {
  try {
    const raw = storage()?.getItem(KEY)
    session = raw ? JSON.parse(raw) : null
  } catch {
    session = null
  }
  return session
}

export function setSession(next) {
  session = next
  try {
    if (next) storage()?.setItem(KEY, JSON.stringify(next))
    else storage()?.removeItem(KEY)
  } catch {
    /* storage unavailable: keep in memory only */
  }
}

export class ApiError extends Error {
  constructor(status, message, detail) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

/** Human-safe message: never leaks stack traces or raw server internals. */
export function safeMessage(status, detail) {
  if (status === 0) return 'Cannot reach the PULSE server. Check your connection and try again.'
  if (status === 401) return 'Your session has ended. Please sign in again.'
  // Structured, merchant-safe server messages (plan limits, reward rules, voice availability).
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.message === 'string' && status < 500) return detail.message
  if (status === 403) return typeof detail === 'string' ? detail : 'You do not have permission to do this.'
  if (status === 404) return typeof detail === 'string' ? detail : 'Not found.'
  if (status === 429) return 'Too many attempts. Please wait a few minutes.'
  if (status >= 500) return 'Something went wrong on the server. Please try again.'
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail[0]?.msg) {
    const d = detail[0]
    const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : ''
    return `${field ? field.replace(/_/g, ' ') + ': ' : ''}${d.msg.replace(/^Value error, /, '')}`
  }
  return 'Request failed.'
}

/** True when the server refused because the shop's plan does not include a feature. */
export const isPlanLocked = (err) => err?.status === 403 && err?.detail?.code === 'PLAN_UPGRADE_REQUIRED'

export async function request(path, { method = 'GET', body, query, signal, retries, extraHeaders } = {}) {
  const url = new URL(BASE + path, window.location.origin)
  if (query) {
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v)
  }
  const headers = { Accept: 'application/json', ...(extraHeaders || {}) }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (session?.token) headers.Authorization = `Bearer ${session.token}`
  else if (session?.apiKey) headers['X-Pulse-Api-Key'] = session.apiKey
  const attempts = retries ?? (method === 'GET' ? 2 : 0) // only idempotent reads are retried
  for (let i = 0; ; i++) {
    let res
    try {
      res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal })
    } catch (e) {
      if (e?.name === 'AbortError') throw e
      if (i < attempts) {
        await new Promise((r) => setTimeout(r, 400 * 2 ** i))
        continue
      }
      throw new ApiError(0, safeMessage(0))
    }
    if (res.status >= 500 && i < attempts) {
      await new Promise((r) => setTimeout(r, 400 * 2 ** i))
      continue
    }
    let data = null
    try {
      data = await res.json()
    } catch {
      data = null
    }
    if (!res.ok) {
      if (res.status === 401) setSession(null)
      throw new ApiError(res.status, safeMessage(res.status, data?.detail), data?.detail)
    }
    return data
  }
}

/** Audio from the backend voice proxy (ElevenLabs). Resolves to a Blob, or null when server voice is unavailable. */
export async function requestAudio(path, body, signal) {
  const url = new URL(BASE + path, window.location.origin)
  const headers = { Accept: 'audio/mpeg', 'Content-Type': 'application/json' }
  if (session?.token) headers.Authorization = `Bearer ${session.token}`
  else if (session?.apiKey) headers['X-Pulse-Api-Key'] = session.apiKey
  try {
    const res = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body), signal })
    if (!res.ok) return null
    return await res.blob()
  } catch (e) {
    if (e?.name === 'AbortError') throw e
    return null
  }
}

export async function uploadAudio(blob, language) {
  const url = new URL(BASE + '/api/v1/voice/stt', window.location.origin)
  const headers = { Accept: 'application/json' }
  if (session?.token) headers.Authorization = `Bearer ${session.token}`
  else if (session?.apiKey) headers['X-Pulse-Api-Key'] = session.apiKey
  const body = new FormData()
  body.append('file', blob, 'speech.webm')
  body.append('language', language || 'auto')
  const res = await fetch(url, { method: 'POST', headers, body })
  let data = null
  try { data = await res.json() } catch { data = null }
  if (!res.ok) throw new ApiError(res.status, safeMessage(res.status, data?.detail), data?.detail)
  return data
}

const INTERNAL_KEY = 'pulse.internal'
export const internalToken = {
  get: () => { try { return window.sessionStorage.getItem(INTERNAL_KEY) } catch { return null } },
  set: (t) => { try { t ? window.sessionStorage.setItem(INTERNAL_KEY, t) : window.sessionStorage.removeItem(INTERNAL_KEY) } catch { /* memory only */ } },
}
const internal = (path, query) => request(path, { query, extraHeaders: { 'X-Pulse-Internal-Token': internalToken.get() || '' } })

export const api = {
  copilotChat: (body) => request('/api/v1/copilot/chat', { method: 'POST', body }),
  copilotDraft: (body) => request('/api/v1/copilot/drafts', { method: 'POST', body }),
  copilotRewardDraft: (body) => request('/api/v1/copilot/reward-drafts', { method: 'POST', body }),
  voiceConfig: () => request('/api/v1/voice/config'),
  growthOverview: () => request('/api/v1/growth/overview'),
  growthScore: () => request('/api/v1/growth/score'),
  growthWarnings: () => request('/api/v1/growth/warnings'),
  growthLeaks: () => request('/api/v1/growth/leaks'),
  simulate: (q) => request('/api/v1/growth/simulate', { query: q }),
  simulateCompare: (q) => request('/api/v1/growth/simulate/compare', { query: q }),
  budgetPlan: (q) => request('/api/v1/growth/budget', { query: q }),
  cannibalisation: () => request('/api/v1/growth/cannibalisation'),
  demand: (q) => request('/api/v1/growth/demand', { query: q }),
  peakHours: () => request('/api/v1/growth/peak-hours'),
  margin: (month) => request('/api/v1/growth/margin', { query: { month } }),
  saveExpenses: (body) => request('/api/v1/growth/expenses', { method: 'PUT', body }),
  clv: () => request('/api/v1/growth/clv'),
  customerAnalytics: () => request('/api/v1/growth/customers/analytics'),
  paymentAnalytics: (q) => request('/api/v1/growth/payments/analytics', { query: q }),
  brief: (agent) => request(`/api/v1/growth/briefs/${agent}`),
  adCopy: (body) => request('/api/v1/growth/ad-copy', { method: 'POST', body }),
  channels: () => request('/api/v1/growth/channels'),
  capabilities: () => request('/api/v1/integrations/paytm-capabilities'),
  loyalty: () => request('/api/v1/loyalty'),
  saveLoyaltyProgram: (body) => request('/api/v1/loyalty/program', { method: 'PUT', body }),
  createRewardOffer: (body) => request('/api/v1/loyalty/offers', { method: 'POST', body }),
  setRewardStatus: (id, status) => request(`/api/v1/loyalty/offers/${id}/status`, { method: 'POST', body: { status } }),
  loyaltyCustomer: (key) => request(`/api/v1/loyalty/customers/${encodeURIComponent(key)}`),
  redeemPoints: (body) => request('/api/v1/loyalty/redeem', { method: 'POST', body }),
  subscription: () => request('/api/v1/subscription'),
  changePlan: (plan) => request('/api/v1/subscription/change', { method: 'POST', body: { plan } }),
  cancelPlan: (resume = false) => request('/api/v1/subscription/cancel', { method: 'POST', body: { resume } }),
  referrals: () => request('/api/v1/referrals'),
  approveReferral: (id) => request(`/api/v1/referrals/${id}/approve`, { method: 'POST' }),
  network: () => request('/api/v1/network'),
  saveNetworkProfile: (body) => request('/api/v1/network/profile', { method: 'PUT', body }),
  proposePartnership: (body) => request('/api/v1/network/partnerships', { method: 'POST', body }),
  setPartnershipStatus: (id, status) => request(`/api/v1/network/partnerships/${id}/status`, { method: 'POST', body: { status } }),
  internalSession: () => request('/api/v1/demo/internal-session', { method: 'POST' }),
  internalGeo: (q) => internal('/api/v1/internal/geo', q),
  internalFieldSales: (q) => internal('/api/v1/internal/field-sales', q),
  internalMonetisation: () => internal('/api/v1/internal/monetisation'),
  internalCapabilities: () => internal('/api/v1/internal/capabilities'),
  config: () => request('/api/v1/config/public'),
  demoScenarios: () => request('/api/v1/demo/scenarios'),
  demoReset: () => request('/api/v1/demo/reset', { method: 'POST' }),
  demoSession: (scenario) => request('/api/v1/demo/session', { method: 'POST', body: { scenario } }),
  demoAdvance: (id) => request(`/api/v1/demo/campaigns/${id}/advance`, { method: 'POST' }),
  demoSimulatePayment: (body) => request('/api/v1/demo/payments/simulate', { method: 'POST', body }),
  demoVerifyPayment: (id) => request(`/api/v1/demo/payments/${id}/verify`, { method: 'POST' }),
  register: (body) => request('/api/v1/auth/register', { method: 'POST', body }),
  login: (body) => request('/api/v1/auth/login', { method: 'POST', body }),
  logout: () => request('/api/v1/auth/logout', { method: 'POST' }),
  me: () => request('/api/v1/auth/me'),
  settings: () => request('/api/v1/settings'),
  saveSettings: (body) => request('/api/v1/settings', { method: 'PUT', body }),
  dashboard: (q) => request('/api/v1/dashboard', { query: q }),
  customers: (q) => request('/api/v1/customers', { query: q }),
  products: () => request('/api/v1/products/insights'),
  recommendations: () => request('/api/v1/recommendations'),
  campaigns: () => request('/api/v1/campaigns'),
  campaign: (id) => request(`/api/v1/campaigns/${id}`),
  createCampaign: (body) => request('/api/v1/campaigns', { method: 'POST', body }),
  patchCampaign: (id, body) => request(`/api/v1/campaigns/${id}`, { method: 'PATCH', body }),
  preflight: (id) => request(`/api/v1/campaigns/${id}/preflight`, { method: 'POST' }),
  approve: (id) => request(`/api/v1/campaigns/${id}/approve`, { method: 'POST', body: { confirm: true } }),
  launch: (id) => request(`/api/v1/campaigns/${id}/launch`, { method: 'POST' }),
  monitor: (id) => request(`/api/v1/campaigns/${id}/monitor`),
  complete: (id) => request(`/api/v1/campaigns/${id}/complete`, { method: 'POST' }),
  results: (id) => request(`/api/v1/campaigns/${id}/results`),
  explain: (id, language) => request(`/api/v1/campaigns/${id}/explain`, { query: { language } }),
  payments: (q) => request('/api/v1/payments', { query: q }),
  createOrder: (body) => request('/api/v1/payments/create-order', { method: 'POST', body }),
  orderStatus: (id) => request(`/api/v1/payments/orders/${id}`),
  verifyOrder: (id) => request(`/api/v1/payments/orders/${id}/verify`, { method: 'POST' }),
  streamToken: () => request('/api/v1/payments/stream-token', { method: 'POST' }),
  audit: () => request('/api/v1/audit'),
  insights: () => request('/api/v1/insights'),
  insight: (id) => request(`/api/v1/insights/${encodeURIComponent(id)}`),
  movement: () => request('/api/v1/customers/movement'),
  campaignImpact: (campaignId) => request('/api/v1/customers/campaign-impact', { query: { campaign_id: campaignId } }),
  customerProfile: (key) => request(`/api/v1/customers/${encodeURIComponent(key)}/profile`),
  paymentsOverview: (q) => request('/api/v1/payments/overview', { query: q }),
  uploadPaytmCsv: async (file) => {
    const url = new URL(BASE + '/api/v1/connectors/paytm-csv', window.location.origin)
    const headers = { Accept: 'application/json' }
    if (session?.token) headers.Authorization = `Bearer ${session.token}`
    else if (session?.apiKey) headers['X-Pulse-Api-Key'] = session.apiKey
    const body = new FormData()
    body.append('file', file)
    const res = await fetch(url, { method: 'POST', headers, body })
    let data = null
    try { data = await res.json() } catch { data = null }
    if (!res.ok) throw new ApiError(res.status, safeMessage(res.status, data?.detail), data?.detail)
    return data
  },
}

/**
 * Live payment updates: SSE with a short-lived token, falling back to polling.
 * onEvent is called for every server event; it never receives a "success" the backend did not verify.
 */
export function subscribePayments(onEvent, { pollMs = 15000 } = {}) {
  let es = null
  let timer = null
  let closed = false
  const poll = () => {
    if (closed) return
    onEvent({ type: 'poll' })
    timer = setTimeout(poll, pollMs)
  }
  const start = async () => {
    try {
      if (typeof EventSource === 'undefined') throw new Error('no-sse')
      const { stream_token } = await api.streamToken()
      if (closed) return
      es = new EventSource(`${BASE}/api/v1/payments/stream?stream_token=${encodeURIComponent(stream_token)}`)
      es.onopen = () => onEvent({ type: 'open' })
      es.addEventListener('ready', () => onEvent({ type: 'open' }))
      es.onmessage = (m) => onEvent({ type: 'message', data: m.data })
      es.addEventListener('payment.updated', (m) => onEvent({ type: 'payment', data: m.data }))
      es.onerror = () => {
        es?.close()
        es = null
        if (!closed && !timer) poll()
      }
      timer = setTimeout(poll, pollMs * 2) // belt and braces: periodic refresh even with SSE
    } catch {
      poll()
    }
  }
  start()
  return () => {
    closed = true
    es?.close()
    clearTimeout(timer)
  }
}
