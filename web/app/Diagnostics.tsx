import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { request } from './api'

type Issue = {
  id: number
  company: string
  title: string
  score: number | null
  revision: string
  profile_state?: 'changed' | 'untracked'
  legacy: boolean
  mexico: boolean
  stale_cv: boolean
  verified: boolean
  available: boolean
  errors: string[]
  cause: string
  state: string
}
type Report = {
  schema: number
  expected: number
  counts: Record<string, number>
  issues: Issue[]
  sent: number
  reserve: number | null
  model: string
}
const modes = {
  verify: 'Comprobar vigencia',
  score: 'Reevaluar con IA',
  repair: 'Retirar estados incorrectos',
}
type Mode = keyof typeof modes
function status(row: Issue) {
  if (row.verified) return 'Vigencia confirmada'
  if (row.cause === 'changed') return 'Anuncio modificado · sincroniza'
  if (!row.available) return 'Fuera de la cola activa'
  if (row.state === 'unavailable') return 'Fuente no disponible'
  return 'Vigencia por confirmar'
}

export default function Diagnostics({
  busy,
  running,
  openJob,
  start,
}: {
  busy: boolean
  running: boolean
  openJob: (id: number) => void
  start: (body: unknown) => Promise<void>
}) {
  const [data, set] = useState<Report>(),
    [failed, fail] = useState(false),
    [reload, refresh] = useState(0)
  const [selected, select] = useState<number[]>([]),
    [mode, change] = useState<Mode>('verify')
  const [query, search] = useState(''),
    [budget, limit] = useState(''),
    [page, move] = useState(0)
  const [byProfile, filterProfile] = useState(false)
  const [onlyCV, cv] = useState(false),
    [mx, local] = useState(false)
  useEffect(() => {
    if (running) return
    let live = true
    set(undefined)
    fail(false)
    select([])
    move(0)
    request('/diagnostics')
      .then((result) => {
        if (live) set(result)
      })
      .catch(() => {
        if (live) fail(true)
      })
    return () => {
      live = false
    }
  }, [running, reload])
  const items = (data?.issues || []).filter(
    (r) =>
      (!byProfile || !!r.profile_state) &&
      (!mx || r.mexico) &&
      (!onlyCV || r.stale_cv) &&
      (r.company + ' ' + r.title + ' ' + r.id).toLowerCase().includes(query.toLowerCase()),
  )
  const rows = items.slice(page * 20, page * 20 + 20)
  const chosen = items.filter((r) => selected.includes(r.id))
  const eligible = (r: Issue) =>
    r.available &&
    (mode === 'verify' ||
      (mode === 'score' ? r.verified && (r.legacy || !!r.profile_state) : r.errors.length > 0))
  const pilot = (data?.issues || []).filter((r) => r.available && r.verified && r.legacy && r.mexico)
  const estimate = data?.reserve ? Number((data.reserve * chosen.length).toFixed(6)) : null
  const blocked =
    busy ||
    !chosen.length ||
    chosen.some((r) => !eligible(r)) ||
    (mode === 'score' && (!estimate || !Number.isFinite(Number(budget)) || Number(budget) < estimate))
  function run() {
    if (blocked) return
    if (
      mode !== 'verify' &&
      !window.confirm(
        modes[mode] +
          ' · ' +
          chosen.length +
          ' vacantes' +
          (mode === 'score'
            ? ' · Reserva máxima estimada de ' +
              estimate +
              ' USD. Se enviarán los datos permitidos al modelo.'
            : ' · Pasarán a Evaluadas y se conservarán los documentos.'),
      )
    )
      return
    start({
      mode,
      budget: mode === 'score' ? Number(budget) : 0,
      revisions: Object.fromEntries(chosen.map((r) => [r.id, r.revision])),
    })
  }
  function reset() {
    move(0)
    select([])
  }
  return (
    <div className="market diagnostics">
      <div className="market-heading">
        <h1>Diagnóstico</h1>
        <button disabled={busy} onClick={() => refresh((v) => v + 1)}>
          <RefreshCw />
          Actualizar diagnóstico
        </button>
      </div>
      {running && <p role="status">Tarea en curso. El informe se actualizará al terminar.</p>}
      {failed ? (
        <p role="alert">No se pudo cargar el diagnóstico. Comprueba la API y el perfil local.</p>
      ) : !data ? (
        !running && <p>Comprobando datos…</p>
      ) : (
        <>
          <p>
            SQLite · esquema {data.schema} de {data.expected} · {data.counts.pending || 0} evaluadas o listas
            · {data.sent} enviadas protegidas
          </p>
          <div className="market-stats">
            <div>
              <strong>{data.counts.legacy || 0}</strong>Evaluaciones anteriores
            </div>
            <div>
              <strong>{data.counts.stale_cv || 0}</strong>CV pendientes de validación
            </div>
            <div>
              <strong>{data.counts.verified || 0}</strong>Vigentes en las últimas 24 h
            </div>
          </div>
          <section>
            <h2>Reevaluación gradual · México</h2>
            <p>
              {pilot.length} evaluaciones anteriores con vigencia confirmada. Se priorizan CV pendientes y
              después puntuaciones históricas. Revisa el coste y confirma cada lote.
            </p>
            <div className="market-filters">
              {[10, 20, 30, 47].map((n) => (
                <button
                  key={n}
                  disabled={busy || !pilot.length}
                  onClick={() => {
                    filterProfile(false)
                    local(true)
                    cv(false)
                    search('')
                    move(0)
                    change('score')
                    limit('')
                    select(pilot.slice(0, n).map((r) => r.id))
                  }}
                >
                  Seleccionar hasta {n}
                </button>
              ))}
            </div>
            <div className="market-heading">
              <h2>Mantenimiento por lotes</h2>
              <select
                aria-label="Operación de mantenimiento"
                value={mode}
                onChange={(e) => {
                  change(e.target.value as Mode)
                  reset()
                }}
              >
                {Object.entries(modes).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            {mode === 'score' ? (
              <>
                <p>
                  Se admiten evaluaciones anteriores, sin versión o con perfil actualizado y vigencia
                  confirmada. Se conserva la evaluación anterior si falla el modelo. No genera PDF.
                </p>
                {!data.reserve ? (
                  <p className="notice">
                    IA desactivada para lotes. Configura LLM_MAX_INPUT_TOKENS, LLM_INPUT_USD_PER_MILLION y
                    LLM_OUTPUT_USD_PER_MILLION en Configuración y reinicia la API.
                  </p>
                ) : (
                  <div className="market-filters">
                    <label>
                      Presupuesto del lote en USD{' '}
                      <input
                        type="number"
                        min="0"
                        step="any"
                        value={budget}
                        onChange={(e) => limit(e.target.value)}
                      />
                    </label>
                    <span>
                      {data.model} · Reserva estimada {estimate} USD según tarifas y límites configurados
                    </span>
                  </div>
                )}
              </>
            ) : (
              <p>
                {mode === 'verify'
                  ? 'Consulta los portales públicos sin usar IA. Si el anuncio cambió, se conserva la evaluación hasta que sincronices.'
                  : 'Retira de Listas las candidaturas que no superan la revisión final. No se modifican envíos ni se borran archivos.'}
              </p>
            )}
            <div className="market-filters">
              <label>
                <input
                  type="checkbox"
                  checked={byProfile}
                  onChange={(e) => {
                    filterProfile(e.target.checked)
                    reset()
                  }}
                />{' '}
                Perfil actualizado ({data.counts.changed || 0}) o sin versión ({data.counts.untracked || 0})
              </label>
              <input
                type="search"
                placeholder="Empresa, puesto o ID"
                aria-label="Buscar en diagnóstico"
                value={query}
                onChange={(e) => {
                  search(e.target.value)
                  reset()
                }}
              />
              <label>
                <input
                  type="checkbox"
                  checked={onlyCV}
                  onChange={(e) => {
                    cv(e.target.checked)
                    reset()
                  }}
                />{' '}
                Solo CV pendientes
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={mx}
                  onChange={(e) => {
                    local(e.target.checked)
                    reset()
                  }}
                />{' '}
                México según evaluación anterior · {data.counts.mexico || 0} vigentes
              </label>
              <button onClick={() => select(rows.filter(eligible).map((r) => r.id))}>
                Seleccionar página
              </button>
              <button disabled={!selected.length} onClick={() => select([])}>
                Limpiar
              </button>
              <button disabled={blocked} className="primary" onClick={run}>
                {modes[mode]} ({chosen.length})
              </button>
            </div>
            <p>
              {items.length} casos · Máximo 50 por lote. Los indicadores pueden coincidir en la misma vacante.
            </p>
            {rows.map((r) => (
              <article key={r.id} className="diagnostic-row">
                <input
                  type="checkbox"
                  aria-label={'Seleccionar vacante ' + r.id}
                  checked={selected.includes(r.id)}
                  disabled={busy || !eligible(r) || (!selected.includes(r.id) && selected.length >= 50)}
                  onChange={(e) =>
                    select(e.target.checked ? [...selected, r.id] : selected.filter((id) => id !== r.id))
                  }
                />
                <div>
                  <button onClick={() => openJob(r.id)}>
                    #{r.id} · {r.company} · {r.title}
                  </button>
                  <p>
                    {r.profile_state === 'changed'
                      ? 'Perfil actualizado · '
                      : r.profile_state === 'untracked'
                        ? 'Sin versión del perfil · '
                        : ''}
                    {r.legacy ? 'Evaluación anterior · ' : ''}
                    {r.stale_cv ? 'Revisar CV · ' : ''}
                    {status(r)}
                  </p>
                  {!!r.errors.length && (
                    <details>
                      <summary>Problemas de revisión final</summary>
                      {r.errors.map((e, i) => (
                        <p key={i}>{e}</p>
                      ))}
                    </details>
                  )}
                </div>
                <strong>{r.score ?? '—'}</strong>
              </article>
            ))}
            <div className="market-heading">
              <button disabled={!page} onClick={() => move(page - 1)}>
                Anterior
              </button>
              <span>
                {page + 1} de {Math.max(1, Math.ceil(items.length / 20))}
              </span>
              <button disabled={(page + 1) * 20 >= items.length} onClick={() => move(page + 1)}>
                Siguiente
              </button>
            </div>
          </section>
        </>
      )}
    </div>
  )
}
