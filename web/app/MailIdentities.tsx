import { useEffect, useRef, useState } from 'react'
import { request } from './api'

type Account = {
  account: string
  email?: string
  enabled: number
  configured: boolean
  checked?: string
  error?: string
}
type Book = {
  accounts: Account[]
  aliases: { account: string; email: string; kind: string }[]
  selected: Record<string, string>
  effective: Record<string, string>
  profile: string
}
const purposes = {
  application: 'Postulaciones',
  cv: 'Correo del CV',
  form: 'Autocompletado',
  network: 'Contactos profesionales',
  social: 'Redes sociales',
}

export function MailIdentities({
  job = 0,
  refresh,
  sync,
  busy = false,
  onAccounts,
}: {
  job?: number
  refresh?: unknown
  onAccounts?: (emails: Record<string, string>) => void
  sync?: (account: string) => void
  busy?: boolean
}) {
  const [book, set] = useState<Book>(),
    [error, fail] = useState(''),
    [saving, lock] = useState(false)
  const path = '/mail/identities?job=' + job
  const onAccountsRef = useRef(onAccounts)
  useEffect(() => {
    onAccountsRef.current = onAccounts
  })
  useEffect(() => {
    let active = true
    request(path, 'POST')
      .then((data) => {
        if (active) {
          set(data)
          onAccountsRef.current?.(
            Object.fromEntries(data.accounts.map((a: Account) => [a.account, a.email || ''])),
          )
        }
      })
      .catch(() => {
        if (active) fail('No se pudieron consultar las identidades.')
      })
    return () => {
      active = false
    }
  }, [path, refresh])
  async function update(body: object) {
    lock(true)
    fail('')
    try {
      set(await request(path, 'PUT', body))
    } catch (e) {
      fail(e instanceof Error ? e.message : 'No se guardó el cambio.')
    } finally {
      lock(false)
    }
  }
  if (!book) return error ? <p role="alert">{error}</p> : null
  const options = Array.from(
    new Set(
      [book.profile, ...book.accounts.map((a) => a.email), ...book.aliases.map((a) => a.email)].filter(
        Boolean,
      ),
    ),
  )
  return (
    <details className="identities">
      <summary>{job ? 'Correo de esta candidatura' : 'Cuentas y direcciones de correo'}</summary>
      <fieldset disabled={saving || busy}>
        {!job && (
          <>
            <p>
              Conecta otra cuenta de Gmail o Workspace desde la terminal con una etiqueta única y vuelve a
              abrir Seguimiento.
            </p>
            <code>python -m backend.gmail --account trabajo</code>
            {book.accounts.map((a) => (
              <article key={a.account}>
                <strong>
                  {a.account} · {a.email || (!a.configured ? 'Sin conectar' : 'Pendiente de comprobar')}
                </strong>
                <p>
                  {a.enabled ? 'Activa' : 'Pausada'} · {a.checked ? a.checked + ' UTC' : 'Sin comprobar'}
                </p>
                {a.error && <p role="alert">{a.error}</p>}
                {a.configured && (
                  <>
                    <button
                      onClick={() => update({ action: a.enabled ? 'pause' : 'enable', account: a.account })}
                    >
                      {a.enabled ? 'Pausar' : 'Activar'}
                    </button>
                    {!!a.enabled && <button onClick={() => sync?.(a.account)}>Consultar esta cuenta</button>}
                  </>
                )}
                {book.aliases
                  .filter((x) => x.account === a.account)
                  .map((x) => (
                    <p key={x.email}>
                      {x.kind === 'alias' ? 'Alias' : 'Reenvío'} · {x.email}{' '}
                      <button onClick={() => update({ action: 'remove', email: x.email })}>Quitar</button>
                    </p>
                  ))}
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const f = new FormData(e.currentTarget)
                    update({ action: f.get('kind'), account: a.account, email: f.get('email') })
                  }}
                >
                  <select aria-label="Tipo de dirección" name="kind">
                    <option value="alias">Alias</option>
                    <option value="forward">Reenvío hacia este buzón</option>
                  </select>
                  <input
                    aria-label={'Dirección para ' + a.account}
                    type="email"
                    required
                    name="email"
                    placeholder="correo@ejemplo.com"
                  />
                  <button>Asociar dirección</button>
                </form>
              </article>
            ))}
            <p>
              Registra direcciones propias. Los reenvíos se configuran en el proveedor. Redes y contactos son
              preferencias locales.
            </p>
          </>
        )}
        <h4>{job ? 'Preferencias de esta vacante' : 'Direcciones predeterminadas'}</h4>
        <p>
          {job
            ? 'El correo de postulación sustituye los predeterminados. Puedes elegir otros para el CV y el formulario. Regenera el PDF si cambias su correo.'
            : 'Sin selección se usa el correo de postulación o el del perfil.'}
        </p>
        {Object.entries(purposes)
          .filter(([key]) => !job || key in book.effective)
          .map(([key, label]) => (
            <label key={key}>
              {label}
              <select
                value={book.selected[key] || ''}
                onChange={(e) => update({ action: 'choose', purpose: key, email: e.target.value })}
              >
                <option value="">Heredar</option>
                {options.map((mail) => (
                  <option key={mail} value={mail}>
                    {mail}
                  </option>
                ))}
              </select>
              <small>{book.effective[key] || book.selected[key] || book.profile}</small>
            </label>
          ))}
      </fieldset>
      {error && <p role="alert">{error}</p>}
    </details>
  )
}
