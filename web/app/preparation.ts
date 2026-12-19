import type { Application } from './metrics'

type Requirement = { name: string; kind: string; status: string; quote: string; ids: string[] }
export type Context = { excerpt: string; requirements: Requirement[] }
export type Question = {
  id: string
  section: string
  es: string
  en: string
  guide: string
  ref?: Requirement
}

const specialties = {
  backend_fullstack: [
    'Diseña una API para procesar pedidos. Si el cliente reintenta tras un timeout, ¿cómo evitas duplicados?',
    'Design an order API. How would you prevent duplicate orders if the client retries after a timeout?',
    'Define una clave de idempotencia, una restricción única y una transacción. Explica dos solicitudes simultáneas y cómo recuperar la respuesta.',
    'Implementa un filtro que conserve el primer evento de cada ID en orden de llegada.',
    'Write a filter that keeps the first event for each ID in arrival order.',
    '[a, b, a, c] → [a, b, c]. Prueba entrada vacía y repeticiones consecutivas. Compara memoria de un conjunto con una ventana temporal.',
  ],
  ai_systems: [
    'Una nueva versión de un asistente responde más rápido pero comete más errores. ¿Cómo decidirías si desplegarla?',
    'A new assistant is faster but makes more mistakes. How would you decide whether to ship it?',
    'Compara versiones con los mismos casos, separa fallos por gravedad y mide calidad, coste y latencia p95. Define cuándo revertir.',
    'Implementa precisión y exhaustividad para etiquetas binarias. Explica cómo tratarías divisores en cero.',
    'Implement precision and recall for binary labels. How would you handle zero denominators?',
    'Real [1,0,1,1], predicción [1,1,0,1] → ambas 2/3. Prueba sin positivos y longitudes distintas. Justifica tu convención.',
  ],
  graphics_gpu: [
    'Una escena baja de 60 a 30 FPS al añadir transparencias. ¿Cómo aislarías el cuello de botella?',
    'A scene drops from 60 to 30 FPS after adding transparency. How would you isolate the bottleneck?',
    'Compara tiempos de CPU y GPU por pase, mide sobrecarga por píxel y cambia una variable por prueba. Contrasta rendimiento y calidad visual.',
    'Implementa una prueba de intersección de dos cajas alineadas con los ejes en 3D. Cuenta el contacto como intersección.',
    'Implement intersection testing for two axis-aligned 3D boxes. Count touching as intersection.',
    'Compara los intervalos en cada eje. Prueba cajas que comparten una cara, una caja contenida y separación solo en Z.',
  ],
  general: [
    '¿Cómo dividirías una entrega ambigua en tareas que se puedan validar?',
    'How would you turn an ambiguous request into independently testable tasks?',
    'Aclara el resultado, identifica dependencias, acuerda criterios de aceptación y explica cómo detectarías un fallo.',
    'Escribe una función para combinar intervalos de tiempo que se solapan.',
    'Write a function that merges overlapping time intervals.',
    '[(3,5),(1,4),(8,9)] → [(1,5),(8,9)]. Define qué hacer con extremos iguales, entradas vacías y rangos invertidos.',
  ],
}
const probes: [RegExp, string, string, string][] = [
  [
    /postgres|mysql|\bsql\b|base de datos/i,
    'Una consulta se vuelve lenta al crecer los datos. ¿Cómo la diagnosticas?',
    'A query slows down as the dataset grows. How would you diagnose it?',
    'Revisa el plan de ejecución, selectividad, índices y coste de escritura. Compara antes y después con datos representativos.',
  ],
  [
    /react|frontend|next\.js/i,
    '¿Cómo evitarías mostrar resultados de una búsqueda anterior al escribir rápidamente?',
    'How would you prevent stale search results when a user types quickly?',
    'Separa debounce de cancelación. Prueba respuestas fuera de orden, errores y navegación.',
  ],
  [
    /python|fastapi|asyncio/i,
    '¿Qué pasaría si una función bloqueante se ejecuta dentro de una ruta asíncrona?',
    'What happens if a blocking function runs inside an async endpoint?',
    'Explica el bucle de eventos, distingue CPU de E/S y propone una prueba concurrente.',
  ],
  [
    /kubernetes|docker|aws|gcp|azure/i,
    '¿Cómo desplegarías una versión nueva sin interrumpir el servicio?',
    'How would you roll out a new version without downtime?',
    'Describe verificaciones de salud, capacidad disponible, compatibilidad de datos y reversión.',
  ],
  [
    /\brag\b|llm|embeddings/i,
    '¿Cómo separarías errores de recuperación y errores de generación?',
    'How would you distinguish retrieval errors from generation errors?',
    'Usa documentos de referencia, mide cobertura en los primeros resultados y prueba el generador con contexto ideal.',
  ],
  [
    /cuda|gpu|vulkan|shader/i,
    '¿Cómo distinguirías un límite de ancho de banda de uno de cómputo?',
    'How would you distinguish a memory bandwidth bottleneck from a compute bottleneck?',
    'Mide transferencia y utilización. Varía la cantidad de operaciones por dato y compara los tiempos.',
  ],
]

export function prepare(a: Application, ctx: Context) {
  const role = a.title,
    company = a.company
  const stage = a.events[0]?.stage
  const track =
    a.track === 'ai_systems' || a.track === 'backend_fullstack' || a.track === 'graphics_gpu'
      ? a.track
      : 'general'
  const pack = specialties[track]
  const rank = (r: Requirement) =>
    (r.kind === 'mandatory' ? 0 : 2) + (['unknown', 'missing'].includes(r.status) ? 0 : 1)
  const topics = [...ctx.requirements].sort((a, b) => rank(a) - rank(b))
  const focus = topics[0]?.name || role
  const proof = topics.find((r) => r.ids.length)
  const intro: Question = {
    id: 'intro',
    section: 'Presentación',
    es: '¿Qué te interesa del puesto de ' + role + ' en ' + company + ' y qué aportarías?',
    en:
      'Why are you interested in the ' +
      role +
      ' position at ' +
      company +
      ', and what would you contribute?',
    guide:
      'En 60 segundos conecta una necesidad del anuncio con un ejemplo real. Evita suponer detalles de la empresa.',
    ref: proof,
  }
  const used = new Set<RegExp>()
  const technical: Question[] = topics.map((r, i) => {
    const probe = probes.find(([pattern]) => !used.has(pattern) && pattern.test(r.name))
    if (probe) used.add(probe[0])
    return {
      id: 'skill' + i,
      section: 'Técnica',
      ref: r,
      es:
        probe?.[1] ||
        '¿Cómo aplicarías «' + r.name + '» en este puesto? Describe un fallo posible y cómo lo detectarías.',
      en:
        probe?.[2] ||
        'How would you approach “' +
          (r.quote || r.name) +
          '” in this role? Describe a failure mode and how you would detect it.',
      guide:
        probe?.[3] ||
        'Aclara el requisito, compara dos opciones y define una prueba que pueda refutar tu propuesta.',
    }
  })
  technical.push(
    { id: 'design', section: 'Diseño', es: pack[0], en: pack[1], guide: pack[2] },
    { id: 'code', section: 'Ejercicio', es: pack[3], en: pack[4], guide: pack[5] },
  )
  const behavior: Question[] = [
    {
      id: 'ownership',
      section: 'Conductual',
      ref: proof,
      es: 'Cuéntame sobre un problema difícil que resolviste y qué parte dependió de ti.',
      en: 'Tell me about a difficult problem you solved. What did you personally own?',
      guide:
        'Distingue tu contribución de la del equipo. Explica una decisión, cómo comprobaste el resultado y qué aprendiste.',
    },
    {
      id: 'conflict',
      section: 'Conductual',
      es: 'Describe un desacuerdo técnico con tu equipo. ¿Qué evidencia cambió la decisión?',
      en: 'Describe a technical disagreement with your team. What evidence changed the decision?',
      guide:
        'Presenta las dos posturas con respeto. Describe cómo acordaron un criterio y qué ocurrió después.',
    },
    {
      id: 'learning',
      section: 'Conductual',
      es:
        'Pensando en ' +
        focus +
        ', ¿cómo afrontarías una tarea que excede tu experiencia? Usa un ejemplo real de aprendizaje.',
      en: 'How would you handle a task outside your experience? Give a real example of learning a new skill.',
      guide:
        'Declara tus límites, explica cómo buscarías ayuda y qué entrega pequeña usarías para validar el aprendizaje.',
    },
  ]
  const questions =
    stage === 'technical'
      ? [...technical, intro, ...behavior]
      : stage === 'final'
        ? [...behavior, intro, ...technical]
        : [intro, ...technical, ...behavior]
  return {
    topics,
    questions,
    ask: [
      '¿Qué resultado esperan de quien ocupe el puesto de ' + role + ' en los primeros 90 días?',
      '¿Qué reto concreto enfrenta el equipo en relación con ' + focus + '?',
      '¿Cómo revisan la calidad del trabajo y cómo se comparte la retroalimentación en ' + company + '?',
    ],
  }
}
