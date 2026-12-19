import { useEffect, useState } from 'react'
import { channels, referrals, type RequestFn } from './connections'
import { stages } from './metrics'

const dimensions: Record<string, string> = {
  track: 'Especialidad',
  channel: 'Canal al enviar',
  referral: 'Referencia al enviar',
  narrative: 'Narrativa del CV',
  projects: 'Proyectos seleccionados',
  answers: 'Respuestas revisadas',
  timing: 'Tiempo desde publicación',
  ats: 'Portal',
  band: 'Rango de afinidad',
  version: 'Versión del PDF',
}
const metrics: Record<string, string> = {
  positive: 'Interés positivo',
  interview: 'Cualquier entrevista',
  technical: 'Entrevista técnica',
  final: 'Entrevista final',
  offer: 'Oferta',
  hired: 'Contratación',
}
const labels: Record<string, string> = {
  ...channels,
  ...referrals,
  auto: 'Automático',
  impact: 'Impacto',
  technical: 'Profundidad técnica',
  linked: 'Con proyectos',
  unlinked: 'Sin proyectos',
  reviewed: 'Con respuestas revisadas',
  no_review: 'Sin respuestas revisadas',
  day: 'Menos de 24 h',
  three: '24 a menos de 72 h',
  later: '72 h o más',
  unknown: 'Sin registrar',
}
const milestones: Record<string, string> = { ...stages, submitted: 'Enviadas', positive: 'Interés positivo' }
type Group = {
  key: string
  total: number
  success: number
  rate: number
  interval: number[]
  interviews: number
  offers: number
}
type Counts = Record<string, number>
type Report = {
  counts: Counts
  steps: string[]
  rejected: Counts
  transitions: Counts
  median_hours: number | null
  groups: Group[]
  minimum: number
  recent: number
  maturity: number
}
const pct = (k: number, n: number) => (n ? ((100 * k) / n).toFixed(1) + ' %' : '—')

export default function Conversions({
  request,
  tracks,
  since,
  rows,
}: {
  request: RequestFn
  tracks: Record<string, string>
  since: string
  rows: unknown[]
}) {
  const [dimension, group] = useState('track'),
    [metric, measure] = useState('interview')
  const [mature, toggle] = useState(true),
    [report, set] = useState<Report>()
  const [error, fail] = useState(false),
    [attempt, retry] = useState(0)
  const [a, left] = useState(''),
    [b, right] = useState('')
  useEffect(() => {
    let live = true
    set(undefined)
    fail(false)
    const params = new URLSearchParams({ dimension, metric, mature: String(mature) })
    if (since) params.set('since', since)
    request('/conversions?' + params)
      .then((r) => {
        if (live) set(r)
      })
      .catch(() => {
        if (live) fail(true)
      })
    return () => {
      live = false
    }
  }, [dimension, metric, mature, since, rows, request, attempt])
  const name = (k: string) => tracks[k] || labels[k] || k
  const choices = report?.groups.filter((g) => g.key !== 'unknown') || []
  const first = choices.find((g) => g.key === a) || choices[0]
  const second = choices.find((g) => g.key === b && g !== first) || choices.find((g) => g !== first)
  const gap = first && second ? 100 * (first.success / first.total - second.success / second.total) : 0
  const counts = report?.counts
  return (
    <section className="conversions">
      <div className="flex flex-wrap gap-3 justify-between items-center">
        <h2>Conversiones por etapa</h2>
        <label>
          <input type="checkbox" checked={mature} onChange={(e) => toggle(e.target.checked)} /> Solo envíos
          con al menos 14 días
        </label>
      </div>
      {error ? (
        <p role="alert">
          No se pudo cargar el análisis. <button onClick={() => retry(attempt + 1)}>Reintentar</button>
        </p>
      ) : !report || !counts ? (
        <p role="status">Calculando conversiones…</p>
      ) : (
        <>
          <p>
            {counts.submitted} envíos del periodo · {report.recent} recientes{' '}
            {mature ? 'excluidos' : 'incluidos'} · {counts.unanswered} sin respuesta · {counts.withdrawn}{' '}
            retirados
          </p>
          {counts.submitted === 0 ? (
            <p>Sin envíos para esta selección. Amplía el periodo o incluye los recientes.</p>
          ) : (
            <>
              <p>
                {counts.interview} con entrevista · {counts.rejected} con rechazo · Mediana hasta la primera
                respuesta registrada {report.median_hours === null ? '—' : report.median_hours + ' h'}
              </p>
              <div className="overflow-x-auto">
                <table>
                  <thead>
                    <tr>
                      <th>Hito</th>
                      <th>Del total</th>
                      <th>Desde el anterior</th>
                      <th>Rechazos tras el hito</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.steps.map((s, i) => {
                      const n = counts[s],
                        prev = counts[report.steps[i - 1]],
                        converted = report.transitions[s]
                      return (
                        <tr key={s}>
                          <th>{milestones[s]}</th>
                          <td>
                            <progress aria-label={milestones[s]} max={counts.submitted} value={n} /> {n} ·{' '}
                            {pct(n, counts.submitted)}
                          </td>
                          <td>{i && prev ? converted + '/' + prev + ' · ' + pct(converted, prev) : '—'}</td>
                          <td>{report.rejected[s] ?? '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <small>
                El interés positivo incluye las respuestas marcadas como positivas, entrevistas y ofertas. Una
                contratación implica oferta. No se inventan entrevistas omitidas. Cada transición requiere
                ambos hitos en orden. El primer rechazo se atribuye a la etapa más avanzada registrada hasta
                entonces.
              </small>
            </>
          )}
        </>
      )}
      <h3>Comparar estrategias</h3>
      <div className="flex gap-3 flex-wrap">
        <label>
          Agrupar envíos por{' '}
          <select
            aria-label="Agrupar envíos por"
            value={dimension}
            onChange={(e) => {
              group(e.target.value)
              left('')
              right('')
            }}
          >
            {Object.entries(dimensions).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Resultado{' '}
          <select aria-label="Resultado" value={metric} onChange={(e) => measure(e.target.value)}>
            {Object.entries(metrics).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      {report && report.groups.length > 0 && (
        <>
          <div className="overflow-x-auto">
            <table>
              <thead>
                <tr>
                  <th>{dimensions[dimension]}</th>
                  <th>Resultado / envíos</th>
                  <th>Conversión</th>
                  <th>Intervalo 95 %</th>
                  <th>Entrevistas</th>
                  <th>Ofertas</th>
                </tr>
              </thead>
              <tbody>
                {report.groups.map((g) => (
                  <tr key={g.key}>
                    <th>
                      {name(g.key)}
                      {g.total < report.minimum && <small className="block">Muestra pequeña</small>}
                    </th>
                    <td>
                      {g.success}/{g.total}
                    </td>
                    <td>{g.rate} %</td>
                    <td>{g.interval.join(' – ')} %</td>
                    <td>{g.interviews}</td>
                    <td>{g.offers}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {first && second ? (
            <div className="comparePair">
              <label>
                Grupo A{' '}
                <select value={first.key} onChange={(e) => left(e.target.value)}>
                  {choices.map((g) => (
                    <option key={g.key} value={g.key}>
                      {name(g.key)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Grupo B{' '}
                <select value={second.key} onChange={(e) => right(e.target.value)}>
                  {choices
                    .filter((g) => g !== first)
                    .map((g) => (
                      <option key={g.key} value={g.key}>
                        {name(g.key)}
                      </option>
                    ))}
                </select>
              </label>
              <strong>
                A − B · {gap > 0 ? '+' : ''}
                {gap.toFixed(1)} puntos porcentuales
              </strong>
              {Math.min(first.total, second.total) < report.minimum && (
                <p>Menos de {report.minimum} envíos en algún grupo. Evita sacar conclusiones todavía.</p>
              )}
            </div>
          ) : (
            <p>Necesitas dos grupos registrados para comparar diferencias.</p>
          )}
          <small>
            Intervalos de Wilson por grupo. Las diferencias son descriptivas y no demuestran causalidad. Se
            usa la estrategia registrada al enviar. Un PDF o proyecto guardado no acredita que se compartiera.
            Los datos desconocidos quedan fuera del contraste A/B.
          </small>
        </>
      )}
    </section>
  )
}
