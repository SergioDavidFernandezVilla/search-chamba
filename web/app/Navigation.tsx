import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ChevronDown,
  Activity,
  TrendingUp,
  ChartNoAxesColumn,
  Users,
  CalendarDays,
  Inbox,
  Bookmark,
  Building2,
  History,
} from 'lucide-react'
const destinations = [
  ['today', 'Hoy', CalendarDays],
  ['jobs', 'Vacantes', Inbox],
  ['favorites', 'Favoritos', Bookmark],
  ['tracking', 'Seguimiento', History],
  ['network', 'Red', Users],
  ['skills', 'Brechas', ChartNoAxesColumn],
  ['market', 'Mercado', TrendingUp],
  ['companies', 'Empresas', Building2],
  ['diagnostics', 'Diagnóstico', Activity],
  ['calibration', 'Calibración', ChartNoAxesColumn],
] as const
export function Navigation({
  screen,
  navigate,
  children,
}: {
  screen: string
  navigate: (key: string) => void
  children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const container = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!open) return
    function outside(event: PointerEvent) {
      if (!container.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  const links = (start: number, end: number) =>
    destinations.slice(start, end).map(([key, name, Icon]) => (
      <button key={key} aria-current={screen === key ? 'page' : undefined} onClick={() => navigate(key)}>
        <Icon />
        {name}
      </button>
    ))
  return (
    <nav className="main-nav" aria-label="Principal">
      {links(0, 4)}
      <div
        ref={container}
        className="more-nav"
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setOpen(false)
            trigger.current?.focus()
          }
        }}
      >
        <button
          ref={trigger}
          aria-expanded={open}
          aria-controls="more-links"
          className={destinations.slice(0, 4).some(([key]) => key === screen) ? '' : 'secondary-active'}
          onClick={() => setOpen(!open)}
        >
          Más <ChevronDown />
        </button>
        <div
          id="more-links"
          hidden={!open}
          onClick={(e) => {
            if ((e.target as Element).closest('button')) {
              setOpen(false)
              trigger.current?.focus()
            }
          }}
        >
          <div>{links(4, 8)}</div>
          <div>
            {links(8, 10)}
            {children}
          </div>
        </div>
      </div>
    </nav>
  )
}
