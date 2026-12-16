FROM node:24-bookworm-slim AS ui
WORKDIR /src
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/app ./app
COPY web/tsconfig.json web/next.config.mjs web/postcss.config.mjs ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=ui /src/out ./web/out
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.demo:app","--host","0.0.0.0","--port","8000"]
