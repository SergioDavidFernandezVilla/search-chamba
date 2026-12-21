import { useState } from 'react'
import type { Assessment } from './Requirements'
import { ApiError, errorMessage, type RequestFn } from './api'
const labels: Record<string, string> = {
  met: 'Cumplido',
  missing: 'No cumplido',
  unknown: 'Por confirmar',
  equivalent: 'Equivalente',
}
type ReviewFeedback = { index: number; message: string; pending?: Record<string, unknown> }
type ProofGroup = { confidential?: boolean; bullets: { id: string; text: string; verified: boolean }[] }
type Log = {
  name: string
  reviewed_at: string
  reason: string
  decision: string
  previous_status: string
  evidence_id?: string
}

export function Review({
  job,
  request,
  save,
  busy,
}: {
  job: { id: number; analysis: Assessment; revision: string; status: string }
  request: RequestFn
  save: (v: unknown) => Promise<void>
  busy: boolean
}) {
  const [facts, setFacts] = useState<{ id: string; text: string }[]>()
  async function proofs() {
    if (facts) return
    try {
      const { profile } = await request('/profile/view', 'POST')
      const groups: ProofGroup[] = [...profile.experiences, ...profile.projects]
      const publicGroups = groups.filter((g) => !g.confidential)
      setFacts(publicGroups.flatMap((g) => g.bullets).filter((b) => b.verified))
    } catch {
      fail(true)
    }
  }
  const [log, show] = useState<Log[]>()
  const [error, fail] = useState(false)
  const [feedback, setFeedback] = useState<ReviewFeedback>()
  async function submit(index: number, values: Record<string, unknown>) {
    setFeedback(undefined)
    try {
      await save(values)
    } catch (err) {
      setFeedback({
        index,
        message: errorMessage(err),
        pending: err instanceof ApiError && err.code === 'semantic_mismatch' ? values : undefined,
      })
    }
  }
  const choices = (job.analysis.requirements || [])
    .map((r, index) => ({ ...r, index }))
    .filter((r) => r.quote_verified && ['mandatory', 'contract'].includes(r.kind))
  if (!choices.length) return null
  return (
    <details
      className="local-review"
      onToggle={(e) => {
        if (e.currentTarget.open) proofs()
      }}
    >
      <summary>Revisión manual e historial</summary>
      {job.status === 'scored' && !job.analysis.needs_reevaluation && (
        <>
          <p>
            Confirma condiciones personales sin incluir datos privados. Para una competencia técnica indica un
            logro verificado; para formación o trayectoria puedes dejarlo sin vincular si consta en el perfil.
            La revisión no cambia la afinidad inicial ni la elegibilidad geográfica.
          </p>
          {choices.map((r) => (
            <details key={r.index}>
              <summary>
                {r.name} · {labels[r.status]}
              </summary>
              <blockquote>{r.quote}</blockquote>
              <form
                onChange={() => setFeedback(undefined)}
                onSubmit={(e) => {
                  e.preventDefault()
                  const values = Object.fromEntries(new FormData(e.currentTarget))
                  void submit(r.index, {
                    ...values,
                    force_override: false,
                    revision: job.revision,
                    index: r.index,
                  })
                }}
              >
                <label>
                  Decisión
                  <select required name="decision" defaultValue="" disabled={busy}>
                    <option value="" disabled>
                      Selecciona una opción
                    </option>
                    <option value="met">Confirmo que cumplo</option>
                    <option value="missing">No cumplo</option>
                    <option value="unknown">Pendiente de confirmar</option>
                  </select>
                </label>
                {r.kind === 'mandatory' && (
                  <label>
                    Logro verificado para confirmar
                    <select name="evidence_id" defaultValue="" disabled={busy}>
                      <option value="">Sin vincular</option>
                      {facts?.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.id} · {b.text}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <label>
                  Motivo local
                  <input name="reason" maxLength={500} required autoComplete="off" disabled={busy} />
                </label>
                <button className="primary" disabled={busy}>
                  Registrar revisión
                </button>
              </form>
              {feedback?.index === r.index && (
                <>
                  <p role="alert">{feedback.message}</p>
                  {feedback.pending && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault()
                        const input = e.currentTarget.elements.namedItem('override_reason')
                        if (!(input instanceof HTMLInputElement)) return
                        const reason = input.value.trim()
                        if (!reason) {
                          input.setCustomValidity('Escribe un motivo para confirmar el override.')
                          input.reportValidity()
                          return
                        }
                        void submit(r.index, {
                          ...feedback.pending,
                          force_override: true,
                          override_reason: reason,
                        })
                      }}
                    >
                      <label>
                        Motivo del override (obligatorio)
                        <input
                          name="override_reason"
                          maxLength={500}
                          required
                          autoComplete="off"
                          onInput={(e) => e.currentTarget.setCustomValidity('')}
                        />
                      </label>
                      <button className="primary" disabled={busy}>
                        Confirmar pese a discrepancia semántica
                      </button>
                      <button type="button" disabled={busy} onClick={() => setFeedback(undefined)}>
                        Cancelar override
                      </button>
                    </form>
                  )}
                </>
              )}
            </details>
          ))}
        </>
      )}
      <button
        onClick={async () => {
          try {
            show(await request('/jobs/' + job.id + '/review'))
            fail(false)
          } catch {
            fail(true)
          }
        }}
      >
        Consultar historial local
      </button>
      {error && <p role="alert">No se pudo leer el historial.</p>}
      {log?.length === 0 && <p>Sin decisiones manuales.</p>}
      {log?.map((e, i) => (
        <article key={i}>
          <b>{e.name}</b> · {labels[e.previous_status]} → {labels[e.decision]}
          <p>
            {new Date(e.reviewed_at).toLocaleString('es-MX')} · {e.reason} {e.evidence_id}
          </p>
        </article>
      ))}
    </details>
  )
}

type Copy = {
  title: string
  company: string
  submitted_at: string
  algorithm: string
  description: string
  match_score: number | null
  remote_eligible: string | null
  analysis: Assessment
  pdf_sha256?: string
  drafts: { question: string; draft: string }[]
  bullet_ids: string[]
  ats: string
}
export function Original({ id, request }: { id: number; request: RequestFn }) {
  const [data, set] = useState<Copy>()
  const [error, fail] = useState(false)
  const path = '/applications/' + id + '/snapshot'
  return (
    <details
      className="local-review"
      onToggle={async (e) => {
        if (e.currentTarget.open && !data)
          try {
            set(await request(path))
            fail(false)
          } catch {
            fail(true)
          }
      }}
    >
      <summary>Ver copia de la postulación</summary>
      {error ? (
        <p role="alert">No se pudo obtener la copia.</p>
      ) : !data ? (
        <p>Cargando…</p>
      ) : (
        <>
          <strong>
            {data.company} · {data.title}
          </strong>
          <p>
            {new Date(data.submitted_at).toLocaleString('es-MX')} · {data.ats} · Afinidad{' '}
            {data.match_score ?? '—'} · Algoritmo {data.algorithm}
          </p>
          <p>
            Elegibilidad ·{' '}
            {(
              {
                confirmed: 'Confirmada',
                likely: 'Probable',
                incompatible: 'Incompatible',
                uncertain: 'Incierta',
              } as Record<string, string>
            )[data.remote_eligible || ''] || 'Sin evaluar'}
          </p>
          <details>
            <summary>Anuncio original</summary>
            <p className="whitespace-pre-wrap">{data.description.replace(/<[^>]+>/g, ' ')}</p>
          </details>
          {data.analysis.requirements?.map((r, i) => (
            <p key={i}>
              {r.name} · {labels[r.status]}
            </p>
          ))}
          {!!data.bullet_ids.length && <p>Logros seleccionados · {data.bullet_ids.join(', ')}</p>}
          {data.pdf_sha256 ? (
            <a href={(process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000') + path + '/pdf'}>
              Descargar PDF archivado · {data.pdf_sha256.slice(0, 12)}
            </a>
          ) : (
            <p>Sin PDF archivado.</p>
          )}
          {data.drafts.map((d, i) => (
            <details key={i}>
              <summary>Borrador · {d.question}</summary>
              <p>{d.draft}</p>
            </details>
          ))}
          <small>
            Esta copia conserva lo generado localmente. No verifica lo enviado en el portal externo.
          </small>
        </>
      )}
    </details>
  )
}

export function Privacy({ request }: { request: RequestFn }) {
  const [fields, set] = useState<Record<string, string[]>>()
  const [error, fail] = useState(false)
  return (
    <details
      className="privacy-info"
      onToggle={async (e) => {
        if (e.currentTarget.open && !fields)
          try {
            set(await request('/privacy'))
            fail(false)
          } catch {
            fail(true)
          }
      }}
    >
      <summary>Datos que recibe el modelo</summary>
      {error && <p role="alert">No se pudo consultar la política local.</p>}
      {Object.entries(fields || {}).map(([k, v]) => (
        <p key={k}>
          <b>
            {
              (
                { Score: 'Evaluación', Plan: 'CV y borradores', Mappings: 'Prellenado' } as Record<
                  string,
                  string
                >
              )[k]
            }
          </b>{' '}
          · {v.join(' · ')}
        </p>
      ))}
      <p>
        Las respuestas guardadas, notas y motivos de revisión se quedan fuera de las solicitudes al modelo.
        Revisa el texto libre de tus logros antes de sincronizar.
      </p>
    </details>
  )
}
