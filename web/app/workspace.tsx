import { useEffect, useRef, useState } from 'react'
import { request } from './api'
import type { Job } from './jobTypes'

type Activity = { running: boolean; browser: number | null; logs: string[]; error: string | null }

type Queue = { items: Job[]; page: number; total: number; size: number; status: string }
type ReportError = (e: unknown) => void

export function useQueue(enabled: boolean, filters: Record<string, string>, report: ReportError) {
  useEffect(() => {
    if (!enabled) return
    const renew = () => reload((n) => n + 1)
    window.addEventListener('focus', renew)
    return () => window.removeEventListener('focus', renew)
  }, [enabled])
  const key = new URLSearchParams(filters).toString()
  const [target, setTarget] = useState({ key, page: 1, focus: undefined as number | undefined })
  const [data, setResult] = useState<Queue & { path: string }>()
  const lastKey = useRef(key)
  const [revision, reload] = useState(0)
  const page = target.key === key ? target.page : 1
  const focus = target.key === key ? target.focus : undefined
  const path = '/queue?' + key + '&page=' + page + (focus ? '&focus=' + focus : '')
  useEffect(() => {
    if (lastKey.current !== key) {
      lastKey.current = key
      if (target.key !== key) setTarget({ key, page: 1, focus: undefined })
    }
    if (!enabled) return
    let live = true
    const controller = new AbortController()
    const timer = setTimeout(
      () => {
        request<Queue>(path, 'GET', undefined, controller.signal)
          .then((data: Queue) => {
            if (live) setResult({ ...data, path })
          })
          .catch((e) => {
            if (live) report(e)
          })
      },
      filters.q ? 200 : 0,
    )
    return () => {
      live = false
      controller.abort()
      clearTimeout(timer)
    }
  }, [enabled, path, revision])
  return {
    result: data?.path === path ? data : undefined,
    reload: () => reload((n) => n + 1),
    move: (page: number) => setTarget({ key, page, focus: undefined }),
    locate: (id: number) =>
      setTarget({
        key: new URLSearchParams({
          ...filters,
          status: 'all',
          saved_only: 'false',
          ats: '',
          q: '',
          minimum: '0',
          region: '',
          tier: '',
          decision: '',
        }).toString(),
        page: 1,
        focus: id,
      }),
  }
}

export function useActivity(refresh: () => Promise<void>, tell: (s: string) => void, report: ReportError) {
  const [activity, update] = useState<Activity>({ running: false, browser: null, logs: [], error: null })
  const latest = useRef(refresh)
  latest.current = refresh
  useEffect(() => {
    let live = true
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const next: Activity = await request<Activity>('/activity', 'GET', undefined, controller.signal)
        if (!live) return
        update(next)
        if ((activity.running && !next.running) || (activity.browser && !next.browser)) {
          await latest.current()
          if (activity.running) tell('Ciclo terminado. Consulta el registro.')
        }
      } catch (e) {
        if (live) report(e)
      }
      if (live) timer = setTimeout(poll, activity.running || activity.browser ? 2000 : 15000)
    }
    timer = setTimeout(poll, activity.running || activity.browser ? 2000 : 0)
    return () => {
      live = false
      controller.abort()
      clearTimeout(timer)
    }
  }, [activity.running, activity.browser])
  return { activity, update }
}

type Run = { id: number; kind: string; status: string; started_at: string; logs: string[]; job_id: number }
const labels: Record<string, string> = {
  running: 'En curso',
  completed: 'Completada',
  failed: 'Fallida',
  interrupted: 'Interrumpida',
}
export function RunHistory({ active }: { active: boolean }) {
  const [runs, setRuns] = useState<Run[]>([])
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    request('/runs')
      .then((data) => {
        if (live) {
          setRuns(data)
          setFailed(false)
        }
      })
      .catch(() => {
        if (live) setFailed(true)
      })
    return () => {
      live = false
    }
  }, [active])
  return (
    <details>
      <summary>Historial de ejecuciones</summary>
      {failed
        ? 'No se pudo consultar el historial.'
        : !runs.length
          ? 'Sin ejecuciones registradas.'
          : runs.map((r) => (
              <details key={r.id}>
                <summary>
                  {new Date(r.started_at.replace(' ', 'T') + 'Z').toLocaleString()} ·{' '}
                  {r.kind.startsWith('auto-')
                    ? 'Automática · ' + r.kind.slice(5)
                    : r.kind === 'sync'
                      ? 'Sincronización'
                      : r.kind === 'verify'
                        ? 'Vigencia'
                        : r.kind === 'score'
                          ? 'Reevaluación'
                          : r.kind === 'repair'
                            ? 'Corrección de estados'
                            : 'Formulario #' + r.job_id}{' '}
                  · {labels[r.status]}
                </summary>
                {r.logs.map((line, i) => (
                  <p key={i}>{line}</p>
                ))}
              </details>
            ))}
    </details>
  )
}

type AutomationData = {
  enabled: boolean
  jobs: {
    name: string
    title: string
    due: number
    run_id: number | null
    alert: string | null
    result: string | null
  }[]
  interviews: { starts: string; job_id: number | null }[]
}

export function Automation({ today, openJob }: { today: boolean; openJob: (id: number) => void }) {
  const [data, set] = useState<AutomationData>()
  const [failed, fail] = useState(false)
  useEffect(() => {
    let live = true
    async function poll() {
      try {
        const next = await request('/automation')
        if (live) {
          set(next)
          fail(false)
        }
      } catch {
        if (live) fail(true)
      }
    }
    poll()
    const timer = setInterval(poll, 30000)
    return () => {
      live = false
      clearInterval(timer)
    }
  }, [])
  const digest = data?.jobs.find((j) => j.name === 'digest')
  return (
    <>
      {failed && (
        <p role="alert" className="warn">
          No se pudo consultar el programador local.
        </p>
      )}
      {data?.jobs.map(
        (j) =>
          j.alert && (
            <p key={j.name} role="alert" className="warn">
              {j.title} · {j.alert}
            </p>
          ),
      )}
      {today && data && (
        <details className="automation" open={data.enabled}>
          <summary>Automatización local · {data.enabled ? 'Activa' : 'Desactivada'}</summary>
          {!data.enabled ? (
            <p>Activa AUTOMATION_ENABLED en .env y reinicia la API. Funciona mientras la API esté abierta.</p>
          ) : (
            <>
              {digest?.result && <p>{digest.result}</p>}
              {data.interviews.length > 0 && <h3>Posibles entrevistas · confirma en Calendar</h3>}
              {data.interviews.map((i, k) => (
                <p key={k}>
                  {new Date(i.starts).toLocaleString()}
                  {i.job_id && <button onClick={() => openJob(i.job_id!)}>Ver vacante #{i.job_id}</button>}
                </p>
              ))}
              <details>
                <summary>Próximas ejecuciones</summary>
                {data.jobs.map((j) => (
                  <p key={j.name}>
                    <strong>{j.title}</strong> ·{' '}
                    {j.run_id ? 'En curso' : new Date(j.due * 1000).toLocaleString()}
                    {j.result && j.name !== 'digest' ? ' · Último resultado · ' + j.result : ''}
                  </p>
                ))}
              </details>
            </>
          )}
        </details>
      )}
    </>
  )
}
