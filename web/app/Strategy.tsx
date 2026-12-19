import type { Strategy } from './agenda'

export function StrategyReport({ value: s, base }: { value?: Strategy; base?: number | null }) {
  if (!s) return null
  if (!s.parts || s.score == null) return <p className="flags">{s.reason}</p>
  const rows: [string, number, number][] = [
    ['Requisitos con evidencia', s.parts.requirements, 45],
    ['Nivel y responsabilidades', s.parts.scope, 20],
    ['Logros en el CV', s.parts.cv, 20],
    ['Proyectos vinculados', s.parts.projects, 15],
  ]
  return (
    <section className="strategy">
      <div className="flex flex-wrap justify-between gap-2">
        <strong>Competitividad {s.score}/100</strong>
        <strong>Prioridad estratégica {s.priority}/100</strong>
      </div>
      <p>{s.action}</p>
      <details>
        <summary>Cómo se calculó la prioridad</summary>
        {rows.map(([label, points, max]) => (
          <div className="strategyPart" key={label}>
            <span>{label}</span>
            <progress aria-label={label} value={points} max={max} />
            <small>
              {points}/{max}
            </small>
          </div>
        ))}
        <p>
          Prioridad base {base} × 60 % + competitividad {s.score} × 40 %. Tras redondear, canal +{s.access} y
          ubicación {s.location}. El ajuste histórico opcional se muestra en Hoy.
        </p>
        <small>
          Los requisitos obligatorios pesan 3, los preferidos 2 y los que puedes aprender 1. Solo cuentan
          proyectos seleccionados que comparten logros del CV con un requisito cubierto. Una referencia
          confirmada suma 5, el contacto entrante o por reclutador suma 2 y la ubicación probable resta 3.
        </small>
        <p>
          Estimación de la evidencia disponible. Se desconoce el nivel de otros candidatos y la probabilidad
          de contratación.
        </p>
      </details>
    </section>
  )
}
