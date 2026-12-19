import { useEffect, useState } from 'react'

type Result = {
  revision: string
  errors: string[]
  warnings: string[]
  detected: number
  matched: number
  reviewed: number
  achievements: number
  projects?: string[]
}

export function FinalReview({
  id,
  request,
  disabled,
  canOpen,
  launch,
  edit,
}: {
  id: number
  request: (path: string, method: string) => Promise<Result>
  disabled: boolean
  canOpen: boolean
  launch: (revision: string) => void
  edit: (tab: string) => void
}) {
  const [result, setResult] = useState<Result>(),
    [error, fail] = useState('')
  const [attempt, retry] = useState(0),
    [approved, approve] = useState(false)
  useEffect(() => {
    let valid = true
    approve(false)
    setResult(undefined)
    fail('')
    request('/jobs/' + id + '/final-review', 'POST')
      .then((r) => {
        if (valid) setResult(r)
      })
      .catch((e) => {
        if (valid) fail(e.message || 'No se pudo completar la revisión.')
      })
    return () => {
      valid = false
    }
  }, [id, attempt, request])
  return (
    <section className="finalReview">
      <h3>Revisión final</h3>
      <p>
        Se compara el PDF con el análisis de la vacante, los logros verificados y las respuestas guardadas.
        Los cambios sin guardar quedan fuera.
      </p>
      {error ? (
        <p role="alert">{error}</p>
      ) : !result ? (
        <p role="status">Comprobando la candidatura…</p>
      ) : (
        <>
          <h3 className={result.errors.length ? 'flags' : 'yes'}>
            {result.errors.length ? 'Corrige antes de prellenar' : 'Sin bloqueos automáticos'}
          </h3>
          <p>
            {result.achievements} logros · {result.reviewed} respuestas revisadas · {result.matched} de{' '}
            {result.detected} preguntas detectadas con respuesta
          </p>
          {!!result.projects?.length && (
            <p>Proyectos para compartir manualmente · {result.projects.join(' · ')}</p>
          )}
          {!!result.errors.length && (
            <ul>
              {result.errors.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          )}
          {!!result.warnings.length && (
            <>
              <h3>Confirma manualmente</h3>
              <ul>
                {result.warnings.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </>
          )}
          <div className="flex flex-wrap gap-2">
            <button onClick={() => edit('Análisis')}>Ver requisitos</button>
            <button onClick={() => edit('Proyectos')}>Proyectos</button>
            <button onClick={() => edit('CV y respuestas')}>Revisar CV y respuestas</button>
          </div>
          {!result.errors.length && (
            <>
              <p>
                Verifica el nombre de la empresa, el puesto, las cifras y el idioma. Compara el formulario
                completo antes de enviar, incluidos los campos personales y legales. La revisión local puede
                pasar por alto contradicciones.
              </p>
              {canOpen ? (
                <>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={approved} onChange={(e) => approve(e.target.checked)} />
                    Revisé esta versión del CV, las respuestas y los avisos.
                  </label>
                  <button
                    className="primary"
                    disabled={!approved || disabled}
                    onClick={() => {
                      approve(false)
                      launch(result.revision)
                    }}
                  >
                    Abrir prellenado sin enviar
                  </button>
                </>
              ) : (
                <p>
                  El prellenado no está disponible. Revisa la vigencia y completa el formulario en el portal.
                </p>
              )}
            </>
          )}
        </>
      )}
      <button disabled={disabled || (!result && !error)} onClick={() => retry((v) => v + 1)}>
        Repetir revisión
      </button>
    </section>
  )
}
