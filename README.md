# URL Shortener API

A URL shortening service built with **FastAPI, SQLAlchemy, and PostgreSQL**. It provides an API for creating short URLs, redirecting users to their original destinations, and optionally setting expiration dates.

## Features

- Create short URLs from valid HTTP and HTTPS URLs with idempotent deduplication (`201 Created` for new links, `200 OK` for existing active links).
- Generate cryptographically random six-character Base62 short codes with reserved-path protection.
- SSRF / phishing protection blocking private, loopback, link-local, metadata, and reserved IPv4/IPv6 ranges (including DNS resolution checks), embedded credentials, and self-redirect loops.
- Optional timezone-aware URL expiration with `404 Not Found` for expired or nonexistent links.
- Redis-backed redirect caching and per-IP rate limiting with graceful fallback if Redis is unavailable.
- Structured JSON logging with `X-Request-ID` propagation, plus `/health` and `/ready` probes.
- Multi-stage non-root Docker build, Docker Compose stack (app + PostgreSQL + Redis), and GitHub Actions CI.

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.12+ |
| API Framework | FastAPI |
| Database | PostgreSQL |
| Cache & Rate Limiting | Redis (with graceful fallback) |
| ORM | SQLAlchemy (Async) |
| Database Driver | asyncpg |
| Migrations | Alembic |
| Validation | Pydantic |
| Testing & Coverage | pytest + pytest-cov |
| Type Checking | Pyright |
| Linting & Formatting | Ruff |
| Package Management | uv |

## Project Structure

```text
url-shortener/
├── app/
│   ├── api/
│   │   ├── dependencies.py
│   │   ├── health.py
│   │   ├── middleware.py
│   │   └── v1/
│   │       └── urls.py
│   ├── core/
│   │   ├── cache.py
│   │   ├── config.py
│   │   ├── exceptions.py
│   │   ├── logging.py
│   │   ├── rate_limit.py
│   │   ├── short_code.py
│   │   └── url_validator.py
│   ├── db/
│   │   ├── base.py
│   │   └── session.py
│   ├── models/
│   │   └── url.py
│   ├── repositories/
│   │   └── url.py
│   ├── schemas/
│   │   └── url.py
│   ├── services/
│   │   └── url.py
│   └── main.py
├── alembic/
├── tests/
├── .github/workflows/ci.yml
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
├── uv.lock
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.12+
- PostgreSQL
- [uv](https://docs.astral.sh/uv/)

### 1. Clone the repository

```bash
git clone <repository-url>
cd url-shortener
```

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure environment variables

Create a `.env` file in the project root:

```env
DATABASE_URL=postgresql+asyncpg://username:password@localhost:5432/url_shortener
TEST_DATABASE_URL=postgresql+asyncpg://username:password@localhost:5432/url_shortener_test
BASE_URL=http://localhost:8000
ALLOW_PRIVATE_URLS=false
DNS_TIMEOUT_SECONDS=2.0
```

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URL used by the application. Required. |
| `TEST_DATABASE_URL` | PostgreSQL connection URL used for integration testing. Optional. |
| `BASE_URL` | Base URL used when constructing shortened URLs. Defaults to `http://localhost:8000`. |
| `ENVIRONMENT` | Runtime environment (`development`, `staging`, `production`). Defaults to `development`. |
| `LOG_LEVEL` | Structured JSON log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). Defaults to `INFO`. |
| `ENABLE_DOCS` | Enable/disable `/docs`, `/redoc`, and `/openapi.json`. Defaults to `true` outside `production`, `false` in `production`. |
| `CORS_ORIGINS` | JSON list of allowed CORS origins. Defaults to `[]`. |
| `ALLOW_PRIVATE_URLS` | Allow shortening private, loopback, link-local, or reserved IP targets (for local dev only). Defaults to `false`. |
| `DNS_TIMEOUT_SECONDS` | Timeout in seconds for DNS resolution when validating target hostnames. Defaults to `2.0`. |
| `DB_POOL_SIZE` | SQLAlchemy connection pool size. Defaults to `10`. |
| `DB_MAX_OVERFLOW` | Maximum overflow connections above pool size. Defaults to `20`. |
| `DB_POOL_RECYCLE` | Connection recycle interval in seconds. Defaults to `1800`. |
| `DB_COMMAND_TIMEOUT` | PostgreSQL `asyncpg` statement timeout in seconds. Defaults to `10.0`. |
| `REDIS_URL` | Optional Redis URL (e.g. `redis://localhost:6379/0`) for redirect caching and distributed rate limiting. Falls back gracefully if unset or unreachable. |
| `REDIS_SOCKET_TIMEOUT` | Redis socket/connect timeout in seconds. Defaults to `1.0`. |
| `CACHE_TTL_SECONDS` | Default redirect cache TTL in seconds (automatically capped to remaining URL expiration). Defaults to `300`. |
| `RATE_LIMIT_ENABLED` | Enable/disable API rate limiting. Defaults to `true`. |
| `RATE_LIMIT_CREATE_PER_MINUTE` | Max `POST /api/v1/urls` requests per IP per minute. Defaults to `30`. |
| `RATE_LIMIT_REDIRECT_PER_MINUTE` | Max `GET /{short_code}` requests per IP per minute. Defaults to `300`. |

The application loads settings from `.env` using Pydantic Settings.

Keep credentials out of version control. Do not commit your `.env` file.

### 4. Run database migrations

```bash
uv run alembic upgrade head
```

### 5. Start the application

```bash
uv run uvicorn app.main:create_app --factory --reload
```

The API will be available at:

`http://127.0.0.1:8000`

Interactive documentation:

- Swagger UI: `/docs`
- ReDoc: `/redoc`

## API Reference

### Create a Short URL

`POST /api/v1/urls`

Creates a shortened URL.

**Request:**

```json
{
  "original_url": "https://example.com"
}
```

Expiration is optional:

```json
{
  "original_url": "https://example.com",
  "expires_at": "2027-12-31T23:59:59Z"
}
```

**Response: `201 Created` (new short URL) or `200 OK` (existing active short URL)**

If the same `original_url` is submitted again while an active, unexpired short URL already exists, the existing short URL is returned idempotently with status `200 OK` and the same response schema. If the previous link has expired, a new short URL is created with status `201 Created`.

```json
{
  "original_url": "https://example.com/",
  "short_code": "aB123x",
  "short_url": "http://localhost:8000/aB123x",
  "expires_at": null
}
```

**Validation & Security:**

- Only valid HTTP and HTTPS URLs are accepted.
- URLs with embedded credentials (`user:pass@host`) are rejected.
- Self-referential URLs pointing to `BASE_URL` are rejected (prevents redirect loops).
- When `ALLOW_PRIVATE_URLS=false` (default), loopback, private, link-local, metadata, and reserved IPv4/IPv6 addresses — as well as hostnames resolving to them or failing DNS resolution — are rejected with `422 Unprocessable Entity`.
- Expiration timestamps must be timezone-aware and in the future.

### Redirect to Original URL

`GET /{short_code}`

Redirects the client to the original URL associated with the supplied short code.

| Status | Description |
|---|---|
| `307 Temporary Redirect` | Successfully redirects to the original URL. |
| `404 Not Found` | Short code does not exist or has expired. |

### Health & Readiness

- `GET /health` — Liveness probe returning `200 {"status": "ok"}`.
- `GET /ready` — Readiness probe checking PostgreSQL (`SELECT 1`) and Redis (`PING`). Returns `200` with `"status": "ok"` (or `"degraded"` if Redis is unreachable, since redirects gracefully fall back to PostgreSQL) and `503` if PostgreSQL is unavailable.

## URL Expiration

URLs can be created with or without an expiration date.

- URLs without an expiration date remain available.
- URLs with a future expiration date remain available until expiration.
- Expired URLs are treated as unavailable.
- Expiration is checked whenever a short URL is requested.

Expiration timestamps should use timezone-aware ISO 8601 formats.

## Testing & Quality Checks

Run the complete test suite with coverage (minimum 85% enforced):

```bash
uv run pytest -v --cov=app --cov-report=term-missing --cov-fail-under=85
```

Run linting, formatting, type checking, and security scans:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright app
uv run ruff check --select S app
uv run pip-audit
```

Verify database migration consistency:

```bash
uv run alembic check
```

## Deployment

### Docker Compose (App + PostgreSQL + Redis)

Start the full stack (automatically runs `alembic upgrade head` before starting the API):

```bash
docker compose up --build
```

Verify health and readiness:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

### Standalone Production Docker Build

The multi-stage `Dockerfile` installs locked production dependencies via `uv` and runs as a non-root user (`appuser`) with a built-in `/health` `HEALTHCHECK`:

```bash
docker build -t url-shortener:latest .
docker run -p 8000:8000 \
  -e DATABASE_URL="postgresql+asyncpg://user:pass@host:5432/url_shortener" \
  -e REDIS_URL="redis://host:6379/0" \
  -e BASE_URL="https://sho.rt" \
  -e ENVIRONMENT="production" \
  url-shortener:latest
```

### CI Pipeline

GitHub Actions (`.github/workflows/ci.yml`) runs on pushes to `main` and pull requests:
- **Lint & Type Check:** `ruff check`, `ruff format --check`, `pyright app`
- **Tests & Coverage:** PostgreSQL + Redis service containers, `alembic upgrade head`, `alembic check`, `pytest --cov=app --cov-fail-under=85`
- **Security Scan:** `ruff check --select S app` and `pip-audit`
- **Docker Build:** verifies the multi-stage production image builds cleanly

## Database Migrations

Generate a migration after modifying database models:

```bash
uv run alembic revision --autogenerate -m "migration description"
```

Apply migrations:

```bash
uv run alembic upgrade head
```

Roll back the most recent migration:

```bash
uv run alembic downgrade -1
```

## Architecture

The application follows a layered architecture:

- **API layer:** Handles HTTP requests, responses, and input validation.
- **Service layer:** Contains business logic and application rules.
- **Repository layer:** Handles database operations.
- **Model layer:** Defines database entities.
- **Schema layer:** Defines request and response validation.

This separation promotes maintainability, testability, and clear responsibility boundaries.

## Current Scope

The current implementation covers idempotent URL creation, SSRF-safe URL validation, redirection with Redis caching and graceful fallback, expiration management, per-IP rate limiting, structured logging, health/readiness probes, containerization, and CI.

Authentication, click analytics, custom aliases, and administrative functionality are not currently implemented.

## License

Add a license before distributing this project.
