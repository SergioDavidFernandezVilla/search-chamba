import {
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
export function Navigation({ screen, navigate }: { screen: string; navigate: (key: string) => void }) {
  return (
    <nav>
      {destinations.map(([key, name, Icon]) => (
        <button key={key} aria-current={screen === key ? 'page' : undefined} onClick={() => navigate(key)}>
          <Icon />
          {name}
        </button>
      ))}
    </nav>
  )
}
