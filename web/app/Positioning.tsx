import { useState } from 'react'

export type Position = {
  track: string
  headline: string
  summary: string
  pitch_en: string
  pitch_es: string
  proof: Record<string, string>
  question: string
  story?: {
    version: number
    mode: string
    lead: string | null
    requirements: string[]
    signals: string[]
    topic: string | null
  }
}
const modes: Record<string, string> = {
  auto: 'Automático',
  impact: 'Impacto',
  technical: 'Profundidad técnica',
}
const explanations: Record<string, string> = {
  auto: 'Equilibra la acción, el método y el resultado.',
  impact: 'Da preferencia a logros que muestran qué cambió y en qué medida.',
  technical: 'Destaca cómo se implementó la solución y qué herramientas se usaron.',
}
const direction: Record<string, string> = {
  ai_systems: 'Evaluación de modelos, recuperación de información, inferencia y costo por solicitud.',
  backend_fullstack: 'Diseño de APIs, consistencia de datos, rendimiento y experiencia de usuario.',
  graphics_gpu: 'Renderizado, shaders, memoria de GPU y tiempo por cuadro.',
}

export function Pitch({ position: p }: { position: Position }) {
  const [english, select] = useState(true)
  const [message, tell] = useState('')
  const text = english ? p.pitch_en : p.pitch_es
  return (
    <div className="pitch">
      <strong lang="en">{p.headline}</strong>
      <p lang={english ? 'en' : 'es'}>{text}</p>
      <div className="flex flex-wrap gap-2">
        <button
          onClick={() => {
            select(!english)
            tell('')
          }}
        >
          {english ? 'Versión en español' : 'English version'}
        </button>
        <button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(text)
              tell('Presentación copiada.')
            } catch {
              tell('Selecciona el texto para copiarlo.')
            }
          }}
        >
          Copiar presentación
        </button>
      </div>
      {message && <small role="status">{message}</small>}
      <small>
        {Object.keys(p.proof).length
          ? 'Logros de respaldo · ' +
            Object.entries(p.proof)
              .map(([skill, id]) => skill + ' (' + id + ')')
              .join(' · ')
          : 'Solo se indica el objetivo profesional. No se identificaron tecnologías con respaldo suficiente.'}
      </small>
      {p.story && (
        <details>
          <summary>Narrativa · {modes[p.story.mode]}</summary>
          {p.story.lead ? (
            <>
              <p>
                Logro principal · {p.story.lead}
                {p.story.topic ? ' · ' + p.story.topic : ''}
              </p>
              <p>{p.story.signals.join(' · ')}</p>
              <small>
                {p.story.requirements.length
                  ? 'Requisitos vinculados · ' + p.story.requirements.join(' · ')
                  : 'Elegido por especialidad, sin requisito vinculado.'}
              </small>
            </>
          ) : (
            <p>
              Para mostrar una contribución concreta, vincula una herramienta de tus habilidades a una acción
              verificada.
            </p>
          )}
        </details>
      )}
    </div>
  )
}

type Props = {
  track: string
  suggested?: string
  position?: Position
  tracks: Record<string, string>
  editable: boolean
  busy: boolean
  ready: boolean
  mode?: string
  save: (track: string, mode: string) => void
}
export function Positioning({
  track,
  suggested,
  position,
  tracks,
  editable,
  busy,
  ready,
  mode = 'auto',
  save,
}: Props) {
  const [choice, set] = useState(track)
  const [style, selectMode] = useState(mode)
  const changed = choice !== track || style !== mode
  return (
    <div className="positioning">
      <h3>Enfoque de la candidatura</h3>
      {editable ? (
        <select
          aria-label="Especialidad de la candidatura"
          value={choice}
          onChange={(e) => set(e.target.value)}
        >
          {Object.entries(tracks).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
      ) : (
        <strong>{tracks[track]}</strong>
      )}
      <p>{direction[choice]}</p>
      <small>Sugerencia inicial · {tracks[suggested || track]}</small>
      {editable && (
        <>
          <label className="block mt-3">
            Narrativa del CV
            <select value={style} onChange={(e) => selectMode(e.target.value)}>
              {Object.entries(modes).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <p>{explanations[style]} Los requisitos obligatorios mantienen la prioridad.</p>
        </>
      )}
      {!changed && position && <Pitch position={position} />}
      {editable && (changed || (ready && !position?.story)) && (
        <>
          <p>
            El próximo ciclo preparará el CV si la vacante sigue siendo apta. Se mantienen la afinidad y los
            requisitos.
          </p>
          <button
            disabled={busy}
            className="primary"
            onClick={() => {
              if (
                !ready ||
                window.confirm(
                  'Se retirará el CV y se archivarán las respuestas revisadas. Cuando se regenere el CV podrás recuperarlas y validar su evidencia. ¿Continuar?',
                )
              )
                save(choice, style)
            }}
          >
            {choice !== track
              ? 'Aplicar especialidad'
              : changed
                ? 'Aplicar narrativa'
                : 'Actualizar CV con este enfoque'}
          </button>
        </>
      )}
    </div>
  )
}
