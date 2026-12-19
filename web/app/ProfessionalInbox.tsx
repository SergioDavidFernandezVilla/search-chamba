import { useEffect, useState } from 'react'
import { request } from './api'
import { closed, stages, stageOf, type Application } from './metrics'

export type Suggestion = {
  account: string
  message_id: string
  thread_id: string
  job_id: number | null
  revision: number
  received_at: string
  kind: string
  candidates: number[]
  accounts: string[]
  copies: { account: string; thread_id: string }[]
  interviews: string[]
  forwarded: boolean
  recruiter: boolean
  can_contact: boolean
  contact?: number
  conversation?: string
}
type Person = { id: number; alias: string; company: string }
type Props = {
  mails: Suggestion[]
  apps: Application[]
  addresses: Record<string, string>
  busy: boolean
  open: (id: number) => void
  review: (s: Suggestion, stage?: string) => void
  update: (s: Suggestion, path: string, body: object) => void
}
const kinds: Record<string, string> = { receipt: 'Acuse de recibo', assessment: 'Prueba técnica', ...stages }
const choices = ['reply', 'positive', 'screen', 'technical', 'final', 'offer', 'rejected']

function url(email: string, thread: string) {
  return (
    'https://mail.google.com/mail/?authuser=' +
    encodeURIComponent(email || '0') +
    '#all/' +
    encodeURIComponent(thread)
  )
}
function Row({
  item,
  people,
  apps,
  addresses,
  open,
  busy,
  review,
  update,
}: Props & { item: Suggestion; people: Person[] }) {
  const [stage, set] = useState(item.kind === 'assessment' ? 'positive' : item.kind)
  const [pick, choose] = useState(0),
    [contact, link] = useState(0)
  const app = apps.find((a) => a.id === item.job_id)
  const person = people.find((p) => p.id === item.contact)
  const options = apps
    .filter((a) => !closed.includes(stageOf(a)))
    .sort((a, b) => Number(item.candidates.includes(b.id)) - Number(item.candidates.includes(a.id)))
  const selected = options.find((a) => a.id === pick)
  const stale = app && (item.revision !== (app.events[0]?.id || 0) || closed.includes(stageOf(app)))
  return (
    <article className="mail-row">
      <div>
        <strong>
          {kinds[item.kind]} ·{' '}
          {app?.company ||
            (item.candidates.length
              ? item.candidates.length === 1
                ? 'Revisar conversación'
                : 'Coincidencia ambigua'
              : item.kind === 'receipt'
                ? 'Posible postulación externa'
                : 'Sin vincular')}
        </strong>
        <p>
          {app && app.title + ' · '}
          {item.account} · {new Date(item.received_at).toLocaleString('es-MX')}
        </p>
        {item.accounts.length > 1 && <p>Conversación entre cuentas · {item.accounts.join(', ')}</p>}
        {!!item.forwarded && <p>Posible reenvío</p>}
        {item.interviews.map((date, i) => (
          <p key={i}>Calendar · Entrevista de esta candidatura · {new Date(date).toLocaleString('es-MX')}</p>
        ))}
        <a target="_blank" rel="noopener noreferrer" href={url(addresses[item.account], item.thread_id)}>
          Revisar hilo en Gmail ↗
        </a>
        {item.copies.map((copy, i) => (
          <p key={i}>
            <a target="_blank" rel="noopener noreferrer" href={url(addresses[copy.account], copy.thread_id)}>
              Copia en {copy.account} ↗
            </a>
          </p>
        ))}
        {person ? (
          <p>
            Contacto · {person.alias} · {person.company}
          </p>
        ) : item.can_contact ? (
          <details>
            <summary>
              {item.recruiter ? 'Posible reclutador · Vincular contacto' : 'Vincular remitente a la red'}
            </summary>
            <p>
              Comprueba el remitente en Gmail. La asociación se aplicará a futuros mensajes de la misma
              dirección.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const f = new FormData(e.currentTarget)
                update(
                  item,
                  'contact',
                  contact ? { contact_id: contact } : { alias: f.get('alias'), company: f.get('company') },
                )
              }}
            >
              <select
                aria-label="Contacto de la red"
                value={contact}
                onChange={(e) => link(Number(e.target.value))}
              >
                <option value={0}>Nuevo reclutador</option>
                {people.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.alias} · {p.company}
                  </option>
                ))}
              </select>
              {!contact && (
                <>
                  <input name="alias" placeholder="Alias" required maxLength={100} />
                  <input
                    name="company"
                    placeholder="Empresa"
                    required
                    defaultValue={app?.company}
                    maxLength={150}
                  />
                </>
              )}
              <button disabled={busy}>Guardar vínculo</button>
            </form>
          </details>
        ) : (
          !!item.recruiter && <p>Posible reclutador · Comprueba el remitente</p>
        )}
      </div>
      {app ? (
        <>
          <button onClick={() => open(app.id)}>Ver candidatura</button>
          {stale ? (
            <small>El historial cambió. Revisa la candidatura manualmente.</small>
          ) : (
            item.kind !== 'receipt' && (
              <>
                <select
                  aria-label={'Etapa sugerida para ' + app.company}
                  value={stage}
                  onChange={(e) => set(e.target.value)}
                >
                  {choices.map((key) => (
                    <option key={key} value={key}>
                      {stages[key]}
                    </option>
                  ))}
                </select>
                <button className="primary" disabled={busy} onClick={() => review(item, stage)}>
                  Confirmar etapa
                </button>
              </>
            )
          )}
        </>
      ) : options.length ? (
        <div>
          <select
            aria-label="Candidatura del correo"
            value={pick}
            onChange={(e) => choose(Number(e.target.value))}
          >
            <option value={0}>Selecciona una candidatura</option>
            {options.map((a) => (
              <option value={a.id} key={a.id}>
                {item.candidates.includes(a.id) ? 'Sugerida · ' : ''}
                {a.company} · {a.title} · #{a.id}
              </option>
            ))}
          </select>
          <button
            disabled={!selected || busy}
            onClick={() =>
              selected && update(item, 'link', { job_id: selected.id, revision: selected.events[0]?.id || 0 })
            }
          >
            Vincular sin cambiar etapa
          </button>
        </div>
      ) : (
        <small>Sin candidaturas abiertas para vincular.</small>
      )}
      <button disabled={busy} onClick={() => review(item)}>
        {item.kind === 'receipt' ? 'Entendido' : 'Descartar aviso'}
      </button>
    </article>
  )
}

export function ProfessionalInbox(props: Props) {
  const { mails, apps, busy } = props
  const [people, load] = useState<Person[]>([]),
    [query, search] = useState(''),
    [account, mailbox] = useState(''),
    [kind, category] = useState(''),
    [mode, filter] = useState('')
  useEffect(() => {
    if (busy || !mails.length) return
    let live = true
    request('/contacts')
      .then((rows) => {
        if (live) load(rows)
      })
      .catch(() => {
        if (live) load([])
      })
    return () => {
      live = false
    }
  }, [busy, mails.length])
  if (!mails.length) return <p>No hay mensajes pendientes.</p>
  const groups: Record<string, string> = {
    linked: 'Vinculados',
    ambiguous: 'Ambiguos',
    external: 'Posibles postulaciones externas',
    unknown: 'Sin vincular',
    people: 'Reclutadores',
    calendar: 'Con entrevista',
    copies: 'Con copias',
    forwarded: 'Reenviados',
    cross: 'Varias cuentas',
  }
  const visible = mails.filter((m) => {
    const a = apps.find((x) => x.id === m.job_id)
    const flags: Record<string, unknown> = {
      linked: a,
      ambiguous: !a && m.candidates.length > 1,
      external: !a && !m.candidates.length && m.kind === 'receipt',
      unknown: !a,
      people: m.recruiter || m.contact,
      calendar: m.interviews.length,
      copies: m.copies.length,
      forwarded: m.forwarded,
      cross: m.accounts.length > 1,
    }
    const text = [
      a?.company,
      a?.title,
      people.find((p) => p.id === m.contact)?.alias,
      ...apps.filter((x) => m.candidates.includes(x.id)).map((x) => x.company + ' ' + x.title),
    ].join(' ')
    return (
      (!account || account === m.account || m.copies.some((c) => c.account === account)) &&
      (!kind || m.kind === kind) &&
      (!mode || flags[mode]) &&
      text.toLowerCase().includes(query.trim().toLowerCase())
    )
  })
  const groupsByThread = new Map<string, Suggestion[]>()
  for (const m of visible) {
    const key = m.conversation || m.message_id
    if (!groupsByThread.has(key)) groupsByThread.set(key, [])
    groupsByThread.get(key)!.push(m)
  }
  return (
    <section className="professional">
      <div className="mail-filters">
        <input
          aria-label="Buscar en la bandeja"
          type="search"
          placeholder="Empresa, puesto o contacto"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select aria-label="Buzón" value={account} onChange={(e) => mailbox(e.target.value)}>
          <option value="">Todas las cuentas</option>
          {Array.from(new Set(mails.flatMap((m) => m.accounts))).map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <select aria-label="Clase de mensaje" value={kind} onChange={(e) => category(e.target.value)}>
          <option value="">Todas las clases</option>
          {Array.from(new Set(mails.map((m) => m.kind))).map((x) => (
            <option key={x} value={x}>
              {kinds[x]}
            </option>
          ))}
        </select>
        <select aria-label="Filtro de bandeja" value={mode} onChange={(e) => filter(e.target.value)}>
          <option value="">Todos los avisos</option>
          {Object.entries(groups).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <button
          onClick={() => {
            search('')
            mailbox('')
            category('')
            filter('')
          }}
        >
          Limpiar filtros
        </button>
      </div>
      <small>
        {visible.length} de {mails.length} mensajes pendientes
      </small>
      {Array.from(groupsByThread, ([thread, items]) => {
        const rows = items.map((m) => <Row key={m.message_id} {...props} item={m} people={people} />)
        return items.length > 1 ? (
          <details key={thread} open>
            <summary>
              Conversación · {items.length} mensajes · {items[0].accounts.join(', ')}
            </summary>
            {rows}
          </details>
        ) : (
          rows[0]
        )
      })}
    </section>
  )
}
