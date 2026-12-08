# VectorFlow

A personalized job recommendation engine: two-stage retrieval and ranking over vector embeddings, with
event-driven profile updates and a cached serving path.

**Live demo:** https://vectorflow-54dg.onrender.com (free tier, so the first request after an idle period can take
about a minute while the service wakes up)

## How it works

```
                       ┌──────────────────────────── request path ────────────────────────────┐
  GET /recommendations │  Redis cache ──miss──▶ Stage 1: pgvector     ──▶ Stage 2: XGBoost    │──▶ top 10
                       │  (5 min TTL)           cosine top-50 jobs        rank:ndcg re-ranker  │
                       └──────────────────────────────────────────────────────────────────────┘

  POST /interactions/simulate ──▶ Kafka "interaction-events" ──▶ consumer: record interaction,
  (view / click / apply / save)                                    move user embedding toward the
                                                                   job's, invalidate user's cache
```

1. **Embeddings.** Jobs and user profiles are embedded with Google's `gemini-embedding-001` at 768 dimensions
   (L2-normalised) and stored in PostgreSQL with pgvector.
2. **Stage 1, retrieval.** A cosine-distance query (`<=>`) pulls the 50 jobs nearest the user's embedding.
3. **Stage 2, ranking.** An XGBoost model trained with the `rank:ndcg` objective re-ranks those 50 using eight
   features: cosine similarity, same location, title overlap, skill overlap, years of experience, days since
   posted, job popularity and the user's activity level.
4. **Real-time personalization.** Each interaction is published to Kafka. A consumer records it and moves the
   user's embedding toward the job's embedding (by 1% for a view, 3% for a click, 8% for an apply or save),
   re-normalises it, and clears that user's cached recommendations, so the next request reflects the action.
5. **Caching.** Results are cached in Redis for 5 minutes per user. The cache is optional: if Redis is unreachable
   or misconfigured, recommendations are computed live.

### Offline evaluation

On a held-out set of 100 users (2,476 candidate rows), from `python scripts/evaluate.py`:

| Metric    | Cosine only (stage 1) | + XGBoost (stage 1+2) | Change  |
| --------- | --------------------- | --------------------- | ------- |
| nDCG@5    | 0.2827                | 0.3654                | +29.3%  |
| nDCG@10   | 0.3630                | 0.4505                | +24.1%  |
| Recall@5  | 0.2410                | 0.3010                | +24.9%  |
| Recall@10 | 0.4486                | 0.5290                | +17.9%  |
| MAP@5     | 0.6990                | 0.7472                | +6.9%   |
| MAP@10    | 0.6135                | 0.6883                | +12.2%  |

**Data caveat:** the jobs are real (5,000 sampled from the public LinkedIn job postings dataset on Kaggle). The 500
user profiles and their interactions are **synthetic**, generated with a fixed seed. Read these metrics as evidence
that the pipeline and the re-ranker work, not as a measure of real-world relevance.

## Features

* **Three roles.** Job seekers see their own recommendations and act on jobs. Recruiters post, edit and delete
  their own listings. Admins see system stats and accounts.
* **Accounts.** bcrypt-hashed passwords and HS256 JWT sessions. Role checks are enforced server-side, and job
  seekers can only act as their own linked profile.
* **Sign-up builds a profile.** A new job seeker's profile is embedded on sign-up, so recommendations work
  immediately.
* **Operational console.** The Next.js frontend shows recommendations with latency and cache/live source, a jobs
  browser with search and filters, and a live activity feed.

## Tech stack

| Layer     | Technology                                                       |
| --------- | ---------------------------------------------------------------- |
| API       | FastAPI, SQLAlchemy, Pydantic                                    |
| Data      | PostgreSQL 15 + pgvector                                         |
| ML        | XGBoost (learning to rank), pandas, NumPy, Gemini embeddings     |
| Streaming | Apache Kafka 3.7 (KRaft), kafka-python                           |
| Cache     | Redis 7                                                          |
| Frontend  | Next.js 16 (App Router), React 19, TypeScript, Tailwind v4, SWR  |
| Hosting   | Render (Docker), Neon (Postgres), Upstash (Redis)                |

## Repository layout

```
backend/
  app/          FastAPI service: main.py (routes), recommend.py (two-stage pipeline), auth.py, cache.py
  scripts/      data pipeline: load_jobs, generate_users/interactions, embed_*, build_features,
                train_model, evaluate, consume_events (Kafka consumer), seed_accounts
  sql/          schema migrations (001-003)
  docker-compose.yml   Postgres+pgvector, Kafka, Redis for local development
frontend/       Next.js console (see frontend/README.md)
deploy/         hosted demo: Dockerfile, single-origin entrypoint, Neon seeder (see deploy/README.md)
render.yaml     Render Blueprint
hf-deploy/      earlier single-container Hugging Face Spaces build (Postgres, Kafka and Redis in one image)
```

## Running locally

Prerequisites: Docker, Python 3.11, Node.js 20.9 or later, and a free
[Gemini API key](https://aistudio.google.com/app/apikey).

```bash
# 1. Infrastructure: Postgres+pgvector, Kafka, Redis
cd backend
cp .env.example .env            # then fill in GEMINI_API_KEY and a random JWT_SECRET
docker compose up -d

# 2. Python environment
python -m venv venv
venv/Scripts/activate           # Windows; on macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

# 3. API and Kafka consumer (two shells, from backend/)
cd app && uvicorn main:app --reload --port 8000
python scripts/consume_events.py

# 4. Frontend
cd ../frontend
npm install
npm run dev                     # http://localhost:3000
```

The frontend reads the API address from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`). If those ports
are taken, run the API with `--port 8010` and start the frontend with
`NEXT_PUBLIC_API_URL=http://localhost:8010 npx next dev -p 3001`.

**Data.** The database ships empty apart from its schema. To build it from scratch, download `postings.csv` from the
Kaggle LinkedIn job postings dataset into `backend/data/`, then run the pipeline in `backend/scripts/`:
`load_jobs` → `generate_users` → `generate_interactions` → `embed_jobs` → `embed_users` → `build_training_data` →
`train_model` → `evaluate` → `seed_accounts`.

## Deployment

The live demo runs on free plans: one Render web service serves the API under `/api` and the statically exported
frontend on the same origin, with Postgres on Neon and an optional Upstash Redis cache. Free tiers cannot host a
Kafka broker, so the hosted service sets `KAFKA_ENABLED=false`: interactions run the consumer's own handler inline
and the UI labels them that way. Measured under the same 512 MB memory limit locally, the service uses about 390 MB.

Setup steps, the Neon seeding script and free-tier behaviour are in [deploy/README.md](deploy/README.md).

## Security notes

* Secrets (`JWT_SECRET`, `GEMINI_API_KEY`, database and Redis URLs) come from environment variables. `.env` files
  are gitignored, and on Render they are entered in the dashboard, never committed.
* `backend/scripts/seed_accounts.py` creates demo accounts with fixed passwords for local development. Change
  them before seeding any database that is reachable from the internet.
* CORS is open (`*`) for local development. The hosted demo serves the frontend and API from one origin.
