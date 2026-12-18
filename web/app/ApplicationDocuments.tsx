import { Download } from 'lucide-react'
import { api, request, downloadPDF } from './api'
import { CVReport } from './CVReport'
import { CVVersions } from './CVVersions'
import { TailoredCV } from './TailoredCV'
import { FormAnswers } from './FormAnswers'
import type { Detail } from './jobTypes'
import type { Dispatch, SetStateAction } from 'react'

export function ApplicationDocuments({
  d,
  occupied,
  display,
  action,
}: {
  d: Detail
  occupied: boolean
  display: Dispatch<SetStateAction<Detail | undefined>>
  action: (run: () => Promise<void>) => void
}) {
  const id = d.id
  return (
    <>
      <TailoredCV key={'draft' + id} job={d} onPromoted={(updated) => display(updated)} />
      <CVVersions key={d.id} id={d.id} />
      {d.pdf && <h2>CV de la postulación</h2>}
      {d.analysis.cv_report ? (
        <CVReport report={d.analysis.cv_report} />
      ) : (
        d.pdf && <p>CV anterior sin informe de validación.</p>
      )}
      {d.pdf ? (
        <>
          <a
            href={api + '/jobs/' + id + '/pdf'}
            download
            onClick={(e) => {
              e.preventDefault()
              action(async () => {
                await downloadPDF('/jobs/' + id + '/pdf', 'CV-' + id + '.pdf')
              })
            }}
          >
            <Download />
            Descargar CV
          </a>
          <iframe title="CV adaptado" src={api + '/jobs/' + id + '/pdf'} />
          <FormAnswers
            key={d.id}
            id={d.id}
            revision={d.answers_revision}
            answers={d.answers}
            disabled={occupied}
            editable={d.status === 'ready_for_review' && !['closed', 'expired'].includes(d.availability)}
            request={request}
            saved={(data) => display((old) => (old?.id === d.id ? { ...old, ...data } : old))}
          />
        </>
      ) : null}
    </>
  )
}
