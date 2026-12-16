# Search Chamba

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
        ATS["5 Direct ATS APIs\n(Greenhouse, Lever, Ashby,\nWorkable, SmartRecruiters)"]
        Feeds["3 Job Feeds\n(WWR, Himalayas,\nGet on Board)"]
        ATS --> Poller["Async Poller\n(per-host locks & backoff)"]
        Feeds --> Poller
    end

    subgraph Gate["2. Deterministic Pre-Filters & Privacy"]
        Poller --> DB[("SQLite WAL\n17 tables · 4 triggers")]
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
    Mandatory -- All Verified --> Thresh{"Technical Score >= 75?"}
    Thresh -- No --> Below["Below Threshold\n(Growth Opportunity)"]
    Thresh -- Yes --> Clear["Clear for Resume Tailoring"]
    Clear --> PDF["Compile 1-Page LaTeX PDF\n+ Verify Claims & SHA-256"]
    PDF -- Fails Validation --> Manual
    PDF -- Passes --> Ready["Ready for Final Review & Autofill"]
```

---

## Key Engineering Highlights

* **Async Multi-Source Ingestion (`backend/ats/`):** Polls **200 active company boards** across 5 ATS platforms (*Greenhouse, Lever, Ashby, Workable, SmartRecruiters*) and 3 remote job feeds (*WeWorkRemotely, Himalayas, Get on Board*) using `httpx` + `asyncio` with semaphores, per-host locks, and exponential backoff. Tracks vacancy liveness and content-hash changes.
* **Transactional Local Storage (`backend/schema.sql`, `backend/api.py`):** **40 FastAPI endpoints** backed by a **17-table, 4-trigger SQLite (WAL)** schema featuring optimistic concurrency control (`HTTP 409` on stale writes), automatic discard auditing, and database triggers that freeze submitted application snapshots (`submission_snapshots` + `submission_strategy`) along with `SHA-256`-verified PDF bytes.
* **Positioning, Narrative & LaTeX Verification (`backend/pipeline/`):**
  * Tailors resumes across **3 engineering tracks** (*AI Systems*, *Backend & Full-Stack*, *Graphics & GPU*) and **3 narrative modes** (*Auto*, *Impact*, *Technical Depth*).
  * Compiles single-page LaTeX PDFs (Tectonic / pdfLaTeX) with up to 3 automatic trimming passes while protecting mandatory requirement evidence, then validates layout, links, encoding, and page count via `pypdf`.
* **Anti-Hallucination Claim Checker (`backend/pipeline/claims.py`):** Cross-checks tailored summaries, bilingual pitches, and form answers against verified bullet IDs—catching unbacked numbers, inverted directions, unit mismatches, and swapped metrics (e.g., attributing a `30%` latency reduction to memory usage).
* **6-View Next.js Workspace (`web/app/`):**
  1. **Today (`Daily.tsx`):** Prioritized daily queue, 24h arrivals, follow-up deadlines, and bounded outcome-based ranking adjustments.
  2. **Jobs (`page.tsx`):** Requirement evidence matrix, track/narrative controls, PDF audit report, form Q&A drafting, public project matcher, and discard auditor.
  3. **Tracking (`Tracking.tsx`):** Immutable application snapshots, bilingual (EN/ES) technical & behavioral interview rehearsal, and funnel conversion comparisons with **95% Wilson confidence intervals**.
  4. **Network (`Network.tsx`):** Local contact CRM, referral attribution, and bilingual outreach templates.
  5. **Skill Gaps (`Skills.tsx`):** Weighted market-demand breakdown with an interactive **"What-If" simulator** showing how many blocked roles unlock if you demonstrate specific skills.
  6. **Companies:** Active ATS board management.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & API** | Python 3.12+, FastAPI, Uvicorn, Pydantic v2, `httpx`, SQLite (WAL) |
| **AI & Document Engine** | DeepSeek / OpenAI-compatible Chat Completions (structured JSON), Jinja2, LaTeX (Tectonic / pdfLaTeX), `pypdf` |
| **Browser Automation** | Playwright (Chromium persistent context for HITL form inspection & prefill) |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript 5.9, Tailwind CSS 4, Lucide Icons |
| **Testing & Packaging** | Python `unittest` (126 tests), Node.js test runner (24 tests), Ruff, Gitleaks, Docker Compose, GitHub Actions CI, Dependabot |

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

## Verification & Benchmarks

The repository includes **150 automated tests across 29 test suites** covering ATS polling, deterministic eligibility gates, PDF quality validation, claim consistency, optimistic locking (`HTTP 409`), funnel conversions, skill-gap simulation, and interview preparation:

```bash
# Run Python unit & integration tests (126 tests)
python -m unittest discover -s tests -v

# Run Node.js frontend logic tests (24 tests)
node --test tests/*.test.mjs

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
│   ├── api.py                 # 40-endpoint FastAPI server (loopback only, X-Chamba header)
│   ├── schema.sql             # 17 SQLite WAL tables & 4 immutability/audit triggers
│   ├── ats/                   # Async pollers for 5 ATS APIs + 3 remote job feeds
│   ├── pipeline/              # Prefilters, privacy allowlist, scoring, assessment, LaTeX tailoring,
│   │                          # cv_quality (pypdf), claims anti-hallucination, strategy & final review
│   ├── autofill/              # Playwright HITL form mapper & prefill runner (never submits)
│   └── tracking.py / ...      # Optimistic-locked tracking, networking CRM, conversions & learning
├── web/app/                   # Next.js 16 + TypeScript + Tailwind 4 local dashboard (6 views)
├── config/                    # 200 public ATS boards, blocklists & validated example profile template
├── tests/                     # 126 isolated Python tests + 24 Node.js tests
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
