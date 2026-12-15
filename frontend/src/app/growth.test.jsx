import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api, isPlanLocked, safeMessage, setSession } from './api'
import { pageOf } from './assistant/Assistant'
import { askPulse, setAssistant, useAssistant } from './assistant/store'
import { speechLang, Speaker } from './assistant/voice'
import { Locked, ScoreRing } from './growth/bits'
import { DOCK } from './Dock'

afterEach(() => { vi.unstubAllGlobals(); setSession(null) })

describe('assistant page context', () => {
  it('maps every existing page to a context the backend understands', () => {
    expect(pageOf('/app')).toBe('home')
    expect(pageOf('/app/customers')).toBe('customers')
    expect(pageOf('/app/customers/CUSTOMER_1')).toBe('customer')
    expect(pageOf('/app/payments')).toBe('payments')
    expect(pageOf('/app/campaigns')).toBe('campaigns')
    expect(pageOf('/app/campaigns/new')).toBe('campaigns')
    expect(pageOf('/app/campaigns/CMP_1')).toBe('campaign')
    expect(pageOf('/app/insights/products')).toBe('products')
    expect(pageOf('/app/settings/loyalty')).toBe('loyalty')
    expect(pageOf('/app/settings/expenses')).toBe('money')
    expect(pageOf('/app/results/CMP_1')).toBe('results')
  })
  it('sends page, advisor role and channel with each question', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ message: 'ok' }) })
    vi.stubGlobal('fetch', fetchMock)
    await api.copilotChat({ message: 'Why are payment failures increasing?', history: [], language: 'auto', page: 'payments', agent: 'ops', channel: 'voice' })
    const body = JSON.parse(fetchMock.mock.calls[0][1].body)
    expect(body).toMatchObject({ page: 'payments', agent: 'ops', channel: 'voice', language: 'auto' })
  })
  it('askPulse opens the one shared assistant with a pending question', () => {
    let snap
    function Probe() { snap = useAssistant(); return null }
    render(<Probe />)
    act(() => askPulse('What should I do today?'))
    expect(snap.open).toBe(true)
    expect(snap.pendingAsk).toBe('What should I do today?')
    act(() => setAssistant({ open: false, pendingAsk: null }))
  })
})

describe('plan gating is explained, never hidden', () => {
  it('recognises the server plan error and shows its message', () => {
    const detail = { code: 'PLAN_UPGRADE_REQUIRED', required_plan: 'GROWTH', message: 'What-if planner is part of the Growth plan.' }
    expect(isPlanLocked({ status: 403, detail })).toBe(true)
    expect(isPlanLocked({ status: 403, detail: 'nope' })).toBe(false)
    expect(safeMessage(403, detail)).toBe(detail.message)
    expect(safeMessage(429, { code: 'PLAN_LIMIT_REACHED', message: 'Limit reached.' })).toBe('Limit reached.')
    render(<MemoryRouter><Locked detail={detail} /></MemoryRouter>)
    expect(screen.getByText(detail.message)).toBeTruthy()
    expect(screen.getByRole('link').getAttribute('href')).toBe('/app/settings/plan')
  })
})

describe('growth visuals', () => {
  it('score ring announces the score in words', () => {
    render(<ScoreRing score={62} label="Business health score" />)
    expect(screen.getByRole('img', { name: 'Business health score 62 out of 100' })).toBeTruthy()
    render(<ScoreRing score={null} />)
    expect(screen.getByRole('img', { name: 'Score not available yet' })).toBeTruthy()
  })
  it('keeps the bottom dock unchanged (features live inside existing pages)', () => {
    expect(DOCK.map((d) => d.to)).toEqual(['/app', '/app/customers', '/app/campaigns', '/app/monitor', '/app/results',
      '/app/payments', '/app/insights', '/app/settings'])
  })
})

describe('voice', () => {
  it('uses Indian English and Hindi speech codes', () => {
    expect(speechLang('hi')).toBe('hi-IN')
    expect(speechLang('en')).toBe('en-IN')
  })
  it('falls back to the browser voice when the server has no ElevenLabs, and can be interrupted', async () => {
    const spoken = []
    const synth = { speak: (u) => spoken.push(u), cancel: vi.fn(), getVoices: () => [] }
    vi.stubGlobal('speechSynthesis', synth)
    vi.stubGlobal('SpeechSynthesisUtterance', function U(t) { this.text = t })
    const s = new Speaker()
    await s.speak('नमस्ते', 'hi', { server: false })
    expect(spoken[0].text).toBe('नमस्ते')
    expect(spoken[0].lang).toBe('hi-IN')
    s.stop()
    expect(synth.cancel).toHaveBeenCalled()
    expect(s.speaking).toBe(false)
  })
  it('uses the backend audio proxy when available and never sends a provider key', async () => {
    setSession({ token: 'ps_x' })
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, blob: async () => new Blob(['ID3'], { type: 'audio/mpeg' }) })
    vi.stubGlobal('fetch', fetchMock)
    const play = vi.fn().mockResolvedValue()
    vi.stubGlobal('Audio', function A() { this.play = play; this.pause = vi.fn() })
    URL.createObjectURL = () => 'blob:x'
    URL.revokeObjectURL = () => {}
    const s = new Speaker()
    await s.speak('Hello', 'en', { server: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url.pathname).toBe('/api/v1/voice/tts')
    expect(init.headers.Authorization).toBe('Bearer ps_x')
    expect(JSON.stringify(init.headers).toLowerCase()).not.toContain('xi-api-key')
    expect(play).toHaveBeenCalled()
  })
})
