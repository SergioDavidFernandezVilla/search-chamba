import { X } from 'lucide-react'
import { AiSummary } from './AiSummary'
import { request } from './api'
import { RunHistory, type Activity } from './workspace'

type Props = {
  activity: Activity
  occupied: boolean
  close: () => void
  tell: (message: string) => void
  action: (fn: () => Promise<void>) => Promise<void>
  update: (activity: Activity) => void
}

export function ActivityPanel({ activity, occupied, close, tell, action, update }: Props) {
  return (
    <section className="log">
      <button className="icon float-right" aria-label="Cerrar registro" onClick={close}>
        <X />
      </button>
      <h3 aria-live="polite">{activity.running ? 'Sincronizando vacantes' : 'Registro de actividad'}</h3>
      <p>Sincronizar solo busca y filtra. Pide a Codex o Gemini que evalúe las pendientes con chamba_eval.</p>
      <button
        disabled={occupied}
        onClick={() => {
          const limit = window.prompt(
            'DeepSeek puede generar cargos al evaluar vacantes nuevas y preparar CV. ¿Cuántas vacantes quieres procesar en este ciclo? (1 a 50)',
            '1',
          )
          if (limit === null) return
          if (!/^([1-9]|[1-4][0-9]|50)$/.test(limit)) {
            tell('Elige un número entero entre 1 y 50.')
            return
          }
          action(async () => update(await request('/sync?limit=' + limit, 'POST')))
        }}
      >
        Sincronizar con DeepSeek
      </button>
      <div>
        {activity.logs.length
          ? [...activity.logs].reverse().map((line, index) => <p key={index}>{line}</p>)
          : 'Sin actividad en esta sesión.'}
      </div>
      <AiSummary active={!!(activity.running || activity.browser)} />
      <RunHistory active={!!(activity.running || activity.browser)} />
    </section>
  )
}
