import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react'

const read = () => location.hash.slice(1) // platform ids are plain ASCII

const subscribe = (tell: () => void) => {
  window.addEventListener('hashchange', tell)
  return () => window.removeEventListener('hashchange', tell)
}

/** Name a platform in the URL ("" for none) without a new history entry. */
export function namePlatform(id: string) {
  history.replaceState(null, '', location.pathname + location.search + (id && `#${id}`))
  window.dispatchEvent(new HashChangeEvent('hashchange'))
}

/**
 * The platform the URL names (`#sleeper`; "" when it names none), and a way back to naming none. A row is a plain link
 * to its hash, so reload and the browser's back button work.
 */
export function usePlatformHash(): [string, () => void] {
  const hash = useSyncExternalStore(subscribe, read)
  const fromOverview = useRef(false) // the entry before this one is the overview, so Back can be the browser's own

  useEffect(() => {
    const note = (e: HashChangeEvent) => {
      fromOverview.current = !!read() && !!e.oldURL && !new URL(e.oldURL).hash
    }
    window.addEventListener('hashchange', note)
    return () => window.removeEventListener('hashchange', note)
  }, [])

  const close = useCallback(() => {
    if (fromOverview.current) return history.back()
    namePlatform('')
  }, [])
  return [hash, close]
}
