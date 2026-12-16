.PHONY: help install run test test-unit test-cov lint format format-check typecheck security check migrate migrate-down migrate-check revision docker-build docker-up docker-down clean

.DEFAULT_GOAL := help

help: ## Show available make targets
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n\nTargets:\n"} /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

install: ## Install all dependencies with uv
	uv sync

run: ## Start the development server with auto-reload
	uv run uvicorn app.main:create_app --factory --reload

test: ## Run the full test suite (unit + integration)
	uv run pytest -v

test-unit: ## Run unit and mocked API tests only (no database required)
	uv run pytest -v -m "not integration"

test-cov: ## Run full test suite with coverage (minimum 85%)
	uv run pytest -v --cov=app --cov-report=term-missing --cov-fail-under=85

lint: ## Run Ruff linter
	uv run ruff check .

format: ## Format code with Ruff
	uv run ruff format .

format-check: ## Check code formatting with Ruff
	uv run ruff format --check .

typecheck: ## Run Pyright static type checker
	uv run pyright app

security: ## Run Bandit security rules (Ruff S) and pip-audit
	uv run ruff check --select S app
	uv run pip-audit

check: lint format-check typecheck security test-cov ## Run all CI checks locally

migrate: ## Apply all pending Alembic migrations
	uv run alembic upgrade head

migrate-down: ## Roll back the most recent Alembic migration
	uv run alembic downgrade -1

migrate-check: ## Verify Alembic migrations match SQLAlchemy models
	uv run alembic check

revision: ## Generate a new Alembic migration (usage: make revision msg="description")
	@if [ -z "$(msg)" ]; then echo "Error: pass msg=\"migration description\""; exit 1; fi
	uv run alembic revision --autogenerate -m "$(msg)"

docker-build: ## Build the production Docker image
	docker build -t url-shortener:local .

docker-up: ## Start app, PostgreSQL, and Redis via Docker Compose
	docker compose up --build

docker-down: ## Stop Docker Compose stack
	docker compose down

clean: ## Remove local cache, coverage, and build artifacts
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov dist
