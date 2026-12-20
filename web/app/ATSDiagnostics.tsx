import { useState } from 'react'
import { Download } from 'lucide-react'
import { api, request, errorMessage } from './api'

type Reader = {
  fields: number
  percent: number
  missing: string[]
  order: boolean
  encoding: boolean
  ligatures?: boolean
  spacing?: boolean
  structure?: { valid: boolean; issues: string[]; roles: number }
}
type Cohorts = {
  learning?: {
    dimension: string
    label: string
    version: number
    n: number
    comparison_n: number
    delta: number
    signal: string
  }[]
  calibration?: {
    version: number
    band: string
    n: number
    interviews: number
    rejected: number
    rate: number | null
    rejection_rate: number | null
    needed?: number
    difference_pp?: number | null
    comparison_n?: number
    interval: number[] | null
  }[]
  observations?: {
    dimension: string
    label: string
    version: number
    n: number
    interviews: number
    rate: number
    interval: number[]
  }[]
  days: number
  minimum: number
  groups: {
    provider: string
    format: string
    band: string
    track?: string
    version?: number
    observed_percent?: number | null
    n: number
    interviews: number
    rejected: number
    fast_rejected?: number
    response_hours: number | null
    interval: number[] | null
  }[]
}
const names: Record<string, string> = {
  technical: 'Vocabulario técnico',
  semantic: 'Requisitos',
  experience: 'Experiencia',
  people: 'Habilidades interpersonales',
  education: 'Formación',
  bonus: 'Deseables',
  readability: 'Lectura',
  writing: 'Extensión y concisión',
}
export type Diagnosis = {
  version?: number
  quality: number
  fit?: {
    score: number | null
    total: number
    missing: number
    provisional: boolean
    components: Record<string, number | null>
    weights: Record<string, number>
  }
  technical_provisional?: boolean
  weights: Record<string, number>
  effective_weights?: Record<string, number>
  components: Record<string, number | null>
  questions: { requirement: string; prompt: string }[]
  review_needed: boolean
  writing_checks: boolean[]
}
export type Screening = {
  provider: string | null
  required: number | null
  risks: string[]
  flags?: string[]
  required_risks?: string[]
  restrictions: string[]
  hint: string
  geography: string
  checklist?: string[]
}
export type ATSVersion = {
  semantic_version?: string
  diagnosis?: Diagnosis
  screening?: Screening
  version: number
  engine: string
  reviewer?: string
  review?: {
    decision: string
    strengths: string
    gaps: string
    changes: string
    findings?: { quote: string; evidence?: string; disagreement: boolean }[]
  }
  sent_format?: string
}
export type Readers = {
  placement?: { total: number; counts: Record<string, number>; weights: Record<string, number> }
  semantic_review?: { topic: string; question: string; candidates: string[] }[]
  readers?: Record<string, Reader>
  unavailable?: string[]
  document_pass?: boolean
  docx_estimated_pages?: number
  docx_pages?: number | null
  docx_engine?: string
  writing?: { measured: string[]; early_metrics: number; repeated: string[] }
}
export function ATSDiagnostics({ id, report, checks }: { id: number; report: ATSVersion; checks: Readers }) {
  const [history, setHistory] = useState<Cohorts>()
  const [notice, setNotice] = useState('')
  const d = report.diagnosis,
    s = report.screening
  if (!d || !s) return null
  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      setNotice('Solicitud copiada')
    } catch {
      setNotice(text)
    }
  }
  const peer = report.engine === 'codex' ? 'Gemini' : 'Codex'
  return (
    <div className="ats-diagnosis">
      <div className="cv-line">
        <b>
          ATS {report.semantic_version ?? String(d.version ?? 2) + '.0'} ·{' '}
          {(d.version ?? 0) >= 4 ? 'Presentación de la evidencia' : 'Calidad del CV'}
        </b>
        <strong>{d.quality}/100</strong>
      </div>
      <div className="cv-line">
        <span>{s.provider ?? 'ATS final sin confirmar'}</span>
        <a href={api + '/jobs/' + id + '/versions/' + report.version + '/docx'} download>
          <Download size={16} />
          Descargar Word
        </a>
      </div>
      {d.fit && (
        <details open>
          <summary>
            Ajuste a la vacante · {d.fit.score == null ? 'Sin datos' : d.fit.score + '/100'}
            {d.fit.provisional && ' · Provisional'}
          </summary>
          <p>
            {d.fit.missing} de {d.fit.total} requisitos obligatorios sin acreditar en el CV.
          </p>
          <small>
            Índice orientativo independiente de la calidad de redacción. Las dimensiones sin datos se excluyen
            del cálculo.
          </small>
          {Object.entries(d.fit.weights).map(([key, weight]) => (
            <p key={key}>
              {
                (
                  {
                    mandatory: 'Obligatorios',
                    literal: 'Coincidencias literales',
                    concepts: 'Conceptos',
                    experience: 'Experiencia',
                    projects: 'Proyectos',
                    writing: 'Redacción',
                    title: 'Título',
                    preferred: 'Deseables',
                  } as Record<string, string>
                )[key]
              }
              {' · '}
              {d.fit?.components[key]}% · peso {weight}
            </p>
          ))}
        </details>
      )}
      <small>
        Calidad de presentación ·{' '}
        {d.review_needed ? 'Revisa los puntos pendientes' : 'Requisitos obligatorios cubiertos'}
      </small>
      <details>
        <summary>Desglose del índice</summary>
        {!!checks.placement?.total && (
          <>
            <p>
              Términos respaldados por sección · {checks.placement.total} en total. Cada término cuenta una
              vez por sección.
            </p>
            {Object.entries(checks.placement.counts).map(([key, count]) => (
              <p key={key}>
                {
                  (
                    {
                      experience: 'Experiencia',
                      projects: 'Proyectos',
                      summary: 'Resumen',
                      skills: 'Habilidades',
                      headline: 'Título',
                    } as Record<string, string>
                  )[key]
                }{' '}
                · {count} · peso {checks.placement?.weights[key]}%
              </p>
            ))}
          </>
        )}
        {checks.semantic_review?.map((row) => (
          <p key={row.topic}>
            {row.topic} · {row.candidates.length} logros relacionados por verificar. {row.question}
          </p>
        ))}
        {checks.writing && (
          <p>
            {checks.writing.measured.length} logros con métricas · {checks.writing.early_metrics} entre los
            primeros tres.{' '}
            {checks.writing.repeated.length > 0 &&
              'Revisa el inicio repetido de los logros con ' + checks.writing.repeated.join(', ')}{' '}
          </p>
        )}
        {Object.entries(d.effective_weights ?? d.weights).map(([k, w]) => (
          <div key={k} className="cv-line cv-item">
            <span>
              {((d.version ?? 0) >= 4 &&
                (
                  {
                    semantic: 'Evidencia aprovechada',
                    technical: 'Vocabulario respaldado',
                    experience: 'Evidencia en los primeros tres logros',
                    writing: 'Redacción y métricas',
                  } as Record<string, string>
                )[k]) ||
                names[k]}{' '}
              {k === 'technical' && d.technical_provisional ? '(provisional) ' : ''}· peso {w}%
            </span>
            <b>{d.components[k] == null ? 'Sin datos' : d.components[k] + '%'}</b>
          </div>
        ))}
        <small>
          Los pesos sin datos se redistribuyen. El índice mide la presentación del CV. Consulta aparte la
          cobertura de requisitos. Con menos de tres términos respaldados o baja confianza se excluye el
          vocabulario del índice.
        </small>
        {d.writing_checks.map(
          (ok, i) =>
            !ok && (
              <p key={i}>
                {
                  [
                    'Resumen de más de 65 palabras',
                    'Titular de más de 80 caracteres',
                    'Algún logro supera las 45 palabras',
                    'Algún logro tiene menos de 5 palabras',
                    'Precisa tu contribución en los logros',
                    'Hay tres o más logros que empiezan igual',
                    'Considera acortar los logros de más de 35 palabras',
                    'Busca métricas verificables para documentar el alcance',
                  ][i]
                }
              </p>
            ),
        )}
      </details>
      <details>
        <summary>Lectura de PDF y Word</summary>
        {checks.document_pass != null && (
          <p>
            {checks.document_pass
              ? 'Validación documental superada'
              : 'Corrige la extracción antes de guardar'}
          </p>
        )}
        {!!s.checklist?.length && (
          <p>
            Comprueba en el portal ·{' '}
            {s.checklist
              .map(
                (x) =>
                  (
                    ({
                      contact: 'contacto',
                      roles: 'puestos',
                      role: 'cargo',
                      company: 'empresa',
                      dates: 'fechas',
                      attribution: 'asignación de logros',
                      skills: 'habilidades',
                      education: 'educación',
                      projects: 'proyectos',
                    }) as Record<string, string>
                  )[x],
              )
              .join(', ')}
          </p>
        )}
        {Object.entries(checks.readers ?? {}).map(([name, x]) => (
          <div key={name} className="cv-line cv-item">
            <span>
              {name} · {x.fields} bloques
            </span>
            <b>
              {x.percent}% ·{' '}
              {x.order && x.encoding && x.spacing !== false && !x.ligatures
                ? 'Orden correcto'
                : 'Revisar lectura'}
            </b>
            {x.spacing === false && <small>Posibles palabras pegadas o partidas en la extracción.</small>}
            {x.ligatures && <small>Se detectaron ligaduras tipográficas (ﬁ/ﬂ) en el texto crudo.</small>}
            {x.structure && (
              <small>
                {x.structure.valid
                  ? 'Estructura verificada · ' + x.structure.roles + ' puestos'
                  : 'Revisar campos · ' + x.structure.issues.join(', ')}
              </small>
            )}
            {x.missing.length > 0 && <small>Sin localizar: {x.missing.join(', ')}</small>}
          </div>
        ))}
        {!!checks.unavailable?.length && <small>Sin ejecutar · {checks.unavailable.join(', ')}</small>}
        {checks.docx_pages != null && <p>DOCX en LibreOffice · {checks.docx_pages} pág.</p>}
        {checks.docx_engine === 'failed' && <p>Falló la comprobación del DOCX en LibreOffice.</p>}
        {checks.docx_engine === 'unavailable' && <p>LibreOffice no disponible. Paginación sin verificar.</p>}
        {checks.docx_pages == null && !!checks.docx_estimated_pages && checks.docx_estimated_pages > 1 && (
          <small>
            Aviso · El Word podría ocupar {checks.docx_estimated_pages} páginas; revísalo al abrirlo.
          </small>
        )}
      </details>
      <details>
        <summary>Formulario y condiciones</summary>
        <p>{s.hint}</p>
        <p>
          {s.required === null
            ? 'Sin formulario verificado. Las preguntas eliminatorias siguen pendientes de revisión.'
            : s.required + ' preguntas obligatorias detectadas.'}
        </p>
        {!!s.flags?.length && <p>Posibles condiciones excluyentes de la oferta · {s.flags.join(', ')}</p>}
        {!!s.required_risks?.length && (
          <p>Preguntas obligatorias sensibles · {s.required_risks.join(', ')}</p>
        )}
        {!!s.risks.length && <p>Revisa las respuestas sobre {s.risks.join(', ')}.</p>}
        {s.restrictions.map((x, i) => (
          <p key={i}>{x}</p>
        ))}
      </details>
      {d.questions.length > 0 && (
        <details>
          <summary>Completar evidencias · {d.questions.length}</summary>
          {d.questions.map((q, i) => (
            <p key={i}>
              <b>{q.requirement}</b> · {q.prompt}
            </p>
          ))}
          <button
            onClick={() =>
              copy(
                'Usa chamba_eval para entrevistarme sobre las brechas de la vacante #' +
                  id +
                  ' con get_cv_context. Solo guarda hechos confirmados con confirm_profile_evidence. No uses DeepSeek.',
              )
            }
          >
            Copiar entrevista para MCP
          </button>
        </details>
      )}
      <details>
        <summary>Segunda revisión · {report.reviewer ?? 'pendiente'}</summary>
        {report.review ? (
          <>
            <p>{report.review.strengths}</p>
            <p>{report.review.gaps}</p>
            <p>{report.review.changes}</p>
            {report.review.findings?.map((f, i) => (
              <p key={i}>
                <b>{f.disagreement ? 'Criterio en disputa' : 'Coincidencia entre revisores'}</b> · {f.quote} —{' '}
                {f.evidence ?? 'Sin evidencia'}
              </p>
            ))}
          </>
        ) : (
          <>
            <p>Abre una sesión de {peer} para pedir una evaluación independiente.</p>
            <button
              onClick={() =>
                copy(
                  'Usa chamba_eval, consulta pending_cv_reviews y get_blind_cv para #' +
                    id +
                    ' versión ' +
                    report.version +
                    '. Evalúa como reclutador sin ver puntuaciones previas y guarda submit_cv_review. Sin DeepSeek.',
                )
              }
            >
              Copiar solicitud para {peer}
            </button>
          </>
        )}
      </details>
      <details
        onToggle={(e) => {
          if (e.currentTarget.open)
            request<Cohorts>('/ats-outcomes')
              .then(setHistory)
              .catch((e) => setNotice(errorMessage(e)))
        }}
      >
        <summary>Resultados de postulaciones</summary>
        {report.sent_format && <p>Envío registrado · {report.sent_format}</p>}
        {history && (
          <>
            <p>
              Versiones enviadas hace al menos {history.days} días. El intervalo se muestra desde{' '}
              {history.minimum} casos por grupo.
            </p>
            {history.learning?.map((row) => (
              <p key={row.dimension + row.label + row.version}>
                {row.dimension} · {row.label} · ATS {row.version} · {row.delta} puntos de diferencia en
                entrevistas u ofertas frente al resto ({row.n} frente a {row.comparison_n}).{' '}
                {row.signal === 'uncertain'
                  ? 'Intervalos superpuestos.'
                  : 'Asociación observada, sin atribuir causalidad.'}
              </p>
            ))}
            {history.calibration?.length === 0 && (
              <p>Aún no hay envíos maduros con índice de ajuste fiable para calibrar.</p>
            )}
            {history.calibration?.map((row) => (
              <p key={row.version + row.band}>
                Ajuste {row.band} · v{row.version} · {row.n} envíos · {row.interviews} con entrevista u oferta
                · {row.rejected} con rechazo
                {row.rate == null
                  ? ' · Muestra insuficiente'
                  : ' · Entrevistas u ofertas ' + row.rate + '% · Rechazos ' + row.rejection_rate + '%'}
                {row.needed != null && row.needed > 0 && ' · Faltan ' + row.needed + ' envíos maduros'}
                {row.difference_pp != null && (
                  <>
                    {' '}
                    · Diferencia frente a las demás bandas de la misma versión ({row.comparison_n} envíos){' '}
                    {row.difference_pp} puntos porcentuales
                  </>
                )}
                {row.interval && ' · IC 95 % de entrevistas u ofertas ' + row.interval.join('–') + '%'}
              </p>
            ))}
            {!history.groups.length && (
              <small>
                Sin envíos vinculados con suficiente antigüedad. Después de postularte puedes confirmar la
                versión con record_sent_cv por MCP.
              </small>
            )}
            {history.groups.map((g, i) => (
              <p key={i}>
                {g.provider} · {g.format} · {g.track} · ATS {g.version} · {g.band} puntos · {g.interviews}/
                {g.n} entrevistas u ofertas {g.observed_percent != null && '(' + g.observed_percent + '%)'} ·{' '}
                {g.rejected} rechazos
                {!!g.fast_rejected && ' (' + g.fast_rejected + ' en ≤72 h)'}
                {g.response_hours != null ? ' · Mediana de respuesta ' + g.response_hours + ' h' : ''}
                {g.interval ? ' · IC 95% ' + g.interval.join('–') + '%' : ''}
              </p>
            ))}
            {!!history.observations?.length && (
              <>
                <p>
                  Resultados por factor. Cada envío puede aparecer en varios grupos. Estas asociaciones no
                  demuestran causalidad.
                </p>
                {history.observations.map((x, i) => (
                  <p key={i}>
                    {x.dimension} · {x.label} · ATS {x.version} · {x.interviews}/{x.n} entrevistas u ofertas ·{' '}
                    {x.rate}% · IC 95% {x.interval.join('–')}%
                  </p>
                ))}
              </>
            )}
          </>
        )}
      </details>
      {notice && <small role="status">{notice}</small>}
    </div>
  )
}
