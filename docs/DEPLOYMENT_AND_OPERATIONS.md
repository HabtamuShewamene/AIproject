# Deployment & Operations Runbook — X Intelligence

This runbook satisfies the release, security, backup/restore, and rollback gates defined in [ROADMAP.md](../ROADMAP.md).

## 1. Environment & Secret Preparation

1. Copy `.env.example` to `.env` (never commit `.env` to Git):
   ```bash
   cp .env.example .env
   ```
2. Generate a persistent 32+ byte signing secret for Bearer sessions:
   ```bash
   python -c "import secrets; print('SENTIAI_AUTH_SECRET=' + secrets.token_hex(32))"
   ```
3. Configure production variables in `.env`:
   - `SENTIAI_AUTH_SECRET` — required persistent HMAC signing key.
   - `SENTIAI_DEV_AUTH_CODES=0` — **must be `0` in production** so verification/reset codes are never exposed in JSON responses.
   - `CORS_ORIGINS` — exact HTTPS origin(s) for the deployed frontend (e.g. `https://intel.yourdomain.com`).
   - `NEXT_PUBLIC_API_URL` — public API URL baked at frontend image build time (e.g. `https://api.yourdomain.com`).
   - `MODEL_PATH` — path to trained weights (`models/bert_sentiment` locally or `/app/models/bert_sentiment` in Docker).
   - Optional external integrations: `APIFY_TOKEN` / `TWITTER_COOKIE` (live X scraping) and `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` (verification & password recovery email delivery).

## 2. Containerized Single-Node Startup (Docker Compose)

1. Ensure trained weights are present at `./models/bert_sentiment/` before building (or mount them read-only at `/app/models/bert_sentiment` in `docker-compose.yml`).
2. Validate compose configuration and start both containers:
   ```bash
   docker compose config --quiet
   docker compose up --build -d
   ```
3. Wait for `/health/ready` (`start_period: 25s`) and run the smoke check:
   ```bash
   python tools/smoke_check.py --api-url http://127.0.0.1:8000 --frontend-url http://127.0.0.1:3005
   ```

## 3. Reverse Proxy & TLS (Production)

Put Nginx, Caddy, or a managed cloud load balancer in front of both services:
- Route `/` -> frontend container (`port 3000` inside container / `3005` host).
- Route `/api/*`, `/health/*`, `/openapi.json` (or `api.yourdomain.com`) -> backend container (`port 8000`).
- Terminate TLS 1.2+ at the proxy and enforce HTTPS redirects + HSTS headers.
- Note: Per-IP rate limiting (`RATE_LIMIT_PER_MINUTE`) runs inside the FastAPI process; behind a reverse proxy, forward client IPs cleanly and align proxy timeouts (`>= 60s` for synchronous large topic/batch payloads; long jobs use `/api/v1/jobs/*` `202 Accepted` polling).

## 4. SQLite Hot Backups & Disaster Recovery

SQLite runs in WAL mode at `SENTIAI_DB_PATH` (default `data/x_intelligence.db`, persisted in Docker volume `xintel_data`).

- **Create a verified hot backup (safe while the API is serving traffic):**
  ```bash
  python tools/backup_db.py backup --keep 14
  ```
- **Restore from a verified snapshot:**
  1. Stop the backend container (`docker compose stop backend`).
  2. Restore and verify integrity (`PRAGMA integrity_check`):
     ```bash
     python tools/backup_db.py restore --backup-file data/backups/<snapshot>.db --force
     ```
  3. Restart backend (`docker compose start backend`) and run `python tools/smoke_check.py`.

> **Multi-Replica Scaling Note:** SQLite + in-memory rate limiting are designed for single-instance / vertical-scaling SaaS deployments. Before scaling `backend` horizontally across `> 1` container replicas, migrate `app/storage_service.py` & `app/jobs_service.py` to managed PostgreSQL and back rate limiting with Redis.

## 5. CI/CD Gate & Rollback Procedure

- **Automated CI (`.github/workflows/ci.yml`):** Every push/PR runs:
  1. `pytest -m "not requires_model"` (unit, workspace RBAC/session/recovery, rate limiting, async jobs, intelligence, and stubbed API contracts).
  2. Frontend `npm run lint` (0 errors/warnings) + `npm run build` (`Next.js 14`).
  3. `docker compose config --quiet` + container image builds for backend & frontend.
- **Pre-Promotion Full Model Gate (where `models/bert_sentiment` is present):**
  ```bash
  pytest -q --tb=short
  ```
- **Rollback:**
  1. Re-deploy the prior known-good Git commit or container image digest (`docker compose up -d --no-build` after tagging prior images).
  2. If a schema change ran, restore the pre-release SQLite snapshot via `tools/backup_db.py restore`.
  3. Confirm recovery with `python tools/smoke_check.py`.
