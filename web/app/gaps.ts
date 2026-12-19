import type { Assessment } from './Requirements'

export type GapJob = {
  id: number
  title: string
  company: string
  status: string
  availability?: string
  match_score: number | null
  remote_eligible: string | null
  published_at: string | null
  first_seen_at: string
  analysis: Assessment & { track?: string }
}
type Req = NonNullable<Assessment['requirements']>[number]
type Row = { job: GapJob; req: Req }
type Skill = {
  key: string
  name: string
  rows: Row[]
  missing: number
  unknown: number
  mandatory: number
  weight: number
}
export type Filters = { track: string; days: number; minimum: number; mandatory: boolean }

const aliases = new Map([
  ['amazon web services', 'aws'],
  ['amazon web services (aws)', 'aws'],
  ['golang', 'go'],
  ['google cloud platform', 'gcp'],
  ['postgres', 'postgresql'],
  ['k8s', 'kubernetes'],
  ['nodejs', 'node.js'],
  ['react.js', 'react'],
  ['reactjs', 'react'],
  ['microsoft azure', 'azure'],
])
export function skillKey(name: string) {
  const key = name.normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')
  return aliases.get(key) ?? key
}

const verified = (r: Req) =>
  r.kind !== 'contract' && r.quote_verified === true && !!r.quote?.trim() && !!r.name.trim()
const gap = (r: Req) => r.status === 'missing' || r.status === 'unknown'
const weight = (r: Req) => (!gap(r) ? 0 : (r.kind === 'mandatory' ? 4 : 1) * (r.status === 'missing' ? 2 : 1))

export function analyze(jobs: GapJob[], filters: Filters, now = Date.now()) {
  const skills = new Map<string, Skill>()
  const cohort: GapJob[] = []
  const seen = new Set<number>()
  let excluded = 0
  for (const job of jobs) {
    if (
      (job.availability && job.availability !== 'active') ||
      seen.has(job.id) ||
      !['ready_for_review', 'scored'].includes(job.status) ||
      !['confirmed', 'likely'].includes(job.remote_eligible || '') ||
      job.match_score === null ||
      job.match_score < filters.minimum ||
      (filters.track && job.analysis.track !== filters.track)
    )
      continue
    const pub = Date.parse(job.published_at || '')
    const stamp = Number.isFinite(pub) && pub <= now ? pub : Date.parse(job.first_seen_at)
    if (filters.days && (!Number.isFinite(stamp) || stamp > now || now - stamp >= filters.days * 86400000))
      continue
    seen.add(job.id)
    const unique = new Map<string, Req>()
    for (const r of job.analysis.requirements || []) {
      if (!verified(r) || (filters.mandatory && r.kind !== 'mandatory')) continue
      const key = skillKey(r.name)
      const previous = unique.get(key)
      if (!previous || weight(r) > weight(previous)) unique.set(key, r)
    }
    if (!unique.size) {
      excluded++
      continue
    }
    cohort.push(job)
    for (const [key, req] of unique) {
      const skill: Skill = skills.get(key) ?? {
        key,
        name: req.name.trim(),
        rows: [],
        missing: 0,
        unknown: 0,
        mandatory: 0,
        weight: 0,
      }
      skill.rows.push({ job, req })
      skill.missing += Number(req.status === 'missing')
      skill.unknown += Number(req.status === 'unknown')
      skill.mandatory += Number(req.kind === 'mandatory' && gap(req))
      skill.weight += weight(req)
      skills.set(key, skill)
    }
  }
  const ranked = [...skills.values()].sort(
    (a, b) => b.weight - a.weight || b.rows.length - a.rows.length || a.key.localeCompare(b.key),
  )
  return { cohort, excluded, ranked }
}

// Keep the original score fixed. Only explicitly mapped technical constraints can be resolved.
export function opportunities(cohort: GapJob[], selected: Set<string>) {
  return cohort.filter((j) => {
    const a = j.analysis
    if (!['blocked', 'review'].includes(a.decision || '') || (j.match_score ?? 0) < (a.threshold ?? 75))
      return false
    const outstanding = (a.requirements || []).filter(
      (r) => ['mandatory', 'contract'].includes(r.kind) && gap(r),
    )
    if (!outstanding.length || !outstanding.every((r) => verified(r) && selected.has(skillKey(r.name))))
      return false
    return [...(a.blockers || []), ...(a.pending || [])].every((label) =>
      outstanding.some((r) => skillKey(r.name) === skillKey(label)),
    )
  })
}

export function companions(skill: Skill, ranked: Skill[]) {
  const ids = new Set(skill.rows.filter((row) => gap(row.req)).map((row) => row.job.id))
  return ranked
    .filter((s) => s.key !== skill.key)
    .map((s) => ({
      key: s.key,
      name: s.name,
      count: s.rows.filter((row) => ids.has(row.job.id) && gap(row.req)).length,
    }))
    .filter((s) => s.count)
    .sort((a, b) => b.count - a.count)
    .slice(0, 3)
}

export function project(key: string, track: string) {
  if (/años|years|antigüedad|seniority|liderazgo|leadership/.test(key))
    return 'Reconstruye la cronología de tus responsabilidades y documenta decisiones reales, alcance y resultados. Si el requisito supera tu trayectoria, busca puestos con menor alcance.'
  if (/inglés|english|idiomas/.test(key))
    return 'Graba una explicación breve de una decisión técnica en el idioma solicitado. Practica preguntas de seguimiento y pide retroalimentación sobre claridad.'
  if (/postgres|mysql|\bsql\b|redis/.test(key))
    return 'Construye un catálogo con búsquedas y paginación. Compara tiempos de consulta antes y después de optimizar índices o caché.'
  if (/aws|gcp|azure|kubernetes|docker|terraform/.test(key))
    return 'Despliega una API de prueba reproducible. Documenta configuración, métricas de salud y cómo volver a la versión anterior.'
  if (/react|frontend|typescript|next\.js/.test(key))
    return 'Crea un buscador accesible con filtros, cancelación de solicitudes y pruebas de navegación con teclado.'
  if (/gpu|vulkan|shader|cuda/.test(key) || track === 'graphics_gpu')
    return 'Implementa una escena o cálculo de referencia. Mide tiempos por etapa, identifica el cuello de botella y compara dos implementaciones.'
  if (/llm|embeddings|pytorch|\brag\b/.test(key) || track === 'ai_systems')
    return 'Crea un conjunto de evaluación sintético. Compara dos configuraciones y registra calidad, latencia y ejemplos de error.'
  return 'Implementa una función pequeña que resuelva el requisito citado. Incluye una prueba de fallo, una alternativa y una comparación reproducible.'
}
