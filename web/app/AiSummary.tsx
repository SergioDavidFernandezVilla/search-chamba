import { useEffect, useState } from 'react'
import { request } from './api'

type Usage = {
  purpose: string
  provider: string
  model: string
  resolved_model: string | null
  operation: string
  prompt_version: string
  algorithm: string
  calls: number
  retries: number
  failures: number
  latency_ms: number
  input_tokens: number | null
  output_tokens: number | null
  priced: number
  usd: number | null
}
type Metrics = {
  n: number
  tp: number
  tn: number
  fp: number[]
  fn: number[]
  precision: number | null
  recall: number | null
  precision_at_10: number | null
  ndcg_at_10: number | null
}
type Benchmark = {
  total: number
  labeled: number
  human: number
  threshold: number
  runs: { name: string; provider: string; model: string; errors: number; metrics: Metrics; paired: Metrics }[]
}
type Summary = { usage: Usage[]; evaluation: Benchmark | null }
const pct = (value: number | null) => (value == null ? '—' : (100 * value).toFixed(1) + '%')

export function AiSummary({ active }: { active: boolean }) {
  const [data, setData] = useState<Summary>()
  const [failed, setFailed] = useState(false)
  const [threshold, change] = useState('')
  const [reviewed, restrict] = useState(false)
  const [revision, reload] = useState(0)
  useEffect(() => {
    let live = true
    request('/ai/summary?reviewed=' + reviewed + (threshold ? '&threshold=' + threshold : ''))
      .then((result) => {
        if (live) {
          setData(result)
          setFailed(false)
        }
      })
      .catch(() => {
        if (live) setFailed(true)
      })
    return () => {
      live = false
    }
  }, [active, revision, threshold, reviewed])
  const evaluation = data?.evaluation
  return (
    <details className="ai-summary">
      <summary>Consumo y evaluación de IA</summary>
      <button onClick={() => reload((n) => n + 1)}>Actualizar informe</button>
      {failed ? (
        <p>No se pudo consultar el informe.</p>
      ) : !data ? (
        <p>Cargando…</p>
      ) : (
        <>
          <h4>Consumo acumulado</h4>
          {!data.usage.length && <p>Aún no se han registrado llamadas.</p>}
          {data.usage.map((u, i) => (
            <details key={i}>
              <summary>
                {u.purpose === 'evaluation'
                  ? 'Evaluación'
                  : u.purpose === 'maintenance'
                    ? 'Reevaluación por lote'
                    : 'Uso diario'}{' '}
                · {u.operation} · {u.model} · {u.calls} intentos ·{' '}
                {u.usd == null ? 'Costo desconocido' : u.usd.toFixed(6) + ' USD estimados'}
              </summary>
              <p>
                {u.provider} · {u.resolved_model || u.model} · {u.prompt_version} · algoritmo {u.algorithm}
              </p>
              <p>
                {u.input_tokens ?? '—'} tokens de entrada · {u.output_tokens ?? '—'} de salida ·{' '}
                {u.latency_ms} ms en promedio
              </p>
              <p>
                {u.retries} reintentos · {u.failures} intentos fallidos · {u.priced}/{u.calls} con costo
                calculado
              </p>
            </details>
          ))}
          <h4>Afinidad técnica</h4>
          {!evaluation ? (
            <p>
              Sin muestra local. Crea una con <code>python -m backend.evaluation sample</code>.
            </p>
          ) : (
            <>
              <div className="flex items-center gap-3 flex-wrap my-2">
                <label>
                  Simular umbral{' '}
                  <select value={threshold} onChange={(e) => change(e.target.value)}>
                    <option value="">Configurado</option>
                    {[55, 60, 65, 70, 75, 80, 85, 90].map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <input type="checkbox" checked={reviewed} onChange={(e) => restrict(e.target.checked)} />{' '}
                  Solo mis etiquetas
                </label>
              </div>
              <p>
                {evaluation.labeled} de {evaluation.total} vacantes etiquetadas · {evaluation.human} revisadas
                por ti · umbral {evaluation.threshold}/100
              </p>
              {evaluation.human < evaluation.labeled && (
                <p>Incluye etiquetas provisionales. No mide elegibilidad ni entrevistas.</p>
              )}
              {evaluation.runs.map((run) => {
                const m = run.metrics
                return (
                  <details key={run.name}>
                    <summary>
                      {run.name === 'historical'
                        ? 'Histórico'
                        : run.name + ' · ' + run.provider + ' · ' + run.model}{' '}
                      · {m.n} {m.n === 1 ? 'caso' : 'casos'} · {run.errors}{' '}
                      {run.errors === 1 ? 'error' : 'errores'}
                    </summary>
                    <p>
                      {m.tp} verdaderos positivos · {m.tn} verdaderos negativos
                    </p>
                    <p>
                      Precisión {pct(m.precision)} · Sensibilidad {pct(m.recall)} · Precisión@10{' '}
                      {pct(m.precision_at_10)} · NDCG@10 {pct(m.ndcg_at_10)}
                    </p>
                    <p>
                      Falsos positivos ({m.fp.length}) · {m.fp.join(', ') || '—'}
                    </p>
                    <p>
                      Falsos negativos ({m.fn.length}) · {m.fn.join(', ') || '—'}
                    </p>
                    {evaluation.runs.length > 1 && (
                      <p>
                        Comparación sobre {run.paired.n} casos comunes · Precisión {pct(run.paired.precision)}{' '}
                        · Sensibilidad {pct(run.paired.recall)} · NDCG@10 {pct(run.paired.ndcg_at_10)}
                      </p>
                    )}
                  </details>
                )
              })}
            </>
          )}
        </>
      )}
    </details>
  )
}
