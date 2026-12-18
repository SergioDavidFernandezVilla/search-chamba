'use client'
import { Navigation } from './Navigation'
import { Evaluations } from './Evaluations'
import { Requirements, decisions } from './Requirements'
import { Positioning } from './Positioning'
import { StrategyReport } from './Strategy'
import type { Detail, Board } from './jobTypes'
import { useScreenJobs } from './useScreenJobs'
import { Companies } from './Companies'
import { QueueRows, Brand, age, atsOptions } from './QueueRows'
import { MailIdentities } from './MailIdentities'
import { Projects } from './Projects'
import { FinalReview } from './FinalReview'
import { ApplicationDocuments } from './ApplicationDocuments'
import { CVReport } from './CVReport'
import Diagnostics from './Diagnostics'
import Market from './Market'
import Skills from './Skills'
import { Review, Privacy } from './LocalReview'
import { Discards, Status, availability } from './Discards'
import Calibration from './Calibration'
import Inventory from './Inventory'
import ProfileEditor from './ProfileEditor'
import Setup from './Setup'
import Daily from './Daily'
import Network from './Network'
import { Channel } from './Channel'
import Tracking from './Tracking'
import { useState, useEffect, useRef } from 'react'
import {
  Settings,
  Inbox,
  Bookmark,
  Sun,
  Moon,
  RefreshCw,
  History,
  ArrowUpRight,
  ArrowLeft,
  MapPin,
  Clock3,
  TriangleAlert,
  Globe2,
  Check,
  PenLine,
  FileText,
  Info,
  X,
  ChevronDown,
  Search,
  Layers3,
} from 'lucide-react'

import { AiSummary } from './AiSummary'
import { request, errorMessage } from './api'
import { useQueue, useActivity, RunHistory, Automation } from './workspace'
const states: Record<string, string> = {
  ready_for_review: 'Listas para revisar',
  scored: 'Evaluadas',
  new: 'Nuevas',
  submitted: 'Enviadas',
  skipped: 'Omitidas',
  rejected_filter: 'Descartadas',
  all: 'Todos los estados',
}
const geo: Record<string, string> = {
  confirmed: 'Confirmada',
  likely: 'Probable',
  uncertain: 'Incierta',
  incompatible: 'Incompatible',
}
const bands: Record<string, string> = {
  priority: 'Afinidad máxima',
  recommended: 'Recomendada',
  review_manual: 'Revisión manual',
  stretch: 'Aspiracional',
  low: 'Baja',
}
const tracks: Record<string, string> = {
  ai_systems: 'Sistemas de IA',
  backend_fullstack: 'Backend y full-stack',
  graphics_gpu: 'Gráficos y GPU',
}
function Select({
  label,
  value,
  change,
  items,
}: {
  label: string
  value: string
  change: (s: string) => void
  items: Record<string, string>
}) {
  return (
    <label className="select">
      <select aria-label={label} value={value} onChange={(e) => change(e.target.value)}>
        {Object.entries(items).map(([v, t]) => (
          <option key={v} value={v}>
            {t}
          </option>
        ))}
      </select>
      <ChevronDown size={15} />
    </label>
  )
}
export default function Page() {
  const [companies, setCompanies] = useState<Board[]>([])
  const [repository, setRepository] = useState('')
  const [sample, setSample] = useState('')
  const [screen, go] = useState('today'),
    [dark, theme] = useState(false),
    [error, fail] = useState(''),
    [message, tell] = useState('')
  const [logs, show] = useState(false),
    [state, filter] = useState('auto'),
    [ats, portal] = useState(''),
    [min, minimum] = useState(''),
    [query, search] = useState('')
  const [person, setPerson] = useState<number>()
  const [caseId, setCase] = useState<number>()
  const [current, choose] = useState<number>(),
    [detail, display] = useState<Detail>(),
    [tab, open] = useState('Análisis'),
    [mobile, expand] = useState(false)
  const drafts = useRef<Record<number, string>>({}),
    last = useRef<number | undefined>(undefined)
  const [dismiss, hide] = useState<string | null>(null)
  const [notes, note] = useState(''),
    [busy, lock] = useState(false)
  const [decision, decide] = useState('')
  const [region, setRegion] = useState(''),
    [tier, setTier] = useState('')
  function problem(e: unknown) {
    fail(errorMessage(e))
  }
  const favorites = screen === 'favorites'
  const inQueue = screen === 'jobs' || favorites
  const queue = useQueue(
    inQueue,
    {
      status: state,
      saved_only: String(favorites),
      ats,
      q: query,
      minimum: String(Math.max(0, Math.min(100, Math.trunc(Number(min))))),
      region,
      tier,
      decision,
    },
    problem,
  )
  const { jobs, reloadJobs, revision } = useScreenJobs(screen, problem)
  async function refresh() {
    queue.reload()
    reloadJobs()
    if (screen === 'companies') setCompanies(await request('/companies'))
  }
  const { activity, update } = useActivity(refresh, tell, problem)
  useEffect(() => {
    theme(document.documentElement.dataset.theme === 'dark')
  }, [])
  useEffect(() => {
    if (screen === 'companies') request('/companies').then(setCompanies).catch(problem)
  }, [screen])
  useEffect(() => {
    if (message) {
      const t = setTimeout(() => tell(''), 4000)
      return () => clearTimeout(t)
    }
  }, [message])
  const auto = queue.result?.status || 'new'
  const active = state === 'auto' ? auto : state
  const rows = queue.result?.items || []
  const selected = rows.find((j) => j.id === current) || rows[0]
  const id = inQueue ? selected?.id : undefined
  useEffect(() => {
    let valid = true
    if (last.current !== id) {
      display(undefined)
      open('Análisis')
      last.current = id
    }
    if (id)
      request('/jobs/' + id)
        .then((d) => {
          if (valid) {
            display(d)
            note(drafts.current[d.id] ?? d.notes ?? '')
          }
        })
        .catch(problem)
    return () => {
      valid = false
    }
  }, [id, queue.result])
  async function action(fn: () => Promise<void>) {
    lock(true)
    fail('')
    try {
      await fn()
    } catch (e) {
      problem(e)
    } finally {
      lock(false)
    }
  }
  function save(status: string) {
    action(async () => {
      await request('/jobs/' + id, 'PUT', { status, notes })
      expand(false)
      await refresh()
      tell(
        d?.status === 'submitted'
          ? 'Notas guardadas'
          : status === 'submitted'
            ? 'Envío registrado localmente'
            : 'Vacante omitida',
      )
    })
  }
  function openJob(value: number) {
    filter('all')
    decide('')
    setRegion('')
    setTier('')
    portal('')
    minimum('')
    search('')
    queue.locate(value)
    choose(value)
    expand(true)
    open('Análisis')
    go('jobs')
    requestAnimationFrame(() => {
      document.querySelector('.job[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' })
      window.scrollTo(0, 0)
    })
  }
  const retry = (inQueue && !queue.result) || (['today', 'network', 'skills'].includes(screen) && !jobs)
  const occupied = busy || activity.running || !!activity.browser
  const d = detail?.id === id ? detail : undefined
  const toggle = () => {
    const next = dark ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    localStorage.theme = next
    theme(!dark)
  }
  return (
    <>
      <header>
        <div className="shell flex items-center gap-6">
          <div className="brand">
            <Layers3 size={26} strokeWidth={2.6} />
            Chamba
          </div>
          <Navigation
            screen={screen}
            navigate={(key) => {
              if (key === 'favorites' || (favorites && key === 'jobs')) {
                filter(key === 'favorites' ? 'all' : 'auto')
                decide('')
                setRegion('')
                setTier('')
                portal('')
                minimum('')
                search('')
                choose(undefined)
              }
              go(key)
              setRepository('')
              setPerson(undefined)
              expand(false)
            }}
          >
            <button
              aria-current={screen === 'setup' ? 'page' : undefined}
              aria-label="Configuración"
              title="Configuración"
              onClick={() => go('setup')}
            >
              <Settings /> Configuración
            </button>
            <button
              aria-label="Registro de actividad"
              title="Registro de actividad"
              onClick={() => show(!logs)}
            >
              <History /> Registro de actividad
            </button>
            <button onClick={toggle}>
              {dark ? <Sun /> : <Moon />}
              {dark ? 'Modo claro' : 'Modo oscuro'}
            </button>
          </Navigation>
          <div className="ml-auto flex items-center gap-2">
            <button
              className="primary"
              disabled={occupied}
              onClick={() =>
                action(async () => {
                  update(await request('/sync?search_only=true', 'POST'))
                  show(true)
                })
              }
            >
              <RefreshCw className={activity.running ? 'animate-spin' : ''} />
              {activity.running ? 'Sincronizando' : 'Sincronizar'}
            </button>
          </div>
        </div>
      </header>
      <main className="shell">
        <Privacy request={request} />
        {logs && (
          <section className="log">
            <button className="icon float-right" aria-label="Cerrar registro" onClick={() => show(false)}>
              <X />
            </button>
            <h3 aria-live="polite">
              {activity.running ? 'Sincronizando vacantes' : 'Registro de actividad'}
            </h3>
            <p>
              Sincronizar solo busca y filtra. Pide a Codex o Gemini que evalúe las pendientes con
              chamba_eval.
            </p>
            <button
              disabled={occupied}
              onClick={() => {
                const limit = window.prompt(
                  'DeepSeek puede generar cargos al evaluar vacantes nuevas y preparar CV. ¿Cuántas vacantes quieres procesar en este ciclo? (1 a 50)',
                  '1',
                )
                if (limit === null) return
                if (!/^([1-9]|[1-4][0-9]|50)$/.test(limit)) {
                  tell('Elige un número entero entre 1 y 50.')
                  return
                }
                action(async () => update(await request('/sync?limit=' + limit, 'POST')))
              }}
            >
              Sincronizar con DeepSeek
            </button>
            <div>
              {activity.logs.length
                ? [...activity.logs].reverse().map((l, i) => <p key={i}>{l}</p>)
                : 'Sin actividad en esta sesión.'}
            </div>
            <AiSummary active={!!(activity.running || activity.browser)} />
            <RunHistory active={!!(activity.running || activity.browser)} />
          </section>
        )}
        {(error || (activity.error && activity.error !== dismiss)) && (
          <div role="alert" className="warn">
            {error || activity.error}
            <button
              onClick={() => {
                fail('')
                hide(activity.error)
                if (retry) action(refresh)
              }}
            >
              {retry ? 'Reintentar' : 'Cerrar'}
            </button>
          </div>
        )}
        {message && (
          <div role="status" className="toast">
            {message}
          </div>
        )}
        {activity.browser && (
          <p className="notice">Chromium abierto. Revisa el formulario y cierra la pestaña al terminar.</p>
        )}
        <Automation today={screen === 'today'} openJob={openJob} />
        {screen === 'today' && jobs?.length === 0 && (
          <button className="notice" onClick={() => go('setup')}>
            Iniciar configuración guiada
          </button>
        )}
        {screen === 'github' ? (
          <Inventory
            close={() => go('setup')}
            open={(name) => {
              setRepository(name)
              go('profile')
            }}
          />
        ) : screen === 'profile' ? (
          <ProfileEditor
            initialRepo={repository}
            close={() => {
              setRepository('')
              go('setup')
            }}
          />
        ) : screen === 'setup' ? (
          <Setup go={go} />
        ) : screen === 'calibration' ? (
          <Calibration initial={sample} openJob={openJob} />
        ) : screen === 'diagnostics' ? (
          <Diagnostics
            busy={occupied}
            running={activity.running}
            openJob={openJob}
            start={(body) =>
              action(async () => {
                update(await request('/maintenance', 'POST', body))
                show(true)
              })
            }
          />
        ) : screen === 'market' ? (
          <Market openJob={openJob} running={activity.running} />
        ) : screen === 'network' ? (
          <Network request={request} jobs={jobs} initial={person} />
        ) : screen === 'discards' ? (
          <Discards jobs={revision} request={request} refresh={refresh} tell={tell} busy={occupied} />
        ) : screen === 'today' ? (
          <Daily
            onRank={(name) => {
              setSample(name)
              go('calibration')
            }}
            jobs={jobs}
            request={request}
            openContact={(value) => {
              setPerson(value)
              go('network')
            }}
            openCase={(value) => {
              setCase(value)
              go('tracking')
            }}
            openJob={openJob}
          />
        ) : screen === 'skills' ? (
          <Skills jobs={jobs} tracks={tracks} openJob={openJob} />
        ) : screen === 'tracking' ? (
          <Tracking request={request} tracks={tracks} initial={caseId} remember={setCase} />
        ) : screen === 'companies' ? (
          <Companies
            companies={companies}
            setCompanies={setCompanies}
            busy={busy || activity.running}
            action={action}
            tell={tell}
          />
        ) : (
          <div className={mobile ? 'expanded' : ''}>
            <div className="overview">
              <div className="flex items-center gap-3 mb-5">
                <h1>{favorites ? 'Favoritos' : 'Cola de vacantes'}</h1>
                <span className="total">{queue.result?.total ?? 0}</span>
                {favorites ? (
                  <button className="audit-open" onClick={queue.reload}>
                    Actualizar
                  </button>
                ) : (
                  <button className="audit-open" onClick={() => go('discards')}>
                    Auditar descartes
                  </button>
                )}
              </div>
              <div className="filters">
                <label className="search">
                  <Search />
                  <input
                    aria-label="Buscar vacantes"
                    placeholder="Buscar puesto o empresa"
                    value={query}
                    onChange={(e) => search(e.target.value)}
                  />
                </label>
                <Select label="Estado" value={active} change={filter} items={states} />
                <Select
                  label="ATS"
                  value={ats}
                  change={portal}
                  items={{ '': 'Todos los ATS', ...atsOptions }}
                />
                <Select
                  label="Elegibilidad remota"
                  value={region}
                  change={setRegion}
                  items={{ '': 'Elegibilidad remota', ...geo }}
                />
                <Select
                  label="Banda"
                  value={tier}
                  change={(v) => {
                    setTier(v)
                    if (v === 'review_manual') {
                      filter('scored')
                      minimum('')
                    }
                  }}
                  items={{ '': 'Todas las bandas', ...bands }}
                />
                <Select
                  label="Decisión"
                  value={decision}
                  change={(v) => {
                    decide(v)
                    if (v) filter('all')
                  }}
                  items={{ '': 'Toda decisión', ...decisions }}
                />
                <label className="scoreInput">
                  Puntaje mín.
                  <input
                    aria-label="Puntaje mínimo"
                    type="number"
                    min="0"
                    max="100"
                    placeholder="0"
                    value={min}
                    onChange={(e) => minimum(e.target.value)}
                  />
                </label>
              </div>
              {queue.result && state === 'auto' && auto !== 'ready_for_review' && (
                <div className="notice">
                  <Info />
                  No hay vacantes listas para revisar. Mostrando{' '}
                  {auto === 'scored' ? 'las evaluadas' : 'las nuevas'}.
                </div>
              )}
            </div>
            {queue.result && queue.result.total > queue.result.size && (
              <div className="flex items-center justify-center gap-4 my-3">
                <button
                  disabled={queue.result.page === 1}
                  onClick={() => {
                    choose(undefined)
                    queue.move(queue.result.page - 1)
                  }}
                >
                  Anterior
                </button>
                <span aria-live="polite">
                  Página {queue.result.page} de {Math.ceil(queue.result.total / queue.result.size)}
                </span>
                <button
                  disabled={queue.result.page * queue.result.size >= queue.result.total}
                  onClick={() => {
                    choose(undefined)
                    queue.move(queue.result.page + 1)
                  }}
                >
                  Siguiente
                </button>
              </div>
            )}
            {!queue.result ? (
              <section className="empty">Cargando vacantes…</section>
            ) : !id ? (
              <section className="empty">
                {favorites ? <Bookmark size={32} /> : <Inbox size={32} />}
                <h3>{favorites ? 'No hay favoritos en esta vista' : 'No hay coincidencias'}</h3>
                {favorites && (
                  <p>Revisa los filtros o guarda una vacante desde su detalle, ChatGPT o Gemini.</p>
                )}
                <button
                  onClick={() => {
                    if (favorites) go('jobs')
                    filter('all')
                    decide('')
                    setRegion('')
                    setTier('')
                    portal('')
                    minimum('')
                    search('')
                  }}
                >
                  Ver todas las vacantes
                </button>
              </section>
            ) : (
              <div className="workspace">
                <QueueRows rows={rows} id={id} choose={choose} expand={expand} geo={geo} />
                <section className="detail">
                  <button
                    className="back"
                    onClick={() => {
                      expand(false)
                      requestAnimationFrame(() =>
                        document.querySelector<HTMLButtonElement>('.job[aria-pressed=true]')?.focus(),
                      )
                    }}
                  >
                    <ArrowLeft />
                    {favorites ? 'Volver a favoritos' : 'Volver a la cola'}
                  </button>
                  {!d ? (
                    <p>Cargando detalle…</p>
                  ) : (
                    <>
                      <div className="flex items-center gap-3">
                        <Brand name={d.company} />
                        <strong>{d.company}</strong>
                        <span className="muted">· {atsOptions[d.ats]}</span>
                        {/^https:\/\//.test(d.url) && (
                          <a className="ml-auto" href={d.url} target="_blank" rel="noreferrer">
                            Ver oferta <ArrowUpRight />
                          </a>
                        )}
                      </div>
                      <h2>{d.title}</h2>
                      <div className="metadata">
                        <button
                          className="favorite-action"
                          aria-pressed={!!selected?.saved}
                          disabled={busy}
                          onClick={() =>
                            action(async () => {
                              const saved = !selected?.saved
                              await request('/jobs/' + d.id + '/favorite?saved=' + saved, 'PUT')
                              if (favorites && !saved) expand(false)
                              queue.reload()
                              tell(saved ? 'Vacante guardada en favoritos' : 'Vacante eliminada de favoritos')
                            })
                          }
                        >
                          <Bookmark fill={selected?.saved ? 'currentColor' : 'none'} />
                          {selected?.saved ? 'Quitar de favoritos' : 'Guardar en favoritos'}
                        </button>
                        <span>
                          <MapPin />
                          {d.location || 'Sin ubicación'}
                        </span>
                        <span>
                          <Clock3 />
                          {age(d)}
                        </span>
                      </div>
                      <div className="tabs">
                        {[
                          'Análisis',
                          'Descripción',
                          'CV y respuestas',
                          'Proyectos',
                          'Notas',
                          ...(d.status === 'ready_for_review' ? ['Revisión final'] : []),
                        ].map((t) => (
                          <button key={t} aria-pressed={tab === t} onClick={() => open(t)}>
                            {t}
                          </button>
                        ))}
                      </div>
                      {tab === 'CV y respuestas' && d.status !== 'submitted' && (
                        <MailIdentities key={d.id} job={d.id} busy={occupied} />
                      )}
                      <div className="reading" key={tab}>
                        {tab === 'Proyectos' ? (
                          <Projects
                            key={d.id}
                            id={d.id}
                            request={request}
                            tracks={tracks}
                            changed={() => refresh().catch(problem)}
                          />
                        ) : tab === 'Revisión final' && d.status === 'ready_for_review' ? (
                          <FinalReview
                            key={d.id + '-' + d.answers_revision}
                            id={d.id}
                            request={request}
                            disabled={occupied}
                            canOpen={d.can_open}
                            edit={open}
                            launch={(revision) =>
                              action(async () => {
                                hide(null)
                                update(
                                  await request('/jobs/' + id + '/autofill', 'POST', {
                                    revision,
                                    confirmed: true,
                                  }),
                                )
                              })
                            }
                          />
                        ) : tab === 'Análisis' ? (
                          <>
                            {!['submitted', 'skipped'].includes(d.status) && (
                              <Status
                                job={d}
                                busy={occupied}
                                run={(op) =>
                                  action(async () => {
                                    const result = await request('/jobs/' + d.id + '/revalidate', 'POST', {
                                      action: op,
                                    })
                                    await refresh()
                                    tell('Vigencia · ' + availability[result.state])
                                  })
                                }
                              />
                            )}
                            <div className="metrics">
                              <div>
                                <small>Afinidad técnica</small>
                                <strong>
                                  {d.match_score ?? '—'}
                                  <small> / 100</small>
                                </strong>
                              </div>
                              <div>
                                <small>Elegibilidad para trabajo remoto</small>
                                <span className={d.remote_eligible === 'confirmed' ? 'yes' : 'no'}>
                                  <Globe2 />
                                  {d.remote_eligible === null ? 'Sin evaluar' : geo[d.remote_eligible]}
                                </span>
                              </div>
                            </div>
                            {d.analysis.band && (
                              <>
                                <h3>
                                  {bands[d.analysis.band]} · {tracks[d.analysis.track || '']}
                                </h3>
                                <p>
                                  Stack {d.analysis.core_stack_match}/40 · Sistemas{' '}
                                  {d.analysis.domain_and_systems_match}/25 · Alcance{' '}
                                  {d.analysis.seniority_and_scope_fit}/20 · Extras{' '}
                                  {d.analysis.nice_to_have_and_bonus}/15
                                </p>
                                <h3>Ubicación y restricciones</h3>
                                <p>{d.analysis.geo_evidence || 'Sin evidencia geográfica explícita'}</p>
                              </>
                            )}
                            {d.analysis.track && (
                              <Positioning
                                key={d.id + '-' + d.revision}
                                track={d.analysis.track}
                                tracks={tracks}
                                suggested={d.analysis.suggested_track}
                                position={d.analysis.cv_report?.positioning}
                                busy={occupied}
                                ready={d.status === 'ready_for_review'}
                                editable={
                                  ['scored', 'ready_for_review'].includes(d.status) &&
                                  !!d.analysis.requirements?.length
                                }
                                mode={d.analysis.narrative_mode}
                                save={(track, mode) =>
                                  action(async () => {
                                    await request('/jobs/' + d.id + '/positioning', 'PUT', {
                                      track,
                                      mode,
                                      revision: d.revision,
                                    })
                                    filter('scored')
                                    choose(d.id)
                                    await refresh()
                                    tell('Enfoque guardado para el próximo ciclo.')
                                  })
                                }
                              />
                            )}
                            <StrategyReport value={d.analysis.strategy} base={d.analysis.priority} />
                            <Channel
                              key={d.id}
                              id={d.id}
                              request={request}
                              saved={() => refresh().catch(problem)}
                            />
                            <Evaluations key={d.revision} id={d.id} />
                            <Requirements a={d.analysis} />
                            <Review
                              key={d.revision}
                              job={d}
                              request={request}
                              busy={occupied}
                              save={(values) =>
                                action(async () => {
                                  await request('/jobs/' + d.id + '/review', 'POST', values)
                                  decide('')
                                  await refresh()
                                  tell('Decisión guardada. El próximo ciclo procesará las vacantes aptas.')
                                })
                              }
                            />
                            {!!d.analysis.cv_report?.errors.length && (
                              <CVReport report={d.analysis.cv_report} />
                            )}
                            {d.analysis.needs_reevaluation ? (
                              <button className="primary" onClick={() => go('diagnostics')}>
                                Revisar en Diagnóstico
                              </button>
                            ) : (
                              ['scored', 'ready_for_review'].includes(d.status) && (
                                <button
                                  disabled={occupied}
                                  onClick={() => {
                                    if (
                                      window.confirm(
                                        '¿Volver a evaluar en el próximo ciclo? Se retirará el análisis actual y el CV dejará de estar disponible hasta que se genere otro.',
                                      )
                                    )
                                      action(async () => {
                                        await request('/jobs/' + d.id + '/reevaluate', 'POST')
                                        expand(false)
                                        await refresh()
                                        tell('Pendiente de reevaluación en el próximo ciclo.')
                                      })
                                  }}
                                >
                                  Reevaluar en el próximo ciclo
                                </button>
                              )
                            )}
                            <h3>Motivo del puntaje</h3>
                            <p>{d.analysis.summary || 'Esta vacante aún no se ha evaluado.'}</p>
                            {!!d.analysis.red_flags?.length && (
                              <>
                                <h3 className="flags">
                                  <TriangleAlert />
                                  Alertas
                                </h3>
                                <ul>
                                  {d.analysis.red_flags.map((r, i) => (
                                    <li key={i}>{r}</li>
                                  ))}
                                </ul>
                              </>
                            )}
                            {!!d.analysis.missing_keywords?.length && (
                              <>
                                <h3>Competencias faltantes</h3>
                                <p>{d.analysis.missing_keywords.join(' · ')}</p>
                              </>
                            )}
                          </>
                        ) : tab === 'Descripción' ? (
                          <p className="whitespace-pre-line">
                            {d.description || 'Consulta el anuncio original.'}
                          </p>
                        ) : tab === 'Notas' ? (
                          <label>
                            Notas personales
                            <textarea
                              maxLength={5000}
                              value={notes}
                              onChange={(e) => {
                                drafts.current[d.id] = e.target.value
                                note(e.target.value)
                              }}
                              placeholder="Se guardan al omitir o marcar como enviada."
                            />
                          </label>
                        ) : (
                          <ApplicationDocuments d={d} occupied={occupied} display={display} action={action} />
                        )}
                      </div>
                      <button
                        className="blockCompany"
                        disabled={occupied || d.analysis.summary === 'custom_blocked'}
                        onClick={() => {
                          if (
                            window.confirm(
                              '¿Bloquear ' +
                                d.company +
                                ' y descartar sus vacantes pendientes? Se conservarán los envíos anteriores.',
                            )
                          )
                            action(async () => {
                              await request('/jobs/' + id + '/block', 'POST')
                              await refresh()
                              expand(false)
                              tell('Empresa bloqueada')
                            })
                        }}
                      >
                        Bloquear empresa
                      </button>
                      <footer>
                        {d.status === 'submitted' && (
                          <button
                            className="primary"
                            onClick={() => {
                              setCase(d.id)
                              go('tracking')
                            }}
                          >
                            Seguimiento
                          </button>
                        )}
                        {d.status !== 'submitted' && (
                          <button disabled={busy || d.status === 'skipped'} onClick={() => save('skipped')}>
                            <X />
                            Omitir
                          </button>
                        )}
                        <button
                          title="Solo registra el estado local"
                          disabled={busy}
                          onClick={() => {
                            if (
                              d.status === 'submitted' ||
                              window.confirm(
                                '¿Ya enviaste la candidatura en el portal? Esto solo registra el envío localmente.',
                              )
                            )
                              save('submitted')
                          }}
                        >
                          <Check />
                          {d.status === 'submitted' ? 'Guardar notas' : 'Marcar como enviada'}
                        </button>
                        {d.status === 'ready_for_review' && tab !== 'Revisión final' && (
                          <button
                            className="primary"
                            disabled={occupied}
                            onClick={() => open('Revisión final')}
                          >
                            <PenLine />
                            Revisión final
                          </button>
                        )}
                      </footer>
                    </>
                  )}
                </section>
              </div>
            )}
          </div>
        )}
      </main>
    </>
  )
}
