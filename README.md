# Search Chamba

**Career Intelligence & Resume Verification Platform**

[![CI](https://github.com/SergioDavidFernandezVilla/search-chamba/actions/workflows/ci.yml/badge.svg)](https://github.com/SergioDavidFernandezVilla/search-chamba/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=next.js&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

**A local, human-in-the-loop job search intelligence platform that separates technical fit from real eligibility, grounds every claim in verified evidence, and automates tailoring without ever auto-applying.**

[![Watch the 15-second walkthrough](portfolio/docs/dashboard.png)](portfolio/docs/walkthrough.webm)

> 🎥 **[Watch the 15-second Walkthrough Video](portfolio/docs/walkthrough.webm)** · 🏗️ **[Portfolio Architecture Notes](portfolio/docs/architecture.md)** · 📊 **[Evaluation & Benchmarks](portfolio/docs/evaluation.md)** · 🎨 **[Design System](DESIGN.md)** · 📘 **[Phase & ATS Reference](docs/phases.md)** · 🔌 **[MCP Guide](MCP.md)**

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
* **Transactional Local Storage (`backend/schema.sql`, `backend/migrations.py`, `backend/api.py`):** **78 FastAPI endpoints** backed by a **37-table (v10 migrated; 26 base), 5-trigger SQLite (WAL)** schema featuring optimistic concurrency control (`HTTP 409` on stale writes), automatic discard auditing, and database triggers that freeze submitted application snapshots (`submission_snapshots` + `submission_strategy`) along with `SHA-256`-verified PDF bytes.
* **Positioning, Narrative & LaTeX Verification (`backend/pipeline/`):**
  * Tailors resumes across **3 engineering tracks** (*AI Systems*, *Backend & Full-Stack*, *Graphics & GPU*) and **3 narrative modes** (*Auto*, *Impact*, *Technical Depth*).
  * Compiles single-page LaTeX PDFs (Tectonic / pdfLaTeX) with up to 3 automatic trimming passes while protecting mandatory requirement evidence, then validates layout, links, encoding, and page count via `pypdf`.
* **Anti-Hallucination Claim Checker (`backend/pipeline/claims.py`):** Cross-checks tailored summaries, bilingual pitches, and form answers against verified bullet IDs—catching unbacked numbers, inverted directions, unit mismatches, and swapped metrics (e.g., attributing a `30%` latency reduction to memory usage).
* **10-View Next.js Workspace (`web/app/`):**
  1. **Today (`Daily.tsx`):** Prioritized daily queue, 24h arrivals, follow-up deadlines, and bounded outcome-based ranking adjustments.
  2. **Jobs (`QueueView.tsx`, `JobDetail.tsx`):** Requirement evidence matrix, track/narrative controls, PDF audit report, form Q&A drafting, public project matcher, and discard auditor.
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
| **AI & Document Engine** | DeepSeek / OpenAI-compatible Chat Completions (structured JSON), Jinja2, LaTeX (Tectonic / pdfLaTeX), `pypdf`, `PyMuPDF`, `pdfminer.six`, `python-docx`, optional Apache Tika |
| **Browser Automation** | Playwright (Chromium persistent context for HITL form inspection & prefill) |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript 5.9, Tailwind CSS 4, Lucide Icons |
| **Testing & Packaging** | Python `unittest` (318 tests, ~81% branch coverage), Node.js test runner (28 tests), Ruff, Mypy, ESLint (`react-hooks`), Prettier, Gitleaks, Docker Compose, GitHub Actions CI, Dependabot |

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

### Phase 6 calibration workspace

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

## Technical coverage and CV diagnostics

Use the Skills view to compare verified evidence with technical requirements.
The simulator reads the current profile and a read-only snapshot of SQLite.
Its scopes cover active, confirmed-remote, review, and evaluated listings.
Market counts include all stored ads. Verified technical coverage applies to
unique evaluated listings with requirements supported by quoted source text.

In the simulator, select technologies to model a portfolio project. Compare
the same scope and profile revision when measuring a change. A simulated
technology does not become evidence in the profile or CV. Add a verified
project fact only after implementing and testing the corresponding work.

The CV report separates evidence-backed requirement coverage, literal and
conceptual keyword matches, document checks, and presentation. A technically
complete project does not resolve employment history, location, or contract
requirements. The scores are local estimates and do not represent results from
an employer's ATS. See [phase notes](docs/phases.md) for prior evaluations and
[verification instructions](#verification--benchmarks) for current tests.

## Phase Notes & ATS Diagnostics Reference

Detailed guides for **Phases 7–10.4** (local automation, guided setup, calibration, profile evidence, GitHub inventory, multi-account inbox) and **ATS 5 / ATS 6.0** diagnostics live in [docs/phases.md](docs/phases.md).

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

The local refresh token is stored in `gmail-token.json` next to the database. By default neither
credential file is encrypted so Docker can reuse tokens authorized on the host via the shared data
directory; on native Windows without Docker/WSL2 sharing, you can set `CHAMBA_DPAPI_TOKENS=true` in
`.env` to encrypt saved OAuth tokens with Windows DPAPI (current-user scope). Keep both files private
and restrict access to that directory. To disconnect, disable periodic checks, revoke the app in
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

The repository includes **346 main tests (318 Python and 28 Node.js), 1 Chromium E2E test and 35 portfolio tests (17 Python and 18 Node.js)** covering ATS polling, deterministic eligibility gates, PDF quality validation, claim consistency, optimistic locking (`HTTP 409`), funnel conversions, skill-gap simulation, and interview preparation:

```bash
# Run Python unit & integration tests (318 tests)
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
│   ├── api.py                 # 78-endpoint FastAPI server (loopback only, X-Chamba header)
│   ├── schema.sql             # 26 base tables & 5 triggers (37 tables after v10 migrations)
│   ├── ats/                   # Async pollers for 8 ATS platforms + 5 job feeds
│   ├── pipeline/              # Prefilters, privacy allowlist, scoring, assessment, LaTeX tailoring,
│   │                          # cv_quality (pypdf), claims anti-hallucination, strategy & final review
│   ├── autofill/              # Playwright HITL form mapper & prefill runner (never submits)
│   └── tracking.py / ...      # Optimistic-locked tracking, networking CRM, conversions & learning
├── web/app/                   # Next.js 16 + strict TypeScript + Tailwind 4 dashboard (10 views)
├── config/                    # 202 active boards, example blocklist & profile template
├── tests/                     # 318 Python tests + 28 Node.js tests + 1 Chromium E2E
├── docs/phases.md             # Chronological notes for Phases 7–10.4 and ATS 5/6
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
