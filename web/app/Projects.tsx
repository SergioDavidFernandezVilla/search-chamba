import { useEffect, useState } from 'react'

const kinds: Record<string, string> = {
  repo: 'Repositorio',
  demo: 'Demo',
  architecture: 'Arquitectura',
  benchmark: 'Benchmark',
  case: 'Caso de estudio',
  contribution: 'Contribución',
  tests: 'Pruebas',
}
type Link = { kind: string; url: string }
type Project = {
  title: string
  contribution: string
  skills: string[]
  tracks: string[]
  bullets: string[]
  links: Link[]
}
type Item = Project & {
  id: number
  score: number
  focus: boolean
  matches: string[]
  proof: string[]
  hits: { name: string; status: string; critical: boolean; ids: string[]; tags: string[] }[]
}
type Catalog = {
  projects: Item[]
  archived: boolean
  stale: boolean
  revision: string
  ids: number[]
  suggested?: number[]
  bullets: string[]
}
type Props = {
  id: number
  changed?: () => void
  tracks: Record<string, string>
  request: (path: string, method?: string, data?: unknown) => Promise<Catalog>
}
const split = (s: string) =>
  s
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean)
function toggle<T>(values: T[], v: T) {
  return values.includes(v) ? values.filter((x) => x !== v) : [...values, v]
}

function Editor({
  item,
  tracks,
  bullets,
  save,
  cancel,
}: {
  item?: Item
  tracks: Props['tracks']
  bullets: string[]
  save: (p: Project) => void
  cancel: () => void
}) {
  const [links, setLinks] = useState<Link[]>(item?.links || [{ kind: 'repo', url: '' }])
  return (
    <form
      className="projectEditor"
      onSubmit={(e) => {
        e.preventDefault()
        const f = new FormData(e.currentTarget)
        save({
          title: String(f.get('title')),
          contribution: String(f.get('contribution')),
          skills: split(String(f.get('skills'))),
          tracks: f.getAll('track').map(String),
          bullets: split(String(f.get('bullets'))),
          links,
        })
      }}
    >
      <h3>{item ? 'Editar proyecto global' : 'Nuevo proyecto público'}</h3>
      <label>
        Proyecto
        <input name="title" required minLength={2} maxLength={100} defaultValue={item?.title} />
      </label>
      <label>
        Tu contribución verificable
        <textarea
          name="contribution"
          required
          minLength={10}
          maxLength={450}
          defaultValue={item?.contribution}
          placeholder="Qué hiciste y dónde se puede comprobar"
        />
      </label>
      <label>
        Habilidades separadas por comas
        <input
          name="skills"
          required
          defaultValue={item?.skills.join(', ')}
          placeholder="FastAPI, PostgreSQL, Docker"
        />
      </label>
      <div className="flex flex-wrap gap-3">
        {Object.entries(tracks).map(([k, v]) => (
          <label key={k}>
            <input type="checkbox" name="track" value={k} defaultChecked={item?.tracks.includes(k)} />
            {v}
          </label>
        ))}
      </div>
      <label>
        IDs de logros asociados, separados por comas (opcional)
        <input name="bullets" defaultValue={item?.bullets.join(', ')} />
      </label>
      <small>Logros disponibles en este CV · {bullets.join(', ') || 'Sin CV validado'}</small>
      {links.map((l, i) => (
        <div key={i} className="flex flex-wrap gap-2">
          <select
            aria-label={'Tipo ' + (i + 1)}
            value={l.kind}
            onChange={(e) => setLinks(links.map((x, j) => (i === j ? { ...x, kind: e.target.value } : x)))}
          >
            {Object.entries(kinds).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <input
            aria-label={'Enlace ' + (i + 1)}
            className="grow"
            type="url"
            required
            pattern="https://.+"
            maxLength={500}
            placeholder="https://…"
            value={l.url}
            onChange={(e) => setLinks(links.map((x, j) => (i === j ? { ...x, url: e.target.value } : x)))}
          />
          {links.length > 1 && (
            <button type="button" onClick={() => setLinks(links.filter((_, j) => i !== j))}>
              Quitar
            </button>
          )}
        </div>
      ))}
      {links.length < 7 && (
        <button type="button" onClick={() => setLinks([...links, { kind: 'demo', url: '' }])}>
          Añadir enlace
        </button>
      )}
      <small>
        Usa HTTPS sin parámetros, fragmentos, credenciales ni datos privados. Comprueba el acceso público en
        una ventana privada.
      </small>
      <label>
        <input type="checkbox" required />
        Confirmo que los recursos son públicos y que la contribución es mía.
      </label>
      <div className="flex gap-2">
        <button className="primary">Guardar proyecto</button>
        <button type="button" onClick={cancel}>
          Cancelar
        </button>
      </div>
    </form>
  )
}

export function Projects({ id, request, tracks, changed }: Props) {
  const path = '/jobs/' + id + '/evidence'
  const [data, set] = useState<Catalog>(),
    [editing, edit] = useState<number>(),
    [ids, choose] = useState<number[]>([])
  const [busy, wait] = useState(false),
    [message, tell] = useState(''),
    [attempt, reload] = useState(0)
  function show(d: Catalog) {
    set(d)
    choose(d.ids.filter((i) => d.projects.some((p) => p.id === i)))
    edit(undefined)
  }
  useEffect(() => {
    let active = true
    request(path)
      .then((d) => {
        if (active) show(d)
      })
      .catch((e) => {
        if (active) tell(e.message)
      })
    return () => {
      active = false
    }
  }, [path, request, attempt])
  async function change(body: object) {
    wait(true)
    tell('')
    try {
      show(await request(path, 'PUT', { revision: data?.revision, ...body }))
      changed?.()
      tell('Cambios guardados localmente.')
    } catch (e) {
      tell(e instanceof Error ? e.message : 'Revisa los datos.')
    } finally {
      wait(false)
    }
  }
  const selected = ids.map((i) => data?.projects.find((p) => p.id === i)).filter((p): p is Item => !!p)
  const dirty = data && JSON.stringify(ids) !== JSON.stringify(data.ids)
  return (
    <section className="projects">
      {data && !data.archived && <Recommendations id={id} request={request} />}
      <h3>Evidencia profesional</h3>
      <p role="status">{message}</p>
      <fieldset disabled={busy}>
        <button
          onClick={() => {
            tell('')
            reload(attempt + 1)
          }}
        >
          Recargar catálogo
        </button>
        {data &&
          (data.archived ? (
            <p>Selección archivada al registrar el envío · {ids.length} proyectos</p>
          ) : (
            <>
              <p>
                Catálogo local compartido entre vacantes. Se priorizan los logros del CV, los requisitos
                obligatorios y la especialidad. Las coincidencias no cambian tu evaluación.
              </p>
              {data.stale && (
                <p className="flags">
                  La selección anterior cambió. Revisa los enlaces y guarda de nuevo o limpia la selección.
                </p>
              )}
              {editing !== undefined ? (
                <Editor
                  item={data.projects.find((p) => p.id === editing)}
                  tracks={tracks}
                  bullets={data.bullets}
                  save={(p) =>
                    change({ action: 'save', id: editing || null, project: { ...p, public: true } })
                  }
                  cancel={() => edit(undefined)}
                />
              ) : (
                <div className="flex gap-2 flex-wrap">
                  <button disabled={!!dirty} onClick={() => edit(0)}>
                    Nuevo proyecto
                  </button>
                  {!!data.suggested?.length && (
                    <button onClick={() => choose(data.suggested || [])}>
                      Proponer selección complementaria
                    </button>
                  )}
                  <button
                    className="primary"
                    disabled={!dirty && !data.stale}
                    onClick={() => change({ action: 'select', ids })}
                  >
                    Guardar selección ({ids.length}/3)
                  </button>
                  {!!ids.length && <button onClick={() => choose([])}>Limpiar selección</button>}
                </div>
              )}
              {dirty && <small>Guarda la selección antes de editar el catálogo o cambiar de pestaña.</small>}
              {!!selected.length && <p>Selección · {selected.map((p) => p.title).join(' · ')}</p>}
            </>
          ))}
        {data && selected.length > 0 && !dirty && !data.stale && (
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(
                  selected
                    .map((p) => [p.title, p.contribution, ...p.links.map((l) => l.url)].join('\n'))
                    .join('\n\n'),
                )
                tell('Presentación copiada.')
              } catch {
                tell('Copia los enlaces manualmente.')
              }
            }}
          >
            Copiar presentación con enlaces
          </button>
        )}
        {data &&
          editing === undefined &&
          data.projects.map((p) => (
            <article key={p.id}>
              <h3>{p.title}</h3>
              <p>{p.contribution}</p>
              <small>
                {p.skills.join(' · ')}
                {p.focus ? ' · Especialidad coincidente' : ''}
              </small>
              {!!p.proof.length && <p>Logros del CV · {p.proof.join(', ')}</p>}
              {!!p.matches.length && <p>En el anuncio · {p.matches.join(', ')}</p>}
              {!p.score && <p>Sin coincidencias detectadas</p>}
              <ul>
                {p.hits.map((h, i) => (
                  <li key={i}>
                    {h.critical ? 'Obligatorio · ' : ''}
                    {h.name} —{' '}
                    {h.ids.length ? 'Logros ' + h.ids.join(', ') : 'Coincidencia por ' + h.tags.join(', ')}
                    {['missing', 'unknown'].includes(h.status) ? ' · Pendiente de validar' : ''}
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap gap-3">
                {p.links.map((l) => (
                  <a key={l.url} href={l.url} target="_blank" rel="noopener noreferrer">
                    {kinds[l.kind]} ↗
                  </a>
                ))}
              </div>
              {!data.archived && (
                <div className="flex gap-3 flex-wrap">
                  <label>
                    <input
                      type="checkbox"
                      checked={ids.includes(p.id)}
                      disabled={!ids.includes(p.id) && ids.length >= 3}
                      onChange={() => choose(toggle(ids, p.id))}
                    />
                    Vincular
                  </label>
                  <button disabled={!!dirty} onClick={() => edit(p.id)}>
                    Editar
                  </button>
                  <button
                    disabled={!!dirty}
                    onClick={() => {
                      if (
                        window.confirm(
                          '¿Eliminar este proyecto del catálogo global? Las selecciones pendientes requerirán revisión.',
                        )
                      )
                        change({ action: 'remove', id: p.id })
                    }}
                  >
                    Eliminar
                  </button>
                </div>
              )}
            </article>
          ))}
      </fieldset>
    </section>
  )
}

type Ranking = {
  selected: string[]
  projects: {
    id: string
    name: string
    score: number
    adds?: string[]
    text: string
    bullet: string
    matches: string[]
    parts: Record<string, number>
    hits: { name: string; mandatory: boolean; ids: string[] }[]
  }[]
}
const criteria: Record<string, string> = {
  mandatory: 'Obligatorios',
  stack: 'Tecnologías',
  proof: 'Evidencia',
  domain: 'Área',
  impact: 'Impacto',
  engineering: 'Ingeniería',
  recent: 'Actividad reciente',
}
function Recommendations({ id, request }: Pick<Props, 'id' | 'request'>) {
  const [result, set] = useState<Ranking>(),
    [failed, fail] = useState(false)
  useEffect(() => {
    let active = true
    request('/jobs/' + id + '/recommendations', 'POST')
      .then((r) => {
        if (active) set(r as unknown as Ranking)
      })
      .catch(() => {
        if (active) fail(true)
      })
    return () => {
      active = false
    }
  }, [id, request])
  if (!result) return <p>{failed ? 'No se pudo consultar el perfil.' : 'Comparando proyectos…'}</p>
  return (
    <section className="recommendations">
      <h3>Proyectos para el CV</h3>
      <p>
        {result.selected.length
          ? 'Selección inicial por cobertura. El ajuste a una página puede cambiarla.'
          : 'Sin coincidencias suficientes para priorizar proyectos.'}{' '}
        La afinidad no confirma requisitos.
      </p>
      {result.projects.map((p) => (
        <details key={p.id} open={!!p.adds}>
          <summary>
            {p.adds ? '✓ ' : ''}
            {p.name} · {p.score}/100
          </summary>
          {p.adds && (
            <p>
              <strong>Aporta</strong> · {p.adds.join(', ')}
            </p>
          )}
          <p>
            {p.text} · <code>{p.bullet}</code>
          </p>
          {p.hits.map((h, i) => (
            <p key={i}>
              {h.mandatory ? 'Obligatorio · ' : ''}
              {h.name} · {h.ids.join(', ') || 'Coincidencia sin evidencia vinculada'}
            </p>
          ))}
          <small>
            {Object.entries(p.parts)
              .map(([k, v]) => criteria[k] + ' ' + v)
              .join(' · ')}
          </small>
        </details>
      ))}
    </section>
  )
}
