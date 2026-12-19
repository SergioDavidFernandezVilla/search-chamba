import { useEffect, useState } from 'react'
import { channels, referrals, type Contact, type Link, type RequestFn } from './connections'

export function options(values: Record<string, string>) {
  return Object.entries(values).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ))
}
export function Channel({
  id,
  request,
  saved,
  preferred,
}: {
  id: number
  request: RequestFn
  saved?: (v: Link) => void
  preferred?: number
}) {
  const [open, show] = useState(false),
    [busy, lock] = useState(false)
  const [value, set] = useState<Link>(),
    [contacts, load] = useState<Contact[]>([])
  const [error, fail] = useState(''),
    [message, tell] = useState('')
  const [reload, retry] = useState(0)
  useEffect(() => {
    if (!open) return
    let live = true
    set(undefined)
    fail('')
    tell('')
    Promise.all([request('/jobs/' + id + '/channel'), request('/contacts')])
      .then(([link, people]) => {
        if (live) {
          set({ ...link, contact_id: link.contact_id ?? preferred ?? null })
          load(people)
        }
      })
      .catch(() => {
        if (live) fail('No se pudo consultar el canal.')
      })
    return () => {
      live = false
    }
  }, [id, open, preferred, request, reload])
  async function save() {
    if (!value) return
    if (value.channel === 'referral' && value.referral !== 'confirmed') {
      fail('Confirma la referencia o elige otro canal mientras siga pendiente.')
      return
    }
    lock(true)
    fail('')
    tell('')
    try {
      const { channel, contact_id, referral, revision } = value
      const result = await request('/jobs/' + id + '/channel', 'PUT', {
        channel,
        contact_id,
        referral,
        revision,
      })
      set(result)
      saved?.(result)
      tell('Canal actualizado.')
    } catch (e) {
      fail(e instanceof Error ? e.message : 'Error al guardar.')
    } finally {
      lock(false)
    }
  }
  return (
    <details className="channel" onToggle={(e) => show(e.currentTarget.open)}>
      <summary>Canal de contratación y referencia</summary>
      {error && (
        <div role="alert">
          {error}
          <button onClick={() => retry((n) => n + 1)}>Recargar</button>
        </div>
      )}
      {open && value && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save()
          }}
          onChange={() => {
            tell('')
            fail('')
          }}
        >
          <label>
            ¿Cómo llegaste a la vacante?
            <select value={value.channel} onChange={(e) => set({ ...value, channel: e.target.value })}>
              {options(channels)}
            </select>
          </label>
          <label>
            Contacto principal
            <select
              value={value.contact_id ?? ''}
              onChange={(e) => set({ ...value, contact_id: Number(e.target.value) || null })}
            >
              <option value="">Sin contacto</option>
              {contacts.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.alias} · {c.company}
                </option>
              ))}
            </select>
          </label>
          <label>
            Referencia
            <select value={value.referral} onChange={(e) => set({ ...value, referral: e.target.value })}>
              {options(referrals)}
            </select>
          </label>
          <small>Registra el canal principal. Solo usa «Referencia interna» si ya está confirmada.</small>
          <button className="primary" disabled={busy}>
            Guardar canal
          </button>
          {message && <span role="status">{message}</span>}
        </form>
      )}
    </details>
  )
}
