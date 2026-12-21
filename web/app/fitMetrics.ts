export type FitMetrics = {
  needs_reevaluation?: boolean
  coverage?: number | null
  initial_fit_score?: number | null
  verified_coverage?: number | null
  evidence_adjusted_fit?: number | null
  historical_verified_coverage?: number | null
  historical_evidence_adjusted_fit?: number | null
}

export const pendingRevalidation = 'Pendiente de revalidación'
export const documentConformity = {
  label: 'Conformidad documental',
  description:
    'Integridad, legibilidad y extensión; no calidad narrativa ni probabilidad de superar un ATS externo.',
}

export function fitLabels(a: FitMetrics, score: number | null) {
  const initial = a.initial_fit_score ?? score
  const verified = a.verified_coverage === undefined ? a.coverage : a.verified_coverage
  const historical = [
    a.historical_verified_coverage == null
      ? null
      : 'Cobertura histórica ' + a.historical_verified_coverage + '%',
    a.historical_evidence_adjusted_fit == null
      ? null
      : 'Afinidad ajustada histórica ' + a.historical_evidence_adjusted_fit + '/100',
  ]
    .filter(Boolean)
    .join(' · ')
  return {
    initial: initial == null ? 'Sin evaluar' : initial + '/100',
    coverage: a.needs_reevaluation ? pendingRevalidation : verified == null ? 'Sin datos' : verified + '%',
    adjusted: a.needs_reevaluation
      ? pendingRevalidation
      : a.evidence_adjusted_fit == null
        ? 'Sin datos'
        : a.evidence_adjusted_fit + '/100',
    historical: a.needs_reevaluation ? historical : '',
    warning: !a.needs_reevaluation && initial != null && initial >= 75 && (verified == null || verified < 50),
  }
}
