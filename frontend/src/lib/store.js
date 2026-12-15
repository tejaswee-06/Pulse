import { useSyncExternalStore } from 'react'

// Tiny shared UI state: which colour theme the nav should use and which scene is on screen.
let state = { theme: 'light', scene: 1 }
const listeners = new Set()

export function setUI(patch) {
  const next = { ...state, ...patch }
  if (next.theme === state.theme && next.scene === state.scene) return
  state = next
  listeners.forEach((l) => l())
}

const subscribe = (l) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export const useUI = () => useSyncExternalStore(subscribe, () => state, () => state)
