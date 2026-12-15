import { useEffect, useState } from 'react'

const query = '(max-width: 767px), (max-width: 1100px) and (max-aspect-ratio: 4/5)'

/** 'portrait' for phones / tall screens, 'landscape' otherwise. Used to swap SVG compositions. */
export function useOrientation() {
  const get = () => (typeof window !== 'undefined' && window.matchMedia(query).matches ? 'portrait' : 'landscape')
  const [o, setO] = useState(get)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setO(get())
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return o
}

/** Deterministic pseudo-random so compositions are art-directed, not different on every load. */
export function seeded(seed = 7) {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return (s - 1) / 2147483646
  }
}
