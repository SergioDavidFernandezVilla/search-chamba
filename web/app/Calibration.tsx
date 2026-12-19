import { useEffect, useState } from 'react'
import { request } from './api'
import { Insights, type Report } from './Insights'

const stages: Record<string, string> = {
  prefilter: 'Prefiltrado',
  technical: 'Afinidad técnica',
  eligibility: 'Elegibilidad',
  validation: 'Validación independiente',
}
const questions: Record<string, string> = {
  prefilter: '¿Debería pasar a evaluación técnica?',
  validation: '¿Encaja con tu experiencia técnica, sin considerar la ubicación?',
  technical: '¿Encaja con tu experiencia técnica, sin considerar la ubicación?',
  eligibility: '¿Puedes trabajar en remoto desde tu país según el anuncio?',
  field: '¿Encaja con tu experiencia técnica, sin considerar la ubicación?',
  ranking: '¿Dedicarías tiempo a postularte a esta vacante hoy?',
}
type Metrics = {
  n: number
  tp: number
  fn: number[]
  fp: number[]
  precision: number | null
  recall: number | null
  precision_at_10: number | null
  ndcg_at_10: number | null
}
type Period = { limit: number | null; spent: number; held: number; unknown: number }
type Provider = {
  provider: string
  model: string
  attempted: number
  errors: number
  p50: number | null
  p95: number | null
  cost_per_success: number | null
}
type Data = {
  rank_trials: { name: string; top: number; ndcg: number }[]
  insights: Report | null
  calibration: {
    suggested: number
    current: number
    precision: number | null
    recall: number | null
    fp: number
    fn: number
    n: number
  } | null
  sets: { name: string; context: string; created_at?: string }[]
  case?: {
    id: number
    title: string
    location: string
    description: string
    revision: number
    label: boolean | number | null
  }
  reasons: { reason: string; total: number; reviewed: number; missed: number }[]
  acceptance: string
  coverage: number
  upcoming: number | null
  index: number
  total: number
  metrics: Metrics
  thresholds: number[]
  comparisons: {
    providers: Provider[]
    base: string
    name: string
    prompt: boolean
    before: Metrics
    after: Metrics
    drops: string[]
    status: string
    costs: (number | null)[]
  }[]
  usage: {
    attempts: number
    successful: number
    priced_usd: number | null
    unknown: number
    hits: number
    opportunities: number
    cost_per_opportunity: number | null
    budgets: { daily: Period; monthly: Period }
  }
}
const pct = (v: number | null) => (v == null ? '—' : (100 * v).toFixed(1) + ' %')
const usd = (v: number | null) => (v == null ? '—' : '$' + v.toFixed(6))
function PeriodLine({ title, value: v }: { title: string; value: Period }) {
  return (
    <p>
      {title} · {usd(v.spent)} de {v.limit == null ? 'presupuesto sin límite' : usd(v.limit)} · {usd(v.held)}{' '}
      reservados · {v.unknown} sin tarifa
    </p>
  )
}
export default function Calibration({
  initial,
  openJob,
}: {
  initial: string
  openJob: (id: number) => void
}) {
  const [data, set] = useState<Data>(),
    [name, select] = useState(initial),
    [busy, lock] = useState(true),
    [error, fail] = useState('')
  async function load(target: string, index?: number) {
    const result = await request(
      '/calibration?name=' + encodeURIComponent(target) + (index == null ? '' : '&index=' + index),
    )
    select(target)
    set(result)
  }
  async function run(action: () => Promise<void>) {
    lock(true)
    fail('')
    try {
      await action()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      lock(false)
    }
  }
  useEffect(() => {
    run(() => load(initial))
  }, [initial])
  const stage = name.split('-')[0],
    c = data?.case,
    m = data?.metrics,
    u = data?.usage
  function labelCase(label: boolean) {
    if (!c || busy) return
    run(async () => {
      await request('/calibration/' + name + '/' + c.id, 'PUT', { label, revision: c.revision })
      await load(name)
    })
  }
  useEffect(() => {
    function key(event: KeyboardEvent) {
      if (
        !c ||
        !data ||
        busy ||
        event.repeat ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        (event.target as HTMLElement)?.closest('input,select,textarea,[contenteditable]')
      )
        return
      const k = event.key.toLowerCase()
      if (k === 's' || k === 'n') labelCase(k === 's')
      if (k === 'p' && data.upcoming != null) run(() => load(name, data.upcoming!))
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  function exportReport() {
    if (!data) return
    const { case: _posting, ...summary } = data
    const url = URL.createObjectURL(
      new Blob([JSON.stringify({ name, generated: new Date().toISOString(), ...summary }, null, 2)], {
        type: 'application/json',
      }),
    )
    const link = document.createElement('a')
    link.href = url
    link.download = 'calibracion-' + name + '.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <div className="calibrate daily">
      <h2>Calibración</h2>
      <p>Las etiquetas se guardan localmente. No cambian las vacantes ni ejecutan IA.</p>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Actualizando…</p>}
      {data && u && m && (
        <>
          <section>
            <h3>Muestras de revisión</h3>
            {name && (
              <button disabled={busy} onClick={() => run(() => load(''))}>
                Resumen de fuentes y duplicados
              </button>
            )}
            {data.sets.some((s) => s.name === 'field') && (
              <button disabled={busy} onClick={() => run(() => load('field'))}>
                Muestra ampliada
              </button>
            )}
            <div>
              {Object.entries(stages).map(([key, title]) => (
                <button
                  key={key}
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const exists = data.sets.find((s) => s.name === key || s.name.startsWith(key + '-'))
                      await load(
                        exists?.name ??
                          (await request('/calibration', 'POST', { stage: key, context: title })),
                      )
                    })
                  }
                >
                  {title}
                </button>
              ))}
            </div>
            <p>
              Reserva la validación independiente para la evaluación final. Las muestras nuevas de prefiltrado
              equilibran los motivos de descarte. Las proporciones de la muestra no representan el tráfico
              total.
            </p>
            <p>Para evaluar el ranking, elige «Evaluar este orden» en Hoy.</p>
            <select
              aria-label="Muestra"
              disabled={busy}
              value={name}
              onChange={(e) => run(() => load(e.target.value))}
            >
              <option value="">Selecciona una muestra</option>
              {data.sets.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.context} {s.created_at} {s.created_at && s.name.slice(-4)}
                </option>
              ))}
            </select>
            {['eligibility', 'prefilter'].includes(stage) && (
              <button
                disabled={busy}
                onClick={() =>
                  run(async () =>
                    load(await request('/calibration', 'POST', { stage, context: stages[stage] })),
                  )
                }
              >
                Crear nueva muestra
              </button>
            )}
            {c && (
              <>
                <p aria-live="polite">
                  {m.n} de {data.total} etiquetadas · Caso {data.index + 1} · #{c.id}
                </p>
                <h3>
                  {c.title} · {c.location}
                </h3>
                <article key={c.id}>{c.description?.replace(/<[^>]*>/g, ' ')}</article>
                <p>
                  Atajos · S para sí · N para no · P para pasar a otra pendiente. Si falta información, pasa
                  al siguiente caso.
                </p>
                <strong>{questions[stage]}</strong>
                <div>
                  {[true, false].map((label) => (
                    <button
                      key={String(label)}
                      className={c.label != null && !!c.label === label ? 'primary' : ''}
                      disabled={busy}
                      onClick={() => labelCase(label)}
                    >
                      {label ? 'Sí' : 'No'}
                    </button>
                  ))}
                  <button
                    disabled={busy || data.upcoming == null || data.upcoming === data.index}
                    onClick={() => run(() => load(name, data.upcoming!))}
                  >
                    Siguiente pendiente
                  </button>
                  <button
                    disabled={busy || !data.index}
                    onClick={() => run(() => load(name, data.index - 1))}
                  >
                    Anterior
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => run(() => load(name, (data.index + 1) % data.total))}
                  >
                    Siguiente
                  </button>
                </div>
              </>
            )}
          </section>
          {data.insights && <Insights report={data.insights} openJob={openJob} />}
          {c && (
            <section>
              <h3>Resultados de la muestra</h3>
              {stage === 'ranking' && (
                <details>
                  <summary>Comparar pesos del ranking</summary>
                  {data.rank_trials.length === 0 ? (
                    <p>
                      Se requieren diez vacantes con puntuación y cobertura, todas revisadas y al menos una
                      positiva. Las muestras antiguas pueden carecer de estos datos.
                    </p>
                  ) : (
                    <>
                      <p>
                        Se comparan los mismos puestos. Afinidad y evidencia pesan 80/10, 70/20 o 50/40, más
                        hasta diez puntos de antigüedad. No se modifica la cola.
                      </p>
                      {data.rank_trials.map((trial) => (
                        <p key={trial.name}>
                          {trial.name} · Precisión en diez {pct(trial.top)} · NDCG@10 {pct(trial.ndcg)}
                        </p>
                      ))}
                    </>
                  )}
                </details>
              )}
              {['technical', 'field'].includes(stage) &&
                (data.calibration ? (
                  <article>
                    <strong>
                      Umbral sugerido {data.calibration.suggested} · actual {data.calibration.current}
                    </strong>
                    <p>
                      Validación cruzada en cinco grupos con {data.calibration.n} revisiones humanas.
                      Precisión {pct(data.calibration.precision)} · sensibilidad{' '}
                      {pct(data.calibration.recall)} · {data.calibration.fp} falsos positivos y{' '}
                      {data.calibration.fn} falsos negativos.
                    </p>
                    <small>
                      El umbral maximiza F1 en esta muestra. Verifica el resultado en la muestra independiente
                      antes de cambiar tus preferencias.
                    </small>
                  </article>
                ) : (
                  <p>
                    La sugerencia de umbral requiere al menos 30 revisiones humanas, con cinco ejemplos de
                    cada clase.
                  </p>
                ))}
              <p>
                Cobertura humana · {pct(data.coverage)} · {data.acceptance}
              </p>
              <p>
                {stage === 'prefilter'
                  ? 'Objetivo de hasta 5 % de falsos descartes con 30 descartes revisados como mínimo.'
                  : stage === 'ranking'
                    ? 'Objetivo de 80 % de precisión en los primeros diez.'
                    : 'Objetivo de 80 % de precisión y sensibilidad con 30 casos como mínimo.'}
              </p>
              {stage === 'validation' && (
                <p>
                  La referencia usa puntuaciones históricas. Las ejecuciones independientes se comparan al
                  final.
                </p>
              )}
              {data.reasons.map((r) => (
                <p key={r.reason}>
                  {r.reason} · {r.reviewed}/{r.total} revisados · {r.missed} falsos descartes
                </p>
              ))}
              <button onClick={exportReport}>Exportar informe JSON</button>
              {stage === 'ranking' && m.n < data.total ? (
                <p>Completa las etiquetas para evaluar las posiciones originales.</p>
              ) : (
                <>
                  {stage === 'prefilter' && (
                    <p>
                      Falsos descartes entre descartes revisados · {m.fn.length} de {m.n - m.tp - m.fp.length}
                    </p>
                  )}
                  <p>
                    Precisión · {pct(m.precision)} · Sensibilidad · {pct(m.recall)}
                  </p>
                  <p>
                    Precisión en los primeros 10 · {pct(m.precision_at_10)} · NDCG@10 · {pct(m.ndcg_at_10)}
                  </p>
                  <p>
                    Falsos negativos · {m.fn.join(', ') || '—'} · Falsos positivos · {m.fp.join(', ') || '—'}
                  </p>
                </>
              )}
            </section>
          )}
          <section>
            <h3>Consumo estimado en USD · UTC</h3>
            <PeriodLine title="Día" value={u.budgets.daily} />
            <PeriodLine title="Mes" value={u.budgets.monthly} />
            <p>
              Puntuación en producción y mantenimiento · {u.successful} evaluaciones registradas en{' '}
              {u.attempts} intentos · {usd(u.priced_usd)} con tarifa · {u.unknown} sin coste conocido
            </p>
            <p>
              {u.hits} reutilizaciones de caché · {u.opportunities} oportunidades potenciales ·{' '}
              {usd(u.cost_per_opportunity)} por oportunidad
            </p>
            <p>Umbrales de visibilidad, revisión, prioridad y CV · {data.thresholds.join(' / ')}</p>
          </section>
          <section>
            <h3>Comparación sobre etiquetas humanas</h3>
            {!data.comparisons.length && (
              <p>Se necesitan dos ejecuciones con el mismo perfil en la muestra técnica.</p>
            )}
            {data.comparisons.map((r) => (
              <article key={r.base + '/' + r.name}>
                <p>
                  {r.prompt ? 'Prompt' : 'Ejecución'} · {r.base} → {r.name} · {r.status} · Coste por ejecución{' '}
                  {usd(r.costs[0])} → {usd(r.costs[1])} · {r.before.n} casos comunes · Precisión{' '}
                  {pct(r.before.precision)} → {pct(r.after.precision)} · Sensibilidad {pct(r.before.recall)} →{' '}
                  {pct(r.after.recall)} · NDCG@10 {pct(r.before.ndcg_at_10)} → {pct(r.after.ndcg_at_10)}{' '}
                  {r.drops.length > 0 && <strong>Posible regresión en {r.drops.join(', ')}</strong>}
                </p>
                {r.providers.map((p, i) => (
                  <p key={i}>
                    {p.provider} · {p.model} · {p.errors} errores en {p.attempted} casos · Coste medio por
                    éxito {usd(p.cost_per_success)} · Latencia en casos comunes evaluados, mediana{' '}
                    {p.p50 ?? '—'} ms, p95 {p.p95 ?? '—'} ms
                  </p>
                ))}
              </article>
            ))}
          </section>
        </>
      )}
    </div>
  )
}
