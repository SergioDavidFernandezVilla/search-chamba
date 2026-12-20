import { useEffect, useState } from 'react'
import { ArrowUpRight, Check, Plus, X } from 'lucide-react'
import { errorMessage, request } from './api'
import styles from './SkillSimulator.module.css'

type Impact = { gain: number; after: number | null; improved: number; completed: number }
type Skill = Impact & {
  key: string
  label: string
  market: number
  unique: number
  demand: number
  required: number
  evidence: string
}
type Scenario = Impact & {
  jobs: {
    id: number
    company: string
    title: string
    before: number
    after: number
    covered: string[]
    remaining: string[]
    pending: string[]
    decision: string
  }[]
}
type Data = {
  total: number
  duplicates: number
  evaluated: number
  cohort: number
  analyzed: number
  blocked: number
  before: number | null
  choices: Skill[]
  projects: (Impact & { title: string; keys: string[]; proof: string })[]
  combinations: (Impact & { titles: string[]; keys: string[] })[]
  path: (Impact & { key: string; marginal: number })[]
  scenario: Scenario
}
const evidence: Record<string, string> = {
  verified: 'En logros',
  stack: 'En proyecto',
  partial: 'Evidencia parcial',
  declared: 'Solo declarada',
  absent: 'Sin evidencia',
}
const fmt = (n: number | null) =>
  n == null ? '—' : n.toLocaleString('es-MX', { maximumFractionDigits: 2 }) + ' %'
export default function SkillSimulator({
  tracks,
  openJob,
}: {
  tracks: Record<string, string>
  openJob: (id: number) => void
}) {
  const [scope, setScope] = useState('active'),
    [track, setTrack] = useState(''),
    [minimum, setMin] = useState('0'),
    [mandatory, setMust] = useState(false)
  const [data, setData] = useState<Data>(),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true),
    [retry, refresh] = useState(0)
  const [selected, setSelected] = useState<string[]>([]),
    [search, setSearch] = useState(''),
    [filter, setFilter] = useState(''),
    [expanded, setExpanded] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ scope, track, minimum, mandatory: String(mandatory) })
    selected.forEach((k) => query.append('selected', k))
    const timer = setTimeout(() => {
      request<Data>('/skill-gaps?' + query.toString(), 'GET', undefined, controller.signal)
        .then((r) => {
          if (!controller.signal.aborted) {
            setData(r)
            setLoading(false)
            setError('')
          }
        })
        .catch((e) => {
          if (!controller.signal.aborted) {
            setData(undefined)
            setError(errorMessage(e))
            setLoading(false)
          }
        })
    }, 180)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [scope, track, minimum, mandatory, selected, retry])
  function plan(keys: string[]) {
    setLoading(true)
    setSelected(keys)
  }
  function toggle(k: string) {
    plan(selected.includes(k) ? selected.filter((s) => s !== k) : [...selected, k])
  }
  const names = new Map(data?.choices.map((s) => [s.key, s.label]))
  const labels = (keys: string[]) => keys.map((k) => names.get(k) ?? k).join(' · ')
  const scenario = data?.scenario
  const shown = data?.choices.filter(
    (s) =>
      (!filter || s.evidence === filter) &&
      (s.label + ' ' + s.key).toLowerCase().includes(search.toLowerCase().trim()),
  )
  return (
    <div className={styles.root}>
      <div className="skill-filters">
        <select
          aria-label="Grupo de vacantes"
          value={scope}
          onChange={(e) => {
            setScope(e.target.value)
            setLoading(true)
          }}
        >
          <option value="active">Activas · remotas confirmadas o probables</option>
          <option value="confirmed">Solo remotas confirmadas</option>
          <option value="review">Activas en revisión · sin bloqueo registrado</option>
          <option value="evaluated">Todas las evaluadas · incluye incompatibles</option>
        </select>
        <select
          aria-label="Especialidad"
          value={track}
          onChange={(e) => {
            setTrack(e.target.value)
            setLoading(true)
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
          aria-label="Afinidad mínima"
          value={minimum}
          onChange={(e) => {
            setMin(e.target.value)
            setLoading(true)
          }}
        >
          <option value="0">Toda afinidad</option>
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
              setMust(e.target.checked)
              setLoading(true)
            }}
          />
          Solo obligatorias
        </label>
      </div>
      {error && (
        <p role="alert">
          {error}{' '}
          <button
            onClick={() => {
              setLoading(true)
              refresh(retry + 1)
            }}
          >
            Reintentar
          </button>
        </p>
      )}
      {!data && loading && <p role="status">Analizando el historial local y los logros verificados…</p>}
      {data && scenario && (
        <>
          <section aria-busy={loading}>
            <div className={styles.line}>
              <h2>Simulador de cobertura técnica</h2>
              <button disabled={!selected.length} onClick={() => plan([])}>
                Limpiar selección
              </button>
            </div>
            <p>
              {data.analyzed} de {data.cohort} vacantes del grupo tienen tecnologías medibles. Hay{' '}
              {data.blocked} con bloqueos registrados.
            </p>
            <div className={styles.stats} aria-live="polite">
              <div>
                Actual<strong>{fmt(data.before)}</strong>
              </div>
              <div>
                Con el proyecto<strong>{loading ? '…' : fmt(scenario.after)}</strong>
              </div>
              <div>
                Vacantes que mejoran<strong>{loading ? '…' : scenario.improved}</strong>
              </div>
              <div>
                Cierran brechas técnicas obligatorias<strong>{loading ? '…' : scenario.completed}</strong>
              </div>
            </div>
            <div className={styles.tags}>
              {selected.map((k) => (
                <button key={k} onClick={() => toggle(k)} aria-label={'Quitar ' + labels([k])}>
                  {labels([k])}
                  <X size={14} />
                </button>
              ))}
            </div>
            {!selected.length && <p>Selecciona un proyecto o combina tecnologías para ver su impacto.</p>}
            <small>
              Estimación de términos respaldados si completas el proyecto. No cambia el perfil, la afinidad
              ATS ni los requisitos de antigüedad o residencia.
            </small>
            <details>
              <summary>Cómo se calcula</summary>
              <p>
                Se revisaron {data.total} registros, con {data.duplicates} duplicados marcados y{' '}
                {data.evaluated} evaluaciones únicas con requisitos. Las menciones históricas no se filtran.
                El simulador usa citas verificadas del grupo elegido. Cada tecnología o grupo de alternativas
                cuenta una vez por anuncio. Pesos de 4 para obligatorias, 2 para preferidas y 1 para ejemplos
                y capacidades aprendibles. Se promedia la cobertura por vacante. El punto de partida incluye
                logros verificados y tecnologías de proyectos públicos con algún logro verificado.
              </p>
            </details>
            {scenario.jobs.length > 0 && !loading && (
              <details>
                <summary>Ver las {scenario.improved} vacantes que mejoran</summary>
                <div className={styles.scroll}>
                  {scenario.jobs.map((j) => (
                    <article key={j.id}>
                      <button onClick={() => openJob(j.id)}>
                        {j.company} · {j.title} <ArrowUpRight size={16} />
                      </button>
                      <p>
                        {fmt(j.before)} → {fmt(j.after)} · {j.covered.join(', ')}
                      </p>
                      <small>
                        {j.decision === 'blocked' ? 'Bloqueada · ' : ''}Tecnologías obligatorias pendientes ·{' '}
                        {j.remaining.join(', ') || 'Ninguna detectada'}
                      </small>
                      {!!j.pending.length && (
                        <details>
                          <summary>Requisitos originales sin acreditar ({j.pending.length})</summary>
                          <ul>
                            {j.pending.map((t, i) => (
                              <li key={i}>{t}</li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </article>
                  ))}
                </div>
              </details>
            )}
          </section>
          {!!data.analyzed && (
            <section>
              <h2>Proyectos por impacto estimado</h2>
              <div className={styles.cards}>
                {data.projects.slice(0, expanded ? undefined : 3).map((p, i) => (
                  <article key={p.title}>
                    <strong>
                      {i + 1}. {p.title}
                    </strong>
                    <b>
                      +{p.gain} puntos · {p.improved} vacantes
                    </b>
                    <small>{labels(p.keys)}</small>
                    <p>{p.proof}</p>
                    <button onClick={() => plan(p.keys)}>Simular proyecto</button>
                  </article>
                ))}
              </div>
              <button onClick={() => setExpanded(!expanded)}>
                {expanded ? 'Ver solo tres' : 'Ver los ' + data.projects.length + ' proyectos'}
              </button>
              <details>
                <summary>Mejores combinaciones y orden de aprendizaje</summary>
                {data.combinations.map((x) => (
                  <p key={x.titles.length}>
                    <button onClick={() => plan(x.keys)}>Simular {x.titles.length} proyectos</button>{' '}
                    {x.titles.join(' + ')} · +{x.gain} puntos
                  </p>
                ))}
                <p>
                  Cada paso añade la tecnología que más mejora la cobertura restante. Pulsa un paso para
                  simularlo junto a los anteriores.
                </p>
                <div className={styles.tags}>
                  {data.path.map((x, i) => (
                    <button key={x.key} onClick={() => plan(data.path.slice(0, i + 1).map((y) => y.key))}>
                      {i + 1}. {names.get(x.key)} +{x.marginal}
                    </button>
                  ))}
                </div>
              </details>
            </section>
          )}
          <section>
            <h2>Demanda y evidencia</h2>
            <p>
              Las menciones cuentan vacantes únicas en todo el historial. La demanda y el impacto individual
              usan los filtros actuales.
            </p>
            <div className="skill-filters">
              <input
                type="search"
                aria-label="Buscar tecnología"
                placeholder="Buscar tecnología"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <select aria-label="Evidencia" value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="">Toda la evidencia</option>
                {Object.entries(evidence).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </div>
            <div className={styles.scroll}>
              <table>
                <thead>
                  <tr>
                    {[
                      'Tecnología',
                      'Evidencia',
                      'Menciones',
                      'Demanda',
                      'Obligatoria individual',
                      'Puntos',
                    ].map((t) => (
                      <th key={t}>{t}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown?.map((s) => (
                    <tr key={s.key}>
                      <td>
                        <button aria-pressed={selected.includes(s.key)} onClick={() => toggle(s.key)}>
                          {selected.includes(s.key) ? <Check size={14} /> : <Plus size={14} />}
                          {s.label}
                        </button>
                      </td>
                      <td>{evidence[s.evidence]}</td>
                      <td>{s.unique}</td>
                      <td>{s.demand}</td>
                      <td>{s.required}</td>
                      <td>+{s.gain}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!shown?.length && <p>Sin coincidencias.</p>}
          </section>
        </>
      )}
    </div>
  )
}
