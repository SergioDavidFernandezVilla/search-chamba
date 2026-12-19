import type { ReactNode } from 'react'
import { Bookmark, ChevronDown, Inbox, Info, Search } from 'lucide-react'
import { QueueRows, atsOptions } from './QueueRows'
import { decisions } from './Requirements'
import type { Job } from './jobTypes'
import type { Queue } from './workspace'
import { bands, geo, states, type QueueFilters } from './workspaceLabels'

function Select({
  label,
  value,
  change,
  items,
}: {
  label: string
  value: string
  change: (value: string) => void
  items: Record<string, string>
}) {
  return (
    <label className="select">
      <select aria-label={label} value={value} onChange={(e) => change(e.target.value)}>
        {Object.entries(items).map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
      <ChevronDown size={15} />
    </label>
  )
}

type Props = {
  favorites: boolean
  mobile: boolean
  filters: QueueFilters
  activeStatus: string
  autoStatus: string
  result: Queue | undefined
  rows: Job[]
  selectedId: number | undefined
  onFilterChange: (patch: Partial<QueueFilters>) => void
  onReset: () => void
  onReload: () => void
  onMove: (page: number) => void
  onChoose: (id: number | undefined) => void
  onExpand: (expanded: boolean) => void
  onOpenDiscards: () => void
  children: ReactNode
}

export function QueueView({
  favorites,
  mobile,
  filters,
  activeStatus,
  autoStatus,
  result,
  rows,
  selectedId,
  onFilterChange,
  onReset,
  onReload,
  onMove,
  onChoose,
  onExpand,
  onOpenDiscards,
  children,
}: Props) {
  return (
    <div className={mobile ? 'expanded' : ''}>
      <div className="overview">
        <div className="flex items-center gap-3 mb-5">
          <h1>{favorites ? 'Favoritos' : 'Cola de vacantes'}</h1>
          <span className="total">{result?.total ?? 0}</span>
          {favorites ? (
            <button className="audit-open" onClick={onReload}>
              Actualizar
            </button>
          ) : (
            <button className="audit-open" onClick={onOpenDiscards}>
              Auditar descartes
            </button>
          )}
        </div>
        <div className="filters">
          <label className="search">
            <Search />
            <input
              aria-label="Buscar vacantes"
              placeholder="Buscar puesto o empresa"
              value={filters.query}
              onChange={(e) => onFilterChange({ query: e.target.value })}
            />
          </label>
          <Select
            label="Estado"
            value={activeStatus}
            change={(status) => onFilterChange({ status })}
            items={states}
          />
          <Select
            label="ATS"
            value={filters.ats}
            change={(ats) => onFilterChange({ ats })}
            items={{ '': 'Todos los ATS', ...atsOptions }}
          />
          <Select
            label="Elegibilidad remota"
            value={filters.region}
            change={(region) => onFilterChange({ region })}
            items={{ '': 'Elegibilidad remota', ...geo }}
          />
          <Select
            label="Banda"
            value={filters.tier}
            change={(tier) =>
              onFilterChange(tier === 'review_manual' ? { tier, status: 'scored', min: '' } : { tier })
            }
            items={{ '': 'Todas las bandas', ...bands }}
          />
          <Select
            label="Decisión"
            value={filters.decision}
            change={(decision) => onFilterChange(decision ? { decision, status: 'all' } : { decision })}
            items={{ '': 'Toda decisión', ...decisions }}
          />
          <label className="scoreInput">
            Puntaje mín.
            <input
              aria-label="Puntaje mínimo"
              type="number"
              min="0"
              max="100"
              placeholder="0"
              value={filters.min}
              onChange={(e) => onFilterChange({ min: e.target.value })}
            />
          </label>
        </div>
        {result && filters.status === 'auto' && autoStatus !== 'ready_for_review' && (
          <div className="notice">
            <Info />
            No hay vacantes listas para revisar. Mostrando{' '}
            {autoStatus === 'scored' ? 'las evaluadas' : 'las nuevas'}.
          </div>
        )}
      </div>
      {result && result.total > result.size && (
        <div className="flex items-center justify-center gap-4 my-3">
          <button
            disabled={result.page === 1}
            onClick={() => {
              onChoose(undefined)
              onMove(result.page - 1)
            }}
          >
            Anterior
          </button>
          <span aria-live="polite">
            Página {result.page} de {Math.ceil(result.total / result.size)}
          </span>
          <button
            disabled={result.page * result.size >= result.total}
            onClick={() => {
              onChoose(undefined)
              onMove(result.page + 1)
            }}
          >
            Siguiente
          </button>
        </div>
      )}
      {!result ? (
        <section className="empty">Cargando vacantes…</section>
      ) : !selectedId ? (
        <section className="empty">
          {favorites ? <Bookmark size={32} /> : <Inbox size={32} />}
          <h3>{favorites ? 'No hay favoritos en esta vista' : 'No hay coincidencias'}</h3>
          {favorites && <p>Revisa los filtros o guarda una vacante desde su detalle, ChatGPT o Gemini.</p>}
          <button onClick={onReset}>Ver todas las vacantes</button>
        </section>
      ) : (
        <div className="workspace">
          <QueueRows rows={rows} id={selectedId} choose={onChoose} expand={onExpand} geo={geo} />
          {children}
        </div>
      )}
    </div>
  )
}
