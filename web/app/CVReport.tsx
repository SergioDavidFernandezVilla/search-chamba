import { Pitch, type Position } from './Positioning'
export type Report = {
  claims?: { errors: string[]; warnings: string[]; measurements: number }
  narrative?: {
    scores: Record<string, number | null>
    total: number | null
    changes: Record<string, string[]>
    suggestions: string[]
  }
  positioning?: Position
  errors: string[]
  warnings?: string[]
  words?: number
  achievements?: number
  skills?: number
  sha256?: string
  removed?: string[]
  covered?: number
  matrix?: { name: string; critical: boolean; ids: string[] }[]
}

export function CVReport({ report }: { report: Report }) {
  const failed = !!report.errors.length
  const n = report.narrative
  const criteria: Record<string, string> = {
    relevance: 'Afinidad /25',
    impact: 'Impacto /25',
    clarity: 'Responsabilidad /15',
    depth: 'Método técnico /15',
    wording: 'Redacción en inglés /10',
    readability: 'Lectura /10',
  }
  return (
    <div className="cv-report">
      <h3 className={failed ? 'flags' : 'yes'}>
        {failed ? 'CV pendiente de corrección' : 'PDF validado · 1 página'}
      </h3>
      {failed ? (
        <>
          <ul>
            {report.errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
          <p>Revisa los datos de origen y solicita una reevaluación desde Análisis.</p>
        </>
      ) : (
        <>
          <p>
            {report.words} palabras · {report.achievements} logros · {report.skills} habilidades
          </p>
          <small>
            Versión {report.sha256?.slice(0, 12)} · Texto, orden, correo y enlaces visibles comprobados
            localmente
          </small>
        </>
      )}
      {!failed && report.positioning && <Pitch position={report.positioning} />}
      {report.claims && (
        <details open={!!report.claims.warnings.length}>
          <summary>Coherencia de las presentaciones · {report.claims.measurements} cifras analizadas</summary>
          {report.claims.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
          <small>
            Comprobación local contra los logros de respaldo. Las cifras repetidas en otro idioma se revisan
            por separado.
          </small>
        </details>
      )}
      {n && (
        <details>
          <summary>
            Calidad narrativa · {n.total === null ? 'Sin requisitos evaluables' : n.total + '/100'}
          </summary>
          <small>
            Estimación por cobertura, verbos, señales de resultado, método y longitud. Revisa cada sugerencia
            antes de cambiar tu perfil.
          </small>
          {Object.entries(n.scores).map(([k, v]) => (
            <p key={k}>
              {criteria[k]} · {v ?? 'Sin datos'}
            </p>
          ))}
          {Object.entries(n.changes).map(([id, edits]) => (
            <p key={id}>
              Ajustado · {id} · {edits.join(', ')}
            </p>
          ))}
          <ul>
            {n.suggestions.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </details>
      )}
      {!!report.matrix?.length && (
        <details open={failed}>
          <summary>
            Evidencia en el PDF · {report.covered} de {report.matrix.length} requisitos
          </summary>
          {report.matrix.map((r, i) => (
            <div key={i}>
              <span>
                {r.name}
                {r.critical ? ' · obligatorio' : ''}
              </span>
              <small>{r.ids.join(', ') || 'Sin logro asociado'}</small>
            </div>
          ))}
        </details>
      )}
      {!!report.removed?.length && <p>Logros retirados por espacio · {report.removed.join(', ')}</p>}
      {!!report.warnings?.length && (
        <>
          <h3>Sugerencias de redacción</h3>
          <ul>
            {report.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
