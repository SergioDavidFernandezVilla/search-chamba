# Search Chamba

**Career Intelligence & Resume Verification Platform**

[![CI](https://github.com/SergioDavidFernandezVilla/search-chamba/actions/workflows/ci.yml/badge.svg)](https://github.com/SergioDavidFernandezVilla/search-chamba/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=next.js&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

**A local, human-in-the-loop job search intelligence platform that separates technical fit from real eligibility, grounds every claim in verified evidence, and automates tailoring without ever auto-applying.**

[![Watch the 15-second walkthrough](portfolio/docs/dashboard.png)](portfolio/docs/walkthrough.webm)

> 🎥 **[Watch the 15-second Walkthrough Video](portfolio/docs/walkthrough.webm)** · 🏗️ **[Portfolio Architecture Notes](portfolio/docs/architecture.md)** · 📊 **[Evaluation & Benchmarks](portfolio/docs/evaluation.md)** · 🎨 **[Design System](DESIGN.md)**

---

## Why Search Chamba?

Most job-search tools either spam low-quality applications or collapse a complex hiring decision into an opaque match percentage. A **94/100 technical score** can easily hide a hard geographic restriction, a missing mandatory requirement, or an unverified claim in a generated resume.

**Search Chamba** solves this with four engineering principles:
1. **Strict Human-in-the-Loop Control:** Automates discovery, filtering, LaTeX resume tailoring, and Playwright form prefill—but **never clicks Submit** and never sends external messages.
2. **Fit ≠ Eligibility:** Separates LLM technical scoring from deterministic eligibility gates (geographic restrictions, mandatory/contractual requirements, freshness, and vacancy liveness).
3. **Anti-Hallucination & Evidence Grounding:** Every matched requirement must cite a verbatim excerpt from the job posting and a verified achievement ID from your local profile. A bilingual (EN/ES) claim verifier blocks fabricated or swapped numbers before saving drafts or publishing PDFs.
4. **Privacy by Design:** All personal data, databases, and PDFs stay local in SQLite. Field-level allowlists (`backend/pipeline/privacy.py`) strip personal info, links, employer names, notes, and contacts before any model call.

---

## Visual Tour

| Daily Queue & Priority Ranking | Skill Gaps & "What-If" Simulator |
| :---: | :---: |
| ![Daily queue with ranked roles and deadlines](portfolio/docs/dashboard.png) | ![Skills grouped by verified requirements](portfolio/docs/skills.png) |
| **Bilingual Interview Practice (EN / ES)** | **Funnel Analytics & Outcome Learning** |
| ![Bilingual technical interview practice](portfolio/docs/interview.png) | ![Historical outcomes and bounded priority adjustments](portfolio/docs/outcomes.png) |

---

## System Architecture

### End-to-End Pipeline

```mermaid
flowchart LR
    subgraph Ingest["1. Discovery & Liveness"]
        ATS["8 ATS integrations\n202 active boards"]
        Feeds["5 job feeds\n3 default, 2 optional"]
        ATS --> Poller["Async Poller\n(per-host locks & backoff)"]
        Feeds --> Poller
    end

    subgraph Gate["2. Deterministic Pre-Filters & Privacy"]
        Poller --> DB[("SQLite WAL\nVersioned migrations")]
        DB --> Filters["Geo, Ghost & Blocklist Filters\n+ Discard Audit Trail"]
        Filters --> Privacy["Privacy Allowlist\n(strips PII before LLM)"]
    end

    subgraph Intelligence["3. Grounded AI & Verification"]
        Privacy --> Score["LLM Scoring\n(DeepSeek / OpenAI-compat)"]
        Score --> Assess["Deterministic Eligibility Gate\n& Strategic Priority"]
        Assess --> Tailor["1-Page LaTeX Resume\n(up to 3 compiles + pypdf audit)"]
        Tailor --> Claims["Claim Verifier\n(blocks unbacked/swapped metrics)"]
    end

    subgraph Execution["4. Human Review & Analytics"]
        Claims --> Review["Final Review Gate\n(SHA-256 PDF check)"]
        Review --> Browser["Playwright Autofill\n(Manual Submit Only)"]
        Browser --> Snap["Immutable Submission Snapshot\n(SQLite Trigger + PDF Blob)"]
        Snap --> Stats["Funnel Conversions (Wilson 95%)\n& Skill Gap Simulator"]
    end
```

### Decision & Verification Gate

```mermaid
flowchart TD
    Job["Scored Vacancy + Extracted Requirements"] --> Geo{"Remote Eligible\n(Confirmed / Likely)?"}
    Geo -- No --> Blocked["Blocked (Impediments)"]
    Geo -- Yes --> Mandatory{"All Mandatory &\nContractual Items\nVerified with IDs?"}
    Mandatory -- Missing / Critical Gap --> Blocked
    Mandatory -- Unverified / Pending --> Manual["Needs Manual Review\n(Human Confirmation / Audit)"]
    Mandatory -- All Verified --> Thresh{"Technical Score >= MIN_MATCH_SCORE?"}
    Thresh -- No --> Below["Below Threshold\n(Growth Opportunity)"]
    Thresh -- Yes --> Clear["Clear for Resume Tailoring"]
    Clear --> PDF["Compile 1-Page LaTeX PDF\n+ Verify Claims & SHA-256"]
    PDF -- Fails Validation --> Manual
    PDF -- Passes --> Ready["Ready for Final Review & Autofill"]
```

---

## Key Engineering Highlights

* **Async Multi-Source Ingestion (`backend/ats/`):** The default configuration covers **202 active company boards** across **8 ATS platforms** (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Pinpoint and Teamtailor). Of **5 supported feeds**, We Work Remotely, Himalayas and Get on Board are enabled by default. Hacker News and Remotive are optional. The poller uses `httpx` + `asyncio` with semaphores, per-host locks, and exponential backoff. It tracks vacancy liveness and content-hash changes.
* **Transactional Local Storage (`backend/schema.sql`, `backend/migrations.py`, `backend/api.py`):** **69 FastAPI endpoints** backed by a **34-table, 5-trigger SQLite (WAL)** schema featuring optimistic concurrency control (`HTTP 409` on stale writes), automatic discard auditing, and database triggers that freeze submitted application snapshots (`submission_snapshots` + `submission_strategy`) along with `SHA-256`-verified PDF bytes.
* **Positioning, Narrative & LaTeX Verification (`backend/pipeline/`):**
  * Tailors resumes across **3 engineering tracks** (*AI Systems*, *Backend & Full-Stack*, *Graphics & GPU*) and **3 narrative modes** (*Auto*, *Impact*, *Technical Depth*).
  * Compiles single-page LaTeX PDFs (Tectonic / pdfLaTeX) with up to 3 automatic trimming passes while protecting mandatory requirement evidence, then validates layout, links, encoding, and page count via `pypdf`.
* **Anti-Hallucination Claim Checker (`backend/pipeline/claims.py`):** Cross-checks tailored summaries, bilingual pitches, and form answers against verified bullet IDs—catching unbacked numbers, inverted directions, unit mismatches, and swapped metrics (e.g., attributing a `30%` latency reduction to memory usage).
* **10-View Next.js Workspace (`web/app/`):**
  1. **Today (`Daily.tsx`):** Prioritized daily queue, 24h arrivals, follow-up deadlines, and bounded outcome-based ranking adjustments.
  2. **Jobs (`page.tsx`):** Requirement evidence matrix, track/narrative controls, PDF audit report, form Q&A drafting, public project matcher, and discard auditor.
  3. **Tracking (`Tracking.tsx`):** Immutable application snapshots, bilingual (EN/ES) technical & behavioral interview rehearsal, and funnel conversion comparisons with **95% Wilson confidence intervals**.
  4. **Network (`Network.tsx`):** Local contact CRM, referral attribution, and bilingual outreach templates.
  5. **Skill Gaps (`Skills.tsx`):** Weighted market-demand breakdown with an interactive **"What-If" simulator** showing how many blocked roles unlock if you demonstrate specific skills.
  6. **Companies:** Active ATS board management.
  7. **Favorites:** Saved vacancies for later review.
  8. **Market:** Salary ranges and hiring trends.
  9. **Diagnostics:** Task history and integration status.
  10. **Calibration:** Review ranking quality against manually labeled examples.

**Form inspection.** For Lever and Ashby, `scan_questions` opens the application page in headless Chromium. It allows only GET requests to trusted ATS URLs and blocks redirects. It reads question labels without submitting the form. Interactive prefill uses a fixed 50 ms delay for sequential typing.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & API** | Python 3.12+, FastAPI, Uvicorn, Pydantic v2, `httpx`, SQLite (WAL) |
| **AI & Document Engine** | DeepSeek / OpenAI-compatible Chat Completions (structured JSON), Jinja2, LaTeX (Tectonic / pdfLaTeX), `pypdf` |
| **Browser Automation** | Playwright (Chromium persistent context for HITL form inspection & prefill) |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript 5.9, Tailwind CSS 4, Lucide Icons |
| **Testing & Packaging** | Python `unittest` (244 tests), Node.js test runner (28 tests), Ruff, Gitleaks, Docker Compose, GitHub Actions CI, Dependabot |

---

## Quick Start

### Option 1 · Try the Standalone Portfolio Demo (Zero Credentials)

Run the self-contained demo directly from the repository root. It seeds **7 synthetic jobs and 36 fictional applications** in an in-memory SQLite database—no API keys or personal profile required:

```bash
docker compose --profile demo up --build
```

Open **`http://127.0.0.1:8000`** for the dashboard or **`http://127.0.0.1:8000/docs`** for the OpenAPI reference. Restarting the container resets the in-memory state.

---

### Option 2 · Run the Full Stack with Docker Compose

**Windows:** Open Docker Desktop and double-click [chamba.cmd](chamba.cmd). Choose **1** to build and open the dashboard, **2** to build only, or **3** to reuse your images. The launcher uses the existing Compose configuration and leaves local data intact. You can also run these commands from PowerShell:

~~~powershell
.\chamba.cmd build   # Build the API and dashboard images
.\chamba.cmd up      # Build and run in the background
.\chamba.cmd start   # Start existing images without rebuilding
.\chamba.cmd status  # Show containers
.\chamba.cmd logs    # Show the last 80 log lines per service
.\chamba.cmd stop    # Stop both services
~~~

Use `up` after changing code. Allow ports 3000 and 8000 to be free. The launcher checks both HTTP endpoints before reporting success. Your Windows MCP tunnel is managed separately.

To run both the **FastAPI + LaTeX backend (`:8000`)** and **Next.js workspace (`:3000`)** in containers backed by local volumes (`./data`, `./artifacts`, `./config`):

```bash
cp .env.example .env
cp config/master_profile.example.yaml config/master_profile.yaml
# Edit .env and config/master_profile.yaml locally (git-ignored & docker-ignored)
docker compose up --build
```

Open **`http://127.0.0.1:3000`** in your browser. *(Note: Playwright visible-browser autofill runs best via Option 3 on the host OS or WSLg.)*

---

### Option 3 · Run Natively (Full CLI + Playwright HITL Autofill)

**Prerequisites:** Python 3.12+, Node.js 24+, Tectonic (or pdfLaTeX), and an OpenAI-compatible LLM API key (configured for DeepSeek by default).

#### 1. Configure Environment & Profile
```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m playwright install chromium --no-shell

Copy-Item .env.example .env
Copy-Item config/master_profile.example.yaml config/master_profile.yaml
```
Edit `.env` with your `LLM_API_KEY` and fill in `config/master_profile.yaml` with your verified achievements. *(Both files are git-ignored and stay strictly local.)*

#### 2. Poll Boards & Run the Pipeline (CLI)
```powershell
# Poll active ATS boards and feeds
.venv/Scripts/python -m backend.poll

# Optional: run deterministic filters only (no LLM calls)
.venv/Scripts/python -m backend.pipeline --filter-only

# Score eligible roles and compile 1-page tailored PDFs
.venv/Scripts/python -m backend.pipeline --limit 5
```

#### 3. Launch the Local Dashboard
**Terminal 1 (FastAPI Backend — `127.0.0.1:8000`):**
```powershell
.venv/Scripts/python -m backend.api
```

**Terminal 2 (Next.js Frontend — `127.0.0.1:3000`):**
```powershell
cd web
npm ci
npm run build
npm start
```
Open **`http://127.0.0.1:3000`** in your browser. *(On WSL2/Linux, create a separate `.venv-linux` environment and use `cp` instead of `Copy-Item`.)*

---

## Diagnostic dashboard and data migration

Open **Diagnóstico** to inspect pending evaluations, outdated resumes, verification timestamps
and invalid ready flags. The first connection automatically migrates SQLite using `PRAGMA user_version`.
Back up existing data before upgrading. Migrations run inside an immediate transaction, refuse newer
versions and check foreign keys. Version 1 establishes the baseline tables. Version 2 preserves old
pending assessments in `assessment_history` and moves legacy ready flags back to scored. Submitted
and skipped jobs are excluded. Archived submissions and original resume files are left intact.

- **Comprobar vigencia** reads public boards and feeds once per source group. A matching ID and
  content hash confirm a posting. A changed listing needs a normal sync. Partial feeds, network
  failures and a single missing observation do not establish closure.
- **Retirar estados incorrectos** runs the final checks again and moves failed ready jobs back
  to Evaluadas. Review the reported errors before scheduling CV generation.
- **Reevaluar con IA** accepts up to 50 selected legacy evaluations, verified in the last 24 hours.
  Configure the provider's maximum billable input tokens in `LLM_MAX_INPUT_TOKENS`, the maximum
  output in `LLM_MAX_TOKENS` and positive USD rates per million input/output tokens. Restart the API.
  Enter an explicit USD budget for each batch and confirm the selection. Missing limits disable this action.
  Each selected request reserves the configured input ceiling at the higher of cached and regular prices
  plus the output ceiling, rounded up to a microdollar. An input-size check uses serialized UTF-8 bytes
  plus framing allowance. There is no retry. Missing or excessive reported usage stops further requests.
  The estimate depends on the configured limits and rates. It cannot enforce the provider's billing.
  This budget covers the batch only. Normal synchronization, PDF generation and model replays are separate.
  A successful rescore preserves the previous assessment before replacing it. Failed requests retain the
  old result. No PDF is generated by this batch. Review the score before the next sync.

The API exposes `GET /diagnostics` and `POST /maintenance`. Batch actions require the local write header,
a mode (verify, repair or score), and the selected job IDs mapped to their current revisions.
Use one API worker. Follow task progress in Registro de actividad.

Company exclusions are private. On a fresh checkout, the default policy comes from
`config/blocklist.example.yaml` and contains only fictional entries. To customize it,
copy it to `config/blocklist.yaml` before first startup and replace or clear the examples.
Git and Docker builds ignore the local copy. The first manual block also creates it
if absent. Board priorities (`priority_a`, `priority_b`, `priority_c`) are local search
preferences.

In Docker Compose, the API copies the initial company list and blocklist into
`data/runtime-config/` on first startup. Later starts preserve those files. The original config mount
remains read-only. When backing up a Docker installation from the host, set
`COMPANIES_CONFIG_PATH=data/runtime-config/companies.yaml` and
`BLOCKLIST_PATH=data/runtime-config/blocklist.yaml` for the backup command.
Native installations keep their existing configuration paths by default.

## Local maintenance

Run a single API worker. The activity panel shows the latest 50 sync and autofill runs from SQLite.
Each run retains up to 200 log lines at completion. Startup marks unfinished runs as interrupted.
Inspect the status before retrying manually. Startup never replays a form or model request.

The Vacantes view uses `GET /queue?page=1&size=30` (maximum 100). Filters include `q`, `status`,
`region`, `ats`, `minimum`, `tier` and `decision`. Pass `focus` with a job ID to find its page.
Ranking still evaluates matching candidates before slicing. Aggregate views continue to use `GET /jobs`.

### Backup and recovery

Stop the API and other writers first so the PDF and configuration files stay in sync with SQLite.
From the repository root with the virtual environment active, choose a new archive and a new restore directory.

```powershell
python -m backend.backup create data/chamba-backup.zip
python -m backend.backup restore data/chamba-backup.zip data/recovered
```

The unencrypted ZIP contains a SQLite snapshot including submitted documents and run history,
numbered resume PDFs, master profile, company list and blocklist. Store it privately.
It excludes credentials, browser sessions and the rest of the repository. Only restore trusted archives.
Recovery verifies file hashes, SQLite integrity and foreign keys before publishing the new directory.
It rewrites resume paths for that location. Leave the recovered directory in place.

To try the recovered dataset in a fresh PowerShell session, use the following overrides.
The default private blocklist lives at `config/blocklist.yaml`. Compare it with `data/recovered/blocklist.yaml`
and merge any desired rules before syncing. Close the session to discard the environment overrides.

```powershell
$env:DATABASE_PATH = (Resolve-Path data/recovered/jobs.db).Path
$env:RESUMES_OUTPUT_DIR = (Resolve-Path data/recovered/resumes).Path
$env:MASTER_PROFILE_PATH = (Resolve-Path data/recovered/master_profile.yaml).Path
$env:COMPANIES_CONFIG_PATH = (Resolve-Path data/recovered/companies.yaml).Path
python -m backend.api
```

## AI quality and usage

Open **Registro de actividad → Consumo y evaluación de IA**. The threshold simulator only changes the report.
It never changes eligibility, CV generation or stored scores. `GET /ai/summary?threshold=65&reviewed=true`
returns the same metrics with human labels only.

Each new model request records one SQLite row per attempt. This includes failures, retries, latency,
operation, requested and reported model, prompt/schema fingerprint, algorithm version, job ID and token counts.
The usage table excludes request bodies, generated content, API keys and raw exceptions.
Set `LLM_INPUT_USD_PER_MILLION` and `LLM_OUTPUT_USD_PER_MILLION` in .env using the rates for your model.
Optionally set `LLM_CACHED_USD_PER_MILLION` for reported cache hits. Otherwise all input uses the input rate.
Missing counts or rates leave the estimate unknown. Totals sum priced attempts only. Estimates exclude taxes,
provider-specific fees and discounts outside these rates. Past charges are never reconstructed.

### Phase 6 · Calibración

Open **Calibración** to review one posting at a time. Yes means it should advance past the filter,
fits the technical profile, or permits remote work from Mexico, depending on the selected sample.
Each stage has its own labels. The prefilter sample selects up to 60 rejected and 60 scored postings
by content hash. False discards are positive human answers among reviewed rejections. These are sample
metrics, not estimates of overall traffic. Eligibility treats confirmed and likely as positive.
New filter and eligibility samples keep earlier reviews. Technical review shares the frozen CLI files.
Only human labels count in this view. Avoid editing labels via CLI while using the interface.

In **Hoy**, use **Evaluar este orden** to freeze the first 100 matches at most, including active filters,
strategy and history adjustments. Label whether each job deserves an application today. Cases appear in
hash order while grading. Once complete, precision and normalized discounted gain use the original
order at cutoff 10. Snapshot text and labels for these lists, eligibility and filtering live in SQLite.

For a prompt comparison use distinct run names, the same sample, profile, model and limit, and
`--variant standard` then `--variant evidence` with the opt-in run command below. Use `--alternate`
for a second provider. The panel compares pairs in file modification order on shared human-reviewed IDs
with matching profile hashes. Prompt warnings isolate changes with matching model, provider and algorithm.
Drops are descriptive warnings, especially on small samples. A run sends posting and profile data and
can incur charges. Capturing and labeling samples costs nothing.

The defaults in `.env.example` are `VISIBLE_SCORE=55` for scored jobs in Hoy, `REVIEW_SCORE=60` for
manual review below the CV cutoff, `PRIORITY_SCORE=75` for priority ordering and `MIN_MATCH_SCORE=75`
for CV preparation. Evidence, location and review checks still apply. Restart the backend after edits.
`SCORE_CACHE_DAYS=7` reuses validated production scoring responses in SQLite for identical requests,
provider URL and algorithm version. Zero disables reuse. Maintenance and benchmark runs bypass this cache.

Optional `LLM_DAILY_USD` and `LLM_MONTHLY_USD` apply across model operations in UTC. Unset means unlimited.
Zero blocks new calls. Configure positive input/output prices and `LLM_MAX_INPUT_TOKENS` first. The guard
checks serialized request bytes plus 256 against that token ceiling, reserves maximum estimated cost
before each attempt and settles from reported usage. Missing usage holds the reservation through the period.
Unpriced earlier attempts without a reservation block configured limits during that period. Estimates depend
on rates and provider reporting. For an enforceable billing cap use your provider controls as well.
Cost per opportunity divides priced production and maintenance scoring costs by distinct jobs that passed
the CV score and eligibility checks at scoring time. It stays blank if costs are unknown or none qualified.

### Source analysis, ranking and evidence

Open **Calibración** to see source totals, recorded AI costs and potential duplicates. If a review set is open,
use **Resumen de fuentes y duplicados**. The duplicate panel displays up to 20 candidate pairs from active
companies. It compares normalized employers, titles, identical URLs and word triples from descriptions.
It does not merge or discard these pairs. Similarity is a text statistic, not a probability.
Mature outcomes exclude recent applications and withdrawals under the existing learning rules.

**Muestra ampliada** uses a second local technical-fit sample grouped by ATS and historical score band.
On a new installation freeze the independent validation set first, then the historical technical sample,
then run the following commands once enough scored jobs exist. The first command refuses to replace a set.

```powershell
python -m backend.evaluation field --size 240
python -m backend.evaluation report --field --reviewed
```

The new sample excludes content hashes in the technical baseline and the independent validation set.
Back up the private `field/` directory with the rest of the evaluation files. Label the new cases in the
Calibración panel without consulting the score. The suggested technical threshold maximizes F1 on the
reviewed examples. The displayed error counts use stratified five-fold cross-validation after 30 human
judgments, including at least five of each class. Check the suggestion on the reserved set before changing
any preferences. Historical assistant labels are reported separately and never train this suggestion.

New rankings frozen from **Hoy** store the score, weighted technical coverage and freshness at review time.
Once every item is reviewed, the panel compares three fixed weightings on the same candidates if at least
ten complete rows and a positive label are available. These trials do not change saved priorities.
Scoring version 14.0 weights mandatory, preferred and learnable requirements 4/2/1. The local evidence
check uses bilingual concepts, technology aliases, negation rules and explicit years. It cannot establish
actual proficiency, leadership scope or exact employment duration. Check ambiguous associations manually.

Provider runs are opt-in and may incur charges. To compare providers on this same set, add `--field`
to both existing `evaluation run` commands below. Use the same limit, profile, algorithm and prompt.
The panel shows quality on shared human-labeled cases, full-run costs, execution errors and latency
percentiles on shared successful labeled cases. A partial or mixed comparison cannot establish a winner.

### Frozen local evaluation

The default location is `data/jobs-evaluation/`, next to the configured database. Keep this directory private.
It contains posting text, labels and scores. Back it up separately from the SQLite backup.
Only run the first command on a new dataset. It refuses to overwrite an existing sample.

```powershell
python -m backend.evaluation sample --size 120
python -m backend.evaluation list
python -m backend.evaluation show 123
python -m backend.evaluation label 123 yes
python -m backend.evaluation report --reviewed
python -m backend.evaluation report --threshold 65
```

Replace 123 with an ID from the list. Review the job without consulting its score. Use **yes** for a technically
relevant role, **no** for a mismatch and **skip** for insufficient evidence. Assess the role and stack against
verified skills independently of geography. Only labels entered with the CLI are marked human.
Assistant labels are provisional screening judgments from titles, technology mentions and selected excerpts.
Resolve or replace those labels before calibrating a production threshold.

The deterministic sample uses nonduplicate scored jobs in content-hash order. It excludes prefilter rejects.
The historical baseline can mix model versions and cannot establish the quality of the current model alone.
A positive prediction means technical score at or above the chosen threshold. FP and FN list job IDs.
Precision@10 and binary NDCG@10 sort labeled results by technical score, breaking ties by ascending job ID.
With fewer than ten items precision uses the available count. Undefined metrics are null.
This does not evaluate the final daily priority, geographic restrictions or interview conversion.

### Optional provider comparison

Only the following replay commands send redacted scoring inputs to a provider and may incur fees.
Use a fresh run name each time. Start with a small limit. The existing profile allowlist and evidence checks
apply. Replay writes separate results and usage records without changing job scores or generating CVs.

```powershell
python -m backend.evaluation run primary --limit 10 --send
python -m backend.evaluation run alternative --alternate --limit 10 --send
python -m backend.evaluation report
```

Before the second command set the process environment variables `ALT_LLM_BASE_URL`, `ALT_LLM_MODEL`
and, if needed, `ALT_LLM_API_KEY`. Alternate prices use the same variable names prefixed with `ALT_`.
The alternate provider must support the configured chat completions JSON schema format.
Use HTTPS except for loopback. The primary key and rates are never reused for the alternate provider.
Each replay saves progress after every case and stops after three errors. Review errors alongside metrics.
The paired report restricts every run to the intersection of successfully scored, labeled IDs. Compare the
same profile fingerprint, prompt version and algorithm when attributing differences to providers.

## Phase 10.2 · Professional inbox

Open **Seguimiento → Avisos → Bandeja profesional** to review pending Gmail messages from all enabled accounts. Filter by account, company, title, contact, classification, interview, recruiter, forwarding or duplicate status. Desktop notifications can include all messages, only interviews, assessments and offers, or none. The daily digest counts pending suggestions once.

Classification uses local English and Spanish rules. Matching checks submission time, company, title and recipient aliases. Unmatched receipts are possible external applications, even when there are no local submissions. Select a submitted application to resolve an ambiguity or dismiss the alert. Linking does not record a stage. Confirm stage changes separately after checking Gmail. Upcoming Calendar interviews appear by linked application. Check the sender before creating a recruiter alias or choosing an existing networking contact.

The index stores local message and thread IDs, account labels, category flags, candidate IDs and hashes for sender and message references. Exact Message-ID copies share a single alert. Gmail thread IDs are scoped by account. References help connect conversations across mailboxes. Missing headers, rewritten forwards or automated senders can cause missed or inaccurate matches. The app retains no subjects, bodies or attachments. Existing suggestions remain available after migration. Newly indexed messages get the extra metadata.

## Phase 10.1 · Multiple mail accounts

The first database open upgrades existing Gmail suggestions in place. The original token and message IDs stay under `primary`. To add Gmail or Google Workspace, run `python -m backend.gmail --account trabajo` in the activated virtual environment. Choose the correct Google account for each new label. Use lowercase ASCII letters, digits, underscores and hyphens, starting with a letter. Additional refresh tokens live under `gmail-accounts/` beside the database. Protect this directory like the original token. Each account has separate consent, read-only access, checks and message history. Calendar remains independent.

Open **Seguimiento → Avisos → Cuentas y direcciones de correo**. Check each account to confirm its address, pause or resume synchronization and register aliases or forwarding addresses you control. Configure forwarding at the provider. Pausing preserves the local history and address choices. Periodic checks share a schedule and skip paused accounts. Limits apply per mailbox. A failed mailbox has its own diagnostic. Aliases and forwarding headers can help distinguish applications at the same company.

Choose defaults for applications, CV and autofill. Social and networking choices are local references. **CV y respuestas → Correo de esta candidatura** overrides those defaults. A job-specific CV or form selection wins over the job application address, followed by the respective global default, global application email and profile email. Changing the CV address requires a new PDF. The final check also binds the form email to the approval. SQLite backups include account addresses, aliases and selections. OAuth credentials are excluded.

## Phase 10.4 · Project selection and evidence review

Open **Proyectos** on a vacancy to see the initial CV selection. A local heuristic scores mandatory matches (30), stack (20), verified evidence (15), domain (10), measurable impact (10), engineering signals (10) and recent activity (5). Up to three projects contribute complementary coverage. Keyword matches never change eligibility. Mandatory evidence can restore additional projects before the one-page checks.

In the profile editor, review repository suggestions and confirm each new achievement before saving. GitHub file counts do not establish passing tests or personal authorship. A changed or missing cached commit suspends linked achievements. Synchronize the inventory to detect upstream changes. Confidential projects and known restricted repositories are omitted from future model inputs and CV selection. Existing PDFs and separately entered links remain unchanged. Mark confidential projects explicitly before disconnecting a repository.

Profile history compares saved sections and changed projects. Diagnostics distinguishes changed scoring inputs from older scores without a profile fingerprint. Changes to contact details alone do not trigger reevaluation. Verify vacancy availability, review the batch budget and confirm before rescoring.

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

## Follow-up and Gmail (optional)

Open **Seguimiento → Avisos**. The app works without Gmail. Pending actions include overdue, today,
undated and suggested follow-ups after seven days without an update. Closed applications are excluded.
Desktop alerts are opt-in, require browser permission and only run while Seguimiento is mounted.
The browser notification contains a count. No email is sent or marked read.

1. Enable Gmail API in a dedicated Google Cloud project, configure the OAuth consent screen and
   add your account as a test user if needed. Create an OAuth client of type Desktop app.
   See [Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app).
2. Save the downloaded JSON next to the active database as `gmail-client.json` (default `data/gmail-client.json`).
3. Check the filename and format with `python -m backend.gmail --check`. Windows may hide a second .json extension.
   Run `python -m backend.gmail` on the desktop in the activated virtual environment. Review the
   Google consent screen for the dedicated `gmail.readonly` scope. The local callback expires after three minutes.
4. Reopen Seguimiento, expand Gmail and click **Consultar Gmail**. Optionally enable a check every
   15 minutes while that view is visible. The app does not install a system scheduler.

The local refresh token is stored in `gmail-token.json` next to the database. Neither credential file
is encrypted by the app. Keep both private and restrict access to that directory. For Docker, authorize
on the host with the shared data directory. To disconnect, disable periodic checks, revoke the app in
your Google account, and remove the local token file. The SQLite backup includes suggestion metadata,
not OAuth credentials.

The [Gmail search](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list?hl=en)
uses Spanish and English hiring terms from the last 30 days. A run lists up to five pages of 100 results
and inspects at most 50 new messages. Run again if the limit is reached. The local classifier checks
headers and a short snippet. It stores identifiers, timestamps, categories and review decisions, never
message text or attachments. No mail is sent to an AI model. Ambiguous matches are queued for review. Messages older than the latest registered event cannot advance a stage. This heuristic can miss replies or misclassify messages.
Open the thread in the correct Gmail account and check the suggested stage before confirming.
Receipts do not count as replies. A coding exercise defaults to positive interest, not a completed interview.
Conversion times use the date of manual confirmation. Existing pending tasks remain unless the case closes.

**Comparar dos CV enviados** compares archived PDF fingerprints within the selected period.
For older applications it uses the recorded selection of achievements when available and flags the lack
of a verified PDF. The comparison includes exclusive achievement IDs, replies, interviews and offers.
A generated file does not prove which document was uploaded.

## Market intelligence

Open **Mercado** to compare the last 7, 14, 30 or 90 days against the immediately preceding window.
The read-only report is available at `GET /market?days=7&mexico=false&months=12`. Optional `role`
uses one of the specialty names returned by the report. No API key, paid inference or live FX feed is needed.

- Counts use visible, deduplicated local jobs and include historical closures and filtered listings.
  Published time takes precedence over first observation. UTC windows exclude future dates.
  An incomplete history warning uses the oldest matching posting as a proxy for coverage.
  Changes in sources and import limits can affect the comparison.
- Specialty is the first matching title category. Technology aliases are counted once per listing.
  Changes use percentage points of share within each window. Specialty counts always precede the role filter.
- The Mexico filter includes confirmed and likely remote classifications. Study suggestions use
  scored or review-ready jobs from that pool with at least 55 points and active or unverified availability.
  They compare text mentions against declared profile skills. Review examples before deciding what to learn.
- Salary extraction uses recognizable annual and monthly ranges with an identifiable currency.
  Ambiguous dollars, hourly wages, multiple distinct recognized ranges and annualized lower bounds below
  1,000 are skipped. Monthly pay uses 12 periods. Medians are calculated separately per currency.
  Enter MXN per currency unit to preview the median midpoint in pesos. Rates stay in the current view.
  Salary figures may apply to another region within the same listing.
- Monthly cohorts cover 6, 12, 24 or 36 calendar months including the current month. They count
  unique applications per milestone by original submission month across all roles and regions.
  Recent applications under 14 days are included and flagged. An empty month has no conversion rate.

## ChatGPT and Gemini via MCP

See the [MCP setup and privacy guide](MCP.md) for the ten read-only tools, three Windows-approved writes, ChatGPT tunnel at sign-in,
Gemini via Antigravity CLI, local provider clients, authenticated Streamable HTTP and offline tests.
Install the optional dependencies with `python -m pip install -r requirements-mcp.txt`.
Check discovery and database access with `python -m scripts.mcp_client check`.

## Candidate preferences and application history

Set the two-letter country code (for example `MX`), timezone, desired roles and stack in the profile editor.
Scoring shares these professional preferences with the configured model. Changes affect the profile fingerprint.
SmartRecruiters and Himalayas use the country code when searching. The deterministic Mexico-specific
residency checks run only for Mexican profiles. Other countries rely on model evaluation and manual review.

Schema version 8 stores new validated CVs in SQLite. Open **CV y respuestas → Consultar versiones del CV**
to download an archived copy. The server verifies its SHA-256 before returning it. Downloading does not
replace the active CV or change the submission record. Earlier unarchived builds cannot be reconstructed.
Reviewed answers are archived separately when replaced. Recheck their evidence before reuse.
Backups of the database include this personal history and grow as new versions are generated.

The web client requests smaller projections using `/jobs?view=today`, `skills` or `network`.
The unfiltered `/jobs` endpoint remains available. Run `python -m scripts.benchmark_queue` from the repository
root to measure queue pagination on temporary synthetic databases. The script measures the first page and
the median of three subsequent pages. The in-memory cache holds up to 65,536 ranking results and
recomputes freshness on each request.

## Verification & Benchmarks

The repository includes **272 main tests (244 Python and 28 Node.js), 1 Chromium E2E test and 35 portfolio tests (17 Python and 18 Node.js)** covering ATS polling, deterministic eligibility gates, PDF quality validation, claim consistency, optimistic locking (`HTTP 409`), funnel conversions, skill-gap simulation, and interview preparation:

```bash
# Run Python unit & integration tests (244 tests)
python -m unittest discover -s tests -v

# Run Node.js frontend logic tests (28 tests)
node --test tests/*.test.mjs

# After a production web build with the default API URL, free ports 3000 and 8000.
# Uses temporary data and a local submission record. No external application is sent.
python -m playwright install chromium --no-shell
python -m tests.e2e

# Run the standalone portfolio tests
cd portfolio
python -m unittest discover -s tests
node --test tests/*.test.mjs
cd ..

# Run portfolio outcome-aggregation microbenchmark
python portfolio/benchmark.py
```

*Local microbenchmark (500 runs over 36 synthetic applications in SQLite): **0.176 ms median / 0.297 ms p95** — see [portfolio/docs/evaluation.md](portfolio/docs/evaluation.md) for full methodology and limits.*

---

## Repository Structure

```text
search-chamba/
├── .github/
│   ├── workflows/ci.yml       # Gitleaks secret scan, Ruff, Python/LaTeX/Playwright/Node tests & Docker smoke test
│   └── dependabot.yml         # Automated weekly updates for pip, npm, and GitHub Actions
├── backend/
│   ├── api.py                 # 69-endpoint FastAPI server (loopback only, X-Chamba header)
│   ├── schema.sql             # 26 base tables & 5 triggers (34 tables after migrations)
│   ├── ats/                   # Async pollers for 8 ATS platforms + 5 job feeds
│   ├── pipeline/              # Prefilters, privacy allowlist, scoring, assessment, LaTeX tailoring,
│   │                          # cv_quality (pypdf), claims anti-hallucination, strategy & final review
│   ├── autofill/              # Playwright HITL form mapper & prefill runner (never submits)
│   └── tracking.py / ...      # Optimistic-locked tracking, networking CRM, conversions & learning
├── web/app/                   # Next.js 16 + TypeScript + Tailwind 4 local dashboard (10 views)
├── config/                    # 202 active boards, example blocklist & profile template
├── tests/                     # 244 Python tests + 28 Node.js tests + 1 Chromium E2E
├── portfolio/                 # Self-contained synthetic demo edition, architecture docs & benchmark
├── Dockerfile                 # Multi-target build (FastAPI + TeX Live API & Next.js Web UI)
├── compose.yaml               # Root Docker Compose (full stack + `--profile demo`)
├── pyproject.toml             # Python project metadata, Ruff lint rules & coverage config
├── DESIGN.md                  # "Cola de revisión" design system tokens & accessibility rules
└── PRODUCT.md                 # Product scope, constraints & principles
```

---

## Security & Privacy Scope

* **Loopback-only local tool:** Designed for single-user execution on `127.0.0.1`. Do not expose the local API or SQLite database to the public internet.
* **No secrets in version control:** `.env`, `config/master_profile.yaml`, `data/`, and `artifacts/` are excluded via [`.gitignore`](.gitignore).
* **No silent submissions:** Autofill opens a visible browser tab for human verification; all form submissions and outreach messages remain strictly manual.

## License

See [LICENSE](LICENSE) for details.

### Diagnóstico ATS 5

La vista del CV separa calidad de presentación, ajuste a la oferta, cobertura de todas las palabras obligatorias y aprovechamiento de los términos respaldados por logros. La meta global requiere 90 % literal y 95 % conceptual. Las citas dudosas, menos de tres términos o prioridades pendientes hacen provisional el índice. Comprueba por separado el formulario, la residencia y los permisos de trabajo.

El ajuste pondera requisitos obligatorios (30), coincidencias literales (15), conceptos (10), experiencia (15), proyectos (10), redacción (10), título (5) y deseables (5). Los pesos disponibles se normalizan y las dimensiones sin datos se omiten. Son indicadores locales, sin garantía de entrevista. El historial agrupa índices fiables por versión y rango, con al menos 14 días de seguimiento. Se muestran tasas desde 12 envíos por grupo. Una entrevista seguida de rechazo cuenta para ambos resultados. Los datos se usan para revisar los pesos, sin modificarlos automáticamente.

Para comprobar el DOCX, configura CHAMBA_SOFFICE en .env con la ruta a soffice.exe o instala LibreOffice en PATH. Las rutas relativas se resuelven desde el repositorio. La conversión usa un perfil temporal local. Un fallo del motor configurado o más de una página impiden guardar la variante personalizada. Si no hay motor, se informa que la paginación está sin verificar. La paginación puede variar en Microsoft Word. La plantilla LaTeX muestra los enlaces como texto si la caché no incluye hyperref.

### ATS 6.0

La vista previa con evolve compara hasta seis enfoques de ordenación sobre los logros seleccionados. Descarta duplicados y comprueba el documento ganador. El análisis semántico propone evidencias que requieren revisión. La ubicación de términos respaldados se pondera en experiencia (35), proyectos (25), resumen (20), habilidades (15) y título (5). El historial compara grupos de la misma versión con al menos 12 envíos maduros por lado y usa diferencias de entrevistas u ofertas solo para desempatar estrategias con intervalos separados.

El banco local usa python -m scripts.ats_benchmark freeze para guardar una línea base nueva en artifacts/ats6. No sobrescribe la existente. Revisa las citas con python -m scripts.ats_benchmark show y etiqueta cada fila en labels.txt con claves de VOCAB separadas por espacios. Separa obligatorias de otras relevantes con |. Ejecuta python -m scripts.ats_benchmark score --end 20 durante el desarrollo y python -m scripts.ats_benchmark score una vez reservadas las otras 80 vacantes para la prueba final. No subas textos de vacantes ni perfiles privados al repositorio.
