import test from 'node:test'
import assert from 'node:assert/strict'
import { fitLabels, documentConformity } from '../web/app/fitMetrics.ts'

test('Métricas obsoletas nulas muestran revalidación e histórico aunque la cobertura legacy sea 100', () => {
  const labels = fitLabels({
    needs_reevaluation: true, coverage: 100, verified_coverage: null, evidence_adjusted_fit: null,
    historical_verified_coverage: 100, historical_evidence_adjusted_fit: 0,
  }, 100)
  assert.equal(labels.coverage, 'Pendiente de revalidación')
  assert.equal(labels.adjusted, labels.coverage)
  assert.equal(labels.historical, 'Cobertura histórica 100% · Afinidad ajustada histórica 0/100')
  assert.equal(labels.warning, false)
})

test('Cero vigente no se confunde con ausencia de datos', () => {
  assert.equal(fitLabels({verified_coverage: 0, evidence_adjusted_fit: 0}, 100).coverage, '0%')
  assert.equal(fitLabels({verified_coverage: null}, 100).coverage, 'Sin datos')
  assert.equal(fitLabels({needs_reevaluation: true}, null).historical, '')
})

test('Conformidad documental distingue integridad y legibilidad de probabilidad ATS', () => {
  assert.equal(documentConformity.label, 'Conformidad documental')
  assert.match(documentConformity.description, /Integridad, legibilidad y extensión/)
  assert.match(documentConformity.description, /no calidad narrativa ni probabilidad/)
})
