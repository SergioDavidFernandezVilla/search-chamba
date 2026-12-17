import type { Job } from './jobTypes'
import { Bookmark, Globe2 } from 'lucide-react'
import { availability } from './Discards'
import { decisions } from './Requirements'
export const boards = [
  'greenhouse',
  'lever',
  'ashby',
  'workable',
  'smartrecruiters',
  'recruitee',
  'pinpoint',
  'teamtailor',
]
export function age(j: Job) {
  const hours = Math.max(
    0,
    Math.floor((Date.now() - Date.parse(j.published_at || j.first_seen_at)) / 3600000),
  )
  return (
    (j.published_at ? 'Hace ' : 'Detectada hace ') +
    (hours < 1 ? 'menos de 1 h' : hours < 24 ? hours + ' h' : Math.floor(hours / 24) + ' d')
  )
}
export function Brand({ name }: { name: string }) {
  const n = name.toLowerCase()
  return (
    <span aria-hidden className={'monogram ' + n.replace(/[^a-z]/g, '')}>
      {n === 'elevenlabs' ? <i /> : name[0]}
    </span>
  )
}
export const atsOptions = Object.fromEntries(
  [...boards, 'wwr', 'himalayas', 'getonbrd'].map((b) => [b, b[0].toUpperCase() + b.slice(1)]),
)
const fresh = (j: Job) => {
  const hours = (Date.now() - Date.parse(j.published_at)) / 3600000
  return hours >= 0 && hours < 72
}

export function QueueRows({
  rows,
  id,
  choose,
  expand,
  geo,
}: {
  rows: Job[]
  id?: number
  choose: (id: number) => void
  expand: (open: boolean) => void
  geo: Record<string, string>
}) {
  return (
    <section className="queue">
      {rows.map((j) => (
        <button
          key={j.id}
          className="job"
          aria-pressed={j.id === id}
          onClick={() => {
            choose(j.id)
            expand(true)
            requestAnimationFrame(() => {
              if (innerWidth <= 920) {
                window.scrollTo(0, 0)
                document.querySelector<HTMLButtonElement>('.back')?.focus()
              }
            })
          }}
        >
          <Brand name={j.company} />
          <span className="min-w-0">
            <span className="corp">
              {j.saved && <Bookmark className="saved-mark" aria-label="En favoritos" fill="currentColor" />}
              {j.company}
            </span>
            <strong>{j.title}</strong>
            {j.availability !== 'active' && !['submitted', 'skipped'].includes(j.status) && (
              <small>{availability[j.availability]}</small>
            )}
            <small>
              {atsOptions[j.ats]} · {age(j)} {fresh(j) && <b className="fresh">Fresh &lt;72h</b>}
            </small>
            {j.remote_eligible !== null && (
              <small className={j.remote_eligible === 'confirmed' ? 'eligible' : 'restricted'}>
                <Globe2 size={13} />
                {geo[j.remote_eligible]}
              </small>
            )}
            {j.analysis.cv_report?.errors.length ? (
              <small className="flags">Revisar CV</small>
            ) : (
              j.analysis.decision && (
                <small>
                  {j.analysis.priority != null
                    ? 'Prioridad ' + j.analysis.priority
                    : decisions[j.analysis.decision]}
                </small>
              )
            )}
          </span>
          <span className="rating">
            {j.match_score ?? '—'}
            {j.match_score !== null && (
              <i>
                <b style={{ width: j.match_score + '%' }} />
              </i>
            )}
          </span>
        </button>
      ))}
    </section>
  )
}
