import { useSyncExternalStore } from 'react'

/**
 * One shared conversation for text AND voice, across every page.
 * Kept in sessionStorage so moving between pages (or refreshing) keeps the thread.
 */
const KEY = 'pulse.assistant'
let state = load()
const listeners = new Set()

function load() {
  try {
    const raw = window.sessionStorage.getItem(KEY)
    if (raw) return { ...defaults(), ...JSON.parse(raw), open: false, pendingAsk: null, busy: false }
  } catch { /* storage unavailable */ }
  return defaults()
}

function defaults() {
  return { open: false, messages: [], language: 'auto', agent: 'auto', muted: false, autoSpeak: false, pendingAsk: null, busy: false }
}

function save() {
  try {
    const { messages, language, agent, muted, autoSpeak } = state
    window.sessionStorage.setItem(KEY, JSON.stringify({ messages: messages.slice(-30), language, agent, muted, autoSpeak }))
  } catch { /* ignore */ }
}

export function setAssistant(patch) {
  state = { ...state, ...(typeof patch === 'function' ? patch(state) : patch) }
  save()
  listeners.forEach((l) => l())
}

export const useAssistant = () => useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) }, () => state, () => state)

/** Open the assistant from any card and ask a question on the merchant's behalf. */
export const askPulse = (text) => setAssistant({ open: true, pendingAsk: text })

export function resetConversation() {
  setAssistant({ messages: [] })
}
