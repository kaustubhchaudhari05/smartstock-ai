# Setup

How to run SmartStock AI with Docker, develop it locally, run the tests, and run it in production mode.
For how the system works, see [ARCHITECTURE.md](ARCHITECTURE.md).

- [1. Requirements](#1-requirements)
- [2. Quick start (Docker only)](#2-quick-start-docker-only)
- [3. Configuration](#3-configuration)
- [4. Local development](#4-local-development)
- [5. Tests](#5-tests)
- [6. Production-style run](#6-production-style-run)
- [7. Everyday commands](#7-everyday-commands)
- [8. Troubleshooting](#8-troubleshooting)

## 1. Requirements

| Tool | Version | Needed for |
|---|---|---|
| Docker with Compose v2 | Compose 2.24 or newer | Everything (the production override uses `!reset`) |
| Python | 3.11 | Local backend development and tests |
| Node.js | 24 | Local frontend development and tests |
| An OpenAI-compatible LLM API key | Groq free tier works | AI recommendations (everything else works without it) |

## 2. Quick start (Docker only)

```bash
git clone https://github.com/kaustubhchaudhari05/smartstock-ai.git
cd smartstock-ai
cp .env.example .env              # then edit .env, see below
docker compose up -d --build      # db, redis, migrate, api, worker, beat, web
docker compose run --rm seed      # load the sample data (replaces all data)
```

Open **http://localhost:8080**. The API documentation (Swagger) is at http://localhost:8080/docs.

In `.env`, set at least:

| Variable | Why |
|---|---|
| `POSTGRES_PASSWORD` | Database password (any strong value). Use the same password in `DATABASE_URL` |
| `LLM_API_KEY` | Key for the LLM provider. Groq keys: https://console.groq.com/keys |
| `PO_APPROVERS` | Comma-separated names allowed to approve or reject purchase orders. If it is empty, nobody can |

`docker compose ps -a` should show `migrate` as `Exited (0)` (it applies the database migrations and stops) and every other service as running or healthy.

## 3. Configuration

All settings come from environment variables (`.env` in the project root). `.env.example` lists them with defaults. Never commit `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `APP_NAME` | SmartStock AI | Shown by `/api/health` |
| `ENVIRONMENT` | development | `production` blocks `seed --reset` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | | Database created by the `db` container |
| `POSTGRES_PORT` | 5433 | Host port of the database (5433 avoids a local PostgreSQL on 5432) |
| `DATABASE_URL` | | Used by tools running on the host; containers get their own URL from Compose |
| `REDIS_PORT`, `REDIS_URL` | 6379, `redis://localhost:6379/0` | Task broker; containers use `redis://redis:6379/0` |
| `API_PORT` | 8000 | Host port of the API |
| `WEB_PORT` | 8080 | Host port of the web app |
| `LLM_PROVIDER` | openai_compatible | `fake` gives an offline stand-in (no API calls) |
| `LLM_API_KEY` | | Required for real AI recommendations |
| `LLM_BASE_URL`, `LLM_MODEL` | Groq, `openai/gpt-oss-20b` | Any OpenAI-compatible provider and model with strict JSON-schema output |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | 30, 2 | Per request; retries cover timeouts, rate limits and 5xx |
| `LLM_INVALID_RESPONSE_RETRIES` | 1 | Extra attempts when the model's answer breaks the rules |
| `LLM_INPUT_COST_PER_MILLION`, `LLM_OUTPUT_COST_PER_MILLION` | 0 | USD per million tokens, for cost logging only |
| `PO_APPROVERS` | empty | Names allowed to decide purchase orders (matching ignores case and extra spaces) |
| `MONITOR_INTERVAL_MINUTES` | 15 | Scheduled stock check |
| `STOCKOUT_CHECK_INTERVAL_MINUTES` | 60 | Scheduled stockout-risk check |
| `AI_AUTO_ENABLED`, `AI_AUTO_DAILY_LIMIT` | true, 20 | Automatic AI recommendations for CRITICAL and HIGH alerts, and their daily call limit |

Restart the containers after changing `.env`: `docker compose up -d`.

## 4. Local development

Run the database, Redis and the background workers in Docker, and the API and web app on the host with live reload.

```bash
docker compose up -d db redis worker beat
docker compose stop api web          # if they are running: they use ports 8000 / 8080
```

**Backend** (from `backend/`):

```bash
python -m venv .venv
.venv\Scripts\activate               # Windows; on macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app.seed --reset           # sample data, then alerts
python -m uvicorn app.main:app --reload
```

**Frontend** (from `frontend/`):

```bash
npm install
npm run dev                          # http://localhost:5173, /api is proxied to port 8000
```

Useful backend commands:

| Command | Does |
|---|---|
| `python -m app.monitor` | One stock-monitoring pass over all products |
| `python -m alembic revision --autogenerate -m "..."` | New migration after a model change (export new models from `app/models/__init__.py`) |
| `python scripts/e2e_check.py` | End-to-end check of a running stack, see below |

The Celery worker and scheduler run only in Docker (Celery does not support Windows). After backend changes, rebuild them: `docker compose up -d --build api worker beat`.

## 5. Tests

| Suite | Command | Notes |
|---|---|---|
| Backend (unit + API) | `python -m pytest` in `backend/` | Needs the `db` container. Uses its own database `smartstock_test` (created automatically); every test is rolled back. Never calls the real LLM |
| Backend coverage | `python -m pytest --cov` | Settings in `backend/.coveragerc` |
| Frontend | `npm test` in `frontend/` | Vitest + Testing Library; the API is mocked |
| Frontend lint and types | `npm run lint`, `npm run build` | The build also type-checks the tests |
| End-to-end | `python scripts/e2e_check.py` in `backend/` | Runs the whole replenishment story against the running stack, with the real LLM |

The end-to-end check creates its own records (`E2E-<timestamp>`) and deactivates them at the end; your data is not changed. Options: `--base-url http://localhost:8080` (through the web container), `--approver "<a name from PO_APPROVERS>"` (also approves the order; without it the order stays a draft), `--skip-ai` (no LLM call).

## 6. Production-style run

`docker-compose.prod.yml` runs the same stack the way it would run in production:

- only the web app is published (port 8080); the API is reached through it at `/api` (and its documentation at `/docs`), and the database, Redis and API have no host ports;
- `ENVIRONMENT=production` and two API worker processes;
- container logs are rotated.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm seed     # demo data
python scripts/e2e_check.py --base-url http://localhost:8080                       # from backend/
```

While it runs, tools on the host that use ports 5433, 6379 or 8000 (pytest, a local uvicorn, `python -m app.seed`) cannot connect. Switch back to development with `docker compose up -d`; the data stays in the Docker volumes.

## 7. Everyday commands

| Task | Command |
|---|---|
| Start / stop everything | `docker compose up -d` / `docker compose stop` |
| Reset the data to the sample data | `docker compose run --rm seed` |
| Follow the logs | `docker compose logs -f api worker beat` |
| Check health | http://localhost:8000/api/health, `/api/health/db`, `/api/health/redis`, `/api/health/tasks` |
| Remove everything including data | `docker compose down -v` |

The sample sales end "yesterday" at the time of seeding. Reseed before a demo, so the 7- and 30-day figures are current.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `connection to server at "127.0.0.1", port 5433 failed` | Docker is not running, or the `db` container is stopped: `docker compose up -d db` |
| The web app shows "The SmartStock server is not responding" | The API is down: `docker compose ps`, `docker compose logs api` |
| Approving an order returns "not authorised" | The name is not in `PO_APPROVERS`, or the containers were not restarted after changing `.env` |
| AI recommendation returns 503 | `LLM_API_KEY` is missing; 429 means the provider's rate limit, wait and retry |
| `/api/health/tasks` shows `unknown` | A scheduled task has not run since the scheduler started (the hourly check runs one hour after start) |
| Port 8000 or 8080 already in use | Set `API_PORT` / `WEB_PORT` in `.env`, or stop the other program |

Windows notes:

- If Smart App Control blocks tools such as `uvicorn.exe` or `pip.exe`, run them as modules: `python -m uvicorn`, `python -m pip`, `python -m pytest`, `python -m alembic`.
- Run `npm test`, not `npx vitest`. A terminal opened at a lower-case drive path (`d:\...`) makes Vitest load itself twice; the `npm test` script starts it from the canonical path.
- Docker Desktop does not always start after a reboot; start it before `docker compose`.
- In Git Bash, prefix `docker` commands that take container paths (such as `/tmp/...`) with `MSYS_NO_PATHCONV=1`.
