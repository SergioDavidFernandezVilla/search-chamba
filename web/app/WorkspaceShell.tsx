'use client'

import dynamic from 'next/dynamic'
import { usePathname, useRouter } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import { History, Layers3, Moon, RefreshCw, Settings, Sun } from 'lucide-react'
import { ActivityPanel } from './ActivityPanel'
import Daily from './Daily'
import { JobDetail } from './JobDetail'
import { Privacy } from './LocalReview'
import { Navigation } from './Navigation'
import { QueueView } from './QueueView'
import { errorMessage, request } from './api'
import type { Board, Detail } from './jobTypes'
import { useScreenJobs } from './useScreenJobs'
import { Automation, useActivity, useQueue } from './workspace'
import {
  SCREENS,
  defaultFilters,
  screenFromPath,
  screenPath,
  tracks,
  type QueueFilters,
} from './workspaceLabels'

const loading = () => <section className="empty">Cargando…</section>
const Calibration = dynamic(() => import('./Calibration'), { loading })
const Companies = dynamic(() => import('./Companies').then((m) => m.Companies), { loading })
const Diagnostics = dynamic(() => import('./Diagnostics'), { loading })
const Discards = dynamic(() => import('./Discards').then((m) => m.Discards), { loading })
const Inventory = dynamic(() => import('./Inventory'), { loading })
const Market = dynamic(() => import('./Market'), { loading })
const Network = dynamic(() => import('./Network'), { loading })
const ProfileEditor = dynamic(() => import('./ProfileEditor'), { loading })
const Setup = dynamic(() => import('./Setup'), { loading })
const Skills = dynamic(() => import('./Skills'), { loading })
const Tracking = dynamic(() => import('./Tracking'), { loading })

export function WorkspaceShell() {
  const pathname = usePathname() || '/'
  const router = useRouter()
  const screen = screenFromPath(pathname)

  const [companies, setCompanies] = useState<Board[]>([])
  const [repository, setRepository] = useState('')
  const [sample, setSample] = useState('')
  const [dark, setDark] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [showLogs, setShowLogs] = useState(false)
  const [filters, setFilters] = useState<QueueFilters>(() => defaultFilters('auto'))
  const [person, setPerson] = useState<number>()
  const [caseId, setCaseId] = useState<number>()
  const [current, setCurrent] = useState<number>()
  const [detail, setDetail] = useState<Detail>()
  const [tab, setTab] = useState('Análisis')
  const [mobile, setMobile] = useState(false)
  const [dismissedError, setDismissedError] = useState<string | null>(null)
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const drafts = useRef<Record<number, string>>({})
  const lastId = useRef<number | undefined>(undefined)

  const problem = useCallback((err: unknown) => {
    setError(errorMessage(err))
  }, [])

  function updateFilters(patch: Partial<QueueFilters>) {
    setFilters((prev) => ({ ...prev, ...patch }))
  }

  const favorites = screen === 'favorites'
  const inQueue = screen === 'jobs' || favorites
  const queue = useQueue(
    inQueue,
    {
      status: filters.status,
      saved_only: String(favorites),
      ats: filters.ats,
      q: filters.query,
      minimum: String(Math.max(0, Math.min(100, Math.trunc(Number(filters.min) || 0)))),
      region: filters.region,
      tier: filters.tier,
      decision: filters.decision,
    },
    problem,
  )
  const { jobs, reloadJobs, revision } = useScreenJobs(screen, problem)
  const { locate: locateJob, reload: reloadQueue, result: queueResult } = queue

  async function refresh() {
    reloadQueue()
    reloadJobs()
    if (screen === 'companies') setCompanies(await request('/companies'))
  }

  const { activity, update } = useActivity(refresh, setMessage, problem)

  useEffect(() => {
    setDark(document.documentElement.dataset.theme === 'dark')
  }, [])

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const legacy = params.get('screen')
    const rawJob = params.get('job')
    const parsedJob = rawJob && /^\d+$/.test(rawJob) ? Number(rawJob) : undefined
    if (screen === 'today' && legacy && SCREENS.has(legacy) && legacy !== 'today') {
      router.replace(screenPath(legacy, parsedJob))
      return
    }
    if ((screen === 'jobs' || screen === 'favorites') && parsedJob) {
      setFilters(defaultFilters('all'))
      locateJob(parsedJob)
      setCurrent(parsedJob)
      setMobile(true)
    } else {
      setCurrent(undefined)
      setMobile(false)
    }
  }, [locateJob, router, screen])

  useEffect(() => {
    if (screen === 'companies') request('/companies').then(setCompanies).catch(problem)
  }, [problem, screen])

  useEffect(() => {
    if (!message) return
    const timer = setTimeout(() => setMessage(''), 4000)
    return () => clearTimeout(timer)
  }, [message])

  const autoStatus = queueResult?.status || 'new'
  const activeStatus = filters.status === 'auto' ? autoStatus : filters.status
  const rows = queueResult?.items || []
  const selected = rows.find((item) => item.id === current) || rows[0]
  const id = inQueue ? selected?.id : undefined

  useEffect(() => {
    let valid = true
    if (lastId.current !== id) {
      setDetail(undefined)
      setTab('Análisis')
      lastId.current = id
    }
    if (id) {
      request('/jobs/' + id)
        .then((data) => {
          if (valid) {
            setDetail(data)
            setNotes(drafts.current[data.id] ?? data.notes ?? '')
          }
        })
        .catch(problem)
    }
    return () => {
      valid = false
    }
  }, [id, problem, queueResult])

  function navigateTo(next: string) {
    router.push(screenPath(next))
  }

  async function action(fn: () => Promise<void>, propagate = false) {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (err) {
      if (propagate) throw err
      problem(err)
    } finally {
      setBusy(false)
    }
  }

  const currentDetail = detail?.id === id ? detail : undefined

  function save(status: string) {
    action(async () => {
      await request('/jobs/' + id, 'PUT', { status, notes })
      setMobile(false)
      await refresh()
      setMessage(
        currentDetail?.status === 'submitted'
          ? 'Notas guardadas'
          : status === 'submitted'
            ? 'Envío registrado localmente'
            : 'Vacante omitida',
      )
    })
  }

  function openJob(value: number) {
    setFilters(defaultFilters('all'))
    locateJob(value)
    setCurrent(value)
    setMobile(true)
    setTab('Análisis')
    router.push(screenPath('jobs', value))
    requestAnimationFrame(() => {
      document.querySelector('.job[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' })
      window.scrollTo(0, 0)
    })
  }

  function toggleTheme() {
    const next = dark ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    localStorage.theme = next
    setDark(!dark)
  }

  const retry = (inQueue && !queueResult) || (['today', 'network', 'skills'].includes(screen) && !jobs)
  const occupied = busy || activity.running || !!activity.browser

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
                setFilters(defaultFilters(key === 'favorites' ? 'all' : 'auto'))
                setCurrent(undefined)
              }
              navigateTo(key)
              setRepository('')
              setPerson(undefined)
              setMobile(false)
            }}
          >
            <button
              aria-current={screen === 'setup' ? 'page' : undefined}
              aria-label="Configuración"
              title="Configuración"
              onClick={() => navigateTo('setup')}
            >
              <Settings /> Configuración
            </button>
            <button
              aria-label="Registro de actividad"
              title="Registro de actividad"
              onClick={() => setShowLogs(!showLogs)}
            >
              <History /> Registro de actividad
            </button>
            <button onClick={toggleTheme}>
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
                  setShowLogs(true)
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
        {showLogs && (
          <ActivityPanel
            activity={activity}
            occupied={occupied}
            close={() => setShowLogs(false)}
            tell={setMessage}
            action={action}
            update={update}
          />
        )}
        {(error || (activity.error && activity.error !== dismissedError)) && (
          <div role="alert" className="warn">
            {error || activity.error}
            <button
              onClick={() => {
                setError('')
                setDismissedError(activity.error)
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
          <button className="notice" onClick={() => navigateTo('setup')}>
            Iniciar configuración guiada
          </button>
        )}
        {screen === 'github' ? (
          <Inventory
            close={() => navigateTo('setup')}
            open={(name) => {
              setRepository(name)
              navigateTo('profile')
            }}
          />
        ) : screen === 'profile' ? (
          <ProfileEditor
            initialRepo={repository}
            close={() => {
              setRepository('')
              navigateTo('setup')
            }}
          />
        ) : screen === 'setup' ? (
          <Setup go={navigateTo} />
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
                setShowLogs(true)
              })
            }
          />
        ) : screen === 'market' ? (
          <Market openJob={openJob} running={activity.running} />
        ) : screen === 'network' ? (
          <Network request={request} jobs={jobs} initial={person} />
        ) : screen === 'discards' ? (
          <Discards jobs={revision} request={request} refresh={refresh} tell={setMessage} busy={occupied} />
        ) : screen === 'today' ? (
          <Daily
            onRank={(name) => {
              setSample(name)
              navigateTo('calibration')
            }}
            jobs={jobs}
            request={request}
            openContact={(value) => {
              setPerson(value)
              navigateTo('network')
            }}
            openCase={(value) => {
              setCaseId(value)
              navigateTo('tracking')
            }}
            openJob={openJob}
          />
        ) : screen === 'skills' ? (
          <Skills jobs={jobs} tracks={tracks} openJob={openJob} />
        ) : screen === 'tracking' ? (
          <Tracking request={request} tracks={tracks} initial={caseId} remember={setCaseId} />
        ) : screen === 'companies' ? (
          <Companies
            companies={companies}
            setCompanies={setCompanies}
            busy={busy || activity.running}
            action={action}
            tell={setMessage}
          />
        ) : (
          <QueueView
            favorites={favorites}
            mobile={mobile}
            filters={filters}
            activeStatus={activeStatus}
            autoStatus={autoStatus}
            result={queueResult}
            rows={rows}
            selectedId={id}
            onFilterChange={updateFilters}
            onReset={() => {
              if (favorites) navigateTo('jobs')
              setFilters(defaultFilters('all'))
            }}
            onReload={reloadQueue}
            onMove={queue.move}
            onChoose={(nextId) => {
              setCurrent(nextId)
              if (nextId !== undefined) window.history.replaceState(null, '', screenPath(screen, nextId))
            }}
            onExpand={setMobile}
            onOpenDiscards={() => navigateTo('discards')}
          >
            {id !== undefined && (
              <JobDetail
                id={id}
                detail={currentDetail}
                selected={selected}
                favorites={favorites}
                tab={tab}
                notes={notes}
                drafts={drafts}
                busy={busy}
                occupied={occupied}
                setTab={setTab}
                setNotes={setNotes}
                setDetail={setDetail}
                setMobile={setMobile}
                setCaseId={setCaseId}
                setCurrent={setCurrent}
                setStatusFilter={(status) => updateFilters({ status })}
                clearDecision={() => updateFilters({ decision: '' })}
                hideActivityError={setDismissedError}
                updateActivity={update}
                navigate={navigateTo}
                reloadQueue={reloadQueue}
                refresh={refresh}
                save={save}
                action={action}
                tell={setMessage}
                problem={problem}
              />
            )}
          </QueueView>
        )}
      </main>
    </>
  )
}
