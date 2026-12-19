import { useEffect, useState } from 'react'

export const availability: Record<string, string> = {
  active: 'Activa',
  closed: 'Cerrada',
  expired: 'Vencida',
  unavailable: 'Consulta fallida',
  unknown: 'Sin confirmar',
}
const reasons: Record<string, string> = {
  talent_pool: 'Bolsa de talento',
  unrelated_role: 'Puesto no relacionado',
  ghost_job_suspected: 'Antigüedad superior a 30 días',
  ai_training_gig: 'Entrenamiento de modelos',
  consultancy_limit: 'Límite por consultora',
  repost_loop: 'Republicaciones',
  duplicate_location: 'Otra ubicación de la misma vacante',
  geo_incompatible_deterministic: 'Restricción geográfica',
  custom_blocked: 'Bloqueo manual',
  ...availability,
}
const actions: Record<string, string> = {
  filtered: 'Descartada',
  restored: 'Recuperada',
  reopened: 'Reabierta',
  manual: 'Marcada manualmente',
  missing: 'Cierre probable',
}
const causes: Record<string, string> = {
  seen: 'Encontrada en el portal',
  missing: 'Ausente del listado completo',
  partial: 'No apareció en una fuente parcial',
  error: 'No se pudo consultar el portal',
  manual: 'Confirmación manual',
}
type Info = { checked_at?: string; last_seen?: string; closed_at?: string; cause?: string }
type Row = Info & {
  id: number
  title: string
  company: string
  state: string
  content_hash: string
  reason: string
  active: number
  recoverable: boolean
  location?: string
}
type Audit = {
  rows: Row[]
  totals: Record<string, number>
  events: { title: string; company: string; reason: string; action: string; at: string }[]
}
type RequestFn = (path: string, method?: string, body?: unknown) => Promise<any>
type Props = {
  busy: boolean
  request: RequestFn
  refresh: () => Promise<void>
  tell: (message: string) => void
}
const date = (stamp: string) =>
  new Date(stamp).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })

function Dates({ info }: { info: Info }) {
  return (
    <small>
      {info.cause && causes[info.cause]}
      {info.checked_at && ' · Consulta ' + date(info.checked_at)}
      {info.last_seen && ' · Última vez activa ' + date(info.last_seen)}
      {info.closed_at && ' · Cierre registrado ' + date(info.closed_at)}
    </small>
  )
}
export function Status({
  job,
  busy,
  run,
}: {
  job: Info & { availability: string }
  busy: boolean
  run: (action: string) => void
}) {
  return (
    <div className="validity">
      <strong>
        {job.cause === 'missing' && job.availability === 'closed'
          ? 'Cierre probable'
          : availability[job.availability]}
      </strong>
      <Dates info={job} />
      <div className="flex flex-wrap gap-2">
        <button disabled={busy} onClick={() => run('check')}>
          Revalidar ahora
        </button>
        {['closed', 'expired'].map((v) => (
          <button
            key={v}
            disabled={busy || job.availability === v}
            onClick={() => {
              if (
                window.confirm(
                  '¿Confirmas que el anuncio está ' +
                    availability[v].toLowerCase() +
                    '? Saldrá de la cola de hoy.',
                )
              )
                run(v)
            }}
          >
            Marcar como {availability[v].toLowerCase()}
          </button>
        ))}
      </div>
    </div>
  )
}

export function Discards({ busy, request, refresh, tell, jobs }: { jobs: unknown } & Props) {
  const [preview, show] = useState<{ id: number; description: string }>()
  const [data, load] = useState<Audit>(),
    [error, fail] = useState(''),
    [working, lock] = useState(false)
  const [reason, filter] = useState(''),
    [query, search] = useState(''),
    [count, more] = useState(25),
    [reload, retry] = useState(0)
  useEffect(() => {
    let live = true
    request('/discards')
      .then((d) => {
        if (live) {
          load(d)
          fail('')
        }
      })
      .catch(() => {
        if (live) fail('No se pudo consultar la auditoría.')
      })
    return () => {
      live = false
    }
  }, [jobs, request, reload])
  const all = data?.rows || []
  const rows = all.filter(
    (r) =>
      (!reason || r.reason === reason) &&
      (r.title + ' ' + r.company).toLowerCase().includes(query.trim().toLowerCase()),
  )
  const totals = new Map<string, number>()
  for (const r of all) totals.set(r.reason, (totals.get(r.reason) || 0) + 1)
  async function update(r: Row, restore: boolean) {
    lock(true)
    fail('')
    try {
      if (restore) {
        await request('/jobs/' + r.id + '/restore', 'POST', {
          content_hash: r.content_hash,
          reason: r.reason,
        })
        tell('Recuperada para el próximo ciclo. Se mantienen los demás filtros.')
      } else {
        const result = await request('/jobs/' + r.id + '/revalidate', 'POST', { action: 'check' })
        tell(r.company + ' · ' + availability[result.state])
      }
      await refresh()
    } catch (e) {
      fail(e instanceof Error ? e.message : 'No se pudo actualizar la vacante.')
    } finally {
      lock(false)
    }
  }
  return (
    <div className="audit-view">
      <h1>Auditoría de descartes</h1>
      <p>
        Vacantes filtradas o con vigencia pendiente. Recuperar hace una excepción solo para el motivo actual y
        la versión revisada. Un anuncio modificado vuelve a evaluarse.
      </p>
      {data && (
        <section className="numbers audit-total">
          <div>
            En revisión<strong>{all.length}</strong>
          </div>
          <div>
            Descartes registrados<strong>{data.totals.filtered || 0}</strong>
          </div>
          <div>
            Recuperaciones<strong>{data.totals.restored || 0}</strong>
          </div>
          <div>
            Reaperturas<strong>{data.totals.reopened || 0}</strong>
          </div>
        </section>
      )}
      <details>
        <summary>Historial de decisiones · últimos 100 movimientos</summary>
        {data?.events.map((e, i) => (
          <p key={i}>
            {date(e.at)} · {e.company} · {e.title} · {actions[e.action] || e.action} ·{' '}
            {reasons[e.reason] || e.reason}
          </p>
        ))}
        {!data?.events.length && <p>Aún no hay movimientos registrados.</p>}
      </details>
      <div className="flex flex-wrap gap-3 my-4">
        <input
          value={query}
          onChange={(e) => search(e.target.value)}
          placeholder="Puesto o empresa"
          aria-label="Buscar descartes"
        />
        <select value={reason} onChange={(e) => filter(e.target.value)} aria-label="Motivo del descarte">
          <option value="">Todos los motivos ({all.length})</option>
          {Array.from(totals, ([k, n]) => (
            <option key={k} value={k}>
              {reasons[k] || k} ({n})
            </option>
          ))}
        </select>
      </div>
      {error && (
        <div className="warn" role="alert">
          {error}
          <button onClick={() => retry((n) => n + 1)}>Actualizar</button>
        </div>
      )}
      {!data ? (
        !error && <p>Cargando auditoría…</p>
      ) : !rows.length ? (
        <section className="empty">Sin descartes en esta selección.</section>
      ) : (
        <section>
          {rows.slice(0, count).map((r) => (
            <article key={r.id}>
              <div>
                <small>
                  {r.company} · {r.location}
                </small>
                <h3>{r.title}</h3>
                <p>
                  {reasons[r.reason] || r.reason} ·{' '}
                  {r.cause === 'missing' && r.state === 'closed' ? 'Cierre probable' : availability[r.state]}
                </p>
                <Dates info={r} />
                {r.recoverable && (
                  <small>Recuperar requiere una confirmación activa de las últimas 24 horas.</small>
                )}
                {preview?.id === r.id && (
                  <p className="whitespace-pre-wrap">{preview.description || 'Sin descripción.'}</p>
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  onClick={async () => {
                    if (preview?.id === r.id) {
                      show(undefined)
                      return
                    }
                    try {
                      const d = await request('/jobs/' + r.id)
                      show({ id: r.id, description: d.description })
                    } catch {
                      fail('No se pudo cargar el anuncio.')
                    }
                  }}
                >
                  {preview?.id === r.id ? 'Ocultar anuncio' : 'Leer anuncio'}
                </button>
                <button disabled={busy || working || !r.active} onClick={() => update(r, false)}>
                  Revalidar
                </button>
                {r.recoverable && (
                  <button
                    className="primary"
                    disabled={busy || working || r.state !== 'active'}
                    onClick={() => update(r, true)}
                  >
                    Recuperar
                  </button>
                )}
              </div>
            </article>
          ))}
        </section>
      )}
      {rows.length > count && <button onClick={() => more((n) => n + 25)}>Ver más</button>}
    </div>
  )
}
