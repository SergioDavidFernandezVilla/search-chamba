# syntax=docker/dockerfile:1

# -----------------------------------------------------------------------------
# Target 1: FastAPI + LaTeX Backend (api)
# -----------------------------------------------------------------------------
FROM python:3.15-slim AS api
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        texlive-latex-base \
        texlive-fonts-recommended \
        lmodern \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY config ./config

RUN mkdir -p /app/data /app/artifacts/resumes \
    && chown -R 10001:10001 /app
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "8000"]

# -----------------------------------------------------------------------------
# Target 2: Next.js Local Workspace UI (web)
# -----------------------------------------------------------------------------
FROM node:26-bookworm-slim AS web-build
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
ARG NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}

COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

COPY web/app ./app
COPY web/tsconfig.json web/next.config.mjs web/postcss.config.mjs web/next-env.d.ts ./
RUN npm run build && npm prune --omit=dev --ignore-scripts

FROM node:26-bookworm-slim AS web
WORKDIR /web
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=web-build /web/package.json /web/package-lock.json ./
COPY --from=web-build /web/node_modules ./node_modules
COPY --from=web-build /web/.next ./.next
COPY --from=web-build /web/next.config.mjs ./
USER 10001:10001
EXPOSE 3000
CMD ["./node_modules/.bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
