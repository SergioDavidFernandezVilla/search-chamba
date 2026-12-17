type Posting = { id: number; title: string; location: string | null; ats: string }
type Source = {
  ats: string
  total: number
  scored: number
  remote: number
  submitted: number
  mature: number
  interviews: number
  offers: number
  rate: number | null
  cost: number | null
  calls: number
}
export type Report = {
  sources: Source[]
  minimum: number
  duplicates: {
    total: number
    pairs: { company: string; similarity: number; left: Posting; right: Posting }[]
  }
  reference: null | {
    n: number
    threshold: number
    fp: number
    fn: number
    precision: number | null
    recall: number | null
    top: number | null
  }
}
const pct = (value: number | null) => (value == null ? '—' : (value * 100).toFixed(1) + ' %')
export function Insights({ report, openJob }: { report: Report; openJob: (id: number) => void }) {
  const { reference: r, duplicates: d } = report
  return (
    <>
      {r && (
        <section>
          <h3>Referencia automática histórica</h3>
          <p>
            {r.n} casos con etiquetas de asistente · Umbral {r.threshold} · {r.fp} falsos positivos · {r.fn}{' '}
            falsos negativos
          </p>
          <p>
            Precisión {pct(r.precision)} · Sensibilidad {pct(r.recall)} · Precisión en los primeros diez{' '}
            {pct(r.top)}
          </p>
          <small>Estas referencias no cuentan como revisiones humanas ni modifican el ranking.</small>
        </section>
      )}
      <section>
        <h3>Resultados por fuente</h3>
        <p>
          Vacantes sin duplicados confirmados. La columna remota incluye ubicaciones confirmadas o probables.
          La tasa de entrevista requiere {report.minimum} envíos con al menos 14 días de seguimiento.
        </p>
        <div style={{ overflowX: 'auto' }}>
          <table>
            <thead>
              <tr>
                {[
                  'Portal',
                  'Vacantes',
                  'Evaluadas',
                  'Remotas',
                  'Enviadas',
                  'Maduras',
                  'Entrevistas',
                  'Ofertas',
                  'Tasa',
                  'IA (USD)',
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {report.sources.map((s) => (
                <tr key={s.ats}>
                  <th scope="row">{s.ats}</th>
                  {[
                    s.total,
                    s.scored,
                    s.remote,
                    s.submitted,
                    s.mature,
                    s.interviews,
                    s.offers,
                    pct(s.rate),
                    s.cost == null ? '—' : s.cost.toFixed(4),
                  ].map((value, i) => (
                    <td key={i}>{value}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <small>
          Coste de llamadas registradas de producción y mantenimiento. El guion indica datos insuficientes.
        </small>
      </section>
      <section>
        <h3>Posibles duplicados · {d.total}</h3>
        <p>
          Primeros {d.pairs.length} pares por similitud. Compara las ubicaciones y los requisitos antes de
          decidir. Ambas vacantes siguen disponibles.
        </p>
        {d.pairs.map((pair) => (
          <details key={pair.left.id + '-' + pair.right.id}>
            <summary>
              {pair.company} · {pair.left.title} · {pct(pair.similarity)}
            </summary>
            {[pair.left, pair.right].map((j) => (
              <button key={j.id} onClick={() => openJob(j.id)}>
                #{j.id} · {j.ats} · {j.title} · {j.location || 'Sin ubicación'}
              </button>
            ))}
          </details>
        ))}
      </section>
    </>
  )
}
