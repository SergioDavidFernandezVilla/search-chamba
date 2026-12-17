import { Plus } from 'lucide-react'
import { boards, Brand, atsOptions } from './QueueRows'
import { request } from './api'
import type { Board } from './jobTypes'

export function Companies({
  companies,
  setCompanies,
  busy,
  action,
  tell,
}: {
  companies: Board[]
  setCompanies: (boards: Board[]) => void
  busy: boolean
  action: (run: () => Promise<void>) => void
  tell: (text: string) => void
}) {
  return (
    <>
      <h1>Empresas</h1>
      <p>
        {companies.filter((b) => b.active).length} portales activos de {companies.length}
      </p>
      <form
        className="flex gap-3 flex-wrap my-6"
        onSubmit={(e) => {
          e.preventDefault()
          const f = e.currentTarget
          const data = Object.fromEntries(new FormData(f))
          action(async () => {
            setCompanies(await request('/companies', 'PUT', { ...data, active: true }))
            f.reset()
            tell('Portal guardado')
          })
        }}
      >
        <input name="name" aria-label="Empresa" placeholder="Empresa" required />
        <select aria-label="Plataforma" name="ats">
          {boards.map((b) => (
            <option key={b}>{b}</option>
          ))}
        </select>
        <input
          required
          name="board_token"
          aria-label="Identificador del portal"
          placeholder="Identificador del portal"
          pattern="[a-zA-Z0-9_\-]+"
        />
        <button className="primary" disabled={busy}>
          <Plus />
          Agregar
        </button>
      </form>
      <section>
        {companies.map((b) => (
          <div key={b.ats + b.board_token} className="company">
            <Brand name={b.name} />
            <strong>{b.name}</strong>
            <span>
              {atsOptions[b.ats]} · {b.board_token}
            </span>
            <button
              role="switch"
              aria-label={b.name}
              aria-checked={b.active}
              disabled={busy}
              onClick={() =>
                action(async () =>
                  setCompanies(await request('/companies', 'PUT', { ...b, active: !b.active })),
                )
              }
            >
              {b.active ? 'Activa' : 'Inactiva'}
              <i />
            </button>
          </div>
        ))}
      </section>
    </>
  )
}
