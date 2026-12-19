export const states: Record<string, string> = {
  ready_for_review: 'Listas para revisar',
  scored: 'Evaluadas',
  new: 'Nuevas',
  submitted: 'Enviadas',
  skipped: 'Omitidas',
  rejected_filter: 'Descartadas',
  all: 'Todos los estados',
}

export const geo: Record<string, string> = {
  confirmed: 'Confirmada',
  likely: 'Probable',
  uncertain: 'Incierta',
  incompatible: 'Incompatible',
}

export const bands: Record<string, string> = {
  priority: 'Afinidad máxima',
  recommended: 'Recomendada',
  review_manual: 'Revisión manual',
  stretch: 'Aspiracional',
  low: 'Baja',
}

export const tracks: Record<string, string> = {
  ai_systems: 'Sistemas de IA',
  backend_fullstack: 'Backend y full-stack',
  graphics_gpu: 'Gráficos y GPU',
}

export const SCREEN_ROUTES = [
  'jobs',
  'favorites',
  'tracking',
  'network',
  'skills',
  'market',
  'companies',
  'diagnostics',
  'calibration',
  'setup',
  'profile',
  'github',
  'discards',
] as const

export const SCREENS = new Set<string>(['today', ...SCREEN_ROUTES])

export function screenFromPath(pathname: string): string {
  const segment = pathname.replace(/^\/+|\/+$/g, '')
  return segment && SCREENS.has(segment) ? segment : 'today'
}

export function screenPath(screen: string, jobId?: number): string {
  const base = screen === 'today' ? '/' : '/' + screen
  if ((screen === 'jobs' || screen === 'favorites') && jobId) {
    return `${base}?job=${jobId}`
  }
  return base
}

export type QueueFilters = {
  status: string
  ats: string
  region: string
  tier: string
  decision: string
  min: string
  query: string
}

export const defaultFilters = (status = 'auto'): QueueFilters => ({
  status,
  ats: '',
  region: '',
  tier: '',
  decision: '',
  min: '',
  query: '',
})
