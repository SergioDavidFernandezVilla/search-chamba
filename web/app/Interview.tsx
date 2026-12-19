import { Pitch } from './Positioning'
import { useState } from 'react'
import { prepare, type Context } from './preparation'
import type { Application } from './metrics'

type Props = { a: Application; request: (url: string) => Promise<Context> }
const star = [
  'Situación · ¿Qué ocurría?',
  'Tarea · ¿Qué debías lograr?',
  'Acción · ¿Qué hiciste tú?',
  'Resultado · ¿Cómo lo comprobaste?',
]

export default function Interview({ a, request }: Props) {
  const [visible, toggle] = useState(false)
  const [ctx, load] = useState<Context>()
  const [error, fail] = useState(false)
  async function show() {
    toggle(!visible)
    if (visible || ctx) return
    fail(false)
    try {
      load(await request('/applications/' + a.id + '/interview'))
    } catch {
      fail(true)
    }
  }
  return (
    <div className="interview">
      <button className="practice-toggle" aria-expanded={visible} onClick={show}>
        {visible ? 'Ocultar práctica' : 'Preparar entrevista'}
      </button>
      {visible &&
        (ctx ? (
          <Practice a={a} ctx={ctx} />
        ) : error ? (
          <p role="alert">No se pudo preparar la sesión. Cierra y vuelve a abrir la práctica.</p>
        ) : (
          <p>Preparando preguntas…</p>
        ))}
    </div>
  )
}

function Practice({ a, ctx }: { a: Application; ctx: Context }) {
  const { questions, topics, ask } = prepare(a, ctx)
  const [en, english] = useState(false)
  const [index, choose] = useState(0)
  const [guide, reveal] = useState(false)
  const [drafts, write] = useState<Record<string, string>>({})
  const [ratings, rate] = useState<Record<string, string>>({})
  const q = questions[index]
  const fields =
    q.section === 'Conductual'
      ? star
      : [q.section === 'Ejercicio' ? 'Solución y casos de prueba' : 'Tu respuesta']
  const done = questions.filter((item) => ratings[item.id] === 'Lista').length
  const review = questions.filter((item) => ratings[item.id] === 'Repasar')
  const go = (i: number) => {
    choose(i)
    reveal(false)
  }
  function mark(value: string) {
    rate((prev) => ({ ...prev, [q.id]: value }))
    const next = questions.findIndex((item, i) => i !== index && !ratings[item.id])
    if (next >= 0) go(next)
  }
  return (
    <div className="practice">
      <p>
        Práctica local. Las respuestas y autoevaluaciones se borran al ocultar la práctica, cambiar de
        candidatura o guardar una actualización.
      </p>
      <details>
        <summary>Repaso del puesto y requisitos</summary>
        <p>{ctx.excerpt || 'No hay una descripción disponible.'}</p>
        {!topics.length && (
          <p>Sin matriz de requisitos. Las preguntas usan el puesto y la especialidad disponible.</p>
        )}
        {topics.map((r, i) => (
          <article key={i}>
            <strong>{r.name}</strong> · {r.kind === 'mandatory' ? 'Obligatorio' : 'Complementario'}
            {r.quote && <blockquote>{r.quote}</blockquote>}
            <small>
              {r.ids.length
                ? 'Logros en el CV generado · ' + r.ids.join(', ')
                : 'Sin referencia en el CV. Prepara una explicación honesta de tus límites.'}
            </small>
          </article>
        ))}
      </details>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>
          {done} de {questions.length} listas · {review.length} por repasar
        </strong>
        <button aria-pressed={en} onClick={() => english(!en)}>
          {en ? 'Preguntas en español' : 'Preguntas en inglés'}
        </button>
      </div>
      <progress value={done} max={questions.length} aria-label="Preguntas dominadas" />
      <select aria-label="Pregunta de práctica" value={index} onChange={(e) => go(Number(e.target.value))}>
        {questions.map((item, i) => (
          <option key={item.id} value={i}>
            {i + 1}. {item.section}
            {item.ref ? ' · ' + item.ref.name : ''}
            {ratings[item.id] ? ' · ' + ratings[item.id] : ''}
          </option>
        ))}
      </select>
      <h3 lang={en ? 'en' : 'es'}>{en ? q.en : q.es}</h3>
      {q.id === 'intro' && a.positioning && (
        <details>
          <summary>Practicar mi presentación</summary>
          <Pitch position={a.positioning} />
          <p>{a.positioning.question}</p>
        </details>
      )}
      {q.ref && (
        <p>
          {q.ref.name} ·{' '}
          {q.ref.ids.length
            ? 'Usa un ejemplo real de los logros ' + q.ref.ids.join(', ')
            : 'Si no tienes experiencia directa, explica cómo lo abordarías sin afirmar que ya lo hiciste.'}
        </p>
      )}
      {q.section === 'Conductual' && <strong>Método STAR</strong>}
      {fields.map((label, i) => {
        const key = q.id + '-' + i
        return (
          <label key={key}>
            {label}
            <textarea
              autoComplete="off"
              maxLength={6000}
              spellCheck={false}
              value={drafts[key] || ''}
              onChange={(e) => write({ ...drafts, [key]: e.target.value })}
            />
          </label>
        )
      })}
      <button aria-expanded={guide} onClick={() => reveal(!guide)}>
        {guide ? 'Ocultar guía' : 'Comparar con la guía'}
      </button>
      {guide && (
        <div className="practice-guide">
          <p>{q.guide}</p>
          <p>
            Autoevaluación · ¿Respondiste la pregunta con un ejemplo o una prueba concreta? ¿Puedes defender
            cada afirmación?
          </p>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => mark('Repasar')}>Necesito repasar</button>
            <button className="primary" onClick={() => mark('Lista')}>
              La tengo lista
            </button>
          </div>
        </div>
      )}
      <div className="flex justify-between">
        <button disabled={!index} onClick={() => go(index - 1)}>
          Anterior
        </button>
        <button disabled={index === questions.length - 1} onClick={() => go(index + 1)}>
          Siguiente
        </button>
      </div>
      {!!review.length && (
        <button onClick={() => go(questions.indexOf(review[0]))}>Volver al primer tema por repasar</button>
      )}
      <details>
        <summary>Preguntas para el entrevistador</summary>
        <ul>
          {ask.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </details>
    </div>
  )
}
