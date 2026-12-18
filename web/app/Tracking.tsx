import { MailPanel, CompareCV } from './Followup'
import { Original } from './LocalReview'
import Conversions from './Conversions'
import { ModelOutcomes } from './Evaluations'
import { Channel } from './Channel'
import { channels, referrals, type Link } from './connections'
import Interview from './Interview'
import { useEffect, useState } from 'react'
import { Application, closed, stageOf, stages, summarize } from './metrics'
import { agenda, localDay as day, updateTask, offsetDay } from './agenda'
import { CalendarClock, Check, ChevronRight, Plus } from 'lucide-react'

type RequestFn = (path: string, method?: string, data?: unknown) => Promise<any>
const when = (date: string) =>
  new Date(date).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })
const dateLabel = (date: string) =>
  new Date(date + 'T12:00').toLocaleDateString('es-MX', { day: 'numeric', month: 'short', year: 'numeric' })
function deadline(date: string, today: string) {
  return !date ? 'Sin fecha' : date === today ? 'Hoy' : (date < today ? 'Vencida · ' : '') + dateLabel(date)
}

function Stats({ rows, tracks }: { rows: Application[]; tracks: Record<string, string> }) {
  const [source, group] = useState('0')
  const s = summarize(rows)
  const groups = new Map<string, Application[]>()
  for (const row of rows) {
    const key =
      source === '2'
        ? channels[row.channel || 'unknown']
        : source === '1'
          ? row.ats
          : tracks[row.track || ''] || 'Sin clasificar'
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(row)
  }
  return (
    <section className="stats">
      <div className="numbers">
        {[
          ['Enviadas', s.total, 'Total'],
          ['Respuestas', s.replies, s.rate(s.replies)],
          ['Entrevistas', s.interviews, s.rate(s.interviews)],
          ['Ofertas', s.offers, s.rate(s.offers)],
          ['Contrataciones', s.hires, s.rate(s.hires)],
        ].map(([label, n, p]) => (
          <div key={label}>
            {label}
            <strong>{n}</strong>
            <small>{p}</small>
          </div>
        ))}
      </div>
      <p>Primera respuesta registrada en promedio · {s.delay}</p>
      <details>
        <summary>Comparar resultados y ver cómo se calculan</summary>
        <p>
          Interés positivo · {s.positive} ({s.rate(s.positive)}) · Rechazos actuales · {s.rejected} (
          {s.rate(s.rejected)}) · Sin respuesta registrada · {s.total - s.replies}
        </p>
        <select aria-label="Agrupar por" value={source} onChange={(e) => group(e.target.value)}>
          <option value="0">Por especialidad</option>
          <option value="1">Por portal</option>
          <option value="2">Por canal de contratación</option>
        </select>
        <div className="overflow-x-auto">
          <table>
            <thead>
              <tr>
                <th>{source === '2' ? 'Canal' : source === '1' ? 'Portal' : 'Especialidad'}</th>
                <th>Enviadas</th>
                <th>Respuestas</th>
                <th>Entrevistas</th>
                <th>Conversión a entrevista</th>
                <th>Ofertas</th>
                <th>Conversión a oferta</th>
                <th>Referencias confirmadas</th>
              </tr>
            </thead>
            <tbody>
              {Array.from(groups, ([key, items]) => {
                const g = summarize(items)
                return (
                  <tr key={key}>
                    <th>{key}</th>
                    <td>{g.total}</td>
                    <td>{g.replies}</td>
                    <td>{g.interviews}</td>
                    <td>{g.rate(g.interviews)}</td>
                    <td>{g.offers}</td>
                    <td>{g.rate(g.offers)}</td>
                    <td>{items.filter((item) => item.referral === 'confirmed').length}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p>
          Cada porcentaje usa los envíos del periodo. Cada candidatura cuenta una vez por hito. La primera
          respuesta incluye rechazos, entrevistas y ofertas. Solo cuentan entrevistas registradas. Una
          contratación implica oferta. Los tiempos usan la fecha de registro.
        </p>
      </details>
    </section>
  )
}

function Editor({
  a,
  save,
  busy,
  request,
  attributed,
  now,
}: {
  now: Date
  attributed: (v: Link) => void
  request: RequestFn
  a: Application
  save: (event: unknown) => void
  busy: boolean
}) {
  const latest = a.events[0]
  const task = agenda([a], now)[0]
  const [editing, edit] = useState(false)
  const [stage, set] = useState(stageOf(a))
  const ended = closed.includes(stage)
  return (
    <section className="editor" tabIndex={-1} aria-label={a.title}>
      <button
        className="back-to-cases"
        onClick={() => {
          const row = document.querySelector<HTMLButtonElement>('.tracking .cases [aria-pressed=true]')
          row?.focus()
          row?.scrollIntoView({ block: 'center' })
        }}
      >
        Volver a candidaturas
      </button>
      <div className="case-heading">
        <span>
          {a.company} · {a.ats}
        </span>
        <strong>{stages[stageOf(a)]}</strong>
      </div>
      <h2>{a.title}</h2>
      {task && (
        <div className="next-step">
          <strong>
            <CalendarClock size={17} />
            {task.suggested ? 'Sugerencia' : 'Próxima acción · ' + deadline(task.due, day(now))}
          </strong>
          <p>{task.action}</p>
          {!editing && (
            <div className="flex flex-wrap gap-2">
              <button disabled={busy} onClick={() => save(updateTask(task, null))}>
                <Check />
                {task.suggested ? 'Descartar sugerencia' : 'Completar'}
              </button>
              <button disabled={busy} onClick={() => save(updateTask(task, offsetDay(now, 1)))}>
                Programar para mañana
              </button>
            </div>
          )}
        </div>
      )}
      <button className="primary" disabled={busy} aria-expanded={editing} onClick={() => edit(!editing)}>
        {editing ? (
          'Ocultar formulario'
        ) : (
          <>
            <Plus />
            Registrar avance
          </>
        )}
      </button>
      <div hidden={!editing}>
        <form
          id="progress"
          onSubmit={(e) => {
            e.preventDefault()
            save({
              stage,
              revision: latest?.id || 0,
              due: null,
              ...Object.fromEntries(Array.from(new FormData(e.currentTarget)).filter(([, v]) => v !== '')),
            })
          }}
        >
          <label>
            Etapa
            <select value={stage} onChange={(e) => set(e.target.value)}>
              {Object.entries(stages).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          {stage === 'rejected' && (
            <label>
              Motivo del rechazo
              <input name="reason" maxLength={500} defaultValue={latest?.reason} />
            </label>
          )}
          <label>
            Nota para el historial
            <textarea
              name="note"
              maxLength={5000}
              placeholder="Acuerdos, comentarios o preguntas de entrevista"
            />
          </label>
          {!ended ? (
            <>
              <label>
                Próxima acción
                <input
                  name="next_action"
                  maxLength={300}
                  defaultValue={latest?.next_action}
                  placeholder="Ej. Confirmar horario de entrevista"
                />
              </label>
              <label>
                Fecha pendiente
                <input name="due" type="date" defaultValue={latest?.due || ''} />
              </label>
            </>
          ) : (
            task && <p>Al cerrar la candidatura se quitará el pendiente.</p>
          )}
          <button className="primary" disabled={busy}>
            {busy ? 'Guardando…' : 'Guardar actualización'}
          </button>
        </form>
      </div>
      <h3>Historial</h3>
      <div className="timeline">
        {a.events.map((e) => (
          <article key={e.id}>
            <strong>{stages[e.stage]}</strong> <time>{when(e.recorded_at)}</time>
            {e.reason && <p>Motivo · {e.reason}</p>}
            <p className="whitespace-pre-wrap">{e.note}</p>
            {e.next_action && (
              <small>
                Acción prevista{e.due ? ' · ' + dateLabel(e.due) : ''} · {e.next_action}
              </small>
            )}
          </article>
        ))}
        <article>
          <strong>Enviada</strong> <time>{when(a.submitted_at)}</time>
          <p className="whitespace-pre-wrap">{a.notes}</p>
        </article>
      </div>
      <details>
        <summary>Documentos y canal de envío</summary>
        {a.cv_version && <p>Versión del PDF generado · {a.cv_version}</p>}
        {a.selection && <small>Selección de logros del CV · {a.selection}</small>}
        {a.archived ? (
          <Original id={a.id} request={request} />
        ) : (
          <small>Envío anterior sin copia histórica.</small>
        )}
        <p>
          {channels[a.channel || 'unknown']} · {referrals[a.referral || 'none']}
        </p>
        <Channel id={a.id} request={request} saved={attributed} />
      </details>
      <Interview a={a} request={request} />
    </section>
  )
}

export default function Tracking({
  request,
  tracks,
  initial,
  remember,
}: {
  remember: (id: number) => void
  request: RequestFn
  tracks: Record<string, string>
  initial?: number
}) {
  const [data, load] = useState<Application[]>(),
    [selected, pick] = useState(initial)
  const [query, search] = useState(''),
    [stage, filter] = useState(''),
    [period, limit] = useState('')
  const [busy, lock] = useState(false),
    [error, fail] = useState(''),
    [message, show] = useState('')
  useEffect(() => {
    request('/applications')
      .then(load)
      .catch((e) => fail(e.message))
  }, [request])
  const [now, tick] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => tick(new Date()), 60000)
    return () => clearInterval(timer)
  }, [])
  const today = day(now)
  const cutoff = new Date()
  cutoff.setDate(cutoff.getDate() - Number(period) + 1)
  cutoff.setHours(0, 0, 0, 0)
  const cohort = (data || []).filter((a) => !period || day(new Date(a.submitted_at)) >= day(cutoff))
  const due = (a: Application) => a.events[0]?.due || '9999-12-31'
  const rows = cohort
    .filter(
      (a) =>
        (!stage ||
          (stage === 'due'
            ? due(a) <= today
            : stage === 'open'
              ? !closed.includes(stageOf(a))
              : stageOf(a) === stage)) &&
        (a.company + ' ' + a.title).toLowerCase().includes(query.trim().toLowerCase()),
    )
    .sort((a, b) => due(a).localeCompare(due(b)))
  const active = rows.find((a) => a.id === selected) || rows[0]
  function selectCase(id: number, fromInbox = false) {
    pick(id)
    remember(id)
    show('')
    fail('')
    if (fromInbox || window.matchMedia('(max-width:740px)').matches) {
      requestAnimationFrame(() => {
        const detail = document.querySelector<HTMLElement>('.tracking .editor')
        detail?.focus({ preventScroll: true })
        detail?.scrollIntoView({ block: 'start' })
      })
    }
  }
  useEffect(() => {
    const row = document.querySelector<HTMLElement>('.tracking .cases [aria-pressed=true]')
    const list = row?.parentElement
    if (!row || !list) return
    const top = row.getBoundingClientRect().top - list.getBoundingClientRect().top
    if (top < 0 || top + row.offsetHeight > list.clientHeight) list.scrollTop += top - 5
  }, [active?.id])
  async function save(event: unknown) {
    lock(true)
    fail('')
    show('')
    try {
      await request('/applications/' + active.id + '/events', 'POST', event)
      show('Actualización guardada en ' + active.company)
      pick(active.id)
      remember(active.id)
      filter('')
      load(await request('/applications'))
    } catch (e) {
      fail(e instanceof Error ? e.message : 'Error al guardar')
    } finally {
      lock(false)
    }
  }
  return (
    <div className="tracking">
      <div className="flex flex-wrap justify-between gap-3">
        <h1>Seguimiento</h1>
        <select aria-label="Periodo de envío" value={period} onChange={(e) => limit(e.target.value)}>
          <option value="">Todos los envíos</option>
          <option value="30">Últimos 30 días</option>
          <option value="90">Últimos 90 días</option>
        </select>
      </div>
      {error && (
        <p role="alert" className="warn">
          {error}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {!data ? (
        !error && <p>Cargando candidaturas…</p>
      ) : (
        <>
          <div className="tracking-tools">
            <MailPanel
              apps={data}
              open={(id) => {
                selectCase(id, true)
                filter('')
                search('')
                limit('')
              }}
              refresh={async () => load(await request('/applications'))}
            />
            <details>
              <summary>Resultados y comparación de CV</summary>
              <Stats rows={cohort} tracks={tracks} />
              <ModelOutcomes since={period ? cutoff.toISOString() : ''} />
              <CompareCV apps={cohort} />
              <Conversions
                request={request}
                tracks={tracks}
                since={period ? cutoff.toISOString() : ''}
                rows={data}
              />
            </details>
          </div>
          <div className="case-search">
            <input
              aria-label="Buscar candidaturas"
              placeholder="Puesto o empresa"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            <select aria-label="Filtrar por etapa" value={stage} onChange={(e) => filter(e.target.value)}>
              <option value="">Todas las etapas</option>
              <option value="open">En curso</option>
              <option value="due">Hoy y vencidas ({cohort.filter((a) => due(a) <= today).length})</option>
              {Object.entries(stages).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <span aria-live="polite">
              {rows.length} de {cohort.length}
            </span>
            {(query || period || stage) && (
              <button
                onClick={() => {
                  filter('')
                  search('')
                  limit('')
                }}
              >
                Limpiar filtros
              </button>
            )}
          </div>
          {!active ? (
            <section className="empty">
              {data.length
                ? 'Sin coincidencias. Revisa los filtros.'
                : 'Marca una vacante como enviada para comenzar el seguimiento.'}
            </section>
          ) : (
            <div className="tracker-grid">
              <section className="cases">
                {rows.map((a) => (
                  <button
                    key={a.id}
                    disabled={busy}
                    aria-pressed={active.id === a.id}
                    onClick={() => selectCase(a.id)}
                  >
                    <small>
                      {a.company} · {dateLabel(day(new Date(a.events[0]?.recorded_at || a.submitted_at)))}
                    </small>
                    <strong>{a.title}</strong>
                    <span>{stages[stageOf(a)]}</span>
                    <ChevronRight />
                    {a.events[0]?.next_action && (
                      <small className={due(a) <= today ? 'urgent' : ''}>
                        {deadline(a.events[0].due || '', today)} · {a.events[0].next_action}
                      </small>
                    )}
                  </button>
                ))}
              </section>
              <Editor
                now={now}
                attributed={(v) =>
                  load((prev) =>
                    prev?.map((row) =>
                      row.id === v.job_id ? { ...row, channel: v.channel, referral: v.referral } : row,
                    ),
                  )
                }
                request={request}
                key={active.id + '-' + active.events[0]?.id}
                a={active}
                save={save}
                busy={busy}
              />
            </div>
          )}
        </>
      )}
    </div>
  )
}
