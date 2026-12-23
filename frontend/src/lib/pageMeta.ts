import type { MessageKey } from './i18n'
import type { PageId } from './routing'

export const PAGE_TITLE_KEYS: Record<PageId, MessageKey> = {
  overview: 'page.overview.title',
  charts: 'page.charts.title',
  battery: 'page.battery.title',
  settings: 'page.settings.title',
}

export const PAGE_DESCRIPTION_KEYS: Record<PageId, MessageKey> = {
  overview: 'page.overview.description',
  charts: 'page.charts.description',
  battery: 'page.battery.description',
  settings: 'page.settings.description',
}
