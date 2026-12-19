import type { DailyJob } from './agenda'

export type Dimension = 'track' | 'ats' | 'band'
type Counts = { total: number; responses: number; interviews: number; offers: number; both: number }
type Group = Counts & { key: string; delta: number | null }
export type Report = {
  days: number
  maturity: number
  minimum: number
  positives: number
  overall: Counts
  recent: number
  withdrawn: number
  legacy: number
  groups: Record<Dimension, Group[]>
}

export function rate(n: number, total: number) {
  return total ? ((n * 100) / total).toLocaleString('es-MX', { maximumFractionDigits: 1 }) + '%' : '—'
}

export function adjusted<T extends { job: DailyJob; category: string }>(
  rows: T[],
  groups: Group[],
  dimension: Dimension,
  strategic = false,
) {
  const deltas = new Map(groups.map((g) => [g.key, g.delta ?? 0]))
  const result = rows.map((row) => {
    const j = row.job,
      score = j.match_score
    const key =
      dimension === 'track'
        ? j.analysis.track
        : dimension === 'ats'
          ? j.ats
          : score == null
            ? null
            : score >= 85
              ? '85–100'
              : score >= 75
                ? '75–84'
                : score >= 60
                  ? '60–74'
                  : '0–59'
    const base =
      (strategic && j.analysis.priority !== null && row.category === 'ready'
        ? j.analysis.strategy?.priority
        : null) ?? j.analysis.priority
    const delta =
      key && row.category === 'ready' && j.status === 'ready_for_review' && j.analysis.decision === 'clear'
        ? (deltas.get(key) ?? 0)
        : 0
    const priority = base == null ? null : Math.max(0, Math.min(100, base + delta))
    return { ...row, base, priority, change: priority != null && base != null ? priority - base : 0 }
  })
  // Keep every position outside the ready queue unchanged.
  const ready = result
    .filter((r) => r.category === 'ready')
    .sort((a, b) => (b.priority ?? -1) - (a.priority ?? -1))
  let index = 0
  return result.map((row) => (row.category === 'ready' ? ready[index++] : row))
}
