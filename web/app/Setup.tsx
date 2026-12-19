import { useEffect, useState } from 'react'
import { request } from './api'

type Values = Record<string, boolean | number | null>
type Data = {
  values: Values
  revision: string
  pending: boolean
  profile: boolean
  boards: number
  configured: boolean
  gmail: boolean
  calendar: boolean
}
const pricing = [
  ['llm_input_usd_per_million', 'Entrada por millón'],
  ['llm_output_usd_per_million', 'Salida por millón'],
  ['llm_cached_usd_per_million', 'Entrada en caché por millón'],
  ['llm_max_input_tokens', 'Máximo de tokens de entrada'],
  ['llm_max_tokens', 'Máximo de tokens de salida'],
  ['llm_daily_usd', 'Límite diario'],
  ['llm_monthly_usd', 'Límite mensual'],
]
const sections = ['Perfil y fuentes', 'Criterios de búsqueda', 'Automatización']
const fields: [string, string, number][] = [
  ['visible_score', 'Mostrar desde', 100],
  ['review_score', 'Revisar desde', 100],
  ['priority_score', 'Priorizar desde', 100],
  ['min_match_score', 'Preparar CV desde', 100],
  ['automation_search_hours', 'Búsqueda cada (horas)', 168],
  ['automation_gmail_minutes', 'Gmail cada (minutos)', 1440],
  ['automation_calendar_minutes', 'Calendar cada (minutos)', 1440],
  ['automation_daily_hour', 'Hora local del resumen', 23],
]
export default function Setup({ go }: { go: (name: string) => void }) {
  const [data, set] = useState<Data>(),
    [step, next] = useState(0),
    [error, fail] = useState(''),
    [saved, done] = useState(false),
    [busy, lock] = useState(false)
  useEffect(() => {
    request('/preferences')
      .then(set)
      .catch((e) => fail(e.message))
  }, [])
  function update(key: string, value: number | boolean | null) {
    done(false)
    if (data) set({ ...data, values: { ...data.values, [key]: value } })
  }
  async function save() {
    if (!data) return
    lock(true)
    fail('')
    try {
      set(await request('/preferences?revision=' + data.revision, 'PUT', data.values))
      done(true)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      lock(false)
    }
  }
  return (
    <section className="setup">
      <h1>{data?.configured ? 'Configuración' : 'Configura tu búsqueda'}</h1>
      {error && <p role="alert">{error}</p>}
      {data && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (step === 2) save()
            else next(step + 1)
          }}
        >
          <div className="steps">
            {sections.map((s, i) => (
              <button
                key={s}
                type="button"
                aria-current={i === step ? 'step' : undefined}
                onClick={() => next(i)}
              >
                {i + 1}. {s}
              </button>
            ))}
          </div>
          {step === 0 && (
            <>
              <h2>Perfil y empresas</h2>
              <button type="button" onClick={() => go('profile')}>
                Editar perfil profesional
              </button>
              <p>
                {data.profile
                  ? 'Perfil válido. Comprueba que tus logros estén actualizados.'
                  : 'Revisa config/master_profile.yaml con ayuda de la plantilla de ejemplo.'}
              </p>
              <p>{data.boards} fuentes activas. Revisa las empresas antes de sincronizar.</p>
              <button type="button" onClick={() => go('companies')}>
                Administrar empresas
              </button>
              <h2>Integraciones opcionales</h2>
              <button type="button" onClick={() => go('github')}>
                Inventario de GitHub
              </button>
              <p>
                Gmail · {data.gmail ? 'Archivos detectados' : 'Sin configurar'} · Calendar ·{' '}
                {data.calendar ? 'Archivos detectados' : 'Sin configurar'}
              </p>
              <p>
                Para autorizar desde la terminal usa <code>python -m backend.gmail</code> o añade{' '}
                <code>--calendar</code> para Calendar. La presencia de archivos no verifica la conexión.
              </p>
            </>
          )}
          {step === 1 && (
            <p>
              Escala de 0 a 100. La ubicación y los requisitos obligatorios siguen aplicándose. Los cambios
              afectan también a la preparación de CV.
            </p>
          )}
          {step === 2 && (
            <>
              {['automation_enabled', 'automation_backup'].map((k, i) => (
                <label key={k}>
                  <input
                    type="checkbox"
                    checked={!!data.values[k]}
                    onChange={(e) => update(k, e.target.checked)}
                  />
                  {i ? ' Respaldos diarios' : ' Activar programador local'}
                </label>
              ))}
              <p>
                La API debe permanecer abierta. Un intervalo de cero desactiva esa tarea. El resumen y el
                respaldo usan una hora de 0 a 23.
              </p>
            </>
          )}
          <div className="setup-fields">
            {fields.map(([key, label, max], i) => (
              <label hidden={step !== (i < 4 ? 1 : 2)} key={key}>
                {label}
                <input
                  type="number"
                  min={0}
                  max={max}
                  required
                  value={Number.isNaN(data.values[key]) ? '' : Number(data.values[key])}
                  onChange={(e) => update(key, e.target.valueAsNumber)}
                />
              </label>
            ))}
          </div>
          {step === 2 && (
            <>
              <h2>IA · Tarifas y presupuestos en USD</h2>
              <p>
                Los límites usan UTC. Cero bloquea llamadas y vacío deja el periodo sin límite. Configura
                tarifas positivas de entrada y salida y un máximo de tokens para activar reservas. Los
                importes son estimados.
              </p>
              <div className="setup-fields">
                {pricing.map(([key, title]) => (
                  <label key={key}>
                    {title}
                    <input
                      type="number"
                      required={key === 'llm_max_tokens'}
                      min={key.startsWith('llm_max_') ? 1 : 0}
                      step={key.startsWith('llm_max_') ? 1 : 'any'}
                      value={data.values[key] == null ? '' : Number(data.values[key])}
                      onChange={(e) => update(key, e.target.value === '' ? null : e.target.valueAsNumber)}
                    />
                  </label>
                ))}
              </div>
            </>
          )}
          <p>
            Al guardar, estos valores locales sustituyen los de .env para esta base al reiniciar la API. Las
            claves permanecen fuera del formulario.
          </p>
          {(saved || data.pending) && (
            <strong role="status">
              {saved ? 'Preferencias guardadas. ' : ''}
              {data.pending ? 'Reinicia la API para aplicar los cambios.' : ''}
            </strong>
          )}
          <footer>
            {step > 0 && (
              <button type="button" onClick={() => next(step - 1)}>
                Volver
              </button>
            )}
            <button className="primary" disabled={busy}>
              {step === 2 ? 'Guardar preferencias' : 'Continuar'}
            </button>
            <button type="button" onClick={() => go('today')}>
              Ir a Hoy
            </button>
          </footer>
        </form>
      )}
    </section>
  )
}
