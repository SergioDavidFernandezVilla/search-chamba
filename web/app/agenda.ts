import type { Application } from './metrics'

export type Strategy = {
  review: boolean
  reason: string
  score?: number | null
  priority?: number
  action?: string
  parts?: { requirements: number; scope: number; cv: number; projects: number }
  access?: number
  location?: number
}

export type DailyJob = {
  id: number
  title: string
  company: string
  status: string
  availability?: string
  ats?: string
  published_at: string | null
  first_seen_at: string
  match_score: number | null
  analysis: {
    needs_reevaluation?: boolean
    initial_fit_score?: number | null
    verified_coverage?: number | null
    evidence_adjusted_fit?: number | null
    historical_verified_coverage?: number | null
    historical_evidence_adjusted_fit?: number | null
    document_quality_score?: number | null
    visible_floor?: number
    review_floor?: number
    track?: string
    decision?: string
    priority?: number | null
    pending?: string[]
    cv_report?: { errors: string[] }
    strategy?: Strategy
  }
}

export const localDay = (date: Date) =>
  new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 10)

export function offsetDay(date: Date, days: number) {
  const copy = new Date(date)
  copy.setDate(copy.getDate() + days)
  return localDay(copy)
}

export const groups = {
  ready: 'Aplicar hoy',
  recent: 'Últimas 24 h',
  review: 'Por revisar',
  growth: 'Oportunidades de crecimiento',
  waiting: 'En preparación',
}

export function queue(jobs: DailyJob[], now: Date) {
  const result = jobs.flatMap((job) => {
    const a = job.analysis
    if (
      ['closed', 'expired'].includes(job.availability || '') ||
      !['ready_for_review', 'scored', 'new'].includes(job.status) ||
      a.decision === 'blocked'
    )
      return []
    const published = Date.parse(job.published_at || '')
    const known = Number.isFinite(published) && published <= now.getTime()
    const stamp = known ? published : Date.parse(job.first_seen_at)
    const hours = (now.getTime() - stamp) / 3600000
    const recent = hours >= 0 && hours < 24
    if (job.match_score != null && job.match_score < (a.visible_floor ?? 0)) return []
    const failed = !!a.cv_report?.errors?.length
    let category: keyof typeof groups = 'waiting'
    let reason = 'Pendiente de evaluación'
    if (job.availability && job.availability !== 'active') {
      category = 'review'
      reason = 'Revalidar vigencia'
    } else if (failed || a.decision === 'review') {
      category = 'review'
      reason = failed ? 'Corregir CV' : a.pending?.[0] || 'Verificar ubicación o requisitos'
    } else if (a.strategy?.review) {
      category = 'review'
      reason = a.strategy.reason
    } else if (a.decision === 'below') {
      if ((job.match_score ?? 0) < (a.visible_floor ?? 55)) return []
      category = (job.match_score ?? 0) >= (a.review_floor ?? 101) ? 'review' : 'growth'
      reason = 'Por debajo del umbral de preparación'
    } else if (a.decision === 'clear') {
      if (job.status === 'ready_for_review') {
        category = 'ready'
        reason = (job.match_score ?? 0) >= 85 ? 'Alta afinidad · CV listo' : 'CV listo para revisar'
      } else reason = 'Pendiente de CV'
    } else if (job.status !== 'new') {
      category = 'review'
      reason = 'Reevaluar requisitos'
    }
    return [{ job, category, reason, recent, known, stamp: Number.isFinite(stamp) ? stamp : 0 }]
  })
  return result.sort(
    (a, b) =>
      (b.job.analysis.priority ?? -1) - (a.job.analysis.priority ?? -1) ||
      (b.job.match_score ?? -1) - (a.job.match_score ?? -1) ||
      b.stamp - a.stamp ||
      a.job.id - b.job.id,
  )
}

export function agenda(apps: Application[], now: Date) {
  const today = localDay(now)
  const week = offsetDay(now, 7)
  return apps
    .flatMap((app) => {
      const last = app.events[0]
      if (['hired', 'withdrawn', 'rejected'].includes(last?.stage)) return []
      const idle = last?.recorded_at || app.submitted_at
      const suggested =
        (!last ||
          (!last.next_action &&
            ['reply', 'positive', 'screen', 'technical', 'final', 'silent'].includes(last.stage) &&
            !['Sugerencia descartada', 'Acción completada'].includes(last.note))) &&
        localDay(new Date(idle)) <= offsetDay(now, -7)
      if (!last?.next_action && !suggested) return []
      const due = last?.due || ''
      const group = suggested
        ? 'suggested'
        : !due
          ? 'undated'
          : due < today
            ? 'late'
            : due === today
              ? 'today'
              : due <= week
                ? 'upcoming'
                : 'later'
      const action = suggested ? 'Revisar si conviene contactar al reclutador' : last.next_action
      return [{ app, group, due, action, suggested }]
    })
    .sort(
      (a, b) =>
        (a.due || '9999').localeCompare(b.due || '9999') ||
        a.app.submitted_at.localeCompare(b.app.submitted_at),
    )
}

export function updateTask(item: ReturnType<typeof agenda>[number], tomorrow: string | null) {
  const last = item.app.events[0]
  return {
    stage: last?.stage || 'submitted',
    revision: last?.id || 0,
    note: tomorrow
      ? 'Programada para mañana'
      : item.suggested
        ? 'Sugerencia descartada'
        : 'Acción completada',
    next_action: tomorrow ? item.action : '',
    due: tomorrow,
  }
}
