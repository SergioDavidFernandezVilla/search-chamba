import type { Dispatch, RefObject, SetStateAction } from 'react'
import {
  ArrowLeft,
  ArrowUpRight,
  Bookmark,
  Check,
  Clock3,
  Globe2,
  MapPin,
  PenLine,
  TriangleAlert,
  X,
} from 'lucide-react'
import { ApplicationDocuments } from './ApplicationDocuments'
import { CVReport } from './CVReport'
import { Channel } from './Channel'
import { Status, availability } from './Discards'
import { Evaluations } from './Evaluations'
import { FinalReview } from './FinalReview'
import { Review } from './LocalReview'
import { MailIdentities } from './MailIdentities'
import { Positioning } from './Positioning'
import { Projects } from './Projects'
import { Brand, age, atsOptions } from './QueueRows'
import { FitSummary, Requirements } from './Requirements'
import { StrategyReport } from './Strategy'
import { request } from './api'
import { documentConformity } from './fitMetrics'
import type { Detail, Job } from './jobTypes'
import type { Activity } from './workspace'
import { bands, geo, tracks } from './workspaceLabels'

type Props = {
  id: number
  detail: Detail | undefined
  selected: Job | undefined
  favorites: boolean
  tab: string
  notes: string
  drafts: RefObject<Record<number, string>>
  busy: boolean
  occupied: boolean
  setTab: (tab: string) => void
  setNotes: (notes: string) => void
  setDetail: Dispatch<SetStateAction<Detail | undefined>>
  setMobile: (expanded: boolean) => void
  setCaseId: (id: number) => void
  setCurrent: (id: number | undefined) => void
  setStatusFilter: (status: string) => void
  clearDecision: () => void
  hideActivityError: (value: string | null) => void
  updateActivity: (activity: Activity) => void
  navigate: (screen: string) => void
  reloadQueue: () => void
  refresh: () => Promise<void>
  save: (status: string) => void
  action: (fn: () => Promise<void>, propagate?: boolean) => Promise<void>
  tell: (message: string) => void
  problem: (error: unknown) => void
}

export function JobDetail({
  id,
  detail: d,
  selected,
  favorites,
  tab,
  notes,
  drafts,
  busy,
  occupied,
  setTab,
  setNotes,
  setDetail,
  setMobile,
  setCaseId,
  setCurrent,
  setStatusFilter,
  clearDecision,
  hideActivityError,
  updateActivity,
  navigate,
  reloadQueue,
  refresh,
  save,
  action,
  tell,
  problem,
}: Props) {
  return (
    <section className="detail">
      <button
        className="back"
        onClick={() => {
          setMobile(false)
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
                  if (favorites && !saved) setMobile(false)
                  reloadQueue()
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
            ].map((item) => (
              <button key={item} aria-pressed={tab === item} onClick={() => setTab(item)}>
                {item}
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
                edit={setTab}
                launch={(revision) =>
                  action(async () => {
                    hideActivityError(null)
                    updateActivity(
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
                    <FitSummary a={d.analysis} score={d.match_score} />
                    <small title={documentConformity.description}>
                      {documentConformity.label}{' '}
                      {d.analysis.document_quality_score == null
                        ? 'Sin documento evaluado'
                        : d.analysis.document_quality_score + '/100'}
                    </small>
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
                      Stack {d.analysis.core_stack_match}/40 · Sistemas {d.analysis.domain_and_systems_match}
                      /25 · Alcance {d.analysis.seniority_and_scope_fit}/20 · Extras{' '}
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
                      ['scored', 'ready_for_review'].includes(d.status) && !!d.analysis.requirements?.length
                    }
                    mode={d.analysis.narrative_mode}
                    save={(track, mode) =>
                      action(async () => {
                        await request('/jobs/' + d.id + '/positioning', 'PUT', {
                          track,
                          mode,
                          revision: d.revision,
                        })
                        setStatusFilter('scored')
                        setCurrent(d.id)
                        await refresh()
                        tell('Enfoque guardado para el próximo ciclo.')
                      })
                    }
                  />
                )}
                <StrategyReport value={d.analysis.strategy} base={d.analysis.priority} />
                <Channel key={d.id} id={d.id} request={request} saved={() => refresh().catch(problem)} />
                <Evaluations key={d.revision} id={d.id} />
                <Requirements a={d.analysis} />
                <Review
                  key={d.id + '-' + d.revision}
                  job={d}
                  request={request}
                  busy={occupied}
                  save={(values) =>
                    action(async () => {
                      await request('/jobs/' + d.id + '/review', 'POST', values)
                      clearDecision()
                      await refresh()
                      tell('Decisión guardada. El próximo ciclo procesará las vacantes aptas.')
                    }, true)
                  }
                />
                {!!d.analysis.cv_report?.errors.length && <CVReport report={d.analysis.cv_report} />}
                {d.analysis.needs_reevaluation ? (
                  <button className="primary" onClick={() => navigate('diagnostics')}>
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
                            setMobile(false)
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
                      {d.analysis.red_flags.map((reason, index) => (
                        <li key={index}>{reason}</li>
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
              <p className="whitespace-pre-line">{d.description || 'Consulta el anuncio original.'}</p>
            ) : tab === 'Notas' ? (
              <label>
                Notas personales
                <textarea
                  maxLength={5000}
                  value={notes}
                  onChange={(e) => {
                    drafts.current[d.id] = e.target.value
                    setNotes(e.target.value)
                  }}
                  placeholder="Se guardan al omitir o marcar como enviada."
                />
              </label>
            ) : (
              <ApplicationDocuments d={d} occupied={occupied} display={setDetail} action={action} />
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
                  setMobile(false)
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
                  setCaseId(d.id)
                  navigate('tracking')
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
              <button className="primary" disabled={occupied} onClick={() => setTab('Revisión final')}>
                <PenLine />
                Revisión final
              </button>
            )}
          </footer>
        </>
      )}
    </section>
  )
}
