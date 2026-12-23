export const PAGE_IDS = ['overview', 'charts', 'battery', 'settings'] as const

export type PageId = (typeof PAGE_IDS)[number]

export const DEFAULT_PAGE: PageId = 'overview'

export function isPageId(value: string): value is PageId {
  return (PAGE_IDS as readonly string[]).includes(value)
}

/**
 * Parse a location hash into a known page id. Unknown or malformed hashes fall
 * back to the overview page.
 */
export function parseHash(hash: string): PageId {
  const trimmed = hash.trim()
  if (!trimmed.startsWith('#')) {
    return DEFAULT_PAGE
  }
  const path = trimmed.slice(1).split('?')[0]
  if (!path.startsWith('/')) {
    return DEFAULT_PAGE
  }
  const route = path.replace(/^\/+/, '').replace(/\/+$/, '')
  return isPageId(route) ? route : DEFAULT_PAGE
}

/** Canonical hash for a page. */
export function pageHash(page: PageId): string {
  return `#/${page}`
}
