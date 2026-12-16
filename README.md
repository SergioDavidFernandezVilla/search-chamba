# Search Chamba · Fase 1

Python 3.12 o posterior. Desde la raíz en PowerShell, para una instalación nueva:

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
Copy-Item .env.example .env
Copy-Item config/master_profile.example.yaml config/master_profile.yaml
.venv/Scripts/python -m unittest discover -s tests
.venv/Scripts/python -m backend.poll --smoke gitlab ciandt supabase
.venv/Scripts/python -m backend.poll
```

En WSL2 crea un entorno independiente con python3 -m venv .venv-linux, usa .venv-linux/bin/python y sustituye Copy-Item por cp. Conserva tu perfil y .env si ya existen.

Cada ejecución consulta una vez los tableros activos de config/companies.yaml. Puedes pasar tokens separados por espacios. --smoke requiere los tres proveedores y reproduce cada lote dos veces sobre data/jobs.db para comprobar la idempotencia. Los errores individuales se imprimen sin detener los demás tableros.

POLL_FRESHNESS_HOURS controla la ventana inicial (168 horas, siete días). Si el último ciclo exitoso fue anterior se amplía hasta ese momento. Sin fecha se admite el primer hallazgo con published_at nulo. Lever usa createdAt como aproximación. Solo Ashby aplica el filtro Remote en esta fase. La elegibilidad para México queda pendiente. No compartas data/, .env ni el perfil personal.

## Fase 2

Usa el perfil local completo (incluye education, summary, common_answers, skills por categoría,
tags, priority y verified). La plantilla de ejemplo de fase 1 es incompleta.
Con preferences.roles pendiente se usa un filtro técnico general. Al especificar roles se buscan
esas frases dentro del título, sin distinguir mayúsculas.

Desde la raíz en PowerShell:

```powershell
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m unittest discover -s tests -v
.venv/Scripts/python -m backend.pipeline --filter-only
.venv/Scripts/python -m backend.pipeline --limit 5
.venv/Scripts/python -m backend.pipeline
```

En WSL sustituye .venv/Scripts/python por .venv-linux/bin/python. Instala Tectonic con Arial
o pdfLaTeX. La primera compilación puede descargar recursos. Los tests usan HTTP simulado,
SQLite temporal y compilaciones reales. Requieren el perfil local de Sergio para los casos de selección.

--filter-only guarda descartes en SQLite sin consultar modelos. Sin esa opción configura
LLM_BASE_URL (https://api.deepseek.com), LLM_MODEL y LLM_API_KEY en .env para Chat Completions con
JSON y validación estricta local. Se envían la oferta y datos profesionales, excluyendo personal, links,
answers y URLs de proyectos. El proveedor puede cobrar por las consultas. --limit cuenta filas,
incluidos descartes. Las ofertas elegibles con score >= MIN_MATCH_SCORE (75 por defecto)
pasan a selección y compilación. Los errores de selección o PDF dejan el estado scored
para reintentar. Revisa los borradores antes de usarlos. Los PDFs quedan en artifacts/resumes.

### DeepSeek

Copia .env.example a .env solo si todavía no existe. Sustituye LLM_API_KEY localmente.
El modelo por defecto es deepseek-flash. LLM_REASONING_EFFORT_SCORING y
LLM_REASONING_EFFORT_TAILOR admiten none (desactiva thinking), low, high y max.
DeepSeek recibe json_object con el esquema en el mensaje de sistema. Pydantic valida la
respuesta final. Una respuesta en blanco puede generar una segunda solicitud facturable.
Si hay truncamiento, aumenta LLM_MAX_TOKENS o reduce el razonamiento.
Otros hosts compatibles conservan json_schema estricto. Las rutas relativas se resuelven
desde la raíz del repositorio. Reinicia el proceso tras editar .env.

## Fase 3 · Revisión humana

Desde la raíz en PowerShell:

```powershell
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m playwright install chromium --no-shell
.venv/Scripts/python -m backend.autofill.runner 45 --smoke
```

En WSL2 usa .venv-linux/bin/python con WSLg y playwright install --with-deps chromium --no-shell.
La prueba requiere una URL activa en SQLite. Abre Chromium visible en un perfil temporal,
carga la página, desconecta la red del contexto y escribe datos ficticios. Omite el PDF y el LLM,
verifica campos y cierra la ventana.

Para la revisión real sustituye ID por un número con estado ready_for_review:

```powershell
.venv/Scripts/python -m backend.autofill.runner ID
```

Usa una sesión a la vez. El perfil persistente está en CHROME_PROFILE_DIR. El sitio puede
guardar datos y subir el PDF al adjuntarlo antes del envío. El modelo recibe las preguntas
personalizadas pendientes y contexto profesional. Solo puede elegir claves de respuestas
preexistentes. Revisa cada campo, incluidos autocompletados, listas y preguntas sin marcar.
El resaltado por palabras clave puede omitir etiquetas desconocidas. Los controles personalizados
no compatibles, formularios incrustados en otros dominios y CAPTCHA requieren intervención manual.
Solo se admiten enlaces directos de los ATS. El programa no pulsa Submit ni actualiza el estado.
Cierra la pestaña cuando termines. El teléfono pendiente en el perfil se deja vacío.

## Fase 4 · Dashboard local

Usa Python 3.12+, Node.js 24 y npm. Conserva el perfil y la clave del proyecto.
Para una instalación nueva completa primero las fases anteriores, incluyendo el perfil,
la instalación de Chromium y un compilador LaTeX. No publiques estos servidores en la red.

### Windows PowerShell

En una terminal desde la raíz:

```powershell
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m backend.api
```

En otra terminal desde la raíz:

```powershell
Set-Location web
npm ci
npm run build
npm start
```

### WSL2

Con WSLg, Node 24 y Python 3.12+ instalados, usa la misma distribución para los dos procesos.
Mantén entornos separados de Windows. En la raíz de una copia en el sistema de archivos Linux:

```bash
python3 -m venv .venv-linux
.venv-linux/bin/python -m pip install -r requirements.txt
.venv-linux/bin/python -m playwright install --with-deps chromium --no-shell
.venv-linux/bin/python -m backend.api
```

Abre otra terminal en esa raíz:

```bash
cd web
npm ci
npm run build
npm start
```

Abre http://127.0.0.1:3000 y consulta http://127.0.0.1:8000/docs para ver la API.
Usa Ctrl+C en cada proceso para detenerlo. Para desarrollo usa npm run dev en lugar
de build y start. Al cambiar NEXT_PUBLIC_API_URL recompila la web. Usa una sola instancia
de FastAPI. El registro de actividad se reinicia con el servidor.

Sincronizar consulta todos los portales activos y procesa las ofertas pendientes con el
filtro y DeepSeek. Puede generar cargos por todas las evaluaciones y adaptaciones.
El icono de historial muestra los últimos 200 eventos. POST /sync?limit=1 permite acotar
el número de vacantes que pasan a IA. Los cambios por POST o PUT requieren la cabecera
X-Chamba con valor 1. El backend solo admite los orígenes locales del puerto 3000.

Si no hay listas se muestran las evaluadas o, si tampoco existen, las nuevas.
Las notas en edición se conservan durante la sesión y se guardan en SQLite al omitir
o marcar como enviada. Esta acción solo registra una decisión. El botón de prellenado
requiere una oferta lista, un PDF local y una URL directa admitida. Puede subir datos
al ATS antes de enviar. El envío es exclusivamente manual.

Pruebas desde la raíz en Windows:

```powershell
.venv/Scripts/python -m unittest discover -s tests -v
```

## Fase 5 · Seguimiento y estadísticas

Al reiniciar la API, la siguiente conexión crea la tabla de historial mediante
el esquema habitual. Las candidaturas enviadas con fecha aparecen automáticamente,
incluso si el portal está inactivo. No se infieren etapas anteriores.

1. En Vacantes, marca una postulación como enviada después de enviarla al portal.
2. En Seguimiento, elige la candidatura y registra cada entrevista, respuesta
   o cambio de etapa. Puedes mantener la etapa para añadir una nota.
3. Indica una acción y una fecha para encontrarla en Hoy y vencidas. Para
   completarla, borra ambos campos y guarda. Al cerrar la candidatura se
   retiran los pendientes de la lista y se conserva el historial.

El periodo aplica a la fecha de envío. Los filtros de etapa y búsqueda solo
afectan a la lista. Las tasas usan candidaturas únicas sobre los envíos del
periodo. La primera respuesta incluye rechazos, entrevistas y ofertas, y se
mide al registrar el evento. Registra cada entrevista aunque luego haya oferta.
El identificador de selección compara los IDs ordenados de logros del CV
generado. No identifica cambios de formato ni archivos externos.

- GET /applications devuelve candidaturas e historial en orden descendente.
- POST /applications/{id}/events requiere X-Chamba igual a 1 y un JSON con
  stage y revision (ID del evento más reciente o 0 al inicio). Envía también
  next_action y due para mantener un pendiente. Una revisión obsoleta devuelve 409.

Pruebas aisladas con Python y Node 24:

    python -m unittest discover -s tests -p test_tracking.py
    node --test tests/metrics.test.mjs

## Fase 6 · Afinidad, requisitos críticos y prioridad

La afinidad técnica se mantiene en 100 puntos (40 stack, 25 sistemas,
20 alcance y 15 extras). El filtro Decisión separa cuatro resultados.

- **Con impedimentos**. Restricción geográfica incompatible o brecha crítica.
- **Revisión necesaria**. Ubicación incierta, análisis anterior sin matriz o
  requisito obligatorio o contractual sin verificar.
- **Bajo el umbral**. Afinidad menor al máximo entre 75 y el mínimo configurado.
- **Apta para preparar CV**. Supera las comprobaciones anteriores. Siguen
  aplicándose las reglas de duplicados y revisión humana.

La matriz distingue requisitos obligatorios, contractuales, deseables y
aprendibles. Las alternativas se solicitan como un único requisito. Una
coincidencia o equivalencia requiere una cita localizada en el anuncio y al
menos un ID de logro verificado. El código comprueba la existencia de las
referencias. La relevancia semántica y la extracción de requisitos dependen
del modelo y conviene revisarlas. Las brechas críticas explícitas también
bloquean aunque no figuren en la matriz. Los opcionales afectan la cobertura
sin bloquear por sí solos.

La prioridad ordena las vacantes aptas por 70% de afinidad, 20% de cobertura
de requisitos no contractuales y hasta 10 puntos por antigüedad (10 antes de
24 h, 7 antes de 72 h, 4 antes de 7 días y 0 después). Se usa publicación o,
si falta o es inválida, detección. No es una probabilidad de contratación.

Los análisis previos no se vuelven a enviar al modelo automáticamente.
En Análisis, «Reevaluar en el próximo ciclo» devuelve una vacante evaluada
o lista a la cola de nuevas. Retira el análisis y oculta el PDF anterior hasta
que se genere otro. No permite modificar candidaturas enviadas. Los PDF
ya preparados no se regeneran de forma retroactiva.

Pruebas locales sin cargar configuración:

    python -m unittest discover -s tests -p test_assessment.py

## Fase 7 · Optimización y validación de CV

En **CV y respuestas** se muestra el informe de cada nuevo PDF. La selección
prioriza logros verificados relevantes, recupera evidencia obligatoria omitida
por el modelo y protege al menos un logro por requisito crítico al recortar.
Se conserva el texto original de cada logro. Hay hasta tres compilaciones.

Antes de publicar el archivo se comprueban con pypdf la página única, el
orden de secciones y logros, la presencia de habilidades, correo y enlaces
de cabecera, posibles duplicados, marcadores y algunos errores de codificación.
La matriz asocia requisitos con identificadores de logros legibles. La cobertura
depende del análisis de la fase 6. El informe no almacena el texto extraído.

Si falla la validación, la vacante permanece en Evaluadas con la indicación
**Revisar CV**. No se publica el archivo ni se repite automáticamente su
preparación. Corrige el origen del problema y usa **Análisis → Reevaluar en
el próximo ciclo** para solicitar una nueva evaluación y preparación.
Las sugerencias de claridad, métricas y redacción son orientativas. No agregues
resultados que no puedas verificar. La revisión lingüística usa reglas simples.
No se comprueba en línea el destino de los enlaces ni se simula un ATS externo.

La huella SHA-256 identifica el archivo generado. Se muestra abreviada en
Seguimiento y se comprueba al acceder al PDF y antes del prellenado.
No acredita qué archivo se envió fuera de la aplicación. Los CV anteriores
siguen disponibles sin informe hasta que se regeneren.

Pruebas sintéticas desde la raíz del proyecto:

    python -m unittest discover -s tests -p test_cv_quality.py

La prueba de compilación usa Tectonic con su caché local y sin descargas.
Se omite si el ejecutable no está instalado.

## Fase 8 · Hoy

La pantalla inicial reúne vacantes y seguimientos. La fecha se calcula en
la zona horaria del navegador. Mientras la pantalla esté visible se vuelve
a consultar la API local cada cinco minutos y al recuperar la visibilidad.
Esta actualización no inicia sincronizaciones con portales ni llama al modelo.

- **Aplicar hoy** muestra CV listos con decisión apta. Ordena por prioridad
  de la fase 6, afinidad y fecha. El filtro de alta afinidad exige 85 puntos.
- **Últimas 24 h** usa publicación o, si falta o es futura, detección.
  Incluye vacantes sin evaluar. Puede coincidir con las demás secciones.
- **Por revisar** incluye CV con errores y requisitos pendientes.
- **Oportunidades de crecimiento** incluye afinidad desde 55 por debajo del
  umbral de preparación y sin impedimentos conocidos.
- **En preparación** agrupa vacantes nuevas o pendientes de CV.

Selecciona una vacante para abrir su análisis. Los envíos, descartes, omisiones
e impedimentos conocidos quedan fuera de estas listas.

La agenda prioriza vencidos y acciones de hoy. También muestra los siete días
siguientes, fechas posteriores y pendientes sin fecha. Abre la candidatura para
editar la acción. Completar y mover a mañana registran un evento sin cambiar
la etapa. Los cierres quedan fuera de la agenda.

Tras siete días naturales desde un envío sin eventos se sugiere revisar si
conviene contactar al reclutador. Descartar solo retira esa sugerencia.
No se envían correos, mensajes ni postulaciones automáticas.

Pruebas con datos ficticios y Node 24:

    node --test tests/agenda.test.mjs tests/metrics.test.mjs

## Fase 9 · Práctica de entrevistas

En **Seguimiento**, selecciona una candidatura y pulsa **Preparar entrevista**.
La práctica se abre bajo el puesto. No modifica la etapa ni envía mensajes.

- Revisa el extracto del anuncio, las competencias y las referencias al CV
  generado. Las referencias cruzan los IDs del informe y la evaluación.
- Practica en español o inglés. La etapa técnica comienza con los retos
  técnicos y la final con preguntas conductuales. Las demás comienzan con
  la presentación. Hay ejercicios por especialidad y casos para comprobar
  la solución. Los enunciados se alternan de idioma y las guías están en español.
- Para preguntas conductuales organiza un ejemplo real en situación, tarea,
  acción y resultado. Abre la guía para autoevaluarte y marca cada pregunta
  como lista o pendiente de repaso.
- Revisa las preguntas para el entrevistador antes de cerrar la sesión.

El navegador selecciona plantillas locales según la vacante y su evaluación.
El endpoint GET /applications/{id}/interview proporciona un extracto del
anuncio y requisitos técnicos. No carga el perfil ni el PDF. No hay consultas
al modelo ni búsquedas externas. Las preguntas son de práctica. No se ejecuta
código ni se califica automáticamente la respuesta.

Los borradores y las marcas de repaso existen solo en memoria. Se pierden al
ocultar la práctica, cambiar de candidatura, guardar una actualización,
salir de Seguimiento o recargar la página.

Pruebas con datos ficticios:

    python -m unittest discover -s tests -p test_interview.py
    node --test tests/preparation.test.mjs

## Fase 10 · Brechas profesionales

En **Brechas** filtra por especialidad, antigüedad, afinidad y requisitos
obligatorios. Se utilizan las vacantes de la cola evaluadas o listas, con
ubicación confirmada o probable y al menos un requisito no contractual con
cita verificada. La antigüedad usa publicación y, si falta o es futura, detección.
Los análisis anteriores sin citas requieren reevaluación para participar.

La tabla muestra demanda, faltantes y ausencia de evidencia. Cada competencia
cuenta una vez por vacante. Se normalizan algunos alias exactos sin dividir
alternativas. Se ordena por suma de pesos. Un faltante obligatorio pesa 8,
un obligatorio sin evidencia 4, un faltante opcional 2 y un opcional sin
evidencia 1. En duplicados se conserva el mayor peso. Estos pesos priorizan
el estudio y no alteran la afinidad ni estiman probabilidades de contratación.

Selecciona una competencia para ver citas, abrir anuncios, explorar brechas
que coinciden y consultar ideas de práctica. Las ideas son plantillas locales.
Usa **Simular esta mejora** en varias competencias para estimar cuántas
vacantes bloqueadas o pendientes de revisión quedarían libres de impedimentos
si pudieras demostrar esos requisitos. Se mantienen el puntaje, el umbral y
la elegibilidad actuales. Se excluyen impedimentos contractuales o sin
correspondencia. La simulación se descarta al cambiar filtros de la muestra
o salir de la vista. No modifica el perfil ni vuelve a evaluar vacantes.

Pruebas con vacantes ficticias:

    node --test tests/gaps.test.mjs

## Fase 11 · Aprendizaje por resultados

En **Hoy → Aprendizaje por resultados** selecciona especialidad, portal o
banda de afinidad. Compara los últimos 90, 180 o 365 días o todo el historial.
Activa **Ajustar el orden de Aplicar hoy** para probar una sola dimensión a la
vez. Se recuerda la preferencia en la sesión de la pestaña. Cambiar el periodo
o la dimensión desactiva el ajuste. Si faltan datos se conserva el orden base.

El informe local GET /learning?days=180 se recalcula a partir de los envíos y
los eventos registrados hasta la consulta. No lee notas, motivos, PDFs ni el
perfil. Los envíos nuevos conservan portal, especialidad y puntaje en
application_features. Para registros previos sin esa captura se usan los
datos disponibles, que pudieron cambiar. La tabla se crea automáticamente.

- Se esperan 14 días desde el envío para incluir cualquier resultado. Se
  excluyen retiros sin entrevista ni oferta. Un envío sin noticias pasado
  ese plazo sigue en el denominador y puede actualizarse después.
- Una candidatura cuenta como máximo una vez por hito. Las respuestas
  incluyen rechazos y las ofertas incluyen contrataciones. Solo las etapas
  de entrevista explícitas cuentan para la conversión a entrevista.
- El ajuste compara cada grupo contra el resto clasificado. Se requieren
  12 envíos en cada lado y al menos 3 candidaturas con entrevista u oferta
  entre ambos. Cada candidatura aporta 2 puntos por oferta, 1 por entrevista
  sin oferta o 0 en otro caso. Con m igual al tamaño del grupo menor, se
  multiplica la diferencia de promedios por 20 × m / (m + 12), se redondea
  y se limita a ±5. La prioridad visible se mantiene entre 0 y 100.
- Los pesos y plazos son heurísticos. El historial puede reflejar cambios
  de mercado, selección de vacantes o registros incompletos. No se entrena
  un modelo externo ni se alteran afinidades, requisitos, CV o envíos.

Pruebas aisladas con historiales ficticios:

    python -m unittest discover -s tests -p test_learning.py
    node --test tests/outcomes.test.mjs

## Fase 13 · Revisión manual, privacidad e historial

### Resolver un requisito pendiente

En **Vacantes → Evaluadas → Análisis → Revisión manual e historial** abre el
requisito, elige una decisión y escribe un motivo sin incluir datos privados.
Las condiciones de horario, disponibilidad, idioma obligatorio y autorización
requieren confirmación explícita. No se infieren de logros ni se exigen como
bullets del CV. Para confirmar una exigencia técnica indica el ID de un
logro verificado en el perfil. La existencia del ID se valida localmente.
Comprueba tú la correspondencia con el requisito.

Solo se pueden modificar requisitos críticos con cita verificada en vacantes
evaluadas. La revisión se asocia a la versión del análisis, conserva el motivo
localmente y no elimina otras restricciones. No cambia el puntaje ni el
filtro geográfico. Una pestaña desactualizada recibe 409. En el siguiente
ciclo se podrá preparar el CV si cumple los demás criterios. Una reevaluación
nueva reemplaza el análisis y requiere revisar de nuevo las confirmaciones.
El registro histórico permanece disponible.

### Solicitudes al modelo

Consulta **Datos que recibe el modelo** antes de sincronizar. Cada operación
tiene una lista permitida en backend/pipeline/privacy.py. Evaluación y CV usan
campos profesionales y logros verificados. Se excluyen el bloque personal,
enlaces, nombres de empleadores, respuestas guardadas, notas y motivos de
revisión. El mapeo de formularios solo envía referencias, etiquetas, tipos y
claves disponibles. Los valores se aplican localmente en el formulario.

La sustitución de correos, URLs y posibles teléfonos en el texto libre es
parcial. Revisa tus logros, restricciones y campos libres antes de enviar
contenido al proveedor. Esta medida no garantiza anonimato.

### Copias históricas

Al marcar un nuevo envío, la API conserva en SQLite el anuncio, empresa, ATS,
fechas, análisis, versión del algoritmo, logros, borradores y PDF generado si
está disponible. El PDF se guarda como bytes con huella SHA-256. Si el archivo
disponible contradice la huella de validación se cancela la transacción.
El registro local no certifica qué se entregó a un tercero. No se archivan
las respuestas finales de un portal ajeno.

Abre **Seguimiento → Ver copia de la postulación**. La sincronización deja
intactas las vacantes enviadas y las entrevistas usan la copia histórica
cuando existe. Los envíos anteriores sin copia conservan la información
disponible. No se reconstruyen documentos perdidos. Las notas siguen siendo
editables por separado.

El esquema se amplía al conectar. El archivo SQLite puede crecer por los
PDF y contiene información privada sin cifrado adicional. Protege también
sus copias de seguridad. No lo incluyas en la edición pública.

Pruebas sintéticas independientes de la configuración:

    python -m unittest discover -s tests -p test_phase13.py

## Fase 14 · Vigencia y auditoría de descartes

Desde **Vacantes → Análisis → Revalidar ahora** consulta nuevamente la fuente
pública de la vacante. También puedes registrar manualmente un anuncio cerrado
o vencido. El prellenado normal vuelve a consultar la fuente antes de abrir
el navegador. Si el anuncio cambió, la evaluación queda pendiente y se
requiere un nuevo ciclo. La revalidación individual no llama al modelo.
Abrir el enlace del anuncio manualmente y registrar un envío son operaciones
independientes del prellenado.

| Estado | Interpretación |
| --- | --- |
| Activa | La fuente devolvió el identificador de la oferta. |
| Sin confirmar | Sin comprobar, ausente por primera vez o fuente parcial. |
| Consulta fallida | Error de conexión, respuesta HTTP o formato inesperado. |
| Cerrada | Cierre manual o probable tras dos ausencias separadas por seis horas o más. |
| Vencida | Vencimiento registrado manualmente. |

Se tratan como inventarios completos los resultados de Greenhouse, Lever y
Workable. Ashby y SmartRecruiters pasan por filtros. Las fuentes agregadas
también son parciales. Una ausencia en fuentes parciales nunca basta para
inferir un cierre. Si una oferta agregada no se vuelve a observar en 24 horas,
el siguiente ciclo la deja pendiente de confirmación. Un error no cuenta
como ausencia. La reaparición revierte cierres inferidos. Un cierre o
vencimiento manual requiere una revalidación individual positiva para reabrir.

La aplicación registra la fecha de consulta, la última observación positiva y
la fecha de cierre conocida o inferida. Se conservan las candidaturas enviadas.
Las vacantes sin confirmar o con fallo se separan en **Hoy → Por revisar**.
Las cerradas y vencidas quedan fuera de la agenda y del análisis de brechas.

### Revisar un posible falso negativo

Abre **Vacantes → Auditar descartes**. Busca el puesto, lee su anuncio y
revisa la causa. Para recuperar se requiere una confirmación positiva de las
últimas 24 horas. La excepción solo aplica al motivo indicado y a esa versión
del anuncio. Si cambia el contenido, caduca. El siguiente ciclo ejecuta las
demás reglas, la evaluación técnica y las comprobaciones de elegibilidad.

Se pueden revisar descartes por antigüedad, republicación, bolsa de talento,
tipo de puesto, entrenamiento de IA y límite de consultora. Los bloqueos
explícitos, las restricciones geográficas y los duplicados no admiten una
excepción desde este panel.

La lista corresponde a registros guardados en SQLite. No reconstruye ofertas
que nunca se importaron. Los contadores históricos registran movimientos
desde la instalación de la fase, no personas ni vacantes únicas. La interfaz
muestra los últimos 100 movimientos. Las tablas se crean al conectar.

Pruebas con fuentes simuladas y bases sintéticas:

    python -m unittest discover -s tests -p test_phase14.py
    node --test tests/agenda.test.mjs

## Fase 15 · Red profesional, referencias y canales

En **Red → Nuevo contacto** registra un alias, empresa objetivo, tipo de
relación y, si lo necesitas, cargo, próxima acción y fecha. Busca por alias,
empresa o cargo. Los pendientes de hoy y vencidos aparecen en **Hoy → Red
profesional**. Abre el contacto y pulsa **Completar pendiente** para registrar
la acción en el historial y retirar el recordatorio.

1. Elige una vacante relacionada o una conversación general. Guarda una nota
   para registrar un primer contacto, conversación, respuesta o reunión.
   Cada contacto tiene un pendiente actual, independiente del de la candidatura.
2. Abre **Preparar mensaje** y elige presentación, solicitud de referencia,
   seguimiento o agradecimiento. Selecciona español o inglés, añade contexto
   verificable y edita el texto antes de copiarlo. El borrador solo existe en
   memoria. Copiar no envía mensajes ni registra una conversación.
3. Abre **Canal de contratación y referencia** desde Red, el análisis de la
   vacante o Seguimiento. Registra un canal principal, un contacto opcional
   y el estado de la referencia. El vínculo se guarda al pulsar Guardar canal.
   Puedes hacerlo antes o después de registrar el envío.
4. En **Seguimiento → Comparar resultados y ver cómo se calculan**, agrupa
   por canal. El periodo usa la fecha de envío. Cada candidatura cuenta una
   vez por canal y las tasas de entrevista y oferta usan sus envíos como
   denominador. Las respuestas incluyen rechazos. Las muestras pequeñas
   y los envíos recientes requieren cautela.

El portal ATS y el canal son independientes. Una referencia solicitada no
se considera confirmada. Una referencia confirmada puede acompañar otro
canal de origen. El canal Referencia interna exige confirmación. Los envíos
previos quedan sin registrar hasta que el usuario indique su canal. Al
corregirlo, el informe usa la clasificación actual sin alterar el historial
de etapas ni la copia original. No cambia automáticamente la prioridad.

Los contactos y eventos quedan en la base SQLite local, sin cifrado adicional.
No se importan agendas, no se envían datos de la red al modelo ni se contacta
a terceros. Evita datos sensibles en notas y alias. Eliminar un contacto
borra sus interacciones y desvincula sus vacantes. Conserva canales, estados
de referencia y candidaturas. Las revisiones evitan sobrescribir una edición
desde otra pestaña. El esquema se amplía al abrir la base desde el backend.

Pruebas aisladas con datos sintéticos:

    python -m unittest discover -s tests -p test_phase15.py
    node --test tests/connections.test.mjs

## Fase 16 · Posicionamiento profesional por especialidad

En **Vacantes → Análisis → Enfoque de la candidatura** revisa la sugerencia
del scoring o elige otra especialidad para esa vacante.

| Especialidad | Enfoque del CV y los borradores |
| --- | --- |
| AI Systems | Inferencia, evaluación, recuperación de información, calidad, costo y latencia |
| Backend y Full Stack | APIs, persistencia, fiabilidad, interfaces y rendimiento bajo carga |
| Graphics y GPU | Renderizado, shaders, memoria, cómputo paralelo y tiempo por cuadro |

La selección automática se usa en el primer ciclo. Cambiar la especialidad
en una vacante evaluada o lista conserva la afinidad, los requisitos y las
revisiones. Se guarda la sugerencia inicial. El CV y los borradores anteriores
dejan de estar disponibles hasta que el siguiente ciclo prepare la nueva
versión si se cumplen los criterios. Un CV anterior a esta fase puede
actualizarse con el mismo enfoque. Una reevaluación completa del anuncio
vuelve a inferir la especialidad. Los envíos históricos no son editables.

El enfoque orienta la selección del modelo y la priorización local. El perfil
maestro se mantiene intacto. La evidencia obligatoria tiene prioridad sobre la
especialidad. El titular y el resumen en inglés se recalculan en cada intento
de compilación. Para citar una tecnología en el resumen se requiere una
coincidencia textual en una habilidad seleccionada y un logro verificado
que siga en el CV. Se verifican el titular y el resumen en el PDF. Estas
coincidencias no prueban profundidad de experiencia ni uso en producción.
Comprueba la pertinencia del resultado antes de usarlo.

- **CV y respuestas** muestra el enfoque, la presentación en inglés y
  español, y los identificadores de respaldo. El cambio de idioma no
  traduce el PDF.
- **Red** reutiliza la presentación en los borradores de primer contacto y
  solicitud de referencia cuando eliges una vacante con CV posicionado.
  Puedes sustituirla por tu propio texto. No se envían mensajes.
- **Seguimiento → Preparar entrevista** recupera la presentación y una
  pregunta de práctica en la sección de presentación de la candidatura.
  El informe queda en la copia histórica al registrar el envío.

Pruebas con datos ficticios. La prueba de PDF usa la caché de Tectonic sin
descargas y se omite cuando no está instalado.

    python -m unittest discover -s tests -p test_phase16.py
    node --test tests/connections.test.mjs

## Fase 17 · CV y preguntas del formulario

En **CV y respuestas**, los PDF nuevos incluyen una evaluación editorial orientativa sobre 100 puntos. La afinidad usa la cobertura de requisitos (25). Los logros se revisan por impacto (25), responsabilidad (15), método técnico (15), redacción en inglés (10) y lectura (10). Sin requisitos evaluables se omite el total. La evaluación no modifica el score de la vacante ni estima probabilidades de contratación. Los ajustes de redacción se aplican a una copia antes de compilar y validar el PDF.

1. Abre una vacante lista para revisión. Pulsa **Consultar formulario público** para consultar Greenhouse o intentar abrir la página pública de Lever o Ashby con Chromium. Los formularios dinámicos, con autenticación o de otros portales pueden requerir que pegues la pregunta.
2. Elige una pregunta profesional de texto libre. Comprueba el idioma y los límites del portal. Evita incluir información personal o confidencial. El filtro de campos sensibles es heurístico.
3. **Generar borrador con IA** comparte con el modelo configurado la pregunta seleccionada, idioma, límites, contexto del puesto y empresa, enfoque profesional, restricciones y logros verificados seleccionados. La sincronización ya no prepara dos respuestas genéricas.
4. Contrasta el texto con el CV y los identificadores de evidencia. Corrige cualquier interpretación imprecisa. Si faltan hechos, responde directamente en el portal. Se comprueban identificadores y cifras, pero la verificación automática no garantiza la exactitud de cada afirmación.
5. Guarda la respuesta revisada localmente y cópiala al formulario. No se rellena ni envía automáticamente. Regenerar una candidatura pendiente puede sustituir sus respuestas. Las candidaturas enviadas mantienen su historial.

Prueba sintética con el modelo y la base de datos aislados.

    python -m unittest discover -s tests -p test_phase17.py

## Fase 18 · Revisión final de candidaturas

En una vacante lista para revisar, guarda las respuestas y abre **Revisión final**. La comprobación se ejecuta localmente y no consulta el portal ni llama al modelo. Para actualizar las preguntas, usa **Consultar formulario público** en **CV y respuestas**. El inventario local conserva huellas de las preguntas profesionales, sus límites y la marca de obligatoriedad, sin almacenar los valores del formulario.

- **Errores** impiden el prellenado. Incluyen vacantes cerradas, requisitos críticos sin resolver, PDF modificado, evidencia ausente, cifras sin respaldo y respuestas revisadas que exceden el límite. Los CV anteriores a la fase 17 necesitan regenerarse si carecen de huellas de los logros.
- **Avisos** requieren comprobación humana. Incluyen posibles discrepancias de empresa, idioma, tecnología o dirección del resultado, respuestas repetidas y preguntas pendientes. La cobertura se limita a las preguntas profesionales detectadas en la última consulta guardada. Los avisos de texto usan reglas heurísticas.
- **Confirmación** habilita el prellenado para la versión revisada. Si cambia el contenido, vuelve a revisar. El prellenado revalida la vigencia y comprueba la versión antes de completar campos. Comprueba también los datos que introduzcas directamente en el portal.

El envío sigue siendo manual. **Marcar como enviada** registra localmente una postulación ya realizada, incluso si se hizo fuera de la aplicación.

    python -m unittest discover -s tests -p test_phase18.py

## Fase 19 · Evidencia profesional y proyectos públicos

Abre **Proyectos** en una vacante pendiente. El catálogo local empieza vacío y se comparte entre vacantes. Registra una contribución propia, tecnologías, especialidades y enlaces HTTPS públicos a repositorios, demos, arquitectura, benchmarks, casos de estudio, contribuciones o pruebas. Confirma que cada recurso se abre sin sesión y omite información privada. La aplicación valida el formato sin visitar las URL ni enviarlas al modelo.

Los IDs opcionales permiten vincular logros verificados presentes en el informe del CV con los requisitos que los citan. Esta asociación la declara el usuario. Una coincidencia de tecnología por sí sola no acredita experiencia. No cambia la afinidad, las brechas ni la elegibilidad.

**Proponer selección complementaria** selecciona hasta tres proyectos que añaden cobertura de requisitos, logros o tecnologías del anuncio. Prioriza requisitos obligatorios y evidencia coincidente. La especialidad ayuda a ordenar empates. Revisa y guarda la selección por vacante. **Copiar presentación con enlaces** genera texto para compartir manualmente. No inserta enlaces en el PDF ni en formularios.

Si cambia la vacante, el análisis o un proyecto vinculado, vuelve a confirmar o limpia la selección antes del prellenado. Al registrar el envío se archiva la selección vigente. Las ediciones o eliminaciones posteriores del catálogo no modifican ese historial.

    python -m unittest discover -s tests -p test_phase19.py

## Fase 20 · Competitividad y prioridad estratégica

En **Hoy → Aplicar hoy**, el selector permite alternar entre prioridad estratégica (predeterminada) y prioridad base. En **Análisis** se explica el resultado y se propone una acción. La estrategia solo ordena candidaturas activas listas para revisión. No cambia el score técnico, la elegibilidad ni las decisiones sobre requisitos. Una selección de proyectos desactualizada pasa a revisión.

La competitividad mide evidencia disponible sobre 100 puntos. No estima la probabilidad de conseguir el puesto ni conoce el nivel de otros postulantes.

| Componente | Máximo | Criterio |
| --- | ---: | --- |
| Requisitos con respaldo | 45 | Cumplidos o equivalentes con IDs de evidencia |
| Nivel y responsabilidades | 20 | Evaluación de alcance y seniority del análisis |
| Logros visibles | 20 | Requisitos respaldados por logros presentes en el informe del CV |
| Proyectos vinculados | 15 | Requisitos respaldados por esos mismos logros en proyectos seleccionados |

Para las tres coberturas se pondera cada requisito obligatorio con 3, preferido con 2 y aprendible con 1. Se excluyen los contractuales, que se comprueban por separado. Cada requisito cuenta una sola vez por componente. Si no hay requisitos técnicos o falta el nivel se conserva la prioridad base sin inventar un valor de competitividad.

La prioridad estratégica redondea el 60 % de la prioridad base (afinidad, cobertura y antigüedad) más el 40 % de la competitividad. Una referencia confirmada suma 5 puntos. En ausencia de esa confirmación, un canal entrante o de reclutador suma 2. Una ubicación probable en lugar de confirmada resta 3. Se limita el total a 0–100. El aprendizaje opcional por resultados se aplica una sola vez al final en Hoy. Los pesos son heurísticos y no están calibrados con resultados personales.

El cálculo local utiliza el estado del canal sin cargar contactos ni notas. Los proyectos se asocian mediante IDs declarados por el usuario. La revisión final sigue siendo necesaria para comprobar el PDF y los datos vigentes.

    python -m unittest discover -s tests -p test_phase20.py
    node --test tests/agenda.test.mjs tests/outcomes.test.mjs

## Fase 21 · Narrativa profesional por vacante

En **Análisis → Enfoque de la candidatura → Narrativa del CV** elige el criterio para ordenar los logros verificados, destacar herramientas y construir el titular y el resumen en inglés. La presentación también está disponible en español.

- **Automático** equilibra acción, método y resultados.
- **Impacto** da preferencia a señales de resultados medibles.
- **Profundidad técnica** prioriza métodos y herramientas presentes en las habilidades seleccionadas.

El motor local conserva la prioridad de los requisitos obligatorios. Recalcula la presentación tras cada recorte del PDF. El desglose muestra el ID del logro principal, su tema y sus requisitos vinculados. Si la evidencia es limitada, dos modos pueden producir el mismo resultado. No se generan cifras nuevas. Solo se reformulan métricas cuando se reconoce la oración completa con una acción, un objeto y una herramienta conocidos. Revisa la interpretación y la traducción antes de compartirlas.

Al confirmar un cambio en una candidatura lista, se retiran el CV y las respuestas guardadas de esa candidatura. El siguiente ciclo prepara el PDF si sigue siendo apta. Revisa de nuevo los proyectos y prepara las respuestas. La afinidad se mantiene. Las candidaturas enviadas conservan su versión archivada.

    python -m unittest discover -s tests -p test_phase21.py

## Fase 22 · Coherencia de afirmaciones y evidencias

En **CV y respuestas**, usa **Contrastar con evidencia local** para analizar la respuesta editada sin guardarla. Se usan únicamente los IDs citados que siguen verificados y presentes en la selección del CV. El borrador generado muestra los hallazgos iniciales. La edición invalida el resultado anterior y el servidor vuelve a comprobar el texto al guardar.

- **Errores**. El guardado se bloquea si las reglas detectan cifras sin respaldo, intercambio de métricas, unidades incompatibles, dirección opuesta, cambio de límite o atribuciones como liderazgo, autoría exclusiva y uso en producción sin apoyo en la evidencia. Se puede corregir el texto sin perder la versión guardada.
- **Avisos**. Revisa las herramientas ausentes o atribuidas a otro logro, el trabajo colectivo y las cantidades de contexto ambiguo. Los avisos permiten confirmación manual.
- **CV y presentación**. Se comprueban el resumen y las presentaciones en inglés y español. Cuando existe un logro principal, las cifras se contrastan con ese logro. Una contradicción impide publicar el PDF y aparece en su informe.
- **Revisión final**. Se repiten las comprobaciones de las respuestas revisadas y de las presentaciones. Las contribuciones de los proyectos públicos se contrastan con los logros vinculados y solo producen avisos, ya que pueden documentar trabajo adicional.

Por ejemplo, si el logro registra una reducción del 30 % en latencia y del 15 % en memoria, atribuir el 30 % a memoria se marca como error. El motor usa patrones locales en español e inglés. No consulta servicios externos ni visita repositorios. No certifica la veracidad de las fuentes y puede interpretar mal frases complejas, conversiones, traducciones o varias mediciones en una oración.

    python -m unittest discover -s tests -p test_phase22.py

## Fase 23 · Conversiones y comparación de estrategias

En **Seguimiento → Conversiones por etapa**, elige el periodo de envío. El panel usa el periodo completo, sin los filtros de búsqueda o estado de la lista de candidaturas. Por defecto excluye los envíos con menos de 14 días para darles tiempo de recibir respuesta. Desmarca esa opción para incluirlos. La mediana usa la fecha de registro de la primera respuesta, incluidos rechazos, solo entre candidaturas con respuesta.

Registra **Respuesta positiva** cuando exista interés explícito. Usa **Respuesta sin clasificar** si aún no puedes determinarlo. Una entrevista, oferta o contratación implica interés positivo. Una contratación implica oferta. Los rechazos por sí solos no cuentan como interés y tampoco se deducen entrevistas sin registrar. Cada hito se cuenta una vez por envío. Las transiciones requieren que ambos hitos se hayan alcanzado en orden. El primer rechazo se atribuye al hito más avanzado registrado hasta entonces. Las retiradas permanecen en el denominador.

En **Comparar estrategias**, elige una dimensión y un resultado. Las tasas usan todos los envíos incluidos del grupo. La diferencia A menos B se expresa en puntos porcentuales. Cada tasa muestra su intervalo de Wilson del 95 %. Las muestras de menos de 12 envíos se marcan como pequeñas. Las comparaciones son observacionales, no prueban causalidad y no cambian automáticamente el orden de las vacantes.

La estrategia queda registrada al marcar el envío. Se conservan canal, referencia, modo narrativo del PDF archivado, presencia de proyectos vinculados y respuestas revisadas, y tiempo desde la publicación hasta el registro. También se aprovechan la especialidad, portal, banda de afinidad y huella abreviada del PDF ya conservados. La selección local no garantiza que se compartieran estos materiales. Los envíos antiguos sin metadatos se agrupan como **Sin registrar** y quedan fuera de la comparación A/B. Editar posteriormente el canal no cambia la estrategia histórica.

El endpoint local GET /conversions devuelve agregados. Solo consulta fechas, etapas, categorías y huellas de versión. No requiere notas, contactos, contenido de PDF, textos de respuestas ni llamadas a modelos.

    python -m unittest discover -s tests -p test_phase23.py
