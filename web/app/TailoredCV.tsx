import { useEffect, useState } from 'react'
import { Copy, Download, RefreshCw } from 'lucide-react'
import { api, request, downloadPDF, errorMessage } from './api'
import type { Detail } from './jobTypes'
import { ATSDiagnostics, type ATSVersion, type Readers } from './ATSDiagnostics'

const labels = {
  included: 'En el CV',
  omitted: 'Falta en el CV',
  unverified: 'Sin evidencia',
  equivalent: 'Equivalente',
  partial: 'Parcial',
  missing: 'Incumplido',
}
type Report = ATSVersion & {
  not_applicable?: string[]
  ats?: Readers & {
    keywords: {
      low_confidence?: boolean
      percent: number | null
      found: number
      total: number
      terms: { term: string; kind: string; hit: string[]; equivalent: boolean; locations?: string[] }[]
      conceptual?: number
      unsupported?: string[]
      supported_total?: number
      supported_found?: number
      supported_concepts?: number
      review?: string[]
      review_count?: number
      quote_uncertain?: boolean
      novel?: string[]
      reformulate?: string[]
      skills_only?: string[]
      stuffing?: string[]
      context: { term: string; found: boolean }[]
    }
    title_match?: { percent: number | null; matched: string[]; missing: string[] }
    fill_ratio?: number
    stuffing?: string[]
    readability: number
    checked_fields: number
    traceability: number
    linked: number
    achievements: number
    goal: number
    keyword_target: boolean
    supported_target?: boolean
  }
  version: number
  created_at: string
  stale: boolean
  refresh_pending?: boolean
  potential?: {
    version: string
    profile_ceiling: number | null
    recoverable_points: number | null
    omitted: string[]
    unverified: string[]
  }
  engine: string
  language: string
  headline: string
  bullet_ids?: string[]
  skills?: string[]
  achievements?: string[] | null
  keyword_overrides?: Record<string, string>
  percent: number | null
  semantic_version?: string
  partial_count?: number
  partial_weight?: number
  inclusive_percent?: number | null
  supported_percent: number | null
  earned: number
  total: number
  requirements: {
    name: string
    state: keyof typeof labels
    match?: keyof typeof labels
    weight: number
    reason?: string | null
  }[]
  contracts: string[]
}

export function TailoredCV({ job, onPromoted }: { job: Detail; onPromoted?: (job: Detail) => void }) {
  const [reports, setReports] = useState<Report[]>()
  const [selected, setSelected] = useState<number>()
  const [compare, setCompare] = useState<number>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const id = job.id
  useEffect(() => {
    let controller: AbortController
    function load() {
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      request<Report[]>('/jobs/' + id + '/cv-reports', 'GET', undefined, signal)
        .then((rows) => {
          if (!signal.aborted) {
            setReports(rows)
            setError('')
          }
        })
        .catch((e) => {
          if (!signal.aborted) setError(errorMessage(e))
        })
    }
    load()
    window.addEventListener('focus', load)
    return () => {
      controller.abort()
      window.removeEventListener('focus', load)
    }
  }, [id, refresh])
  const r = reports?.find((x) => x.version === selected) ?? reports?.[0]
  const otherVersions = (reports ?? []).filter((x) => x.version !== r?.version)
  const prev = otherVersions.find((x) => x.version === compare) ?? otherVersions[0]
  const path = '/jobs/' + id + '/versions/' + r?.version + '/pdf'
  const eligible =
    ['scored', 'ready_for_review'].includes(job.status) && !['closed', 'expired'].includes(job.availability)
  const canScanQuestions = eligible && ['greenhouse', 'lever', 'ashby'].includes(job.ats)
  async function promote() {
    if (!r) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await request<Detail>(`/jobs/${id}/versions/${r.version}/promote`, 'POST')
      onPromoted?.(updated)
      setNotice(`Versión #${r.version} promovida como CV activo.`)
      setRefresh((n) => n + 1)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  async function markSent(format: 'pdf' | 'docx') {
    if (!r) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await request(`/jobs/${id}/versions/${r.version}/sent`, 'POST', { format })
      setNotice(`Envío de versión #${r.version} (${format.toUpperCase()}) registrado.`)
      setRefresh((n) => n + 1)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  async function classifyKeyword(term: string, kind: 'mandatory' | 'preferred' | 'ignored' | 'reset') {
    setBusy(true)
    setError('')
    try {
      await request(`/jobs/${id}/keyword-overrides`, 'PUT', { term, kind })
      setRefresh((n) => n + 1)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  async function scanPortalQuestions() {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const found = await request<unknown[]>(`/jobs/${id}/questions`, 'POST')
      setNotice(`${found.length} preguntas leídas del portal.`)
      setRefresh((n) => n + 1)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(
        'Usa chamba_eval para preparar el CV de la vacante #' +
          id +
          '. Consulta get_cv_context y prueba variantes en el idioma de la oferta con preview_cv y evolve. Si hace falta, actualiza primero la evaluación por MCP. Revisa términos pendientes, equivalencias y logros destacados. Conserva el alcance y las cifras verificadas. Nunca inventes datos. Guarda la mejor con generate_cv. Revisa get_cv_report y explícame las brechas. Sin DeepSeek y sin postular.',
      )
      setCopied(true)
      setError('')
    } catch {
      setError(
        'No se pudo copiar. Pide a Codex o Gemini que genere por chamba_eval el CV de la vacante #' +
          id +
          '.',
      )
    }
  }
  return (
    <section className="tailored">
      <div className="cv-line">
        <h2>CV personalizado</h2>
        <button
          type="button"
          onClick={() => {
            setSelected(undefined)
            setRefresh((n) => n + 1)
          }}
        >
          <RefreshCw size={15} />
          Actualizar
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!reports && !error && <p>Cargando versiones…</p>}
      {reports && !r && (
        <p>
          {eligible
            ? 'Copia la solicitud y pégala en Codex o Gemini en Antigravity. Después de aprobar el borrador en Windows, aquí verás el PDF y su compatibilidad ATS.'
            : 'Para crear un CV necesitas una vacante evaluada, abierta y sin enviar.'}
        </p>
      )}
      {r && (
        <>
          <div className="cv-line">
            <strong>{r.headline}</strong>
            <select
              aria-label="Versión personalizada"
              value={r.version}
              onChange={(e) => setSelected(Number(e.target.value))}
            >
              {reports?.map((x) => (
                <option key={x.version} value={x.version}>
                  #{x.version} · {x.engine} · {x.language.toUpperCase()} ·{' '}
                  {new Date(x.created_at).toLocaleDateString('es-MX')}
                </option>
              ))}
            </select>
          </div>
          {r.stale && (
            <strong className="cv-alert">
              Cambió la vacante, la evaluación o el perfil. Revisa esta versión antes de usarla.
            </strong>
          )}
          {r.refresh_pending && <strong className="cv-alert">No se pudo actualizar este diagnóstico.</strong>}
          {!r.stale && !r.refresh_pending && r.potential && r.potential.profile_ceiling !== null && (
            <details>
              <summary>
                ATS {r.potential.version} · Cobertura del perfil {r.potential.profile_ceiling}% ·{' '}
                {r.potential.recoverable_points} puntos por recuperar
              </summary>
              <p>Es un límite teórico según las evidencias disponibles. El espacio del CV puede reducirlo.</p>
              <p>Con evidencia fuera del CV: {r.potential.omitted.join(', ') || 'Ninguno'}</p>
              <p>Sin verificar: {r.potential.unverified.join(', ') || 'Ninguno'}</p>
            </details>
          )}
          {r.ats && <ATSDiagnostics key={r.version} id={id} report={r} checks={r.ats} />}
          {r.ats && (
            <KeywordReport
              metrics={r.ats}
              overrides={r.keyword_overrides}
              canClassify={eligible && !busy}
              onClassify={classifyKeyword}
            />
          )}
          {prev && <VersionDiff current={r} previous={prev} options={otherVersions} onPick={setCompare} />}
          <div className="cv-meter">
            <div className="cv-line">
              <b>{r.ats ? 'Cobertura semántica de requisitos' : 'Compatibilidad ATS estimada'}</b>
              <strong>{r.percent === null ? 'Sin datos' : r.percent + '%'}</strong>
            </div>
            {r.percent !== null && (
              <>
                <div className="cv-track">
                  <div style={{ width: r.percent + '%' }} />
                </div>
                <small>
                  {r.earned} de {r.total} puntos ponderados
                  {r.supported_percent !== null
                    ? ' · ' + r.supported_percent + '% de los puntos con evidencia vinculada'
                    : ''}
                </small>
              </>
            )}
          </div>
          {r.semantic_version && (
            <div className="cv-meter">
              <div className="cv-line">
                <b>Con evidencia transferible · ATS {r.semantic_version}</b>
                <strong>{r.inclusive_percent == null ? 'Sin datos' : r.inclusive_percent + '%'}</strong>
              </div>
              <small>
                {r.partial_count} requisitos con evidencia parcial. Esta estimación añade la mitad de su peso
                a la cobertura completa. No acredita el requisito ni predice una entrevista.
              </small>
            </div>
          )}
          <details>
            <summary>Ver requisitos y cálculo</summary>
            <p>
              Se revisan formación, fechas de empleo y logros visibles en el PDF. Los periodos simultáneos
              cuentan una vez. Si falta un vínculo, pide una reevaluación por MCP. Cada requisito obligatorio
              vale 4 puntos, cada deseable 2 y cada aprendizaje 1. Es una estimación local sin garantía de
              pasar el filtro.
            </p>
            {r.requirements.map((item, i) => (
              <div className="cv-line cv-item" key={i}>
                <span>
                  {item.name} · {item.weight} pt
                </span>
                <b data-state={item.state}>{labels[item.match ?? item.state]}</b>
                {item.reason && <small style={{ width: '100%', color: 'var(--sub)' }}>{item.reason}</small>}
              </div>
            ))}
            {!!r.not_applicable?.length && <p>No aplica · {r.not_applicable.join(', ')}</p>}
            {!!r.contracts.length && <p>Condiciones fuera del cálculo — {r.contracts.join(', ')}</p>}
          </details>
          <details>
            <summary>Vista previa del PDF</summary>
            <iframe loading="lazy" title="CV personalizado" src={api + path + '?preview=true'} />
          </details>
        </>
      )}
      <div className="cv-line">
        {r && (
          <button
            className="cv-save"
            onClick={() =>
              downloadPDF(path, 'CV-' + id + '-v' + r.version + '.pdf').catch((e) =>
                setError(errorMessage(e)),
              )
            }
          >
            <Download size={16} />
            Descargar PDF
          </button>
        )}
        {r && eligible && (
          <button
            type="button"
            disabled={busy || r.stale || r.ats?.document_pass === false}
            onClick={promote}
            title="Activa esta versión para Revisión final, respuestas y autorrelleno"
          >
            Promover para postular
          </button>
        )}
        {r && job.status === 'submitted' && (
          <>
            <button type="button" disabled={busy} onClick={() => markSent('pdf')}>
              {r.sent_format === 'pdf' ? 'Enviado (PDF)' : 'Marcar enviado PDF'}
            </button>
            <button type="button" disabled={busy} onClick={() => markSent('docx')}>
              {r.sent_format === 'docx' ? 'Enviado (Word)' : 'Marcar enviado Word'}
            </button>
          </>
        )}
        {canScanQuestions && r?.screening?.required === null && (
          <button type="button" disabled={busy} onClick={scanPortalQuestions}>
            Leer preguntas del portal
          </button>
        )}
        {eligible && (
          <button className={r ? '' : 'cv-save'} onClick={copy}>
            <Copy size={15} />
            {copied
              ? 'Solicitud copiada'
              : r
                ? 'Copiar solicitud para otra versión'
                : 'Copiar solicitud para MCP'}
          </button>
        )}
      </div>
    </section>
  )
}

function VersionDiff({
  current,
  previous,
  options,
  onPick,
}: {
  current: Report
  previous: Report
  options: Report[]
  onPick: (version: number) => void
}) {
  const curSkills = new Set(current.skills ?? [])
  const prevSkills = new Set(previous.skills ?? [])
  const addedSkills = [...curSkills].filter((s) => !prevSkills.has(s))
  const removedSkills = [...prevSkills].filter((s) => !curSkills.has(s))
  const curBullets = new Map((current.bullet_ids ?? []).map((id, i) => [id, current.achievements?.[i] ?? id]))
  const prevBullets = new Map(
    (previous.bullet_ids ?? []).map((id, i) => [id, previous.achievements?.[i] ?? id]),
  )
  const addedBullets = [...curBullets.keys()].filter((id) => !prevBullets.has(id))
  const removedBullets = [...prevBullets.keys()].filter((id) => !curBullets.has(id))
  const changedBullets = [...curBullets.keys()].filter(
    (id) => prevBullets.has(id) && curBullets.get(id) !== prevBullets.get(id),
  )
  return (
    <details>
      <summary>
        Comparar #{current.version} contra #{previous.version}
      </summary>
      <div className="cv-line">
        <span>Comparar con</span>
        <select
          aria-label="Versión de referencia"
          value={previous.version}
          onChange={(e) => onPick(Number(e.target.value))}
        >
          {options.map((x) => (
            <option key={x.version} value={x.version}>
              #{x.version} · {x.engine} · {x.language.toUpperCase()}
            </option>
          ))}
        </select>
      </div>
      <p>
        Cobertura: {previous.percent ?? '—'}% → {current.percent ?? '—'}% · Palabras clave:{' '}
        {previous.ats?.keywords.percent ?? '—'}% → {current.ats?.keywords.percent ?? '—'}% · Índice:{' '}
        {previous.diagnosis?.quality ?? '—'} → {current.diagnosis?.quality ?? '—'}
      </p>
      {current.headline !== previous.headline && (
        <p>
          Titular: {previous.headline} → <strong>{current.headline}</strong>
        </p>
      )}
      {!!addedSkills.length && <p>+ Habilidades: {addedSkills.join(', ')}</p>}
      {!!removedSkills.length && <p>− Habilidades: {removedSkills.join(', ')}</p>}
      {!!addedBullets.length && <p>+ Logros añadidos: {addedBullets.join(', ')}</p>}
      {!!removedBullets.length && <p>− Logros retirados: {removedBullets.join(', ')}</p>}
      {!!changedBullets.length && <p>~ Logros reescritos: {changedBullets.join(', ')}</p>}
    </details>
  )
}

function KeywordReport({
  metrics: m,
  overrides,
  canClassify,
  onClassify,
}: {
  metrics: NonNullable<Report['ats']>
  overrides?: Record<string, string>
  canClassify: boolean
  onClassify: (term: string, kind: 'mandatory' | 'preferred' | 'ignored' | 'reset') => void
}) {
  const k = m.keywords
  const stuffing = m.stuffing ?? k.stuffing ?? []
  const overrideEntries = Object.entries(overrides ?? {})
  return (
    <>
      <div className="cv-meter">
        <div className="cv-line">
          <b>Palabras clave técnicas</b>
          <strong>
            {k.low_confidence
              ? k.found + ' / ' + k.total
              : k.percent === null
                ? 'Sin datos'
                : k.percent + '%'}
          </strong>
        </div>
        {k.low_confidence && (
          <p>
            {!k.quote_uncertain && (k.review_count ?? 0) > 0
              ? `Hay ${k.review_count} términos sin clasificar en la descripción. Clasifícalos abajo para confirmar la cobertura.`
              : 'Informe incompleto. Hay pocas palabras técnicas o requisitos sin cita. Revisa la oferta antes de interpretar la cobertura.'}
          </p>
        )}
        {!k.low_confidence && k.percent !== null && (
          <>
            <div className="cv-track">
              <div
                style={{
                  width: k.percent + '%',
                  background: k.percent >= m.goal ? 'var(--green)' : 'var(--hot)',
                }}
              />
            </div>
            <small>
              {k.found} de {k.total} coincidencias literales del puesto y requisitos obligatorios
            </small>
          </>
        )}
      </div>
      <details>
        <summary>Revisar palabras clave del PDF</summary>
        {k.conceptual != null && (
          <>
            <p>
              Con equivalencias · {k.conceptual}/{k.total}
            </p>
            {!!k.supported_total && (
              <p>
                Con respaldo en logros · {k.supported_found}/{k.supported_total} literales y{' '}
                {k.supported_concepts}/{k.supported_total} con equivalencias. Metas orientativas del 90 % y 95
                %.
              </p>
            )}
            {m.supported_target != null && !k.low_confidence && (
              <p>
                Meta global {m.keyword_target ? 'alcanzada' : 'pendiente'} · Meta sobre logros respaldados{' '}
                {m.supported_target ? 'alcanzada' : 'pendiente'}
              </p>
            )}
            {!!k.unsupported?.length && <p>Sin respaldo directo en logros · {k.unsupported.join(', ')}</p>}
            {!!k.review?.length && <p>Confirma la prioridad de {k.review.join(', ')}.</p>}
            {!!k.novel?.length && <p>Posibles siglas y herramientas por clasificar · {k.novel.join(', ')}</p>}
            {!!k.reformulate?.length && <p>Revisa la denominación de {k.reformulate.join(', ')}.</p>}
            {!!k.skills_only?.length && <p>Solo en habilidades · {k.skills_only.join(', ')}</p>}
            {m.title_match?.percent != null && (
              <p>
                Alineación con el título del puesto · {m.title_match.percent}%
                {m.title_match.missing.length > 0 ? ' · Faltan: ' + m.title_match.missing.join(', ') : ''}
              </p>
            )}
            {!!stuffing.length && <p>Repetición concentrada · {stuffing.join(', ')}</p>}
            {typeof m.fill_ratio === 'number' && m.fill_ratio < 0.7 && (
              <p>Aviso de densidad · El CV ocupa {Math.round(m.fill_ratio * 100)}% de la página.</p>
            )}
            {!!overrideEntries.length && (
              <p>
                Clasificaciones guardadas:{' '}
                {overrideEntries.map(([term, kind]) => (
                  <button
                    key={term}
                    type="button"
                    disabled={!canClassify}
                    onClick={() => onClassify(term, 'reset')}
                    style={{ marginRight: 6 }}
                  >
                    {term}: {kind} ×
                  </button>
                ))}
              </p>
            )}
          </>
        )}
        <p>
          Se revisan título, citas y descripción con un vocabulario limitado. Cada grupo cuenta una vez. Los
          sinónimos se señalan aparte.
        </p>
        {k.terms.map((t) => (
          <div className="cv-line cv-item" key={t.term}>
            <span>
              {t.term}
              {t.kind === 'review'
                ? ' · Por clasificar'
                : t.kind === 'alternative'
                  ? ' · Alternativa'
                  : t.kind !== 'mandatory'
                    ? ' · Opcional'
                    : ''}
              {t.locations?.includes('first_three') && ' · Primeros tres logros'}
            </span>
            <b data-state={t.hit.length ? 'included' : 'omitted'}>
              {t.hit.length ? t.hit.join(', ') : t.equivalent ? 'Equivalente' : 'Ausente'}
            </b>
            {t.kind === 'review' && canClassify && (
              <span style={{ display: 'inline-flex', gap: 4, width: '100%' }}>
                <button type="button" onClick={() => onClassify(t.term.split(' / ')[0], 'mandatory')}>
                  Oblig.
                </button>
                <button type="button" onClick={() => onClassify(t.term.split(' / ')[0], 'preferred')}>
                  Opc.
                </button>
                <button type="button" onClick={() => onClassify(t.term.split(' / ')[0], 'ignored')}>
                  Ignorar
                </button>
              </span>
            )}
          </div>
        ))}
        {!!k.context.length && (
          <>
            <p>Otros términos de la oferta, fuera del porcentaje técnico</p>
            {k.context.map((t) => (
              <div className="cv-line cv-item" key={t.term}>
                <span>{t.term}</span>
                <b>{t.found ? 'Presente' : 'Ausente'}</b>
              </div>
            ))}
          </>
        )}
      </details>
      <div className="cv-line cv-item">
        <span>Lectura del PDF · {m.checked_fields} campos</span>
        <b>{m.readability}%</b>
      </div>
      <div className="cv-line cv-item">
        <span>
          Logros vinculados al perfil · {m.linked} de {m.achievements}
        </span>
        <b>{m.traceability}%</b>
      </div>
      <small>
        Comprueba la redacción y el alcance de los logros. Vincularlos al perfil no garantiza que cada frase
        sea exacta ni predice el filtro de la empresa.
      </small>
    </>
  )
}
