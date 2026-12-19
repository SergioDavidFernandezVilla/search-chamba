import { useState } from 'react'
import { Download, Printer } from 'lucide-react'
import { summarize, type Application } from './metrics'

type Props = { apps?: Application[]; ready: number; review: number; due: number; recent: number; now: Date }
export default function Overview({ apps, ready, review, due, recent, now }: Props) {
  const [days, set] = useState(30)
  const from = new Date(now)
  from.setDate(from.getDate() - days)
  const stats = summarize(
    (apps || []).filter((a) => {
      const date = new Date(a.submitted_at)
      return date <= now && (!days || date > from)
    }),
  )
  const period = days ? 'Últimos ' + days + ' días' : 'Todo el historial'
  const date = now.toLocaleDateString('es-MX')
  const metrics: [string, number][] = [
    ['Envíos', stats.total],
    ['Respuestas', stats.replies],
    ['Entrevistas', stats.interviews],
    ['Ofertas', stats.offers],
    ['Contrataciones', stats.hires],
  ]
  const queue: [string, number][] = [
    ['Recientes · 24 h', recent],
    ['Listas para aplicar', ready],
    ['Por verificar', review],
    ['Seguimientos de hoy y vencidos', due],
  ]
  function download() {
    const lines = [
      ['Fecha', 'Periodo', 'Indicador', 'Cantidad'],
      ...metrics.map((r) => [date, period, ...r]),
      ...queue.map((r) => [date, 'Agenda actual', ...r]),
    ]
    const url = URL.createObjectURL(
      new Blob(['\ufeff' + lines.map((row) => row.join(',')).join('\r\n')], {
        type: 'text/csv;charset=utf-8',
      }),
    )
    const a = document.createElement('a')
    a.href = url
    a.download = 'chamba-reporte-' + now.toISOString().slice(0, 10) + '.csv'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <section className="overview">
      <div className="report-head">
        <h2>Balance de búsqueda</h2>
        <select aria-label="Periodo del balance" value={days} onChange={(e) => set(Number(e.target.value))}>
          {[30, 90, 180, 0].map((n) => (
            <option key={n} value={n}>
              {n ? 'Últimos ' + n + ' días' : 'Todo el historial'}
            </option>
          ))}
        </select>
        <button disabled={!apps} onClick={download}>
          <Download />
          Exportar CSV
        </button>
        <button disabled={!apps} onClick={() => window.print()}>
          <Printer />
          Imprimir / PDF
        </button>
      </div>
      <p className="print-title">
        Search Chamba · {date} · {period}
      </p>
      {apps ? (
        <>
          <div className="report-metrics">
            {metrics.map(([name, n], i) => (
              <div key={name}>
                <span>{name}</span>
                <strong>{n}</strong>
                {i > 0 && <small>{stats.rate(n)}</small>}
                <div>
                  <i style={{ width: (stats.total ? (100 * n) / stats.total : 0) + '%' }} />
                </div>
              </div>
            ))}
          </div>
          <p>
            Resultados registrados para los envíos del periodo. Una candidatura puede contar en varias etapas.
          </p>
          <div className="report-queue">
            {queue.map(([label, n]) => (
              <span key={label}>
                <b>{n}</b> {label}
              </span>
            ))}
          </div>
        </>
      ) : (
        <p>Sin datos de seguimiento disponibles.</p>
      )}
    </section>
  )
}
