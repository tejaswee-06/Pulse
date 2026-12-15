import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { compactRupees, PAYMENT_STATUS, pct, pp, rupees, statusOf, VERDICT } from './format'
import { api, ApiError, request, safeMessage, setSession } from './api'
import { IntervalBar, ModeBadge, PaymentChip, VerdictBadge } from './ui/kit'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  setSession(null)
})

describe('money formatting (integer paise in, display out)', () => {
  it('uses Indian digit grouping and never floats paise', () => {
    expect(rupees(12345678)).toBe('₹1,23,457') // large amounts hide paise and ROUND, never truncate
    expect(rupees(12345678, { decimals: 'always' })).toBe('₹1,23,456.78')
    expect(rupees(25441)).toBe('₹254.41')
    expect(rupees(100000)).toBe('₹1,000')
    expect(rupees(-50000)).toBe('−₹500')
    expect(rupees(null)).toBe('—')
    expect(compactRupees(17_600_000)).toBe('₹1.76 L')
    expect(pct(0.3442)).toBe('34.4%')
    expect(pp(-0.67)).toBe('−0.7 pts')
  })
})

describe('payment status display', () => {
  it('never renders PENDING, UNKNOWN or FAILED as successful', () => {
    for (const s of ['PENDING', 'UNKNOWN', 'FAILED', 'SOMETHING_NEW']) {
      expect(statusOf(s).tone).not.toBe('ok')
      expect(statusOf(s).label).not.toMatch(/success/i)
    }
    expect(statusOf('SUCCESS').tone).toBe('ok')
    render(<PaymentChip status="PENDING" />)
    expect(screen.getByText('Pending verification')).toBeTruthy()
  })
  it('covers every backend display status', () => {
    for (const s of ['PENDING', 'SUCCESS', 'FAILED', 'UNKNOWN', 'REFUNDED', 'PARTIALLY_REFUNDED', 'REVERSED']) {
      expect(PAYMENT_STATUS[s]).toBeTruthy()
    }
  })
})

describe('verdicts and labels', () => {
  it('has exactly the four decisions', () => {
    expect(Object.keys(VERDICT).sort()).toEqual(['CHANGE', 'INCONCLUSIVE', 'KEEP', 'STOP'])
    render(<VerdictBadge verdict="INCONCLUSIVE" />)
    expect(screen.getByText('Not sure yet')).toBeTruthy()
  })
  it('labels demo data clearly', () => {
    render(<ModeBadge mode="DEMO" />)
    expect(screen.getByText(/DEMO · synthetic data/)).toBeTruthy()
  })
  it('interval bar says when a value is not available instead of inventing one', () => {
    render(<IntervalBar estimate={null} low={null} high={null} />)
    expect(screen.getByText('Not available')).toBeTruthy()
  })
})

describe('api client', () => {
  it('maps errors to safe messages without leaking internals', () => {
    expect(safeMessage(500, 'Traceback: secret')).not.toMatch(/Traceback/)
    expect(safeMessage(0)).toMatch(/Cannot reach/)
    expect(safeMessage(422, [{ loc: ['body', 'upi_destination_vpa'], msg: 'Value error, Not a valid UPI ID' }]))
      .toBe('upi destination vpa: Not a valid UPI ID')
  })
  it('sends the session token as a bearer header and clears it on 401', async () => {
    setSession({ token: 'ps_abc' })
    const fetchMock = vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({ detail: 'x' }) })
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.me()).rejects.toBeInstanceOf(ApiError)
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer ps_abc')
    expect(window.sessionStorage.getItem('pulse.session')).toBeNull()
  })
  it('retries idempotent reads but never retries a POST', async () => {
    const fail = vi.fn().mockRejectedValue(new TypeError('network'))
    vi.stubGlobal('fetch', fail)
    await expect(request('/api/v1/campaigns', { method: 'POST', body: {} })).rejects.toBeInstanceOf(ApiError)
    expect(fail).toHaveBeenCalledTimes(1)
    vi.useFakeTimers()
    const p = request('/api/v1/dashboard').catch((e) => e)
    await vi.runAllTimersAsync()
    expect((await p).status).toBe(0)
    expect(fail).toHaveBeenCalledTimes(1 + 3)
    vi.useRealTimers()
  })
})
