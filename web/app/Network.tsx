import { useEffect, useState } from 'react'
import { Channel, options } from './Channel'
import {
  channels,
  draft,
  interactions,
  kinds,
  referrals,
  type Role,
  type Contact,
  type Link,
  type RequestFn,
} from './connections'
import { localDay } from './agenda'

type Timeline = {
  events: { kind: string; note: string; recorded_at: string; title?: string; company?: string }[]
  links: (Link & { title: string; company: string })[]
}
type Props = { jobs: Role[] | null; request: RequestFn; initial?: number }

function Draft({ contact, role }: { contact: Contact; role?: Role }) {
  const [en, language] = useState(false),
    [style, choose] = useState('intro'),
    [proof, add] = useState('')
  const [text, edit] = useState<string | null>(null),
    [message, tell] = useState('')
  return (
    <details>
      <summary>Preparar mensaje</summary>
      <div
        className="net-fields"
        onChange={() => {
          edit(null)
          tell('')
        }}
      >
        <select aria-label="Propósito" value={style} onChange={(e) => choose(e.target.value)}>
          {options({
            intro: 'Presentación',
            referral: 'Pedir referencia',
            followup: 'Seguimiento',
            thanks: 'Agradecimiento',
          })}
        </select>
        <select aria-label="Idioma" value={Number(en)} onChange={(e) => language(e.target.value === '1')}>
          <option value="0">Español</option>
          <option value="1">English</option>
        </select>
        {role?.analysis?.cv_report?.positioning && (
          <small>
            Enfoque del CV · {role.analysis.cv_report.positioning.headline}. Escribe tu propia presentación
            para sustituir la sugerida.
          </small>
        )}
        <label>
          Presentación o logro real en el idioma elegido
          <input value={proof} onChange={(e) => add(e.target.value)} maxLength={500} />
        </label>
      </div>
      <label>
        Borrador editable
        <textarea
          value={text ?? draft(contact, role, style, en, proof)}
          onChange={(e) => {
            edit(e.target.value)
            tell('')
          }}
        />
      </label>
      <button
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text ?? draft(contact, role, style, en, proof))
            tell('Copiado.')
          } catch {
            tell('Selecciona el texto y cópialo manualmente.')
          }
        }}
      >
        Copiar borrador
      </button>
      <small role="status">{message} Solo se prepara texto local. No se envía ni se guarda.</small>
    </details>
  )
}

export default function Network({ jobs, request, initial }: Props) {
  const [people, load] = useState<Contact[]>(),
    [key, pick] = useState(initial),
    [adding, create] = useState(false)
  const [data, history] = useState<Timeline>(),
    [job, select] = useState(0),
    [query, search] = useState('')
  const [error, fail] = useState(''),
    [busy, lock] = useState(false),
    [reload, retry] = useState(0),
    [message, tell] = useState('')
  const rows = (people || []).filter((c) =>
    (c.alias + ' ' + c.company + ' ' + c.role).toLowerCase().includes(query.toLowerCase()),
  )
  const current = adding ? undefined : rows.find((c) => c.id === key) || rows[0]
  const id = current?.id
  const role = jobs?.find((j) => j.id === job)
  useEffect(() => {
    let live = true
    request('/contacts')
      .then((r) => {
        if (live) load(r)
      })
      .catch(() => {
        if (live) fail('No se pudo cargar la red.')
      })
    return () => {
      live = false
    }
  }, [request, reload])
  useEffect(() => {
    history(undefined)
    if (!id) return
    let live = true
    request('/contacts/' + id + '/events')
      .then((r) => {
        if (live) history(r)
      })
      .catch(() => {
        if (live) fail('No se pudo cargar la actividad.')
      })
    return () => {
      live = false
    }
  }, [id, request, reload])
  useEffect(() => select(0), [id])
  async function save(path: string, method: string, values: object) {
    lock(true)
    fail('')
    tell('')
    try {
      const result = await request(path, method, { revision: current?.revision || 0, ...values })
      const next = await request('/contacts')
      load(next)
      pick(result.removed ? undefined : result.id || id)
      search('')
      create(false)
      retry((n) => n + 1)
      tell(result.removed ? 'Contacto eliminado.' : 'Cambios guardados localmente.')
    } catch (e) {
      fail(e instanceof Error ? e.message : 'No se pudo guardar.')
    } finally {
      lock(false)
    }
  }
  const today = localDay(new Date())
  const due = (people || []).filter((c) => c.due && c.due <= today)
  const reminder = (
    <>
      <label>
        Próxima acción
        <input
          name="next_action"
          maxLength={300}
          defaultValue={current?.next_action}
          placeholder="Deja ambos campos vacíos para cerrar el pendiente"
        />
      </label>
      <label>
        Fecha
        <input type="date" name="due" defaultValue={current?.due || ''} />
      </label>
    </>
  )
  return (
    <div className="network">
      <div className="flex flex-wrap gap-3 items-center">
        <h1>Red profesional</h1>
        <span>
          {people?.length ?? '—'} contactos · {due.length} pendientes hoy
        </span>
        <button
          className="primary ml-auto"
          disabled={busy || !people}
          onClick={() => {
            create(true)
            tell('')
          }}
        >
          Nuevo contacto
        </button>
      </div>
      <p>
        Registra alias y contexto profesional. Evita datos privados. Los registros se guardan en SQLite local.
      </p>
      {error && (
        <div role="alert" className="warn">
          {error}
          <button
            onClick={() => {
              fail('')
              retry((n) => n + 1)
            }}
          >
            Recargar
          </button>
        </div>
      )}
      {message && <p role="status">{message}</p>}
      <div className="tracker-grid">
        <section className="cases">
          <input
            type="search"
            aria-label="Buscar contactos"
            placeholder="Alias, empresa o cargo"
            value={query}
            onChange={(e) => {
              search(e.target.value)
              create(false)
            }}
          />
          {rows.map((c) => (
            <button
              disabled={busy}
              key={c.id}
              aria-pressed={id === c.id}
              onClick={() => {
                pick(c.id)
                create(false)
                tell('')
              }}
            >
              <strong>
                {c.alias} · {c.company}
              </strong>
              <small>{c.role || kinds[c.kind]}</small>
              {c.next_action && (
                <small className={c.due && c.due <= today ? 'urgent' : ''}>
                  {c.due} {c.next_action}
                </small>
              )}
            </button>
          ))}
          {!rows.length && (
            <p>
              {!people ? 'Cargando…' : people.length ? 'Sin coincidencias.' : 'Agrega tu primer contacto.'}
            </p>
          )}
        </section>
        {people && (current || adding || !people.length) && (
          <section className="editor" key={(id || 0) + '-' + current?.revision}>
            <h2>{current ? current.alias + ' · ' + current.company : 'Nuevo contacto'}</h2>
            <details open={!current}>
              <summary>{current ? 'Editar datos y recordatorio' : 'Datos profesionales'}</summary>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const f = Object.fromEntries(new FormData(e.currentTarget))
                  save(id ? '/contacts/' + id : '/contacts', id ? 'PUT' : 'POST', {
                    ...f,
                    due: f.due || null,
                  })
                }}
              >
                <label>
                  Nombre o alias
                  <input name="alias" required maxLength={100} defaultValue={current?.alias} />
                </label>
                <label>
                  Empresa objetivo
                  <input name="company" required maxLength={150} defaultValue={current?.company} />
                </label>
                <label>
                  Tipo
                  <select name="kind" defaultValue={current?.kind}>
                    {options(kinds)}
                  </select>
                </label>
                <label>
                  Cargo
                  <input name="role" maxLength={120} defaultValue={current?.role} />
                </label>
                {reminder}
                <button className="primary" disabled={busy}>
                  Guardar contacto
                </button>
                {current && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      if (
                        window.confirm(
                          '¿Eliminar el contacto y su historial? Los canales y candidaturas se conservan sin el vínculo.',
                        )
                      )
                        save('/contacts/' + id + '/remove', 'POST', {})
                    }}
                  >
                    Eliminar contacto
                  </button>
                )}
              </form>
            </details>
            {current && (
              <>
                {current.next_action && (
                  <article>
                    <strong>Pendiente · {current.due}</strong>
                    <p>{current.next_action}</p>
                    <button
                      disabled={busy}
                      onClick={() =>
                        save('/contacts/' + id + '/events', 'POST', {
                          kind: 'completed',
                          note: current.next_action,
                          next_action: '',
                          due: null,
                        })
                      }
                    >
                      Completar pendiente
                    </button>
                  </article>
                )}
                <label>
                  Vacante relacionada
                  <select value={job} onChange={(e) => select(Number(e.target.value))}>
                    <option value={0}>Conversación general</option>
                    {jobs
                      ?.filter((j) => !['skipped', 'rejected_filter'].includes(j.status))
                      .map((j) => (
                        <option key={j.id} value={j.id}>
                          {j.company} · {j.title}
                        </option>
                      ))}
                  </select>
                </label>
                {role && (
                  <Channel
                    key={role.id}
                    id={role.id}
                    request={request}
                    preferred={id}
                    saved={() => retry((n) => n + 1)}
                  />
                )}
                <Draft key={job} contact={current} role={role} />
                <h3>Registrar interacción</h3>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const f = Object.fromEntries(new FormData(e.currentTarget))
                    save('/contacts/' + id + '/events', 'POST', {
                      ...f,
                      due: f.due || null,
                      job_id: role?.id || null,
                    })
                  }}
                >
                  <select aria-label="Tipo de interacción" name="kind">
                    {options(interactions)}
                  </select>
                  <label>
                    Nota profesional
                    <textarea name="note" required maxLength={1500} />
                  </label>
                  {reminder}
                  <button disabled={busy} className="primary">
                    Registrar interacción
                  </button>
                </form>
                <h3>Vacantes vinculadas</h3>
                {data?.links.map((l) => (
                  <button key={l.job_id} onClick={() => select(l.job_id)}>
                    {l.title} · {channels[l.channel]} · {referrals[l.referral]}
                  </button>
                ))}
                {!data?.links.length && <p>Selecciona una vacante y guarda su canal para vincularla.</p>}
                <h3>Historial</h3>
                {data?.events.map((e, i) => (
                  <article key={i}>
                    <strong>{interactions[e.kind] || 'Referencia'}</strong> ·{' '}
                    {new Date(e.recorded_at).toLocaleString('es-MX')}
                    <small>{e.title && ' · ' + e.title}</small>
                    <p>{e.kind === 'referral' ? referrals[e.note] : e.note}</p>
                  </article>
                ))}
              </>
            )}
          </section>
        )}
      </div>
    </div>
  )
}
