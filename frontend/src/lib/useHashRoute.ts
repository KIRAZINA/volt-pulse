import { useCallback, useEffect, useState } from 'react'

import { DEFAULT_PAGE, pageHash, parseHash, type PageId } from './routing'

function currentHashPage(): PageId {
  if (typeof window === 'undefined') {
    return DEFAULT_PAGE
  }
  return parseHash(window.location.hash)
}

export function useHashRoute(): {
  page: PageId
  navigate: (page: PageId) => void
} {
  const [page, setPage] = useState<PageId>(() => currentHashPage())

  useEffect(() => {
    if (typeof window === 'undefined') {
      return
    }
    const sync = () => {
      const next = parseHash(window.location.hash)
      if (window.location.hash !== pageHash(next)) {
        const url = `${window.location.pathname}${window.location.search}${pageHash(next)}`
        window.history.replaceState(null, '', url)
      }
      setPage(next)
    }
    sync()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  const navigate = useCallback((next: PageId) => {
    setPage(next)
    if (typeof window === 'undefined') {
      return
    }
    const nextHash = pageHash(next)
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash
    }
  }, [])

  return { page, navigate }
}
