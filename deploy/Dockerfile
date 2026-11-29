# Free-tier hosted demo: one web service serving the API (under /api) and the
# statically exported Next.js frontend on one origin. No Kafka broker:
# KAFKA_ENABLED=false makes /interactions/simulate run the consumer's
# process_event() inline. Postgres (pgvector) is Neon, Redis is Upstash.
# Build context is the repository root:  docker build -f deploy/Dockerfile .

FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
# Same-origin API under /api (see deploy/asgi.py).
ENV STATIC_EXPORT=1 NEXT_PUBLIC_API_URL=/api NEXT_TELEMETRY_DISABLED=1
RUN npx next build

FROM python:3.11.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
COPY backend/requirements.txt requirements.txt
RUN pip install -r requirements.txt

RUN groupadd --system app && useradd --system --gid app --home /srv --shell /usr/sbin/nologin app
COPY backend/app/ app/
COPY backend/scripts/ scripts/
# recommend.py loads the ranker from ../data relative to app/ (backend/data is
# not in git; deploy/model is a copy of the two files it needs).
COPY deploy/model/ data/
COPY deploy/asgi.py asgi.py
COPY --from=web /web/out frontend_dist/
RUN chown -R app:app /srv
USER app

ENV KAFKA_ENABLED=false \
    FRONTEND_DIST=/srv/frontend_dist
EXPOSE 8000
# Render injects PORT.
CMD ["sh", "-c", "exec uvicorn asgi:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
