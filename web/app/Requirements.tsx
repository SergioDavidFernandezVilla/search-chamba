const relations: Record<string, string> = {
  concept: 'Concepto relacionado',
  technology: 'Tecnología compatible',
  keyword: 'Coincidencia textual',
  partial: 'Respaldo parcial',
  unsupported: 'Sin respaldo suficiente',
}
export const decisions: Record<string, string> = {
  clear: 'Apta para preparar CV',
  review: 'Revisión necesaria',
  blocked: 'Con impedimentos',
  below: 'Bajo el umbral',
}
const kinds: Record<string, string> = {
  mandatory: 'Obligatorio',
  preferred: 'Deseable',
  contract: 'Contractual',
  learnable: 'Aprendible',
}
const statuses: Record<string, string> = {
  met: 'Con evidencia',
  equivalent: 'Equivalente',
  missing: 'Faltante',
  unknown: 'Por verificar',
}
export type Assessment = {
  needs_reevaluation?: boolean
  decision?: string
  priority?: number | null
  coverage?: number | null
  initial_fit_score?: number | null
  verified_coverage?: number | null
  evidence_adjusted_fit?: number | null
  historical_verified_coverage?: number | null
  historical_evidence_adjusted_fit?: number | null
  document_quality_score?: number | null
  requires_review?: boolean
  threshold?: number
  freshness?: number
  blockers?: string[]
  pending?: string[]
  requirements?: {
    name: string
    kind: string
    status: string
    quote: string
    reviewed_at?: string
    quote_verified?: boolean
    evidence_relation?: string
    explanation: string
    evidence_ids: string[]
  }[]
}

export function FitSummary({ a, score }: { a: Assessment; score: number | null }) {
  const initial = a.initial_fit_score ?? score
  const verified = a.verified_coverage === undefined ? a.coverage : a.verified_coverage
  if (a.needs_reevaluation) {
    return (
      <span className="flex flex-col gap-1">
        <small>Afinidad inicial {initial ?? '—'}/100</small>
        <small className="flags">Pendiente de revalidación</small>
      </span>
    )
  }
  return (
    <span className="flex flex-col gap-1">
      <small>Afinidad inicial {initial ?? '—'}/100</small>
      <small>Cobertura verificada {verified == null ? '—' : verified + '%'}</small>
      <small>Afinidad ajustada {a.evidence_adjusted_fit ?? '—'}/100</small>
      {initial != null && initial >= 75 && (verified == null || verified < 50) && (
        <small className="flags">Afinidad alta, evidencia insuficiente</small>
      )}
    </span>
  )
}

export function Requirements({ a }: { a: Assessment }) {
  if (!a.decision) return null
  const coverage = a.coverage == null ? 'Sin datos' : a.coverage + '%'
  const coverageLabel = a.needs_reevaluation ? 'Pendiente de revalidación' : coverage
  return (
    <div className="requirements">
      <h3>
        {decisions[a.decision]}
        {a.priority != null && ' · Prioridad ' + a.priority + '/100'}
      </h3>
      <p>Cobertura técnica con evidencia · {coverageLabel}</p>
      {!!a.blockers?.length && <p className="flags">Impedimentos · {a.blockers.join(' · ')}</p>}
      {!!a.pending?.length && <p>Por verificar · {a.pending.join(' · ')}</p>}
      {a.decision === 'below' && <p>Se requieren {a.threshold} puntos de afinidad.</p>}
      <details>
        <summary>Cómo se calcula la prioridad</summary>
        <p>
          70% afinidad técnica, 20% cobertura ponderada (obligatorio ×4, deseable ×2, aprendible ×1) y hasta
          10 puntos por antigüedad (+{a.freshness}). Requiere al menos {a.threshold} de afinidad, ubicación
          confirmada o probable y ningún requisito crítico pendiente. No estima la probabilidad de
          contratación.
        </p>
      </details>
      {a.requirements?.map((r, i) => (
        <article key={i}>
          <small>
            {kinds[r.kind]} ·{' '}
            {r.reviewed_at
              ? r.status === 'met'
                ? 'Confirmado manualmente'
                : statuses[r.status] + ' · Manual'
              : statuses[r.status]}
          </small>
          <strong>{r.name}</strong>
          {r.quote ? <blockquote>“{r.quote}”</blockquote> : <p>Sin cita verificable en el anuncio.</p>}
          {!r.reviewed_at && <p>{r.explanation}</p>}
          {!r.reviewed_at && r.evidence_relation && (
            <small>Relación con la evidencia · {relations[r.evidence_relation]}</small>
          )}
          {!!r.evidence_ids.length && <small>Logros · {r.evidence_ids.join(', ')}</small>}
        </article>
      ))}
    </div>
  )
}
