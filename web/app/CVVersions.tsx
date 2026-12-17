import { useState } from 'react'
import { request, errorMessage, downloadPDF } from './api'

type Version = { id: number; created_at: string; track: string | null; pdf_sha256: string }
export function CVVersions({ id }: { id: number }) {
  const [versions, setVersions] = useState<Version[]>()
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  async function show() {
    if (versions) {
      setVersions(undefined)
      return
    }
    wait(true)
    fail('')
    try {
      setVersions(await request<Version[]>('/jobs/' + id + '/versions'))
    } catch (e) {
      fail(errorMessage(e))
    } finally {
      wait(false)
    }
  }
  return (
    <section>
      <button disabled={busy} onClick={show}>
        {versions ? 'Ocultar versiones del CV' : 'Consultar versiones del CV'}
      </button>
      {error && <p role="alert">{error}</p>}
      {versions?.length === 0 && <p>Las versiones se guardan al generar un nuevo CV.</p>}
      {versions?.map((v) => (
        <p key={v.id}>
          <button
            onClick={() => {
              fail('')
              downloadPDF(
                '/jobs/' + id + '/versions/' + v.id + '/pdf',
                'CV-' + id + '-v' + v.id + '.pdf',
              ).catch((e) => fail(errorMessage(e)))
            }}
          >
            Descargar CV #{v.id}
          </button>{' '}
          · {v.created_at} UTC · {v.track} · {v.pdf_sha256.slice(0, 8)}
        </p>
      ))}
    </section>
  )
}
