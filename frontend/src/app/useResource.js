import { useCallback, useEffect, useRef, useState } from 'react'

/** Load data with loading / error / empty states and a manual reload. Stale responses are ignored. */
export function useResource(loader, deps = [], { enabled = true } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: enabled })
  const seq = useRef(0)
  const run = useCallback(async () => {
    if (!enabled) return
    const id = ++seq.current
    setState((s) => ({ ...s, loading: true, error: null }))
    try {
      const data = await loader()
      if (id === seq.current) setState({ data, error: null, loading: false })
    } catch (error) {
      if (id === seq.current) setState((s) => ({ data: s.data, error, loading: false }))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, ...deps])
  useEffect(() => {
    run()
  }, [run])
  return { ...state, reload: run }
}
