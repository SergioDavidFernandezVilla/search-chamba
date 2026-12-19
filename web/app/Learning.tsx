import { rate, type Report, type Dimension } from './outcomes'

const labels: Record<string, string> = {
  ai_systems: 'Sistemas de IA',
  graphics_gpu: 'Gráficos y GPU',
  backend_fullstack: 'Backend y full-stack',
  unknown: 'Sin clasificar',
}
export const dimensions = { track: 'Especialidad', ats: 'Portal', band: 'Afinidad' }
const name = (key: string) => labels[key] || key
type Props = {
  report?: Report
  error: boolean
  days: number
  dimension: Dimension
  enabled: boolean
  period: (n: number) => void
  select: (d: Dimension) => void
  enable: (v: boolean) => void
  retry: () => void
}

export default function Learning({
  report: r,
  error,
  days,
  dimension,
  enabled,
  period,
  select,
  enable,
  retry,
}: Props) {
  const groups = r?.groups[dimension] || []
  const best = groups.filter((g) => (g.delta ?? 0) > 0).sort((a, b) => b.delta! - a.delta!)[0]
  const hasSignal = groups.some((g) => g.delta)
  const s = r?.overall
  return (
    <details className="learning">
      <summary>
        Aprendizaje por resultados{' '}
        {s && (
          <small>
            · {s.total} envíos analizados · {s.interviews} con entrevista · {s.offers} con oferta
          </small>
        )}
        {enabled && hasSignal && <b>Orden personalizado · {dimensions[dimension]}</b>}
      </summary>
      <div className="learn-filters">
        <select
          aria-label="Periodo de aprendizaje"
          value={days}
          onChange={(e) => period(Number(e.target.value))}
        >
          {[90, 180, 365, 0].map((n) => (
            <option key={n} value={n}>
              {n ? 'Últimos ' + n + ' días' : 'Todo el historial'}
            </option>
          ))}
        </select>
        <select
          aria-label="Comparar resultados por"
          value={dimension}
          onChange={(e) => select(e.target.value as Dimension)}
        >
          {Object.entries(dimensions).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <label>
          <input
            type="checkbox"
            disabled={!hasSignal && !enabled}
            checked={enabled}
            onChange={(e) => enable(e.target.checked)}
          />{' '}
          Ajustar el orden de Aplicar hoy
        </label>
      </div>
      {error ? (
        <div role="alert">
          No se pudieron consultar los resultados. Se conserva la prioridad original.
          <button onClick={retry}>Reintentar</button>
        </div>
      ) : !r || !s ? (
        <p>Calculando resultados…</p>
      ) : (
        <>
          <p>
            {r.recent} envíos en espera de cumplir {r.maturity} días · {r.withdrawn} retiros sin entrevista ni
            oferta excluidos
          </p>
          {!s.total ? (
            <p>
              Registra tus avances en Seguimiento. Las candidaturas aparecerán aquí al cumplir el plazo,
              incluso si recibes una respuesta antes.
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table>
                  <thead>
                    <tr>
                      <th>{dimensions[dimension]}</th>
                      <th>Envíos</th>
                      <th>Respuestas</th>
                      <th>Entrevistas</th>
                      <th>Ofertas</th>
                      <th>Entrevistas con oferta</th>
                      <th>Ajuste</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...groups, { ...s, key: 'Total', delta: null }].map((g) => (
                      <tr key={g.key}>
                        <th>{name(g.key)}</th>
                        <td>{g.total}</td>
                        {[g.responses, g.interviews, g.offers].map((n, i) => (
                          <td key={i}>
                            {n} · {rate(n, g.total)}
                          </td>
                        ))}
                        <td>
                          {g.both}/{g.interviews} · {rate(g.both, g.interviews)}
                        </td>
                        <td>{g.delta == null ? '—' : (g.delta > 0 ? '+' : '') + g.delta}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {best && (
                <p>
                  <strong>{name(best.key)}</strong> obtuvo {best.interviews} entrevistas y {best.offers}{' '}
                  ofertas en {best.total} envíos. Prueba priorizar vacantes similares y revisa cómo cambia la
                  conversión.
                </p>
              )}
              {!hasSignal && (
                <p>
                  Sin ajuste por ahora. Se necesitan {r.minimum} envíos en el grupo y otros {r.minimum} en el
                  resto clasificado, al menos {r.positives} candidaturas con entrevista u oferta entre ambos y
                  una diferencia suficiente.
                </p>
              )}
              {s.total >= r.minimum && s.interviews === 0 && s.offers === 0 && (
                <p>
                  Revisa las evidencias de tus CV y compara los requisitos obligatorios en Brechas antes de
                  aumentar el volumen de envíos.
                </p>
              )}
              {s.interviews >= 5 && !s.both && (
                <p>
                  Revisa las etapas alcanzadas en Seguimiento y practica los temas de las entrevistas que aún
                  no han derivado en oferta.
                </p>
              )}
            </>
          )}
          <details>
            <summary>Cómo se interpreta el ajuste</summary>
            <p>
              Cada envío cuenta una vez por hito. Una contratación implica oferta. Las respuestas incluyen
              rechazos. La última tasa indica cuántas candidaturas con entrevista también registraron oferta.
            </p>
            <p>
              Se compara cada grupo con el resto clasificado de la misma dimensión. Una entrevista vale 1
              punto y una oferta 2 en total. La diferencia de promedios se reduce para muestras pequeñas. El
              ajuste máximo es ±5 y solo reordena Aplicar hoy. Es una señal histórica, no una probabilidad ni
              una relación causal.
            </p>
            <p>
              En {r.legacy} envíos anteriores se usa la clasificación disponible actualmente. Los envíos
              nuevos conservan la clasificación del momento de postulación.
            </p>
          </details>
        </>
      )}
    </details>
  )
}
