# Feature Phases & ATS Notes

Detailed operational notes moved out of the root [README.md](../README.md) in chronological order.
ATS 5 and ATS 6.0 notes remain in Spanish as originally authored.

---

## Phase 7 · Local automation

The scheduler is off by default. To enable it, set these variables in the local `.env` and restart
one instance of `python -m backend.api`. Keep the API running. The browser may be closed.
Use a single API worker per database. No Windows service or startup task is installed.

```dotenv
AUTOMATION_ENABLED=true
AUTOMATION_SEARCH_HOURS=6
AUTOMATION_GMAIL_MINUTES=0
AUTOMATION_CALENDAR_MINUTES=0
AUTOMATION_DAILY_HOUR=8
AUTOMATION_BACKUP=true
```

Zero disables each periodic integration. Searches collect postings and apply the local prefilter.
They never request AI scores, generate CVs or submit forms. Once Gmail is connected as described
below, set `AUTOMATION_GMAIL_MINUTES=30` and disable the optional browser timer to avoid duplicate
checks. The same read-only scan and manual review rules apply.

For Calendar, enable the Google Calendar API and create a separate desktop OAuth client. Add your
account as a test user if needed. Save the downloaded credentials to `data/calendar-client.json`
(next to the database) and run `python -m backend.gmail --calendar`. This creates a separate
`calendar-token.json`. Keep both files private. Set `AUTOMATION_CALENDAR_MINUTES=30` and restart.
The [events list](https://developers.google.com/workspace/calendar/api/v3/reference/events/list)
uses only `calendar.events.readonly` for the primary calendar. Interview keywords in English and
Spanish identify possible timed interviews over 30 days. Cancelled and declined events are excluded.
Only an event ID hash, start time and optional unambiguous job link are retained. Verify matches in
Calendar. Stages and communications remain manual. A failed refresh preserves the last successful list.

**Hoy → Automatización local** shows the daily snapshot, upcoming interviews and next runs.
Errors appear in the app and API log. **Registro de actividad** retains the execution history.
The scheduler checks every 15 seconds, waits for active work, and runs one task at a time.
Periodic jobs start when first enabled. The summary and backup run daily at the configured local
hour, catching up once after downtime. Regular failures wait for the next scheduled cycle.
An interrupted automatic run gets one retry after five minutes on restart. Manual tasks are never
replayed. Existing due times survive restarts. New intervals apply after the next execution.

Automatic backups retain the seven most recent generated ZIP files under `data/backups/`.
The archive uses the manual backup format below, with SQLite integrity and ZIP checks. Protect
the folder as private data. Keep a separate copy of the technical evaluation directory and an
off-device backup. OAuth tokens, .env and browser profiles are excluded.

---

## Phase 8 · Dashboard and guided configuration

Open the gear in the header to review profile readiness and sources, then choose the four score cutoffs
and six scheduler options. Saving via the local API writes only the listed non-secret options beside the database
(default `data/jobs.preferences.json`). They take precedence over .env and process environment values
after restarting the API or CLI. Rename that file with the API stopped to resume environment defaults.
The file is separate from SQLite backups. Keys, OAuth tokens and paths stay outside the editor.
The assistant checks local files, without testing provider connections or sending applications.

**Hoy → Balance de búsqueda** groups applications by submission date over 30, 90 or 180 days or all history.
Responses, interviews, offers and hires count recorded outcomes for that cohort. The current queue is
shown separately. Export aggregate counts as CSV or choose **Imprimir / PDF** and save via the browser.
**Mercado** compares annualized median salary midpoints with the preceding equal window for each
currency. Percentage changes require at least five ranges in each window. Local postings can be sparse
and composition can change. Ambiguous units and bare dollar signs remain excluded.
**Brechas** recommends up to three evidence or practice tasks with quoted examples and simulated impact.

The [portfolio demo](portfolio/README.md) includes the dashboard, reports and learning plan.
Run `python benchmark.py` inside `portfolio` to reproduce the [published local measurements](portfolio/docs/evaluation.md#microbenchmark).

---

## Phase 9 · Calibration and independent validation

In **Configuración → Automatización** enter the input, cached-input and output rates in USD per million
tokens, input and output ceilings, and daily/monthly USD limits. Use the highest applicable rates for
variable pricing. These are estimates. Empty limits disable that period and zero blocks new calls.
Restart the API after saving. Rates must match the selected provider and model. Alternate models use
their own prices. Credentials are never returned by the preferences API.

**Diagnóstico** offers batches of up to 10, 20, 30 or 47 fresh, compatible legacy assessments.
Check the selection and the reservation before confirming. An interrupted or invalid response stops
the batch. Already committed scores stay saved, previous scores are archived and failed cases retain
their existing analysis. Check output limits after truncation. This operation does not regenerate PDFs.

Use **Calibración → Validación independiente** once before tuning. It freezes up to 120 distinct scored
postings across score bands and regions, excluding hashes in earlier snapshots, the technical set and
tracked AI calls. Old scores are only a baseline. New technical, filter and eligibility samples exclude
the reserved hashes. Keep these cases out of prompt development. A new filter sample distributes its
60 discards across reasons, plus up to 60 accepted examples across companies. Rare reasons are deliberately
overrepresented. Inspect each stratum separately. Eligibility samples balance geographic outcomes.

Use S and N for yes/no and P to skip uncertain cases. Export JSON for label coverage, false discards,
paired comparisons and estimated usage. The export omits posting text. Complete every case for acceptance.
Initial goals are at most 5% false discards among at least 30 reviewed discards, at least 80% precision
and recall on technical or eligibility samples of at least 30, and 80% precision across the first ten ranked
items. A metric drop flags regression. These are descriptive gates, not statistical guarantees.

For an explicitly authorized paid comparison, run the following twice with different run names and
providers on the same frozen validation sample. Both require the configured profile. Use the same limit
and check the number of common cases. The alternate provider requires separate ALT_LLM credentials.
Each invocation can spend money. The commands do not change production scores.

```powershell
python -m backend.evaluation run primary-final --validation --limit 120 --send
python -m backend.evaluation run alternate-final --validation --alternate --limit 120 --send
```

---

## Phase 10 · Professional profile and evidence

Open **Configuración → Editar perfil profesional**. Review contact details, languages, education,
career preferences, skill groups, roles, projects and evidence. Editing an achievement clears its
confirmation and changes its identifier on save so old reviews cannot silently inherit a different
claim. Only confirm work you can substantiate. In a scored job, open **Revisión manual e historial**
to link a verified achievement to a quoted mandatory requirement. Prior scores and PDFs are unchanged.

**Importar** extracts selectable text from local PDF files of up to 5 MB and 12 pages, without OCR.
Common Spanish and English headings allow summary and skills previews. Assign extracted bullets to
their correct role or project, check hyphenation, dates and numbers, and confirm each achievement.
The optional GitHub lookup sends only the chosen public repository name to api.github.com. It uses no
credentials. It can suggest a project name, repository URL and language. The description is displayed
for review and does not become verified evidence.

**Guardar perfil** writes the configured master YAML locally after validation and a revision check.
**Versiones** loads earlier editable fields into a draft. Private form answers stay local and language
answers follow edits to languages. Keep the API on loopback. The profile and version files contain
private contact information. Versions live in the database directory under `<database stem>-profiles`.
Back up this folder separately if you need history in addition to the current master profile.
The editor requires an existing valid master profile. Configure the private file before saving changes.

---

## Phase 10.1 · Multiple mail accounts

The first database open upgrades existing Gmail suggestions in place. The original token and message IDs stay under `primary`. To add Gmail or Google Workspace, run `python -m backend.gmail --account trabajo` in the activated virtual environment. Choose the correct Google account for each new label. Use lowercase ASCII letters, digits, underscores and hyphens, starting with a letter. Additional refresh tokens live under `gmail-accounts/` beside the database. Protect this directory like the original token. Each account has separate consent, read-only access, checks and message history. Calendar remains independent.

Open **Seguimiento → Avisos → Cuentas y direcciones de correo**. Check each account to confirm its address, pause or resume synchronization and register aliases or forwarding addresses you control. Configure forwarding at the provider. Pausing preserves the local history and address choices. Periodic checks share a schedule and skip paused accounts. Limits apply per mailbox. A failed mailbox has its own diagnostic. Aliases and forwarding headers can help distinguish applications at the same company.

Choose defaults for applications, CV and autofill. Social and networking choices are local references. **CV y respuestas → Correo de esta candidatura** overrides those defaults. A job-specific CV or form selection wins over the job application address, followed by the respective global default, global application email and profile email. Changing the CV address requires a new PDF. The final check also binds the form email to the approval. SQLite backups include account addresses, aliases and selections. OAuth credentials are excluded.

---

## Phase 10.2 · Professional inbox

Open **Seguimiento → Avisos → Bandeja profesional** to review pending Gmail messages from all enabled accounts. Filter by account, company, title, contact, classification, interview, recruiter, forwarding or duplicate status. Desktop notifications can include all messages, only interviews, assessments and offers, or none. The daily digest counts pending suggestions once.

Classification uses local English and Spanish rules. Matching checks submission time, company, title and recipient aliases. Unmatched receipts are possible external applications, even when there are no local submissions. Select a submitted application to resolve an ambiguity or dismiss the alert. Linking does not record a stage. Confirm stage changes separately after checking Gmail. Upcoming Calendar interviews appear by linked application. Check the sender before creating a recruiter alias or choosing an existing networking contact.

The index stores local message and thread IDs, account labels, category flags, candidate IDs and hashes for sender and message references. Exact Message-ID copies share a single alert. Gmail thread IDs are scoped by account. References help connect conversations across mailboxes. Missing headers, rewritten forwards or automated senders can cause missed or inaccurate matches. The app retains no subjects, bodies or attachments. Existing suggestions remain available after migration. Newly indexed messages get the extra metadata.

---

## Phase 10.3 · GitHub inventory

Open **Configuración → Inventario de GitHub**. Keep the API on loopback with one worker.
All repository access is read-only. Choose one method, set the corresponding variable in the local
`.env` and restart the API. Never put a token in chat, frontend variables or source control.

* **GitHub App** — Enable [device flow](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)
  and install your app for the selected repositories. Grant read-only Contents and Metadata. Set
  `GITHUB_APP_CLIENT_ID` to the client ID. Click **Autorizar GitHub App**, enter the displayed code
  at [github.com/login/device](https://github.com/login/device) and review the permissions there.
  Tokens remain in server memory for the session. Reauthorize on expiry or restart.
* **Local token** — For unattended use, create a [fine-grained token](https://github.com/settings/personal-access-tokens/new)
  with a short lifetime, selected repositories and read-only Contents and Metadata. Set
  `CHAMBA_GITHUB_TOKEN` and click **Conectar con token local**. Organization approval may be required.
  Disconnecting pauses this process. Remove the variable and revoke the token for permanent removal.

**Explorar repositorios** returns pages of 50 accessible repositories. Only a deliberate selection
enables content analysis. The default is local only. **Sincronizar selección** checks each default
branch and reuses the last successful analysis for an unchanged commit. Enable `AUTOMATION_ENABLED=true`
and set `AUTOMATION_GITHUB_HOURS=24` for an optional daily check. Zero disables this task.
**Excluir** removes the selected project and its local history. A failed sync keeps the last good snapshot.

The inventory uses GitHub's language statistics, tree paths and up to eight small dependency manifests
per revision. It counts matching test and benchmark files without executing them. Attributed commits
are sampled from the latest 100 matching the signed-in author on the default branch. These signals
cannot prove personal ownership, a passing test count or performance. Activity older than 180 days
and changes to linked projects warrant review. Truncated trees are rejected.

The separate `data/jobs.github.sqlite` cache retains repository identifiers, visibility, policy, branch,
commit IDs, derived indicators and change history per GitHub account. It is excluded from Git and normal
SQLite backups. Keep it private. No code, manifest contents, tokens or commit messages are stored there.
Private and internal repositories are local only. Public projects require explicit permission for a draft,
a fresh unauthenticated public lookup in the editor and manual approval. Sync does not modify profile
claims, PDFs, submissions or model inputs. Changing repository visibility never removes previously
approved entries from a profile. Review those manually.

---

## Phase 10.4 · Project selection and evidence review

Open **Proyectos** on a vacancy to see the initial CV selection. A local heuristic scores mandatory matches (30), stack (20), verified evidence (15), domain (10), measurable impact (10), engineering signals (10) and recent activity (5). Up to three projects contribute complementary coverage. Keyword matches never change eligibility. Mandatory evidence can restore additional projects before the one-page checks.

In the profile editor, review repository suggestions and confirm each new achievement before saving. GitHub file counts do not establish passing tests or personal authorship. A changed or missing cached commit suspends linked achievements. Synchronize the inventory to detect upstream changes. Confidential projects and known restricted repositories are omitted from future model inputs and CV selection. Existing PDFs and separately entered links remain unchanged. Mark confidential projects explicitly before disconnecting a repository.

Profile history compares saved sections and changed projects. Diagnostics distinguishes changed scoring inputs from older scores without a profile fingerprint. Changes to contact details alone do not trigger reevaluation. Verify vacancy availability, review the batch budget and confirm before rescoring.

---

## Diagnóstico ATS 5

La vista del CV separa calidad de presentación, ajuste a la oferta, cobertura de todas las palabras obligatorias y aprovechamiento de los términos respaldados por logros. La meta global requiere 90 % literal y 95 % conceptual. Las citas dudosas, menos de tres términos o prioridades pendientes hacen provisional el índice. Comprueba por separado el formulario, la residencia y los permisos de trabajo.

El ajuste pondera requisitos obligatorios (30), coincidencias literales (15), conceptos (10), experiencia (15), proyectos (10), redacción (10), título (5) y deseables (5). Los pesos disponibles se normalizan y las dimensiones sin datos se omiten. Son indicadores locales, sin garantía de entrevista. El historial agrupa índices fiables por versión y rango, con al menos 14 días de seguimiento. Se muestran tasas desde 12 envíos por grupo. Una entrevista seguida de rechazo cuenta para ambos resultados. Los datos se usan para revisar los pesos, sin modificarlos automáticamente.

Para comprobar el DOCX, configura CHAMBA_SOFFICE en .env con la ruta a soffice.exe o instala LibreOffice en PATH. Las rutas relativas se resuelven desde el repositorio. La conversión usa un perfil temporal local. Un fallo del motor configurado o más de una página impiden guardar la variante personalizada. Si no hay motor, se informa que la paginación está sin verificar. La paginación puede variar en Microsoft Word. La plantilla LaTeX muestra los enlaces como texto si la caché no incluye hyperref.

---

## ATS 6.0

La vista previa con evolve compara hasta seis enfoques de ordenación sobre los logros seleccionados. Descarta duplicados y comprueba el documento ganador. El análisis semántico propone evidencias que requieren revisión. La ubicación de términos respaldados se pondera en experiencia (35), proyectos (25), resumen (20), habilidades (15) y título (5). El historial compara grupos de la misma versión con al menos 12 envíos maduros por lado y usa diferencias de entrevistas u ofertas solo para desempatar estrategias con intervalos separados.

El banco local usa python -m scripts.ats_benchmark freeze para guardar una línea base nueva en artifacts/ats6. No sobrescribe la existente. Revisa las citas con python -m scripts.ats_benchmark show y etiqueta cada fila en labels.txt con claves de VOCAB separadas por espacios. Separa obligatorias de otras relevantes con |. Ejecuta python -m scripts.ats_benchmark score --end 20 durante el desarrollo y python -m scripts.ats_benchmark score una vez reservadas las otras 80 vacantes para la prueba final. No subas textos de vacantes ni perfiles privados al repositorio.
