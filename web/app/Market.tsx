import { useEffect, useState } from 'react'
import { ArrowRight, RefreshCw } from 'lucide-react'
import { request } from './api'

type Trend = { name: string; count: number; previous: number; share: number | null; delta: number | null }
type Pay = {
  prior_n: number
  prior_mid: number | null
  delta_pct: number | null
  currency: string
  n: number
  low: number
  high: number
  mid: number
  examples: { id: number; title: string; company: string; low: number; high: number }[]
}
type Month = {
  month: string
  total: number
  recent: number
  reply: number
  interview: number
  offer: number
  hired: number
}
type Skill = {
  name: string
  count: number
  examples: { id: number; title: string; company: string; score: number; verified: boolean }[]
}
type Report = {
  total: number
  previous: number
  eligible: number
  as_of: string
  start: string
  earlier: string
  oldest: string | null
  limited: boolean
  fallback: number
  roles: Trend[]
  technologies: Trend[]
  salaries: Pay[]
  profile: boolean
  recommendations: Skill[]
  outcomes: Month[]
}
const num = (n: number) => n.toLocaleString('es-MX', { maximumFractionDigits: 0 })
const pct = (n: number, d: number) => (d ? ((100 * n) / d).toFixed(1) + ' %' : '—')
const signed = (v: number | null) => (v == null ? '—' : (v > 0 ? '+' : '') + v.toFixed(1))
const date = (s: string) =>
  new Date(s + 'T00:00:00Z').toLocaleDateString('es-MX', { timeZone: 'UTC', day: 'numeric', month: 'short' })
function Trends({ items, select }: { items: Trend[]; select?: (name: string) => void }) {
  const [mode, change] = useState('count')
  const [all, toggle] = useState(false)
  const ordered =
    mode === 'count'
      ? items
      : [...items].sort((a, b) => ((b.delta ?? 0) - (a.delta ?? 0)) * (mode === 'up' ? 1 : -1))
  return (
    <section>
      <div className="market-heading">
        <h2>{select ? 'Demanda por especialidad' : 'Tecnologías mencionadas'}</h2>
        {!select && (
          <select aria-label="Ordenar tecnologías" value={mode} onChange={(e) => change(e.target.value)}>
            <option value="count">Más frecuentes</option>
            <option value="up">Mayor aumento</option>
            <option value="down">Mayor descenso</option>
          </select>
        )}
      </div>
      <p>
        {select
          ? 'Elige una especialidad para filtrar el informe.'
          : 'Cada tecnología se cuenta una vez por vacante.'}
      </p>
      {!items.length ? (
        <p>Sin datos para estos filtros.</p>
      ) : (
        <>
          <div className="trend-line trend-head">
            <span>Nombre</span>
            <span>Actual</span>
            <span>Previo</span>
            <span title="Cambio en puntos porcentuales">Δ pp</span>
          </div>
          {ordered.slice(0, all ? undefined : 8).map((row) => (
            <div key={row.name} className="trend-line">
              <div>
                {select ? (
                  <button onClick={() => select(row.name)}>{row.name}</button>
                ) : (
                  <strong>{row.name}</strong>
                )}
                <div className="trend-track" title={(row.share ?? 0).toFixed(1) + ' %'}>
                  <i style={{ width: (row.share ?? 0) + '%' }} />
                </div>
              </div>
              <span>{num(row.count)}</span>
              <span>{num(row.previous)}</span>
              <span className={(row.delta ?? 0) > 0 ? 'rise' : ''}>{signed(row.delta)}</span>
            </div>
          ))}
          {items.length > 8 && (
            <button className="market-more" onClick={() => toggle(!all)}>
              {all ? 'Mostrar menos' : 'Ver lista completa (' + items.length + ')'}
            </button>
          )}
        </>
      )}
    </section>
  )
}

function Salaries({ rows, total, openJob }: { rows: Pay[]; total: number; openJob: (id: number) => void }) {
  const [monthly, toggle] = useState(false)
  const [rates, setRates] = useState<Record<string, string>>({})
  const count = rows.reduce((n, r) => n + r.n, 0)
  return (
    <section>
      <div className="market-heading">
        <h2>Salarios publicados</h2>
        <select
          aria-label="Periodo salarial"
          value={monthly ? 'month' : 'year'}
          onChange={(e) => toggle(e.target.value === 'month')}
        >
          <option value="year">Anual</option>
          <option value="month">Mensual</option>
        </select>
      </div>
      <p>
        {count} de {total} vacantes con rango comparable. Las cifras son medianas de mínimos, puntos medios y
        máximos.
      </p>
      {rows.length > 0 && (
        <div className="market-scroll">
          <table>
            <thead>
              <tr>
                <th>Moneda</th>
                <th>Vacantes</th>
                <th>Mínimo</th>
                <th>Punto medio</th>
                <th>Máximo</th>
                <th>Mediana previa (n)</th>
                <th>Cambio</th>
                <th>MXN por unidad</th>
                <th>Mediana en MXN</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const factor = monthly ? 12 : 1
                const mx = r.currency === 'MXN'
                const rate = mx ? 1 : Number(rates[r.currency])
                return (
                  <tr key={r.currency}>
                    <th>{r.currency}</th>
                    <td>
                      {r.n}
                      {r.n < 5 ? ' *' : ''}
                    </td>
                    <td>{num(r.low / factor)}</td>
                    <td>
                      <strong>{num(r.mid / factor)}</strong>
                    </td>
                    <td>{num(r.high / factor)}</td>
                    <td>{r.prior_mid == null ? '—' : num(r.prior_mid / factor) + ' (' + r.prior_n + ')'}</td>
                    <td>{r.delta_pct == null ? '—' : signed(r.delta_pct) + ' %'}</td>
                    <td>
                      {mx ? (
                        '1'
                      ) : (
                        <input
                          type="number"
                          min="0"
                          step="any"
                          aria-label={'MXN por ' + r.currency}
                          placeholder="Tasa"
                          value={rates[r.currency] || ''}
                          onChange={(e) => setRates({ ...rates, [r.currency]: e.target.value })}
                        />
                      )}
                    </td>
                    <td>{rate > 0 && Number.isFinite(rate * r.mid) ? num((r.mid * rate) / factor) : '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 0 && (
        <details>
          <summary>Consultar ejemplos por moneda</summary>
          {rows.map((r) =>
            r.examples.map((job) => (
              <button key={job.id} onClick={() => openJob(job.id)}>
                {job.company} · {job.title} · {r.currency} {num(job.low / (monthly ? 12 : 1))} –{' '}
                {num(job.high / (monthly ? 12 : 1))} <ArrowRight />
              </button>
            )),
          )}
        </details>
      )}
      <p>
        El cambio compara puntos medios con el periodo anterior y requiere cinco rangos por periodo y moneda.
        La tasa de cambio es manual. * Menos de cinco anuncios. El rango puede corresponder a una ubicación
        específica.
      </p>
    </section>
  )
}

function Progress({ rows, months, change }: { rows: Month[]; months: number; change: (v: number) => void }) {
  const max = Math.max(1, ...rows.map((r) => r.total))
  return (
    <section>
      <div className="market-heading">
        <h2>Resultados por mes de envío</h2>
        <select
          aria-label="Historial de resultados"
          value={months}
          onChange={(e) => change(Number(e.target.value))}
        >
          {[6, 12, 24, 36].map((v) => (
            <option value={v} key={v}>
              {v} meses
            </option>
          ))}
        </select>
      </div>
      <p>
        Incluye todas tus candidaturas, independientemente de los filtros de mercado. Cada hito cuenta una vez
        por envío.
      </p>
      {!rows.some((r) => r.total) ? (
        <p>Sin envíos en este periodo.</p>
      ) : (
        <>
          <div className="market-chart" aria-hidden="true">
            {rows.map((r) => (
              <div key={r.month} title={r.month + ' · ' + r.total + ' envíos'}>
                <i style={{ height: (100 * r.total) / max + '%' }} />
                <b style={{ height: (100 * r.interview) / max + '%' }} />
              </div>
            ))}
          </div>
          <div className="market-heading">
            <small>{rows[0].month}</small>
            <small>Gris · Envíos / Naranja · Entrevistas</small>
            <small>{rows.at(-1)?.month}</small>
          </div>
          <div className="market-scroll">
            <table>
              <thead>
                <tr>
                  <th>Mes</th>
                  <th>Envíos</th>
                  <th>Respuestas</th>
                  <th>Entrevistas</th>
                  <th>Conversión a entrevista</th>
                  <th>Ofertas</th>
                  <th>Contrataciones</th>
                  <th>Menos de 14 días</th>
                </tr>
              </thead>
              <tbody>
                {[...rows]
                  .reverse()
                  .filter((r) => r.total)
                  .map((r) => (
                    <tr key={r.month}>
                      <th>{r.month}</th>
                      <td>{r.total}</td>
                      <td>{r.reply}</td>
                      <td>{r.interview}</td>
                      <td>{pct(r.interview, r.total)}</td>
                      <td>{r.offer}</td>
                      <td>{r.hired}</td>
                      <td>{r.recent}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <p>Los envíos recientes aún pueden recibir respuesta. La tabla omite meses sin actividad.</p>
        </>
      )}
    </section>
  )
}

export default function Market({ openJob, running }: { openJob: (id: number) => void; running: boolean }) {
  const [days, period] = useState(7),
    [role, choose] = useState(''),
    [mexico, local] = useState(false)
  const [months, setMonths] = useState(12),
    [attempt, retry] = useState(0)
  const [data, set] = useState<Report>(),
    [error, fail] = useState(''),
    [loading, wait] = useState(true)
  useEffect(() => {
    let live = true
    wait(true)
    fail('')
    const params = new URLSearchParams({
      days: String(days),
      role,
      mexico: String(mexico),
      months: String(months),
    })
    request('/market?' + params)
      .then((d) => {
        if (live) set(d)
      })
      .catch(() => {
        if (live) fail('No se pudo calcular el informe. Revisa la API local.')
      })
      .finally(() => {
        if (live) wait(false)
      })
    return () => {
      live = false
    }
  }, [days, mexico, role, months, attempt, running])
  return (
    <div className="market">
      <div className="market-heading">
        <h1>Mercado laboral</h1>
        <button disabled={loading} onClick={() => retry((v) => v + 1)}>
          <RefreshCw />
          Actualizar informe
        </button>
      </div>
      <div className="market-filters">
        <select aria-label="Periodo de mercado" value={days} onChange={(e) => period(Number(e.target.value))}>
          {[7, 14, 30, 90].map((n) => (
            <option key={n} value={n}>
              Últimos {n} días
            </option>
          ))}
        </select>
        <select aria-label="Especialidad de mercado" value={role} onChange={(e) => choose(e.target.value)}>
          <option value="">Todas las especialidades</option>
          {Array.from(new Set([...(data?.roles || []).map((r) => r.name), role]))
            .filter(Boolean)
            .map((name) => (
              <option key={name}>{name}</option>
            ))}
        </select>
        <label>
          <input type="checkbox" checked={mexico} onChange={(e) => local(e.target.checked)} /> Remoto desde
          México · confirmado o probable
        </label>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : loading || !data ? (
        <p role="status">Calculando tendencias locales…</p>
      ) : (
        <>
          <div className="market-stats">
            <div>
              <strong>{num(data.total)}</strong>Vacantes · {date(data.start)} a {date(data.as_of)}
            </div>
            <div>
              <strong>{num(data.previous)}</strong>Periodo anterior · {date(data.earlier)} a{' '}
              {date(data.start)}
            </div>
            <div>
              <strong>{num(data.eligible)}</strong>Remoto desde México
            </div>
          </div>
          {data.limited && (
            <p className="notice">
              Historial parcial. El periodo anterior puede estar incompleto. Evita interpretar el cambio como
              crecimiento.
            </p>
          )}
          <p>
            Los cambios se expresan en puntos porcentuales de participación. Las especialidades se infieren
            del título y se comparan antes del filtro de especialidad.
          </p>
          <div className="market-grid">
            <Trends items={data.technologies} />
            <Trends items={data.roles} select={choose} />
          </div>
          <section>
            <h2>Habilidades para explorar</h2>
            <p>
              Tecnologías sin coincidencia en las habilidades declaradas, ordenadas por vacantes con afinidad
              desde 55 y ubicación compatible o probable para México. Una mención puede ser opcional.
            </p>
            {!data.profile ? (
              <p>Revisa tu perfil para activar las recomendaciones.</p>
            ) : !data.recommendations.length ? (
              <p>Sin recomendaciones para esta selección.</p>
            ) : (
              data.recommendations.map((skill) => (
                <details key={skill.name}>
                  <summary>
                    {skill.name} · {skill.count} {skill.count === 1 ? 'vacante' : 'vacantes'}
                  </summary>
                  {skill.examples.map((j) => (
                    <button key={j.id} onClick={() => openJob(j.id)}>
                      {j.company} · {j.title} · {j.score}/100{!j.verified && ' · Vigencia pendiente'}{' '}
                      <ArrowRight />
                    </button>
                  ))}
                </details>
              ))
            )}
          </section>
          <Salaries rows={data.salaries} total={data.total} openJob={openJob} />
          <Progress rows={data.outcomes} months={months} change={setMonths} />
          <details>
            <summary>Cómo se calcula</summary>
            <p>
              La muestra usa anuncios de tu base local, incluidos descartados y cerrados para medir demanda
              histórica. Las fechas usan UTC. En {data.fallback} anuncios del periodo actual se usó la primera
              detección en lugar de la fecha de publicación. Las tendencias reflejan las fuentes que
              monitoreas.
            </p>
            <p>
              Se anualizan los rangos mensuales multiplicando por 12. Se excluyen importes sin moneda o
              periodo reconocible, pagos por hora y rangos anuales inferiores a 1,000 unidades. Los tipos de
              cambio solo se aplican a la vista actual.
            </p>
          </details>
        </>
      )}
    </div>
  )
}
