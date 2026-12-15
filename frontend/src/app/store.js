import { useSyncExternalStore } from 'react'

// Shared merchant-app state: who is signed in, which campaign is in focus, language and a refresh tick.
let state = { me: null, campaignId: null, language: 'en', tick: 0, prefill: null, toast: null }
const listeners = new Set()

export function setApp(patch) {
  state = { ...state, ...(typeof patch === 'function' ? patch(state) : patch) }
  listeners.forEach((l) => l())
}

export const refreshAll = () => setApp((s) => ({ tick: s.tick + 1 }))
export const toast = (text, tone = 'info') => setApp({ toast: { text, tone, id: Date.now() } })

const subscribe = (l) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export const useApp = () => useSyncExternalStore(subscribe, () => state, () => state)
