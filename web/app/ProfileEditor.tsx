import { useCallback, useEffect, useState } from 'react'
import { api, request } from './api'

type Bullet = {
  source_sha?: string
  id: string
  text: string
  tags: string[]
  priority: number
  verified: boolean
}
type Block = {
  confidential?: boolean
  id: string
  priority: number
  tags: string[]
  bullets: Bullet[]
  company?: string
  role?: string
  location?: string
  dates?: string
  name?: string
  url?: string
  stack?: string
}
type Group = { category: string; items: string[] }
type Profile = {
  personal: Record<string, string>
  links: Record<string, string>
  languages: Record<string, string>
  summary: string
  education: string
  skills: Group[]
  experiences: Block[]
  projects: Block[]
  tracks: Record<string, string[]>
  preferences: { roles: string[]; stack: string[]; country: string; timezone: string }
  do_not_claim: string[]
}
type Snapshot = {
  comparison: string[]
  suggestions: { id: string; proposal?: string; sha?: string; warnings: string[]; tips: string[] }[]
  profile: Profile
  revision: string
  versions: string[]
  warnings: string[]
}
type Preview = { text: string; skills: Group[]; summary: string; bullets: string[] }
const id = () => crypto.randomUUID().replaceAll('-', '')
const lines = (s: string) =>
  s
    .split('\n')
    .map((v) => v.trim())
    .filter(Boolean)
const labels: Record<string, string> = {
  first_name: 'Nombre',
  last_name: 'Apellidos',
  headline: 'Titular',
  email: 'Correo',
  phone: 'Teléfono',
  location: 'Ubicación',
  company: 'Empresa',
  role: 'Puesto',
  dates: 'Fechas',
  name: 'Proyecto',
  url: 'URL',
  stack: 'Tecnologías',
  country: 'País (código de dos letras, p. ej. MX)',
  timezone: 'Zona horaria',
}
const tabs = ['Datos', 'Competencias', 'Experiencia', 'Proyectos', 'Importar', 'Versiones']

export default function ProfileEditor({
  close,
  initialRepo = '',
}: {
  close: () => void
  initialRepo?: string
}) {
  const [data, set] = useState<Snapshot>(),
    [draft, edit] = useState<Profile>(),
    [tab, show] = useState(initialRepo ? 4 : 0)
  const [error, fail] = useState(''),
    [msg, tell] = useState(''),
    [busy, lock] = useState(false)
  const [preview, load] = useState<Preview>(),
    [repo, change] = useState(initialRepo),
    [target, choose] = useState('')
  const [github, found] = useState<{ name: string; url: string; description: string; language: string }>()
  const dirty = JSON.stringify(data?.profile) !== JSON.stringify(draft)
  const reset = useCallback(
    (s: Snapshot) => {
      set(s)
      edit(s.profile)
      if (
        initialRepo &&
        s.profile.projects.some((g) => g.url?.toLowerCase().endsWith('/' + initialRepo.toLowerCase()))
      )
        show(3)
    },
    [initialRepo],
  )
  useEffect(() => {
    request('/profile/view', 'POST')
      .then(reset)
      .catch((e) => fail(e.message))
  }, [reset])
  useEffect(() => {
    if (!dirty) return
    function warn(e: BeforeUnloadEvent) {
      e.preventDefault()
      e.returnValue = true
    }
    function navigate(e: MouseEvent) {
      if (
        e.target instanceof Element &&
        e.target.closest('header nav button,header button[aria-label=Configuración]') &&
        !confirm('¿Salir y descartar los cambios del perfil?')
      ) {
        e.preventDefault()
        e.stopPropagation()
      }
    }
    window.addEventListener('beforeunload', warn)
    document.addEventListener('click', navigate, true)
    return () => {
      window.removeEventListener('beforeunload', warn)
      document.removeEventListener('click', navigate, true)
    }
  }, [dirty])
  async function run(fn: () => Promise<void>) {
    lock(true)
    fail('')
    tell('')
    try {
      await fn()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      lock(false)
    }
  }
  function update(fn: (p: Profile) => void) {
    if (!draft) return
    const next = structuredClone(draft)
    fn(next)
    edit(next)
    tell('')
  }
  function field(name: string, value: string, apply: (s: string) => void, multi = false) {
    return (
      <label key={name}>
        {labels[name] || name}
        {multi ? (
          <textarea rows={4} value={value} onChange={(e) => apply(e.target.value)} />
        ) : (
          <input value={value} onChange={(e) => apply(e.target.value)} />
        )}
      </label>
    )
  }
  function list(name: string, items: string[], apply: (items: string[]) => void) {
    return field(name, items.join('\n'), (v) => apply(v.split('\n')), true)
  }
  function addBlock(kind: 'experiences' | 'projects', source?: typeof github) {
    update((p) =>
      p[kind].push({
        id: 'group_' + id(),
        priority: 3,
        tags: [source?.language || 'general'],
        bullets: [],
        ...(kind === 'projects'
          ? { name: source?.name || '', url: source?.url || '', stack: source?.language || '' }
          : { role: '', company: '', dates: '', location: '' }),
      }),
    )
    show(kind === 'projects' ? 3 : 2)
  }
  function addBullet(key: string, text = '') {
    update((p) =>
      [...p.experiences, ...p.projects]
        .find((g) => g.id === key)
        ?.bullets.push({ id: 'fact_' + id(), text, verified: false, priority: 3, tags: ['general'] }),
    )
  }
  function save() {
    if (
      !draft ||
      !data ||
      !confirm(
        '¿Confirmas los cambios y los logros marcados como verificados? Se conservará la versión anterior.',
      )
    )
      return
    run(async () => {
      const profile = structuredClone(draft)
      for (const g of profile.skills) g.items = lines(g.items.join('\n'))
      for (const k of Object.keys(profile.tracks)) profile.tracks[k] = lines(profile.tracks[k].join('\n'))
      for (const k of ['roles', 'stack'] as const)
        profile.preferences[k] = lines(profile.preferences[k].join('\n'))
      profile.do_not_claim = lines(profile.do_not_claim.join('\n'))
      const languages = Object.entries(profile.languages).map(([k, v]) => [k.trim(), v.trim()])
      if (languages.some(([k, v]) => !k || !v)) throw Error('Revisa los idiomas y sus niveles.')
      profile.languages = Object.fromEntries(languages)
      reset(await request('/profile', 'PUT', { revision: data.revision, profile, confirmed: true }))
      tell('Perfil guardado. Las evaluaciones anteriores conservan sus resultados.')
    })
  }
  const kind = tab === 2 ? 'experiences' : 'projects'
  const all = draft ? [...draft.experiences, ...draft.projects] : []
  const pending = all.flatMap((g) => g.bullets).filter((b) => !b.verified).length
  return (
    <section className="setup profile-edit">
      <button
        onClick={() => {
          if (!dirty || confirm('¿Descartar el borrador?')) close()
        }}
      >
        Volver a configuración
      </button>
      <h1>Perfil profesional</h1>
      {error && <p role="alert">{error}</p>}
      {msg && <p role="status">{msg}</p>}
      {draft && data && (
        <>
          <p>
            {draft.experiences.length} experiencias · {draft.projects.length} proyectos · {pending} logros
            pendientes. Solo los confirmados se usan como evidencia. Editar un logro cambia su identificador
            al guardar.
          </p>
          {!!data.versions.length && (
            <details>
              <summary>Cambios desde la versión anterior</summary>
              {data.comparison.join(' · ') || 'Sin cambios visibles'}
            </details>
          )}
          {!!data.warnings.length && (
            <details>
              <summary>Revisiones del perfil guardado ({data.warnings.length})</summary>
              {data.warnings.map((w) => (
                <p key={w}>{w}</p>
              ))}
            </details>
          )}
          <fieldset disabled={busy}>
            <div className="steps">
              {tabs.map((s, i) => (
                <button key={s} aria-current={tab === i ? 'step' : undefined} onClick={() => show(i)}>
                  {s}
                </button>
              ))}
            </div>
            {tab === 0 && (
              <>
                {(['personal', 'links'] as const).map((k) => (
                  <div className="profile-fields" key={k}>
                    {Object.entries(draft[k]).map(([key, v]) =>
                      field(key, v, (s) =>
                        update((p) => {
                          p[k][key] = s
                        }),
                      ),
                    )}
                  </div>
                ))}
                {field(
                  'Resumen profesional',
                  draft.summary,
                  (v) =>
                    update((p) => {
                      p.summary = v
                    }),
                  true,
                )}
                {field(
                  'Educación',
                  draft.education,
                  (v) =>
                    update((p) => {
                      p.education = v
                    }),
                  true,
                )}
                <h2>Idiomas</h2>
                {Object.entries(draft.languages).map(([k, v], i) => (
                  <div className="profile-fields" key={i}>
                    {field('Idioma', k, (s) =>
                      update((p) => {
                        if (!(s in p.languages))
                          p.languages = Object.fromEntries(
                            Object.entries(p.languages).map(([key, val]) => [key === k ? s : key, val]),
                          )
                      }),
                    )}
                    {field('Nivel', v, (s) =>
                      update((p) => {
                        p.languages[k] = s
                      }),
                    )}
                    <button
                      onClick={() =>
                        update((p) => {
                          delete p.languages[k]
                        })
                      }
                    >
                      Quitar idioma
                    </button>
                  </div>
                ))}
                <button
                  onClick={() =>
                    update((p) => {
                      p.languages[''] = ''
                    })
                  }
                >
                  Añadir idioma
                </button>
                {list('Restricciones · una por línea', draft.do_not_claim, (v) =>
                  update((p) => {
                    p.do_not_claim = v
                  }),
                )}
              </>
            )}
            {tab === 1 && (
              <>
                <p>
                  Escribe un elemento por línea. Conserva las versiones y tecnologías que puedas demostrar.
                </p>
                {draft.skills.map((g, i) => (
                  <article key={i}>
                    {field('Categoría', g.category, (v) =>
                      update((p) => {
                        p.skills[i].category = v
                      }),
                    )}
                    {list('Competencias', g.items, (v) =>
                      update((p) => {
                        p.skills[i].items = v
                      }),
                    )}
                    <button onClick={() => update((p) => p.skills.splice(i, 1))}>Quitar categoría</button>
                  </article>
                ))}
                <button onClick={() => update((p) => p.skills.push({ category: '', items: [] }))}>
                  Añadir categoría
                </button>
                <h2>Preferencias y especialidades</h2>
                {(['country', 'timezone'] as const).map((k) =>
                  field(k, draft.preferences[k], (v) =>
                    update((p) => {
                      p.preferences[k] = v
                    }),
                  ),
                )}
                {(['roles', 'stack'] as const).map((k) =>
                  list(k, draft.preferences[k], (v) =>
                    update((p) => {
                      p.preferences[k] = v
                    }),
                  ),
                )}
                {Object.entries(draft.tracks).map(([k, values]) =>
                  list(k, values, (v) =>
                    update((p) => {
                      p.tracks[k] = v
                    }),
                  ),
                )}
              </>
            )}
            {(tab === 2 || tab === 3) && (
              <>
                {draft[kind].map((g, i) => (
                  <details key={g.id} open={!g.bullets.length}>
                    <summary>
                      {g.name || g.company || 'Nuevo registro'} · {g.bullets.filter((b) => b.verified).length}
                      /{g.bullets.length} confirmados
                    </summary>
                    {(['company', 'role', 'dates', 'location', 'name', 'url', 'stack'] as const)
                      .filter((k) => k in g)
                      .map((k) =>
                        field(k, g[k] || '', (v) =>
                          update((p) => {
                            p[kind][i][k] = v
                          }),
                        ),
                      )}
                    {tab === 3 && (
                      <>
                        <label>
                          <input
                            type="checkbox"
                            checked={!!g.confidential}
                            onChange={(e) =>
                              update((p) => {
                                p.projects[i].confidential = e.target.checked
                              })
                            }
                          />{' '}
                          Confidencial · excluir de futuros CV y consultas de IA
                        </label>
                        {data.suggestions
                          .filter(
                            (s) =>
                              s.id === g.id &&
                              g.url === data.profile.projects.find((x) => x.id === g.id)?.url,
                          )
                          .map((s) => (
                            <div key={s.id}>
                              {s.warnings.map((w) => (
                                <p key={w} role="alert">
                                  {w}
                                </p>
                              ))}
                              {!g.confidential && (
                                <>
                                  {s.tips.map((t) => (
                                    <p key={t}>{t}</p>
                                  ))}
                                  {s.sha && (
                                    <p>
                                      Revisión de GitHub · <code>{s.sha.slice(0, 12)}</code>
                                    </p>
                                  )}
                                  {s.proposal && !g.bullets.some((b) => b.source_sha === s.sha) && (
                                    <article>
                                      <p>{s.proposal}</p>
                                      <button
                                        onClick={() =>
                                          update((p) =>
                                            p.projects[i].bullets.push({
                                              id: 'fact_' + id(),
                                              text: s.proposal!,
                                              priority: 3,
                                              tags: ['github'],
                                              verified: false,
                                              source_sha: s.sha,
                                            }),
                                          )
                                        }
                                      >
                                        Añadir propuesta sin verificar
                                      </button>
                                    </article>
                                  )}
                                </>
                              )}
                            </div>
                          ))}
                      </>
                    )}
                    {g.bullets.map((b, j) => (
                      <article key={b.id}>
                        {b.source_sha && (
                          <p>
                            Evidencia · <code>{b.source_sha.slice(0, 12)}</code>
                          </p>
                        )}
                        {b.source_sha &&
                          !g.confidential &&
                          data.suggestions
                            .filter(
                              (s) =>
                                s.id === g.id &&
                                s.sha &&
                                s.sha !== b.source_sha &&
                                g.url === data.profile.projects.find((x) => x.id === g.id)?.url,
                            )
                            .map((s) => (
                              <button
                                key={s.id}
                                onClick={() =>
                                  update((p) =>
                                    Object.assign(p.projects[i].bullets[j], {
                                      source_sha: s.sha,
                                      verified: false,
                                    }),
                                  )
                                }
                              >
                                Contrastar con {s.sha?.slice(0, 12)} y volver a verificar
                              </button>
                            ))}
                        {field(
                          'Logro · ' + b.id,
                          b.text,
                          (v) =>
                            update((p) => Object.assign(p[kind][i].bullets[j], { text: v, verified: false })),
                          true,
                        )}
                        <label>
                          <input
                            type="checkbox"
                            checked={b.verified}
                            onChange={(e) =>
                              update((p) => {
                                p[kind][i].bullets[j].verified = e.target.checked
                              })
                            }
                          />{' '}
                          Confirmo que puedo respaldar este logro
                        </label>
                        <button onClick={() => update((p) => p[kind][i].bullets.splice(j, 1))}>
                          Quitar logro
                        </button>
                      </article>
                    ))}
                    <button onClick={() => addBullet(g.id)}>Añadir logro</button>
                    <button
                      onClick={() => {
                        if (confirm('¿Quitar este registro del borrador?'))
                          update((p) => p[kind].splice(i, 1))
                      }}
                    >
                      Quitar registro
                    </button>
                  </details>
                ))}
                <button onClick={() => addBlock(kind)}>
                  Añadir {tab === 2 ? 'experiencia' : 'proyecto'}
                </button>
              </>
            )}
            {tab === 4 && (
              <>
                <h2>CV en PDF</h2>
                <p>
                  Procesamiento local. Hasta 5 MB y 12 páginas con texto. Revisa los saltos de línea antes de
                  guardar.
                </p>
                <input
                  type="file"
                  accept="application/pdf"
                  aria-label="Importar CV"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (!file) return
                    load(undefined)
                    run(async () => {
                      if (file.size > 5000000) throw Error('El PDF supera los 5 MB.')
                      const res = await fetch(api + '/profile/import', {
                        method: 'POST',
                        headers: { 'X-Chamba': '1', 'Content-Type': 'application/pdf' },
                        body: file,
                      })
                      if (!res.ok) throw Error('No se pudo extraer el texto del PDF.')
                      load(await res.json())
                    })
                  }}
                />
                {preview && (
                  <>
                    <details>
                      <summary>Texto extraído</summary>
                      <pre>{preview.text}</pre>
                    </details>
                    {preview.summary && (
                      <>
                        <p>{preview.summary}</p>
                        <button
                          onClick={() =>
                            update((p) => {
                              p.summary = preview.summary
                            })
                          }
                        >
                          Usar resumen
                        </button>
                      </>
                    )}
                    {!!preview.skills.length && (
                      <button
                        onClick={() => {
                          update((p) => {
                            p.skills = preview.skills
                          })
                          show(1)
                        }}
                      >
                        Reemplazar competencias del borrador ({preview.skills.length} grupos)
                      </button>
                    )}
                    <label>
                      Destino del logro
                      <select value={target} onChange={(e) => choose(e.target.value)}>
                        <option value="">Elige una experiencia o proyecto</option>
                        {all.map((g) => (
                          <option key={g.id} value={g.id}>
                            {g.company || g.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    {preview.bullets.map((b, i) => (
                      <article key={i}>
                        <p>{b}</p>
                        <button
                          disabled={
                            !all.some((g) => g.id === target) ||
                            all.some((g) => g.bullets.some((x) => x.text === b))
                          }
                          onClick={() => addBullet(target, b)}
                        >
                          Añadir sin verificar
                        </button>
                      </article>
                    ))}
                  </>
                )}
                <h2>GitHub público</h2>
                <p>
                  Consulta únicamente el repositorio indicado. Los metadatos no acreditan autoría ni
                  experiencia.
                </p>
                {field('Propietario/repositorio', repo, (v) => {
                  change(v)
                  found(undefined)
                })}
                <button
                  disabled={!repo}
                  onClick={() => run(async () => found(await request('/profile/github', 'POST', { repo })))}
                >
                  Consultar GitHub
                </button>
                {github && (
                  <article>
                    <strong>
                      {github.name} · {github.language}
                    </strong>
                    <p>{github.description}</p>
                    <button
                      disabled={draft.projects.some((g) => g.url === github.url)}
                      onClick={() => addBlock('projects', github)}
                    >
                      Añadir proyecto al borrador
                    </button>
                  </article>
                )}
              </>
            )}
            {tab === 5 && (
              <>
                <p>
                  Abre una versión anterior como borrador y revísala antes de guardar. Las respuestas privadas
                  se conservan.
                </p>
                {data.versions.map((v) => (
                  <button
                    key={v}
                    onClick={() =>
                      run(async () => {
                        if (dirty && !confirm('¿Reemplazar el borrador actual?')) return
                        const previous: Snapshot = await request(
                          '/profile/view?version=' + encodeURIComponent(v),
                          'POST',
                        )
                        if (
                          confirm(
                            'Diferencias con el perfil guardado · ' +
                              (previous.comparison.join(' · ') || 'Sin cambios') +
                              '\n¿Cargar esta versión como borrador?',
                          )
                        ) {
                          edit(previous.profile)
                          show(0)
                        }
                      })
                    }
                  >
                    {v.slice(0, 8)} · {v.slice(9, 15)} UTC · {v.slice(-12)}
                  </button>
                ))}
              </>
            )}
            <footer>
              <button className="primary" disabled={!dirty} onClick={save}>
                Guardar perfil
              </button>
              <button disabled={!dirty} onClick={() => edit(data.profile)}>
                Deshacer cambios
              </button>
              {dirty && <span>Borrador sin guardar</span>}
            </footer>
          </fieldset>
        </>
      )}
    </section>
  )
}
