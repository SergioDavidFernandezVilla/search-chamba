import { useCallback, useEffect, useRef, useState } from 'react'
import type { Job } from './jobTypes'
import { request } from './api'

export function useScreenJobs(screen: string, report: (e: unknown) => void) {
  const [result, setResult] = useState<{ screen: string; items: Job[] }>()
  const [revision, setRevision] = useState(0)
  const reportRef = useRef(report)
  useEffect(() => {
    reportRef.current = report
  })
  useEffect(() => {
    if (!['today', 'network', 'skills'].includes(screen)) return
    let current: AbortController | undefined
    async function renew() {
      if (document.hidden) return
      current?.abort()
      const controller = (current = new AbortController())
      try {
        const items = await request<Job[]>('/jobs?view=' + screen, 'GET', undefined, controller.signal)
        if (!controller.signal.aborted) setResult({ screen, items })
      } catch (e) {
        if (!controller.signal.aborted) reportRef.current(e)
      }
    }
    void renew()
    const timer = screen === 'today' ? setInterval(renew, 300000) : undefined
    document.addEventListener('visibilitychange', renew)
    return () => {
      current?.abort()
      clearInterval(timer)
      document.removeEventListener('visibilitychange', renew)
    }
  }, [screen, revision])
  const reloadJobs = useCallback(() => setRevision((n) => n + 1), [])
  return {
    jobs: result?.screen === screen ? result.items : null,
    revision,
    reloadJobs,
  }
}
