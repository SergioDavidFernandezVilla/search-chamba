import { useState } from 'react'

type Prompt = { question: string; language: string; max_length?: number | null; word_limit?: number | null }
type Checks = { errors: string[]; warnings: string[]; measurements: number }
export type Saved = Partial<Prompt> & {
  question: string
  draft: string
  evidence_ids?: string[]
  reviewed?: boolean
}
const empty: Prompt = { question: '', language: 'en' }

export function FormAnswers({
  id,
  revision,
  answers,
  editable,
  request,
  saved,
  disabled,
}: {
  id: number
  revision: string
  answers: Saved[]
  editable: boolean
  disabled: boolean
  request: (path: string, method?: string, data?: unknown) => Promise<any>
  saved: (data: { answers: Saved[]; answers_revision: string }) => void
}) {
  const [list, setList] = useState<Prompt[]>(),
    [prompt, setPrompt] = useState(empty)
  const [draft, edit] = useState(''),
    [proof, setProof] = useState<string[]>([])
  const [checks, review] = useState<Checks>()
  const [history, setHistory] = useState<{ id: number; saved_at: string; answer: Saved }[]>()
  const [busy, wait] = useState(false),
    [message, notify] = useState('')
  const path = '/jobs/' + id
  const words = draft.trim() ? draft.trim().split(/\s+/).length : 0
  const over = !!(
    (prompt.max_length && draft.length > prompt.max_length) ||
    (prompt.word_limit && words > prompt.word_limit)
  )
  function select(p: Prompt, answer?: Saved) {
    setPrompt(p)
    edit(answer?.draft || '')
    setProof(answer?.evidence_ids || [])
    notify('')
    review(undefined)
  }
  async function run(task: () => Promise<void>) {
    wait(true)
    notify('')
    try {
      await task()
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Inténtalo de nuevo.')
    } finally {
      wait(false)
    }
  }
  return (
    <section className="formAnswers">
      <h3>Respuestas del formulario</h3>
      <button
        disabled={busy}
        onClick={() =>
          history
            ? setHistory(undefined)
            : run(async () => setHistory(await request(path + '/answer-history')))
        }
      >
        {history ? 'Ocultar versiones anteriores' : 'Ver respuestas anteriores'}
      </button>
      {history?.length === 0 && <p>No hay versiones anteriores.</p>}
      {history?.map(({ id, saved_at, answer: a }) => (
        <article key={id}>
          <strong>{a.question}</strong>
          <p>{a.draft}</p>
          <small>Archivada el {saved_at} UTC · Revisa la evidencia con el CV actual.</small>
          <button
            disabled={busy}
            onClick={() =>
              run(async () => {
                await navigator.clipboard.writeText(a.draft)
                notify('Respuesta copiada')
              })
            }
          >
            Copiar
          </button>
          {editable && (
            <button
              disabled={busy || disabled}
              onClick={() => {
                if (!draft || window.confirm('¿Reemplazar el borrador sin guardar?')) {
                  select(
                    {
                      question: a.question,
                      language: a.language || 'en',
                      max_length: a.max_length,
                      word_limit: a.word_limit,
                    },
                    a,
                  )
                  setHistory(undefined)
                }
              }}
            >
              Recuperar como borrador
            </button>
          )}
        </article>
      ))}
      {answers.map((a) => (
        <article key={a.question}>
          <strong>{a.question}</strong>
          <p>{a.draft}</p>
          <small>
            {a.reviewed ? 'Revisada' : 'Borrador anterior'} · {a.evidence_ids?.join(', ')}
          </small>
          <div className="flex gap-2">
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await navigator.clipboard.writeText(a.draft)
                  notify('Respuesta copiada')
                })
              }
            >
              Copiar
            </button>
            {editable && a.reviewed && (
              <button
                disabled={busy}
                onClick={() =>
                  select(
                    {
                      question: a.question,
                      language: a.language || 'en',
                      max_length: a.max_length,
                      word_limit: a.word_limit,
                    },
                    a,
                  )
                }
              >
                Editar
              </button>
            )}
          </div>
        </article>
      ))}
      {editable && (
        <fieldset disabled={disabled || busy}>
          <p>
            Consulta el portal o pega solo una pregunta profesional. Omite datos personales, legales y
            salariales.
          </p>
          <button onClick={() => run(async () => setList(await request(path + '/questions', 'POST')))}>
            Consultar formulario público
          </button>
          {list?.length === 0 && <p>Sin preguntas detectadas. Puedes pegar una abajo.</p>}
          {list?.map((p) => (
            <button className="text-left" key={p.question} onClick={() => select(p)}>
              {p.question}
            </button>
          ))}
          <label>
            Pregunta exacta
            <textarea
              maxLength={700}
              value={prompt.question}
              onChange={(e) => select({ ...prompt, question: e.target.value })}
            />
          </label>
          <div className="flex gap-3 flex-wrap">
            <label>
              Idioma
              <select
                value={prompt.language}
                onChange={(e) => select({ ...prompt, language: e.target.value })}
              >
                <option value="en">Inglés</option>
                <option value="es">Español</option>
              </select>
            </label>
            {(['max_length', 'word_limit'] as const).map((k) => (
              <label key={k}>
                {k === 'max_length' ? 'Máx. caracteres' : 'Máx. palabras'}
                <input
                  type="number"
                  min={1}
                  max={99999}
                  placeholder="Sin límite"
                  value={prompt[k] ?? ''}
                  onChange={(e) => setPrompt({ ...prompt, [k]: Number(e.target.value) || null })}
                />
              </label>
            ))}
          </div>
          <small>
            Al generar, el modelo recibe esta pregunta, idioma, límites, empresa, puesto, descripción,
            restricciones y logros verificados del CV. No se envía la candidatura.
          </small>
          <button
            disabled={!prompt.question.trim()}
            onClick={() =>
              run(async () => {
                const a = await request(path + '/draft', 'POST', { ...prompt, revision })
                select({ ...prompt, max_length: a.max_length, word_limit: a.word_limit }, a)
                review(a.checks)
              })
            }
          >
            Generar borrador con IA
          </button>
          {!!proof.length && (
            <>
              <label>
                Revisa los hechos y el tono
                <textarea
                  rows={7}
                  value={draft}
                  onChange={(e) => {
                    edit(e.target.value)
                    review(undefined)
                  }}
                />
              </label>
              <small className={over ? 'flags' : ''}>
                {draft.length} caracteres · {words} palabras · Evidencia del CV · {proof.join(', ')}
                {over ? ' · Acorta la respuesta' : ''}
              </small>
              <button
                disabled={!draft.trim()}
                onClick={() =>
                  run(async () => {
                    review(
                      await request(path + '/check-answer', 'POST', {
                        ...prompt,
                        revision,
                        draft,
                        evidence_ids: proof,
                      }),
                    )
                  })
                }
              >
                Contrastar con evidencia local
              </button>
              {checks && (
                <div aria-live="polite">
                  <strong>
                    {checks.errors.length ? 'Corrige antes de guardar' : 'Sin contradicciones detectadas'} ·{' '}
                    {checks.measurements} cifras
                  </strong>
                  {checks.errors.map((e) => (
                    <p className="flags" key={e}>
                      {e}
                    </p>
                  ))}
                  {checks.warnings.map((w) => (
                    <p key={w}>Revisa · {w}</p>
                  ))}
                  <small>
                    Comprobación por reglas. Verifica también los matices y el alcance de tu contribución.
                  </small>
                </div>
              )}
              <button
                className="primary"
                disabled={over || !draft.trim() || !!checks?.errors.length}
                onClick={() =>
                  run(async () => {
                    if (!checks) {
                      const current = await request(path + '/check-answer', 'POST', {
                        ...prompt,
                        revision,
                        draft,
                        evidence_ids: proof,
                      })
                      review(current)
                      if (current.errors.length || current.warnings.length) return
                    }
                    saved(
                      await request(path + '/answers', 'PUT', {
                        ...prompt,
                        revision,
                        draft,
                        evidence_ids: proof,
                      }),
                    )
                    select(empty)
                    notify('Respuesta revisada y guardada localmente')
                  })
                }
              >
                {checks?.warnings.length
                  ? 'Confirmar avisos y guardar'
                  : answers.some((a) => a.question === prompt.question.trim())
                    ? 'Reemplazar respuesta revisada'
                    : 'Guardar como revisada'}
              </button>
            </>
          )}
        </fieldset>
      )}
      <p role="status">{busy ? 'Procesando…' : message}</p>
    </section>
  )
}
