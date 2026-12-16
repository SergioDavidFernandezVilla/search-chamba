# Architecture and design choices

~~~mermaid
flowchart LR
    Seed["Synthetic fixtures"] --> Audit["Requirement audit"]
    Audit --> DB[("SQLite in memory")]
    DB --> Rank["Eligibility and priority"]
    DB --> Stats["Outcome aggregation"]
    Rank --> API["FastAPI"]
    Stats --> API
    DB --> API
    API --> UI["Next.js static export"]
    UI -->|Revision checked event| API
    API -->|Append event| DB
    UI --> Local["Skill simulation and interview drafts"]
~~~

## Where to start reading

| Question | Entry point | Design decision |
| --- | --- | --- |
| Can a perfect score bypass a missing requirement? | [assessment.py](../backend/pipeline/assessment.py) | A deterministic gate runs before ranking. Invalid references become unknown. |
| What happens when two tabs update a follow-up? | [tracking.py](../backend/tracking.py) | A write transaction compares the latest event ID with the submitted revision. A stale update returns HTTP 409. |
| How do repeated interviews affect the funnel? | [learning.py](../backend/learning.py) | SQL collapses events to one row per application before segmenting by track, portal or score. |
| How does the skills simulator avoid double counting? | [gaps.ts](../web/app/gaps.ts) | Normalize aliases, group by job and require every outstanding mandatory item to be addressed. |
| What stays on the device? | [Interview.tsx](../web/app/Interview.tsx) | Draft text and self-ratings are held in React state and discarded on unmount. |

## Ranking contract

Fit is a fixture input in this edition. A role must pass geographic checks, meet the minimum score of 75 and have no unresolved mandatory requirements. A clear role receives 70% of fit plus 20% of evidence coverage and up to 10 freshness points. For example, a fit of 94 with full coverage in the first 24 hours yields 96 after rounding. This number orders work. It does not predict hiring probability.

The optional adjustment compares one segment against all other classified segments. Each application contributes 2 for an offer, 1 for an interview without an offer or 0 otherwise. The 14-day waiting period, 12 observations per side and 3 positive applications are heuristics. Smaller samples shrink toward zero. The adjustment is capped at five points in either direction. Correlation is sensitive to selection bias and missing history.

## API surface

| Method | Path | Result |
| --- | --- | --- |
| GET | /api/jobs | Seven illustrative roles, requirements and priorities |
| GET | /api/applications | Application timeline, newest event first |
| GET | /api/applications/{id}/interview | Job excerpt and eligible evidence IDs |
| GET | /api/learning?days=180 | Counts, segment comparisons and adjustments |
| POST | /api/applications/{id}/events | Append a stage and optional action using the current revision and X-Demo header set to 1 |

The [adapter](../backend/demo.py) serializes calls to one in-memory connection. This makes a reset cheap and reproducible. The custom header is a request check, not authentication. A shared deployment would require authentication, per-user data isolation, a durable store and explicit retention controls. The local API reference may fetch Swagger UI assets from a CDN. Machine-readable documentation is available at /openapi.json.
