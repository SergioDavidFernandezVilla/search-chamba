# Search Chamba

**A local job-search dashboard that shows why a role is worth reviewing and what evidence is still missing.**

[Watch the 15-second walkthrough](docs/walkthrough.webm) · [System design](docs/architecture.md) · [Evaluation](docs/evaluation.md)

![Daily queue with ranked roles, deadlines and interview practice](docs/dashboard.png)

A high technical score can hide a missing requirement. Search Chamba separates technical fit from eligibility, ties requirements to evidence, and lets the applicant decide what to do next. The interface is in Spanish, with interview prompts in Spanish and English.

This repository is a standalone portfolio edition built from the working application. It ships with **7 synthetic jobs and 36 fictional applications**. Every company, event, score and outcome shown here is illustrative. The demo requires no credentials or model service.

## Explore the dashboard

Use **Hoy → Balance de búsqueda** to compare 30, 90 or 180 days with the full fixture history.
Download aggregate results as CSV or print a PDF. Open **Brechas** for the three highest-ranked
learning priorities and simulate improvements against quoted requirements.
The [benchmark results and reproduction steps](docs/evaluation.md#microbenchmark) use fixed synthetic data.

## Run locally

From the folder containing this README, with Docker Compose installed:

~~~sh
docker compose up --build
~~~

Open [the dashboard](http://127.0.0.1:8000) or [the API reference](http://127.0.0.1:8000/docs). Stop with Ctrl+C. Restart the server to reset the in-memory database. The first build downloads public packages.

### Without Docker

Use Python 3.13 or 3.14 and Node.js 24. Create and activate an empty virtual environment first.

~~~sh
python -m pip install -r requirements.txt
npm --prefix web ci --ignore-scripts
npm --prefix web run build
python -m uvicorn backend.demo:app --host 127.0.0.1 --port 8000
~~~

Run a single worker. Each process owns a separate database. The UI is served by FastAPI after the static build completes.

## Try these three decisions

1. **Which job should I review first?** In *Hoy*, open the Pino Labs role. Compare the supplied 94/100 fit score with its time-sensitive priority. Inspect the evidence attached to each requirement.
2. **What should I learn?** In *Brechas*, select Kubernetes and click *Simular esta mejora*. Inspect the two job excerpts. One has a confirmed gap and one needs evidence. The simulation changes neither score.
3. **Where does the application funnel drop off?** In *Seguimiento*, open a technical interview and choose *Preparar entrevista*. Switch the prompt to English. Close practice and record an *Oferta*. Return to *Hoy → Aprendizaje por resultados*. The offer count moves from two to three while the application count stays at 36.

| Evidence and skill gaps | Interview rehearsal |
| --- | --- |
| ![Skills grouped by verified requirements](docs/skills.png) | ![Bilingual technical interview practice](docs/interview.png) |

## Engineering highlights

- **Python, FastAPI, Pydantic and SQLite.** Schema validation, requirement auditing, revision-checked events and outcome aggregation.
- **Next.js, React and TypeScript.** A static UI for role comparison, follow-ups, learning simulations and interview practice.
- **Explainable ranking.** The backend calculates priority only for eligible roles. Optional historical adjustments are bounded and reversible.
- **Reproducible evaluation.** Unit tests exercise evidence checks, score thresholds, stale writes, duplicate stages, time windows and sparse cohorts. A browser smoke test records the walkthrough.

![Historical outcomes and optional adjustments, using fictional results](docs/outcomes.png)

## Scope and privacy

Use only fictional input. Anyone who can reach the same server shares its temporary state. Keep the demo on loopback. It has no account management or tenant isolation.

This edition uses fixture scores and evidence IDs. It excludes live job ingestion, model calls, personal profiles, résumé files, form automation and external submissions. A ready status represents a simulated workflow state. No résumé is generated. Interview drafts stay in component state. Follow-up updates are sent to the local demo API and disappear on process restart. The browser can retain display preferences for the session.

## Verification

~~~sh
python -m unittest discover -s tests
node --test tests/*.test.mjs
python benchmark.py
~~~

See [evaluation notes](docs/evaluation.md) for measured results, optional browser capture and limitations. The [CI workflow](.github/workflows/verify.yml) runs tests, reports Python coverage and smoke-tests the container when this directory is used as the repository root.

