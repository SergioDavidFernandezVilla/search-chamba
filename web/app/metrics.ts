import type { Position } from './Positioning'
export type Entry = {
  id: number
  stage: string
  recorded_at: string
  note: string
  reason: string
  next_action: string
  due: string | null
}
export type Application = {
  id: number
  title: string
  company: string
  ats: string
  track: string | null
  archived_pdf?: boolean
  cv_bullets?: string[]
  positioning?: Position
  channel?: string
  referral?: string
  archived?: number
  cv_version?: string | null
  selection: string | null
  submitted_at: string
  notes: string | null
  events: Entry[]
}
export const stages: Record<string, string> = {
  submitted: 'Enviada',
  silent: 'Sin respuesta',
  reply: 'Respuesta sin clasificar',
  positive: 'Respuesta positiva',
  screen: 'Entrevista inicial',
  technical: 'Entrevista técnica',
  final: 'Entrevista final',
  offer: 'Oferta',
  hired: 'Contratación',
  rejected: 'Rechazo',
  withdrawn: 'Retirada',
}
export const closed = ['hired', 'rejected', 'withdrawn']
export const stageOf = (a: Application) => a.events[0]?.stage ?? 'submitted'

export function summarize(rows: Application[]) {
  let positive = 0,
    rejected = 0,
    interviews = 0,
    offers = 0,
    replies = 0,
    hires = 0,
    hours = 0
  for (const a of rows) {
    const seen = new Set(a.events.map((e) => e.stage))
    if (['positive', 'screen', 'technical', 'final', 'offer', 'hired'].some((s) => seen.has(s))) positive++
    if (stageOf(a) === 'rejected') rejected++
    if (['screen', 'technical', 'final'].some((s) => seen.has(s))) interviews++
    if (seen.has('offer') || seen.has('hired')) offers++
    if (stageOf(a) === 'hired') hires++
    const first = a.events.findLast((e) => !['submitted', 'silent', 'withdrawn'].includes(e.stage))
    if (first) {
      replies++
      hours += Math.max(0, Date.parse(first.recorded_at) - Date.parse(a.submitted_at)) / 3600000
    }
  }
  const rate = (n: number) =>
    rows.length ? ((100 * n) / rows.length).toLocaleString('es-MX', { maximumFractionDigits: 1 }) + '%' : '—'
  return {
    total: rows.length,
    positive,
    rejected,
    interviews,
    offers,
    replies,
    hires,
    rate,
    delay: replies ? (hours / replies / 24).toFixed(1) + ' días' : '—',
  }
}
