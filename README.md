# URL Shortener API

[![CI](https://github.com/Khatchi/url-shortener/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Khatchi/url-shortener/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)

A production-ready URL shortening service built with **FastAPI, SQLAlchemy (Async), PostgreSQL, and Redis**. It provides idempotent URL creation, SSRF-safe URL validation, fast cached redirects, optional link expiration, rate limiting, structured JSON logging, and containerized deployment.

## Features

- **Idempotent URL Shortening:** Creates a new short URL (`201 Created`) or returns the existing active short URL (`200 OK`) when the same URL is submitted again, backed by a PostgreSQL unique constraint for concurrency safety.
- **Cryptographic Short Codes:** Generates 6-character Base62 codes with `secrets.choice` and guards against reserved system paths (`health`, `status`, etc.).
- **SSRF & Phishing Protection:** Enforces `http`/`https` schemes, blocks embedded credentials (`user:pass@host`), prevents self-redirect loops against `BASE_URL`, and blocks private, loopback, link-local, metadata, and reserved IPv4/IPv6 ranges (including async DNS resolution checks with fail-closed behavior).
- **Optional Link Expiration:** Supports timezone-aware expiration timestamps, rejects past/naive dates, returns `404 Not Found` for expired links, and replaces expired rows on resubmission.
- **Redis Caching & Rate Limiting (Graceful Fallback):** Caches redirects in Redis (with TTL capped to remaining expiration) and enforces per-IP rate limits (`429 Too Many Requests`), falling back seamlessly to PostgreSQL and bounded in-memory rate limiting if Redis is unconfigured or unavailable.
- **Observability & Probes:** Structured JSON logging with `X-Request-ID` propagation, plus `/health` (liveness) and `/ready` (readiness) endpoints.
- **Containerized & CI-Verified:** Multi-stage non-root `Dockerfile`, `docker-compose.yml` (app + PostgreSQL + Redis + auto-migrations), and GitHub Actions CI.

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.12+ |
| API Framework | FastAPI + Uvicorn |
| Database | PostgreSQL 16 |
| Cache & Rate Limiting | Redis 7 (with graceful fallback) |
| ORM & Driver | SQLAlchemy 2.x (Async) + asyncpg |
| Migrations | Alembic |
| Validation & Config | Pydantic v2 + pydantic-settings |
| Testing & Coverage | pytest + pytest-asyncio + pytest-cov |
| Type Checking | Pyright |
| Linting, Formatting & Security | Ruff (`E, F, I, B, UP, DTZ, SIM, S`) + pip-audit |
| Package Management | uv |

## Project Structure

```text
url-shortener/
├── app/
│   ├── api/
│   │   ├── dependencies.py    # FastAPI DI (settings, service, validator, rate limits)
│   │   ├── health.py          # GET /health and GET /ready
│   │   ├── middleware.py      # X-Request-ID & structured HTTP access logs
│   │   └── v1/
│   │       └── urls.py        # POST /api/v1/urls and GET /{short_code}
│   ├── cli/
│   │   └── cleanup.py         # Batched expired-URL cleanup CLI
│   ├── core/
│   │   ├── cache.py           # Redis redirect cache with fallback
│   │   ├── config.py          # Validated Pydantic environment settings
│   │   ├── exceptions.py      # Typed domain exceptions
│   │   ├── logging.py         # JSON log formatter & request_id ContextVar
│   │   ├── rate_limit.py      # Redis + in-memory fallback rate limiter
│   │   ├── short_code.py      # Base62 short-code generator & validator
│   │   └── url_validator.py   # SSRF, DNS, credential & loop validator
│   ├── db/
│   │   ├── base.py            # SQLAlchemy DeclarativeBase
│   │   └── session.py         # Async engine & session factory
│   ├── models/
│   │   └── url.py             # URL ORM model, constraints & partial index
│   ├── repositories/
│   │   └── url.py             # Async PostgreSQL repository
│   ├── schemas/
│   │   └── url.py             # Request/response Pydantic models
│   ├── services/
│   │   └── url.py             # Business logic (idempotency, retries, cache)
│   └── main.py                # App factory, lifespan, middleware & routers
├── alembic/                   # Async Alembic environment & migrations
├── tests/                     # Unit, API, and PostgreSQL integration tests
├── .github/workflows/ci.yml   # GitHub Actions CI pipeline
├── Dockerfile                 # Multi-stage non-root production image
├── .dockerignore
├── docker-compose.yml         # App + PostgreSQL + Redis + migrations
├── Makefile                   # Common dev, test, migration & Docker commands
├── LICENSE                    # MIT License
├── alembic.ini
├── .env.example
├── pyproject.toml
├── uv.lock
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL 16+ (or Docker)
- Redis 7+ *(optional — the app degrades gracefully without it)*

### 1. Clone and install dependencies

```bash
git clone https://github.com/Khatchi/url-shortener.git
cd url-shortener
make install
```

### 2. Configure environment variables

Copy the example environment file and fill in your local credentials:

```bash
cp .env.example .env
```

> Never commit `.env` to version control.

#### Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | *(required)* | Async PostgreSQL URL (`postgresql+asyncpg://...`). |
| `TEST_DATABASE_URL` | `None` | Async PostgreSQL URL used by integration tests. |
| `BASE_URL` | `http://localhost:8000` | Public base URL used to build `short_url` (must be HTTP/HTTPS). |
| `ENVIRONMENT` | `development` | One of `development`, `staging`, `production`. |
| `LOG_LEVEL` | `INFO` | JSON log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `ENABLE_DOCS` | Auto | Enables `/docs`, `/redoc`, `/openapi.json`. Defaults to `true` outside `production`, `false` in `production`. |
| `CORS_ORIGINS` | `[]` | JSON list of allowed CORS origins. |
| `ALLOW_PRIVATE_URLS` | `false` | Allow shortening private/loopback/reserved IP targets (local dev only). |
| `DNS_TIMEOUT_SECONDS` | `2.0` | Timeout in seconds for target hostname DNS resolution. |
| `DB_POOL_SIZE` | `10` | SQLAlchemy connection pool size (`1`–`100`). |
| `DB_MAX_OVERFLOW` | `20` | Max overflow connections above `DB_POOL_SIZE` (`0`–`200`). |
| `DB_POOL_RECYCLE` | `1800` | Connection recycle interval in seconds (`>= 60`). |
| `DB_COMMAND_TIMEOUT` | `10.0` | PostgreSQL `asyncpg` statement timeout in seconds. |
| `REDIS_URL` | `None` | Optional Redis URL (`redis://localhost:6379/0`) for caching & rate limiting. |
| `REDIS_SOCKET_TIMEOUT` | `1.0` | Redis connect/read timeout in seconds. |
| `CACHE_TTL_SECONDS` | `300` | Default redirect cache TTL in seconds (capped to remaining `expires_at`). |
| `RATE_LIMIT_ENABLED` | `true` | Enable/disable per-IP rate limiting. |
| `RATE_LIMIT_CREATE_PER_MINUTE` | `30` | Max `POST /api/v1/urls` requests per IP per minute. |
| `RATE_LIMIT_REDIRECT_PER_MINUTE` | `300` | Max `GET /{short_code}` requests per IP per minute. |

### 3. Run migrations and start the server

```bash
make migrate
make run
```

The API runs at `http://127.0.0.1:8000`. Interactive docs (enabled when `ENVIRONMENT != production` or `ENABLE_DOCS=true`):

- Swagger UI: `/docs`
- ReDoc: `/redoc`

## Common Commands (`Makefile`)

Run `make` or `make help` to list all targets:

| Command | Description |
|---|---|
| `make install` | Install dependencies with `uv sync` |
| `make run` | Run FastAPI dev server with auto-reload |
| `make test` | Run full test suite (unit + integration) |
| `make test-unit` | Run unit & mocked API tests only (no DB required) |
| `make test-cov` | Run full test suite with coverage (`>= 85%`) |
| `make lint` | Run Ruff linter |
| `make format` / `make format-check` | Format code / verify formatting |
| `make typecheck` | Run Pyright static type checker |
| `make security` | Run Ruff Bandit (`S`) rules and `pip-audit` |
| `make check` | Run all CI checks locally |
| `make migrate` / `make migrate-down` | Apply migrations / roll back last migration |
| `make migrate-check` | Verify migrations match SQLAlchemy models |
| `make revision msg="..."` | Autogenerate a new Alembic migration |
| `make docker-build` | Build production Docker image |
| `make docker-up` / `make docker-down` | Start / stop Docker Compose stack |

## API Reference

### Create a Short URL

`POST /api/v1/urls`

**Request:**

```json
{
  "original_url": "https://example.com",
  "expires_at": "2027-12-31T23:59:59Z"
}
```

`expires_at` is optional and must be a timezone-aware ISO 8601 timestamp in the future.

**Response (`201 Created` or `200 OK`):**

```json
{
  "original_url": "https://example.com/",
  "short_code": "aB123x",
  "short_url": "http://localhost:8000/aB123x",
  "expires_at": "2027-12-31T23:59:59Z"
}
```

| Status | Description |
|---|---|
| `201 Created` | A new short URL was created (including when replacing an expired link). |
| `200 OK` | An active, unexpired short URL already exists for this `original_url`; returned idempotently with the same schema. |
| `422 Unprocessable Entity` | Invalid URL, disallowed scheme/credentials/private IP/self-redirect, DNS resolution failure, or naive/past `expires_at`. |
| `429 Too Many Requests` | Rate limit exceeded (includes `Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining`). |
| `503 Service Unavailable` | Short-code collision retries exhausted (includes `Retry-After: 1`). |

### Redirect to Original URL

`GET /{short_code}`

Redirects to the original URL with `307 Temporary Redirect` and security/cache headers (`Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` for expiring links or `private, max-age=300` for non-expiring links). Invalid short-code formats return `404` immediately without querying the database.

| Status | Description |
|---|---|
| `307 Temporary Redirect` | Redirects via `Location` header. |
| `404 Not Found` | Short code is invalid, does not exist, or has expired. |
| `429 Too Many Requests` | Rate limit exceeded. |

### Health & Readiness

- **`GET /health`** — Liveness probe:
  ```json
  { "status": "ok" }
  ```
- **`GET /ready`** — Readiness probe verifying PostgreSQL (`SELECT 1`) and Redis (`PING`):
  - `200 OK` (`"status": "ok"`) when PostgreSQL is reachable and Redis is healthy or disabled.
  - `200 OK` (`"status": "degraded"`) when PostgreSQL is healthy and Redis is unreachable (service continues via PostgreSQL + in-memory fallback).
  - `503 Service Unavailable` (`"status": "unavailable"`) when PostgreSQL is unreachable.

Every HTTP response also includes an `X-Request-ID` header (echoed from the request or generated automatically) correlated with structured JSON logs.

## Testing & Quality Checks

Run the full local CI check suite:

```bash
make check
```

Or run unit tests without a running PostgreSQL instance:

```bash
make test-unit
```

Verify migration consistency:

```bash
make migrate-check
```

## Deployment

### Docker Compose (App + PostgreSQL + Redis)

Starts PostgreSQL, Redis, runs `alembic upgrade head`, and starts the API on port `8000`:

```bash
make docker-up
```

Verify the stack:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

### Standalone Production Docker Build

The multi-stage `Dockerfile` installs locked production dependencies (`uv sync --frozen --no-dev`) and runs as a non-root user (`appuser`) with a built-in `/health` `HEALTHCHECK`:

```bash
make docker-build
docker run -p 8000:8000 \
  -e DATABASE_URL="postgresql+asyncpg://user:pass@host:5432/url_shortener" \
  -e REDIS_URL="redis://host:6379/0" \
  -e BASE_URL="https://sho.rt" \
  -e ENVIRONMENT="production" \
  url-shortener:local
```

### CI Pipeline

GitHub Actions (`.github/workflows/ci.yml`) runs on pushes to `main` and pull requests:

- **Lint & Type Check:** `ruff check .`, `ruff format --check .`, `pyright app`
- **Tests & Coverage:** PostgreSQL 16 + Redis 7 service containers, `alembic upgrade head`, `alembic check`, `pytest --cov=app --cov-fail-under=85`
- **Security Scan:** `ruff check --select S app` and `pip-audit`
- **Docker Build:** verifies the multi-stage production image builds cleanly

### Expired-URL Cleanup CLI

Expired links are hidden immediately on redirect and replaced on resubmission, and can be purged in batches from PostgreSQL without locking the table:

```bash
# Preview how many expired links would be deleted
uv run python -m app.cli.cleanup --dry-run

# Delete expired links in batches (default --batch-size is 1000)
uv run python -m app.cli.cleanup --batch-size 1000
```

The command is idempotent and safe to run on a schedule. Example `cron` entry (runs hourly):

```cron
0 * * * * cd /path/to/url-shortener && uv run python -m app.cli.cleanup --batch-size 1000 >> /var/log/url-shortener-cleanup.log 2>&1
```

In Docker / Kubernetes, run the same image with command `python -m app.cli.cleanup --batch-size 1000` as a scheduled CronJob.

## Architecture

The application follows a layered architecture with strict dependency boundaries:

- **API & Middleware (`app/api/`):** HTTP routing, dependency injection, rate limiting, health probes, and `X-Request-ID` structured access logging.
- **Core (`app/core/`):** Validated config, SSRF/DNS URL validator, Base62 short-code generation, Redis cache, rate limiter, JSON logging, and domain exceptions.
- **Service (`app/services/`):** Idempotent URL creation, collision retry handling, expiration checks, and cache-aside orchestration.
- **Repository (`app/repositories/`):** Async SQLAlchemy data access.
- **Model & Schema (`app/models/`, `app/schemas/`):** PostgreSQL schema (unique constraints, partial `expires_at` index, `eager_defaults`) and Pydantic request/response contracts.

## Current Scope

Covers idempotent URL creation, SSRF-safe validation, cached redirection with graceful fallback, expiration management, per-IP rate limiting, structured logging, health/readiness probes, containerization, and CI.

Authentication, click analytics, custom aliases, and administrative endpoints are intentionally out of scope for the current release.

## License

Licensed under the [MIT License](LICENSE).
