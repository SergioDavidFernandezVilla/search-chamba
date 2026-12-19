import { MailIdentities } from './MailIdentities'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, request } from './api'
import { agenda, localDay } from './agenda'
import { summarize, type Application } from './metrics'

import { ProfessionalInbox, type Suggestion } from './ProfessionalInbox'
type Inbox = { configured: boolean; pending: Suggestion[] }

export function MailPanel({
  apps,
  open,
  refresh,
}: {
  apps: Application[]
  open: (id: number) => void
  refresh: () => Promise<void>
}) {
  const [addresses, bind] = useState<Record<string, string>>({})
  const [inbox, set] = useState<Inbox>()
  const [message, tell] = useState(''),
    [error, fail] = useState('')
  const [auto, toggle] = useState(false),
    [busy, lock] = useState(false)
  const [now, tick] = useState(() => new Date())
  const [mailAlerts, configure] = useState('all')
  const [alerts, notify] = useState(false)
  const running = useRef(false)
  const pending = useMemo(
    () => agenda(apps, now).filter((i) => ['suggested', 'late', 'today', 'undated'].includes(i.group)),
    [apps, now],
  )
  const mails = useMemo(() => inbox?.pending || [], [inbox])
  useEffect(() => {
    let live = true
    request('/mail')
      .then((v) => {
        if (live) set(v)
      })
      .catch(() => {
        if (live) fail('No se pudieron leer los avisos locales.')
      })
    toggle(localStorage.getItem('chamba.mail.auto') === '1')
    configure(localStorage.getItem('chamba.mail.alerts') || 'all')
    notify(
      localStorage.getItem('chamba.alerts') === '1' &&
        'Notification' in window &&
        Notification.permission === 'granted',
    )
    const timer = setInterval(() => tick(new Date()), 60000)
    return () => {
      live = false
      clearInterval(timer)
    }
  }, [])
  useEffect(() => {
    if (!alerts || !inbox || !('Notification' in window) || Notification.permission !== 'granted') return
    const key = 'chamba.notified'
    const saved = JSON.parse(localStorage.getItem(key) || 'null')
    const seen = new Set(saved?.day === localDay(now) ? saved.ids : [])
    const ids = [
      ...pending.map((i) => 't' + i.app.id + '-' + (i.app.events[0]?.id || 0)),
      ...mails
        .filter(
          (m) =>
            mailAlerts === 'all' ||
            (mailAlerts === 'priority' &&
              ['offer', 'screen', 'technical', 'final', 'assessment'].includes(m.kind)),
        )
        .map((m) => 'm' + m.message_id),
    ]
    const count = ids.filter((id) => !seen.has(id)).length
    if (!count) return
    try {
      new Notification('Search Chamba', {
        body: 'Avisos por revisar en Seguimiento · ' + count,
        tag: 'chamba',
      })
      localStorage.setItem(key, JSON.stringify({ day: localDay(now), ids: [...new Set([...seen, ...ids])] }))
    } catch {
      fail('El navegador no admite avisos de escritorio. Los avisos locales siguen disponibles.')
    }
  }, [alerts, inbox, mails, mailAlerts, now, pending])
  const action = useCallback(async (task: () => Promise<void>) => {
    if (running.current) return
    running.current = true
    lock(true)
    fail('')
    tell('')
    try {
      await task()
      set(await request('/mail'))
    } catch (e) {
      fail(e instanceof Error ? e.message : 'No se pudo actualizar Gmail.')
    } finally {
      running.current = false
      lock(false)
    }
  }, [])
  const sync = useCallback(
    (account = '') => {
      action(async () => {
        const r = await request('/mail/sync?account=' + encodeURIComponent(account), 'POST')
        tell(
          'Mensajes revisados · ' +
            r.checked +
            ' · Avisos nuevos · ' +
            r.added +
            (r.failed ? ' · Cuentas con errores · ' + r.failed : '') +
            (r.limited ? ' · Hay más mensajes por revisar.' : ''),
        )
      })
    },
    [action],
  )
  useEffect(() => {
    if (!auto || !inbox?.configured) return
    const timer = setInterval(() => {
      if (!document.hidden) sync()
    }, 900000)
    return () => clearInterval(timer)
  }, [auto, inbox?.configured, sync])
  async function permission() {
    const enabled =
      !alerts && 'Notification' in window && (await Notification.requestPermission()) === 'granted'
    if (!alerts && !enabled) fail('No se concedió permiso para notificaciones de escritorio.')
    notify(enabled)
    localStorage.setItem('chamba.alerts', enabled ? '1' : '0')
  }
  function review(item: Suggestion, stage?: string) {
    action(async () => {
      await request('/mail/' + encodeURIComponent(item.message_id) + '/review', 'POST', {
        action: stage ? 'accept' : 'dismiss',
        revision: item.revision,
        stage,
      })
      if (stage) await refresh()
      tell(stage ? 'Etapa registrada.' : 'Aviso archivado.')
    })
  }
  return (
    <details className="followup">
      <summary>
        Avisos y correo · {pending.length + mails.length}
        {error ? ' · Revisar error' : ''}
      </summary>
      <div className="flex gap-3 flex-wrap items-center justify-between">
        <button aria-pressed={alerts} onClick={permission}>
          {alerts ? 'Desactivar avisos de escritorio' : 'Activar avisos de escritorio'}
        </button>
      </div>
      {pending.length > 0 && (
        <details>
          <summary>Seguimientos pendientes · {pending.length}</summary>
          {pending.map((i) => (
            <button className="mail-row" key={i.app.id} onClick={() => open(i.app.id)}>
              <strong>
                {i.app.company} · {i.app.title}
              </strong>{' '}
              {i.due || 'Sin fecha'} · {i.action}
            </button>
          ))}
        </details>
      )}
      <MailIdentities onAccounts={bind} refresh={busy} sync={sync} busy={busy} />
      <details open={mails.length > 0}>
        <summary>Bandeja profesional · Gmail · {mails.length} por revisar</summary>
        {inbox && !inbox.configured ? (
          <p>
            Sin conectar. Guarda el cliente OAuth de escritorio en <code>data/gmail-client.json</code> y
            ejecuta <code>python -m backend.gmail</code>. Después, vuelve a Seguimiento.
          </p>
        ) : (
          inbox && (
            <div className="flex gap-4 flex-wrap items-center my-3">
              <button className="primary" disabled={busy} onClick={() => sync()}>
                {busy ? 'Actualizando…' : 'Consultar Gmail'}
              </button>
              <label>
                <input
                  type="checkbox"
                  checked={auto}
                  onChange={(e) => {
                    toggle(e.target.checked)
                    localStorage.setItem('chamba.mail.auto', e.target.checked ? '1' : '0')
                  }}
                />{' '}
                Cada 15 minutos con Seguimiento visible
              </label>
            </div>
          )
        )}
        <p>
          Solo lectura · Últimos 30 días. Comprueba el hilo antes de confirmar. No se envía ningún correo.
        </p>
        <label>
          Avisos de correo en escritorio{' '}
          <select
            value={mailAlerts}
            onChange={(e) => {
              configure(e.target.value)
              localStorage.setItem('chamba.mail.alerts', e.target.value)
            }}
          >
            <option value="all">Todos</option>
            <option value="priority">Entrevistas, pruebas y ofertas</option>
            <option value="none">Ninguno</option>
          </select>
        </label>
        <ProfessionalInbox
          mails={mails}
          apps={apps}
          addresses={addresses}
          busy={busy}
          review={review}
          open={open}
          update={(item, path, body) =>
            action(async () => {
              await request('/mail/' + encodeURIComponent(item.message_id) + '/' + path, 'POST', body)
              tell(
                path === 'link'
                  ? 'Candidatura vinculada. Revisa la etapa antes de confirmar.'
                  : 'Contacto vinculado a este remitente.',
              )
            })
          }
        />
      </details>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </details>
  )
}

export function CompareCV({ apps }: { apps: Application[] }) {
  const [left, setLeft] = useState(''),
    [right, setRight] = useState('')
  const versions = new Map<string, Application[]>()
  for (const app of apps) {
    const key =
      app.archived_pdf && app.cv_version
        ? 'PDF ' + app.cv_version
        : !app.archived && app.selection && app.cv_bullets?.length
          ? 'Selección ' + app.selection
          : null
    if (key) versions.set(key, [...(versions.get(key) || []), app])
  }
  const keys = [...versions.keys()]
  const a = versions.has(left) ? left : keys[0]
  const b = versions.has(right) && right !== a ? right : keys.find((k) => k !== a)
  return (
    <details className="followup">
      <summary>Comparar dos CV enviados · {keys.length} versiones</summary>
      {!a || !b ? (
        <p>Se necesitan dos versiones con PDF archivado o selección de logros registrada.</p>
      ) : (
        <>
          <div className="cv-pair">
            {[a, b].map((key, i) => {
              const counterpart = i ? a : b
              const rows = versions.get(key)!,
                first = rows[0],
                stats = summarize(rows)
              const other = versions.get(counterpart)![0]
              const unique = (first.cv_bullets || []).filter((id) => !other.cv_bullets?.includes(id))
              return (
                <article key={i}>
                  <label>
                    CV {i ? 'B' : 'A'}{' '}
                    <select
                      value={key}
                      onChange={(e) => (i ? setRight(e.target.value) : setLeft(e.target.value))}
                    >
                      {keys.map((v) => (
                        <option key={v} disabled={v === (i ? a : b)} value={v}>
                          {versions.get(v)![0].company} · {v}
                        </option>
                      ))}
                    </select>
                  </label>
                  <h3>{first.title}</h3>
                  <p>
                    {stats.total} envíos · {stats.rate(stats.replies)} con respuesta
                  </p>
                  <p>
                    Entrevistas · {stats.interviews} ({stats.rate(stats.interviews)})
                  </p>
                  <p>
                    Ofertas · {stats.offers} ({stats.rate(stats.offers)})
                  </p>
                  <p>Logros exclusivos · {unique.join(', ') || 'Ninguno registrado'}</p>
                  {first.archived_pdf ? (
                    <a href={api + '/applications/' + first.id + '/snapshot/pdf'}>Descargar PDF original</a>
                  ) : (
                    <small>Selección histórica de logros · Sin copia verificable del PDF.</small>
                  )}
                </article>
              )
            })}
          </div>
          <p>
            Las tasas usan los envíos del periodo. Las diferencias pueden depender del puesto y del tiempo
            transcurrido.
          </p>
        </>
      )}
    </details>
  )
}
