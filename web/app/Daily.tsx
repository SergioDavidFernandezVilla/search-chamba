import Overview from './Overview'
import { useEffect, useState } from 'react'
import { ArrowUpRight, Check, CalendarDays } from 'lucide-react'
import { agenda, groups, localDay, offsetDay, queue, updateTask, type DailyJob } from './agenda'
import Learning from './Learning'
import { FitSummary } from './Requirements'
import { adjusted, type Dimension, type Report } from './outcomes'
import type { Contact } from './connections'
import type { RequestFn } from './api'
import type { Application } from './metrics'

type Props = {
  onRank: (name: string) => void
  jobs: DailyJob[] | null
  request: RequestFn
  openJob: (id: number) => void
  openContact: (id: number) => void
  openCase: (id: number) => void
}
const labels: Record<string, string> = {
  late: 'Vencido',
  today: 'Hoy',
  upcoming: 'Próximos 7 días',
  undated: 'Sin fecha',
  suggested: 'Sin actividad · 7 días o más',
  later: 'Más adelante',
}

export default function Daily({ onRank, jobs, request, openJob, openCase, openContact }: Props) {
  const [people, contacts] = useState<Contact[] | null>([])
  useEffect(() => {
    let live = true
    if (!jobs) return
    request('/contacts')
      .then((data) => {
        if (live) contacts(data)
      })
      .catch(() => {
        if (live) contacts(null)
      })
    return () => {
      live = false
    }
  }, [jobs, request])
  const [now, tick] = useState(() => new Date())
  const [apps, load] = useState<Application[]>()
  const [filter, select] = useState<keyof typeof groups>('ready')
  const [scope, change] = useState('due')
  const [high, restrict] = useState(false)
  const [strategic, setStrategic] = useState(true)
  const [count, more] = useState(10)
  const [error, fail] = useState(''),
    [message, tell] = useState(''),
    [busy, lock] = useState(false)
  const [reload, retry] = useState(0)
  useEffect(() => {
    let live = true
    if (!jobs) return
    request('/applications')
      .then((rows) => {
        if (live) {
          load(rows)
          fail('')
        }
      })
      .catch(() => {
        if (live) fail('No se pudo actualizar la agenda.')
      })
    return () => {
      live = false
    }
  }, [jobs, request, reload])
  useEffect(() => {
    const timer = setInterval(() => tick(new Date()), 60000)
    return () => clearInterval(timer)
  }, [])
  const [days, period] = useState(180)
  const [dimension, selectDimension] = useState<Dimension>('track')
  const [enabled, enable] = useState(false)
  const [report, results] = useState<Report>()
  const [unavailable, mark] = useState(false)
  useEffect(() => {
    try {
      const saved = sessionStorage.getItem('chamba.learning.v1')
      if (!saved) return
      const config = JSON.parse(saved)
      if ([0, 90, 180, 365].includes(config.days) && ['track', 'ats', 'band'].includes(config.dimension)) {
        period(config.days)
        selectDimension(config.dimension)
        enable(config.enabled === true)
      }
    } catch {
      /* Storage is optional. */
    }
  }, [])
  function preferences(nextDays: number, nextDimension: Dimension, on: boolean) {
    period(nextDays)
    selectDimension(nextDimension)
    enable(on)
    try {
      sessionStorage.setItem(
        'chamba.learning.v1',
        JSON.stringify({ days: nextDays, dimension: nextDimension, enabled: on }),
      )
    } catch {
      /* Keep the current view usable without browser storage. */
    }
  }
  useEffect(() => {
    let live = true
    if (!jobs) return
    mark(false)
    request('/learning?days=' + days)
      .then((data) => {
        if (live) results(data)
      })
      .catch(() => {
        if (live) {
          results(undefined)
          mark(true)
        }
      })
    return () => {
      live = false
    }
  }, [request, jobs, days, reload])
  const current = report?.days === days ? report : undefined
  const groupsForOrder = enabled && filter === 'ready' ? current?.groups[dimension] || [] : []
  const useStrategy = strategic && filter === 'ready'
  const rows = adjusted(queue(jobs || [], now), groupsForOrder, dimension, useStrategy)
  const tasks = agenda(apps || [], now)
  const due = tasks.filter((t) => ['today', 'late'].includes(t.group))
  const pending = scope === 'due' ? due : scope === 'all' ? tasks : tasks.filter((t) => t.group === scope)
  const sent = apps?.filter((a) => localDay(new Date(a.submitted_at)) === localDay(now)).length
  const options = Object.keys(groups) as (keyof typeof groups)[]
  const matches = (k: keyof typeof groups) =>
    rows.filter(
      (r) => (k === 'recent' ? r.recent : r.category === k) && (!high || (r.job.match_score ?? 0) >= 85),
    )
  const list = matches(filter)
  async function save(item: (typeof tasks)[number], later: boolean) {
    lock(true)
    fail('')
    tell('')
    try {
      const event = updateTask(item, later ? offsetDay(new Date(), 1) : null)
      const result = await request('/applications/' + item.app.id + '/events', 'POST', event)
      const recorded_at = new Date().toISOString()
      load((prev) =>
        prev?.map((a) =>
          a.id !== item.app.id
            ? a
            : { ...a, events: [{ ...event, recorded_at, id: result.revision, reason: '' }, ...a.events] },
        ),
      )
      tell(item.app.company + ' · ' + event.note)
      retry((n) => n + 1)
    } catch (e) {
      fail(e instanceof Error ? e.message : 'No se pudo guardar el cambio.')
    } finally {
      lock(false)
    }
  }
  return (
    <div className="daily">
      <div className="flex flex-wrap items-center gap-3">
        <h1>Hoy</h1>
        <span>{now.toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long' })}</span>
        <strong className="ml-auto">{sent ?? '—'} envíos registrados hoy</strong>
      </div>
      {jobs && (
        <Overview
          apps={apps}
          ready={rows.filter((r) => r.category === 'ready').length}
          review={rows.filter((r) => r.category === 'review').length}
          recent={rows.filter((r) => r.recent).length}
          due={due.length}
          now={now}
        />
      )}
      <Learning
        report={current}
        days={days}
        period={(n) => preferences(n, dimension, false)}
        dimension={dimension}
        select={(d) => preferences(days, d, false)}
        enabled={enabled}
        enable={(on) => preferences(days, dimension, on)}
        error={unavailable}
        retry={() => retry((n) => n + 1)}
      />
      <div className="day-grid">
        <section>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2>Vacantes</h2>
            <label>
              <input
                type="checkbox"
                checked={high}
                onChange={(e) => {
                  restrict(e.target.checked)
                  more(10)
                }}
              />{' '}
              Afinidad de 85 o más
            </label>
          </div>
          <div className="day-tabs">
            {options.map((k) => (
              <button
                key={k}
                aria-pressed={k === filter}
                onClick={() => {
                  select(k)
                  more(10)
                }}
              >
                {groups[k]} <b>{jobs ? matches(k).length : '—'}</b>
              </button>
            ))}
          </div>
          {filter === 'ready' && (
            <label>
              Ordenar por{' '}
              <select
                value={strategic ? 'strategy' : 'base'}
                onChange={(e) => setStrategic(e.target.value === 'strategy')}
              >
                <option value="strategy">Prioridad estratégica</option>
                <option value="base">Prioridad base</option>
              </select>
            </label>
          )}
          <p>
            {useStrategy
              ? '60 % prioridad base y 40 % competitividad, con ajustes por canal y ubicación. El historial opcional se aplica al final.'
              : filter === 'recent'
                ? 'Por fecha de publicación o de detección si no hay fecha válida.'
                : 'Orden por prioridad, afinidad y fecha. Se excluyen vacantes con impedimentos.'}
          </p>
          {!!list.length && (
            <button
              disabled={busy}
              onClick={async () => {
                lock(true)
                try {
                  onRank(
                    await request('/calibration', 'POST', {
                      stage: 'ranking',
                      ids: list.slice(0, 100).map((r) => r.job.id),
                      context: [
                        'Hoy',
                        groups[filter],
                        high ? '85+' : '',
                        useStrategy ? 'Estratégico' : 'Base',
                        groupsForOrder.length ? dimension : '',
                      ]
                        .filter(Boolean)
                        .join(' · '),
                    }),
                  )
                } catch (e) {
                  fail((e as Error).message)
                } finally {
                  lock(false)
                }
              }}
            >
              Evaluar este orden ({Math.min(list.length, 100)})
            </button>
          )}
          {!jobs ? (
            <p>Cargando vacantes…</p>
          ) : !list.length ? (
            <p className="day-empty">Sin vacantes en esta selección.</p>
          ) : (
            list
              .slice(0, count)
              .map(({ job: j, reason, known, recent, stamp, base, priority, change: delta }) => (
                <button className="day-row" key={j.id} onClick={() => openJob(j.id)}>
                  <span>
                    <small>
                      {j.company} · {known ? 'Publicada' : 'Detectada'}{' '}
                      {recent
                        ? 'hace menos de 24 h'
                        : stamp
                          ? new Date(stamp).toLocaleDateString('es-MX')
                          : 'sin fecha'}
                    </small>
                    <strong>{j.title}</strong>
                    <small>{useStrategy ? j.analysis.strategy?.reason || reason : reason}</small>
                  </span>
                  <span>
                    {priority != null && <strong>Prioridad {priority}</strong>}
                    {delta !== 0 && (
                      <small>
                        Historial {delta > 0 ? '+' : ''}
                        {delta} · Antes {base}
                      </small>
                    )}
                    {useStrategy && j.analysis.strategy?.score != null && (
                      <small>Competitividad {j.analysis.strategy.score}</small>
                    )}
                    <FitSummary a={j.analysis} score={j.match_score} />
                  </span>
                  <ArrowUpRight size={16} />
                </button>
              ))
          )}
          {list.length > count && <button onClick={() => more((n) => n + 10)}>Ver más vacantes</button>}
        </section>
        <section>
          {!people && <p role="alert">No se pudieron consultar los pendientes de la red.</p>}
          {people?.some((c) => c.due && c.due <= localDay(now)) && (
            <div className="net-due">
              <h2>Red profesional</h2>
              {people
                .filter((c) => c.due && c.due <= localDay(now))
                .map((c) => (
                  <button key={c.id} onClick={() => openContact(c.id)}>
                    <strong>
                      {c.alias} · {c.company}
                    </strong>
                    <small>
                      {c.due} · {c.next_action}
                    </small>
                  </button>
                ))}
            </div>
          )}
          <h2>Seguimientos{apps && '· ' + due.length + ' pendientes hoy'}</h2>
          <select aria-label="Periodo de seguimiento" value={scope} onChange={(e) => change(e.target.value)}>
            <option value="due">Hoy y vencidos ({due.length})</option>
            {['upcoming', 'undated', 'suggested', 'later'].map((k) => (
              <option key={k} value={k}>
                {labels[k]} ({tasks.filter((t) => t.group === k).length})
              </option>
            ))}
            <option value="all">Todos ({tasks.length})</option>
          </select>
          {error && (
            <div role="alert">
              {error}
              <button disabled={busy} onClick={() => retry((n) => n + 1)}>
                Actualizar agenda
              </button>
            </div>
          )}
          {message && <p role="status">{message}</p>}
          {!apps ? (
            !error && <p>Cargando agenda…</p>
          ) : !pending.length ? (
            <p className="day-empty">Sin pendientes en este periodo.</p>
          ) : (
            pending.map((item) => (
              <article key={item.app.id}>
                <small className={item.group === 'late' ? 'urgent' : ''}>
                  {labels[item.group]} {item.due}
                </small>
                <button className="case-link" disabled={busy} onClick={() => openCase(item.app.id)}>
                  {item.app.company} · {item.app.title}
                  <ArrowUpRight size={15} />
                </button>
                <p>{item.action}</p>
                <div className="flex flex-wrap gap-2">
                  <button disabled={busy} onClick={() => save(item, false)}>
                    <Check size={15} />
                    {item.suggested ? 'Descartar' : 'Completar'}
                  </button>
                  {(!item.due || item.due <= localDay(now)) && (
                    <button disabled={busy} onClick={() => save(item, true)}>
                      <CalendarDays size={15} />
                      Mañana
                    </button>
                  )}
                </div>
              </article>
            ))
          )}
          {scope === 'due' && tasks.some((t) => t.suggested) && (
            <button className="suggestion" onClick={() => change('suggested')}>
              Revisar envíos sin actividad ({tasks.filter((t) => t.suggested).length})
            </button>
          )}
          <p>Las acciones se registran localmente. No se envían mensajes.</p>
        </section>
      </div>
    </div>
  )
}
