import { useMemo, useState } from 'react'
import SkillSimulator from './SkillSimulator'
import { analyze, companions, opportunities, project, type GapJob } from './gaps'

type Props = { jobs: GapJob[] | null; tracks: Record<string, string>; openJob: (id: number) => void }
const state: Record<string, string> = {
  missing: 'Faltante',
  unknown: 'Sin evidencia',
  met: 'Respaldada',
  equivalent: 'Equivalente',
}

export default function Skills({ jobs, tracks, openJob }: Props) {
  const [simulator, showSimulator] = useState(true)
  const [track, setTrack] = useState(''),
    [days, period] = useState(0),
    [minimum, limit] = useState(0)
  const [mandatory, requireOnly] = useState(false),
    [query, search] = useState('')
  const [focus, pick] = useState(''),
    [plan, change] = useState<string[]>([])
  const { cohort, ranked, excluded } = useMemo(
    () => analyze(jobs || [], { track, days, minimum, mandatory }),
    [jobs, track, days, minimum, mandatory],
  )
  const filtered = ranked.filter((s) =>
    (s.name + ' ' + s.key).toLowerCase().includes(query.trim().toLowerCase()),
  )
  const active = filtered.find((s) => s.key === focus) || filtered[0]
  const chosen = ranked.filter((s) => plan.includes(s.key) && s.weight > 0)
  const simulated = opportunities(cohort, new Set(chosen.map((s) => s.key)))
  function toggle(key: string) {
    change((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]))
  }
  function reset() {
    pick('')
    change([])
    search('')
  }
  const gaps = ranked.filter((s) => s.weight > 0)
  if (!jobs) return <p>Cargando vacantes…</p>
  return (
    <div className="skills-view">
      <h1>Brechas profesionales</h1>
      <div className="gap-tabs">
        <button aria-pressed={simulator} onClick={() => showSimulator(true)}>
          Proyectos y tecnologías
        </button>
        <button aria-pressed={!simulator} onClick={() => showSimulator(false)}>
          Requisitos por vacante
        </button>
      </div>
      {simulator ? (
        <SkillSimulator tracks={tracks} openJob={openJob} />
      ) : (
        <>
          <p>Qué aprender y qué demostrar según las vacantes evaluadas que aún no has enviado ni omitido.</p>
          <div className="skill-filters">
            <select
              aria-label="Especialidad"
              value={track}
              onChange={(e) => {
                setTrack(e.target.value)
                reset()
              }}
            >
              <option value="">Todas las especialidades</option>
              {Object.entries(tracks).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <select
              aria-label="Antigüedad"
              value={days}
              onChange={(e) => {
                period(Number(e.target.value))
                reset()
              }}
            >
              <option value={0}>Todo el periodo</option>
              {[7, 30, 90].map((n) => (
                <option key={n} value={n}>
                  Últimos {n} días
                </option>
              ))}
            </select>
            <select
              aria-label="Afinidad mínima"
              value={minimum}
              onChange={(e) => {
                limit(Number(e.target.value))
                reset()
              }}
            >
              <option value={0}>Toda afinidad</option>
              {[55, 60, 75, 85].map((n) => (
                <option key={n} value={n}>
                  Afinidad ≥ {n}
                </option>
              ))}
            </select>
            <label>
              <input
                type="checkbox"
                checked={mandatory}
                onChange={(e) => {
                  requireOnly(e.target.checked)
                  reset()
                }}
              />{' '}
              Solo obligatorios
            </label>
          </div>
          {gaps.length > 0 && (
            <section className="road">
              <h2>Plan de aprendizaje · tres prioridades</h2>
              <p>Ordenado por brechas obligatorias, faltantes y evidencia pendiente según tus filtros.</p>
              {gaps.slice(0, 3).map((skill, i) => {
                const evidence = skill.unknown > 0 && skill.unknown >= skill.missing
                const affected = skill.rows.find((r) => r.req.status === (evidence ? 'unknown' : 'missing'))
                const gain = opportunities(cohort, new Set([skill.key]))
                return (
                  <details key={skill.key}>
                    <summary>
                      {i + 1}. {evidence ? 'Demostrar' : 'Practicar'} {skill.name} · {skill.mandatory}{' '}
                      obligatorias
                    </summary>
                    {affected && (
                      <blockquote>
                        “{affected.req.quote}” · {affected.job.company}
                      </blockquote>
                    )}
                    <p>
                      {evidence
                        ? 'Vincula un logro real con esta exigencia. Incluye tu aportación, una prueba y un resultado medible.'
                        : project(skill.key, track || affected?.job.analysis.track || '')}
                    </p>
                    <p>
                      {gain.length} vacantes podrían superar sus brechas con esta mejora según la simulación.
                    </p>
                    <button
                      onClick={() => {
                        pick(skill.key)
                        search('')
                        if (!plan.includes(skill.key)) toggle(skill.key)
                      }}
                    >
                      Añadir a la simulación
                    </button>
                  </details>
                )
              })}
            </section>
          )}
          <section className="skill-summary">
            <div className="numbers">
              <div>
                Vacantes analizadas<strong>{cohort.length}</strong>
              </div>
              <div>
                Competencias citadas<strong>{ranked.length}</strong>
              </div>
              <div>
                Con faltantes<strong>{gaps.filter((s) => s.missing).length}</strong>
              </div>
              <div>
                Con evidencia pendiente<strong>{gaps.filter((s) => s.unknown).length}</strong>
              </div>
            </div>
            <details>
              <summary>Cómo se priorizan · {excluded} vacantes sin citas aplicables</summary>
              <p>
                Solo se incluyen ubicaciones confirmadas o probables y requisitos no contractuales con cita
                verificada. Cada vacante aporta una vez por competencia. Faltante obligatorio suma 8,
                obligatorio sin evidencia 4, faltante opcional 2 y opcional sin evidencia 1. Si se repite,
                prevalece el mayor peso.
              </p>
              <p>
                Una competencia puede faltar en unas vacantes y carecer de evidencia en otras. Se agrupan
                algunos nombres equivalentes. Las alternativas se mantienen juntas.
              </p>
            </details>
          </section>
          {!ranked.length ? (
            <section className="empty">
              Sin requisitos verificables. Amplía los filtros o reevalúa vacantes anteriores desde Análisis.
            </section>
          ) : (
            <div className="skill-columns">
              <section className="skill-list">
                <input
                  type="search"
                  aria-label="Buscar competencia"
                  placeholder="Buscar competencia"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
                <div className="skill-head">
                  <span>Competencia</span>
                  <span>Demanda</span>
                  <span>Falta</span>
                  <span>Sin prueba</span>
                </div>
                {!filtered.length && <p>Sin coincidencias.</p>}
                {filtered.map((s) => (
                  <button key={s.key} aria-pressed={active?.key === s.key} onClick={() => pick(s.key)}>
                    <span>
                      {s.name}
                      {plan.includes(s.key) && ' ✓'}
                      <i>
                        <b style={{ width: (100 * s.rows.length) / cohort.length + '%' }} />
                      </i>
                    </span>
                    <span>{s.rows.length}</span>
                    <span>{s.missing}</span>
                    <span>{s.unknown}</span>
                  </button>
                ))}
              </section>
              <div className="skill-detail">
                {active && (
                  <section>
                    <h2>{active.name}</h2>
                    <p>
                      {active.rows.length} de {cohort.length} vacantes · {active.mandatory} con brecha
                      obligatoria
                    </p>
                    {active.unknown > 0 && (
                      <p>
                        <strong>Demostrar</strong> · Revisa si ya cuentas con un logro verificable. Describe
                        tu contribución, el contexto y el resultado real.
                      </p>
                    )}
                    {active.missing > 0 && (
                      <p>
                        <strong>Aprender</strong> · Identifica el alcance exacto en las citas antes de elegir
                        un curso o proyecto.
                      </p>
                    )}
                    {active.weight > 0 ? (
                      <>
                        <h3>Práctica sugerida para {active.name}</h3>
                        <p>{project(active.key, track || active.rows[0].job.analysis.track || '')}</p>
                        <p>
                          Documenta el trabajo y sus límites. Un proyecto no acredita años de experiencia
                          profesional.
                        </p>
                        <button className="primary" onClick={() => toggle(active.key)}>
                          {plan.includes(active.key) ? 'Quitar de la simulación' : 'Simular esta mejora'}
                        </button>
                        {companions(active, ranked).length > 0 && (
                          <>
                            <h3>Brechas que aparecen juntas</h3>
                            {companions(active, ranked).map((c) => (
                              <button
                                className="skill-link"
                                key={c.key}
                                onClick={() => {
                                  search('')
                                  pick(c.key)
                                }}
                              >
                                {c.name} · {c.count} en común
                              </button>
                            ))}
                          </>
                        )}
                      </>
                    ) : (
                      <p>Las vacantes analizadas ya tienen evidencia para esta competencia.</p>
                    )}
                  </section>
                )}
                <section>
                  <h2>Simular mejoras</h2>
                  {!chosen.length ? (
                    <p>
                      Selecciona una o varias competencias para estimar cuántas vacantes quedarían sin
                      impedimentos técnicos.
                    </p>
                  ) : (
                    <>
                      <div className="flex flex-wrap gap-2">
                        {chosen.map((s) => (
                          <button key={s.key} aria-label={'Quitar ' + s.name} onClick={() => toggle(s.key)}>
                            {s.name} ×
                          </button>
                        ))}
                      </div>
                      <h3>{simulated.length} vacantes adicionales sin brechas obligatorias</h3>
                      {simulated.map((j) => (
                        <button key={j.id} className="skill-link" onClick={() => openJob(j.id)}>
                          {j.company} · {j.title}
                        </button>
                      ))}
                      <button onClick={() => change([])}>Limpiar selección</button>
                    </>
                  )}
                  <small>
                    Se mantiene el puntaje actual. Solo cuentan vacantes que ya alcanzan el umbral y
                    resolverían todos sus impedimentos al demostrar lo seleccionado. No modifica tu perfil ni
                    las evaluaciones.
                  </small>
                </section>
                {active && (
                  <section>
                    <h2>Requisitos en los anuncios</h2>
                    {active.rows.map(({ job, req }) => (
                      <article key={job.id}>
                        <small>
                          {state[req.status]} · {req.kind === 'mandatory' ? 'Obligatorio' : 'Opcional'}
                        </small>
                        <blockquote>“{req.quote}”</blockquote>
                        <button className="skill-link" onClick={() => openJob(job.id)}>
                          {job.company} · {job.title} ↗
                        </button>
                      </article>
                    ))}
                  </section>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
