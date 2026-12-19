import { useEffect, useRef, useState } from 'react'
import { request } from './api'

type Repo = { id: number; name: string; private: boolean }
type Snapshot = {
  sha: string
  latest: string
  branch: string
  own: number
  limited: boolean
  tests: number
  benchmarks: number
  technologies: string[]
  architecture: string[]
  manifests: number
}
type Item = Repo & {
  in_profile: boolean
  policy: string
  checked?: string
  error?: string
  snapshot?: Snapshot
  history: { at: string; sha: string; delta: string[] }[]
}
type Data = {
  configured: boolean
  app: boolean
  login?: string
  owner?: number
  items: Item[]
  totals?: { cached: number; updated: number; failed: number }
}
type Page = { items: Repo[]; more: boolean }
const date = (value: string) => new Date(value).toLocaleString('es-MX')
const fields: Record<string, string> = {
  own: 'autoría',
  tests: 'pruebas',
  technologies: 'tecnologías',
  architecture: 'arquitectura',
  manifests: 'manifiestos',
  benchmarks: 'benchmarks',
  branch: 'rama',
  limited: 'límite de commits',
}
const call = (action: string, params = {}) => request('/github/inventory', 'POST', { action, ...params })
export default function Inventory({ close, open }: { close: () => void; open: (name: string) => void }) {
  const [data, set] = useState<Data>(),
    [page, list] = useState<Page>(),
    [n, move] = useState(1)
  const [busy, lock] = useState(false),
    [error, fail] = useState(''),
    [query, search] = useState('')
  const [device, prompt] = useState<{ code: string; interval: number }>()
  async function run(action: string, params: { key?: number; policy?: string; page?: number } = {}) {
    lock(true)
    fail('')
    try {
      const result = await call(action, { owner: data?.owner, ...params })
      if (action === 'discover') {
        list(result)
        move(params.page || 1)
      } else if (action === 'device') prompt(result)
      else {
        if (result.owner !== data?.owner) {
          list(undefined)
          search('')
        }
        set(result)
        if (action === 'disconnect') prompt(undefined)
      }
    } catch (e) {
      fail((e as Error).message)
      if (action !== 'status') {
        try {
          const value = await call('status')
          set(value)
          if (!value.login) list(undefined)
        } catch {}
      }
    } finally {
      lock(false)
    }
  }
  const runRef = useRef(run)
  useEffect(() => {
    runRef.current = run
  })
  useEffect(() => {
    void runRef.current('status')
  }, [])
  useEffect(() => {
    if (!device) return
    let live = true
    const timer = setTimeout(async () => {
      try {
        const response = await call('poll')
        if (!live) return
        if (response.interval) prompt({ ...device, interval: response.interval })
        else {
          prompt(undefined)
          list(undefined)
          set(response)
        }
      } catch (e) {
        if (live) {
          prompt(undefined)
          fail((e as Error).message)
        }
      }
    }, device.interval * 1000)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [device])
  const items = data?.items || []
  const totals = data?.totals
  const matches = (r: Repo) => r.name.toLowerCase().includes(query.trim().toLowerCase())
  return (
    <section className="setup inventory">
      <button onClick={close}>Volver a configuración</button>
      <h1>Inventario de GitHub</h1>
      <p>
        Solo lectura. Selecciona qué analizar. La caché guarda indicadores locales sin código, mensajes de
        commits ni credenciales. Ninguna sincronización modifica el CV o llama a la IA.
      </p>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Actualizando inventario…</p>}
      <fieldset disabled={busy}>
        {!data?.login ? (
          <article>
            <h2>Conectar una cuenta</h2>
            <p>
              Configura en .env el ID de una GitHub App instalada con flujo de dispositivo o un token de
              permisos específicos. Limita el acceso a lectura de contenido y metadatos en los repositorios
              elegidos. Reinicia la API tras cambiarlo.
            </p>
            {!data?.app && !data?.configured && (
              <p>Falta GITHUB_APP_CLIENT_ID o CHAMBA_GITHUB_TOKEN. No pegues aquí tus credenciales.</p>
            )}
            {data?.configured && !device && (
              <button className="primary" onClick={() => run('connect')}>
                Conectar con token local
              </button>
            )}
            {data?.app && !device && <button onClick={() => run('device')}>Autorizar GitHub App</button>}
            {device && (
              <>
                <p>
                  Escribe este código en GitHub y confirma los permisos · <strong>{device.code}</strong>
                </p>
                <a target="_blank" rel="noreferrer" href="https://github.com/login/device">
                  Abrir GitHub
                </a>
                <button onClick={() => run('disconnect')}>Cancelar conexión</button>
              </>
            )}
          </article>
        ) : (
          <>
            <div className="controls">
              <strong>@{data.login}</strong>
              <button onClick={() => run('discover', { page: 1 })}>Explorar repositorios</button>
              <button className="primary" disabled={!items.length} onClick={() => run('sync')}>
                Sincronizar selección
              </button>
              <button onClick={() => run('disconnect')}>Desconectar sesión</button>
            </div>
            <p>
              Desconectar pausa el acceso durante esta sesión de la API. Para retirarlo de forma permanente,
              revoca los permisos en GitHub y elimina el token local.
            </p>
            <input
              aria-label="Buscar repositorio"
              placeholder="Filtrar la página y el inventario"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            {page && (
              <article>
                <h2>Repositorios disponibles · página {n}</h2>
                {page.items.filter(matches).map((r) => (
                  <div className="controls" key={r.id}>
                    <span>
                      {r.name} · {r.private ? 'Privado' : 'Público'}
                    </span>
                    {items.some((i) => i.id === r.id) ? (
                      <small>Seleccionado</small>
                    ) : (
                      <button onClick={() => run('select', { key: r.id, policy: 'local' })}>
                        Añadir solo local
                      </button>
                    )}
                  </div>
                ))}
                {!page.items.filter(matches).length && <p>No hay coincidencias en esta página.</p>}
                <div className="controls">
                  <button disabled={n === 1} onClick={() => run('discover', { page: n - 1 })}>
                    Anterior
                  </button>
                  <button disabled={!page.more} onClick={() => run('discover', { page: n + 1 })}>
                    Siguiente
                  </button>
                  <button onClick={() => list(undefined)}>Cerrar lista</button>
                </div>
              </article>
            )}
            {totals && (
              <p role="status">
                {totals.updated} actualizados · {totals.cached} sin cambios · {totals.failed} con errores
              </p>
            )}
            <h2>Mis proyectos · {items.length}</h2>
            <p>
              Se cuentan archivos de pruebas y benchmarks, sin ejecutarlos. Las tecnologías son indicios. Los
              commits atribuidos a tu cuenta no demuestran por sí solos experiencia profesional.
            </p>
            {items.filter(matches).map((r) => {
              const s = r.snapshot
              return (
                <article key={r.id}>
                  <h3>{r.name}</h3>
                  <p>
                    {r.private ? 'Privado' : 'Público'} · {r.in_profile ? 'En tu perfil' : 'Sin vincular'} ·{' '}
                    {r.checked ? 'Última comprobación ' + date(r.checked) : 'Sin analizar'}
                  </p>
                  {r.error && (
                    <p role="alert">{r.error} Los indicadores anteriores pueden estar desactualizados.</p>
                  )}
                  {r.private && r.in_profile && (
                    <p role="alert">Revisa el enlace privado ya presente en tu perfil.</p>
                  )}
                  <div className="controls">
                    <select
                      aria-label={'Política de ' + r.name}
                      value={r.policy}
                      onChange={(e) => run('select', { key: r.id, policy: e.target.value })}
                    >
                      <option value="local">Solo local</option>
                      {!r.private && <option value="public">Permitir borrador público</option>}
                    </select>
                    <button onClick={() => run('sync', { key: r.id })}>Sincronizar</button>
                    {r.policy === 'public' && !r.private && !r.error && (
                      <button onClick={() => open(r.name)}>Revisar en el editor</button>
                    )}
                    <button
                      onClick={() => {
                        if (confirm('¿Excluir el repositorio y borrar sus indicadores e historial locales?'))
                          run('select', { key: r.id, policy: 'excluded' })
                      }}
                    >
                      Excluir
                    </button>
                  </div>
                  {s && (
                    <>
                      <p>
                        {s.branch} · {s.sha.slice(0, 8)} · Último commit {date(s.latest)}
                      </p>
                      <div className="counts">
                        {[
                          [s.own + (s.limited ? '+' : ''), 'commits propios'],
                          [s.tests, 'archivos de prueba'],
                          [s.benchmarks, 'archivos de benchmark'],
                          [s.manifests, 'manifiestos'],
                        ].map(([value, title]) => (
                          <span key={title}>
                            <b>{value}</b> {title}
                          </span>
                        ))}
                      </div>
                      <p>
                        <strong>Tecnologías</strong> · {s.technologies.join(' · ') || 'Sin señales'}
                      </p>
                      <p>
                        <strong>Arquitectura</strong> · {s.architecture.join(' · ') || 'Sin señales'}
                      </p>
                      {Date.now() - Date.parse(s.latest) > 180 * 86400000 && (
                        <p>Más de 180 días sin commits. Revisa la vigencia.</p>
                      )}
                      {r.history.length > 1 && r.in_profile && (
                        <p>Hay cambios desde el primer análisis. Contrasta las métricas del CV.</p>
                      )}
                      <details>
                        <summary>Historial reciente</summary>
                        {r.history.map((h) => (
                          <p key={h.at}>
                            {date(h.at)} · {h.sha.slice(0, 8)} ·{' '}
                            {h.delta.map((k) => fields[k] || k).join(', ') || 'Cambio de versión'}
                          </p>
                        ))}
                      </details>
                    </>
                  )}
                </article>
              )
            })}
          </>
        )}
      </fieldset>
    </section>
  )
}
