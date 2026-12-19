import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

# Compatibility imports for scripts/batch_b.py and API consumers.
from backend.api_dependencies import connect as connect
from backend.api_runtime import lifespan
from backend.pipeline import ghost_filter as ghost  # noqa: F401
from backend.poll import seed as seed
from backend.profile import load_profile as load_profile
from backend.routers import analytics, answers, applications, autofill, companies, jobs, networking, review, system
from backend.settings import settings as cfg

app = FastAPI(title="Chamba", lifespan=lifespan)
origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "X-Chamba"],
    expose_headers=["Content-Disposition"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local(req: Request, call_next):
    if req.method not in ("GET", "HEAD", "OPTIONS") and (
        req.headers.get("x-chamba") != "1" or req.headers.get("origin") not in [None, *origins]
    ):
        return JSONResponse({"detail": "Origen no permitido"}, 403)
    response = await call_next(req)
    response.headers["Cache-Control"] = "no-store"
    return response


# Keep the original registration order across domains.
app.include_router(jobs.router)
app.include_router(system.privacy_router)
app.include_router(review.router)
app.include_router(applications.snapshot_router)
app.include_router(networking.router)
app.include_router(analytics.router)
app.include_router(applications.router)
app.include_router(companies.router)
app.include_router(system.router)
app.include_router(review.evidence_router)
app.include_router(autofill.router)
app.include_router(answers.router)


if __name__ == "__main__":
    uvicorn.run(app, host=cfg.api_host, port=cfg.api_port, loop="asyncio")
