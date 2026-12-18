import { useEffect, useState, type ReactNode } from 'react'
import { request, errorMessage } from './api'

type Source = { engine: string; model: string }
type Version = Source & {
  ats3?: {
    version: string
    checked_at?: string
    terms: number
    missing: number
    pending: number
    uncertain: boolean
  }
  current: boolean
  evaluated_at: string | null
  profile_revision: string | null
  same_content: boolean
  score: number
  decision: string
  coverage: number | null
  remote_eligible: string
  reasons: string[]
  matched: string[]
  components: (number | null)[]
}
type Outcome = Source & { total: number; interviews: number }
const decisions: Record<string, string> = {
  clear: 'Supera controles',
  below: 'Bajo el umbral',
  review: 'Por verificar',
  blocked: 'Bloqueada',
}
const geography: Record<string, string> = {
  confirmed: 'Confirmada',
  likely: 'Probable',
  uncertain: 'Por confirmar',
  incompatible: 'Incompatible',
}

function Report<T>({
  title,
  path,
  children,
}: {
  title: string
  path: string
  children: (data: T) => ReactNode
}) {
  const [open, toggle] = useState(false)
  const [result, set] = useState<{ path: string; data?: T; error?: string }>()
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    request<T>(path, 'GET', undefined, controller.signal)
      .then((data) => set({ path, data }))
      .catch((e) => {
        if (!controller.signal.aborted) set({ path, error: errorMessage(e) })
      })
    return () => controller.abort()
  }, [open, path])
  return (
    <details className="evaluation-report" onToggle={(e) => toggle(e.currentTarget.open)}>
      <summary>{title}</summary>
      {open &&
        (result?.path !== path ? (
          <p>Cargando…</p>
        ) : result.error ? (
          <p role="alert">{result.error}</p>
        ) : (
          result.data && children(result.data)
        ))}
    </details>
  )
}

export function Evaluations({ id }: { id: number }) {
  return (
    <Report<{ items: Version[] }> path={'/jobs/' + id + '/evaluations'} title="Comparar evaluaciones">
      {({ items }) =>
        !items.length ? (
          <p>Aún no hay evaluaciones.</p>
        ) : (
          <>
            <p>La afinidad técnica se calcula aparte de la ubicación y los requisitos obligatorios.</p>
            {items.map((v, i) => (
              <article key={i}>
                {v.ats3 && (
                  <p>
                    <b>ATS {v.ats3.version} · Evidencia</b>{' '}
                    {v.ats3.checked_at && new Date(v.ats3.checked_at).toLocaleDateString('es-MX')} ·{' '}
                    {v.ats3.terms} grupos técnicos · {v.ats3.missing} sin cita · {v.ats3.pending} fragmentos
                    por clasificar{v.ats3.uncertain ? ' · Confianza limitada' : ''}
                  </p>
                )}
                <div className="flex flex-wrap justify-between gap-2">
                  <strong>
                    {v.engine} · {v.model}
                  </strong>
                  <strong>
                    {v.score}/100 · {decisions[v.decision]}
                  </strong>
                </div>
                <small>
                  {v.current ? 'Actual' : 'Anterior'} ·{' '}
                  {v.evaluated_at ? new Date(v.evaluated_at).toLocaleString('es-MX') : 'Fecha sin registrar'}{' '}
                  · Perfil {v.profile_revision?.slice(0, 8) || 'sin versión'}
                  {!v.same_content ? ' · La oferta cambió' : ''}
                </small>
                <p>
                  Ubicación · {geography[v.remote_eligible] || 'Sin confirmar'} · Cobertura{' '}
                  {v.coverage == null ? 'sin calcular' : v.coverage + '%'}
                </p>
                {v.components.every((n) => n != null) && (
                  <p>
                    Tecnologías {v.components[0]}/40 · Dominio {v.components[1]}/25 · Experiencia{' '}
                    {v.components[2]}/20 · Extras {v.components[3]}/15
                  </p>
                )}
                {v.matched.length > 0 && <p>Coincidencias · {v.matched.join(', ')}</p>}
                {v.reasons.length > 0 && <p>Faltantes o dudas · {v.reasons.join(' · ')}</p>}
              </article>
            ))}
          </>
        )
      }
    </Report>
  )
}

export function ModelOutcomes({ since }: { since: string }) {
  return (
    <Report<Outcome[]>
      path={'/evaluation-outcomes?since=' + encodeURIComponent(since)}
      title="Entrevistas por modelo"
    >
      {(rows) =>
        !rows.length ? (
          <p>Sin envíos en este periodo.</p>
        ) : (
          <>
            <p>
              Cada envío cuenta una vez para el último modelo que evaluó la vacante. Las diferencias entre
              puestos y fechas pueden influir en la tasa.
            </p>
            <div className="overflow-x-auto">
              <table>
                <thead>
                  <tr>
                    <th>Motor y modelo</th>
                    <th>Envíos</th>
                    <th>Con entrevista</th>
                    <th>Tasa</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      <td>
                        {r.engine} · {r.model}
                      </td>
                      <td>{r.total}</td>
                      <td>{r.interviews}</td>
                      <td>{((100 * r.interviews) / r.total).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )
      }
    </Report>
  )
}
