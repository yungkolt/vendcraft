# Vendcraft developer tasks. Works with GNU make on Linux/macOS, WSL and Git Bash on Windows.
SHELL := bash
.DEFAULT_GOAL := help

TEST_DB_URL ?= postgresql+psycopg://vendcraft:vendcraft@localhost:5432/vendcraft_test
PY_PROJECTS := api worker cli
# Projects with tests that need Postgres.
DB_PROJECTS := api worker

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

## ---- Stack ----------------------------------------------------------------
.PHONY: up down logs ps
up: ## Build and start the local stack (postgres, azurite, api, worker, web)
	docker compose up -d --build
	@echo "Console: http://localhost:5173   API docs: http://localhost:8000/docs"

down: ## Stop the stack (keeps data volumes)
	docker compose down

logs: ## Follow logs from all services
	docker compose logs -f --tail=100

ps: ## Show service status
	docker compose ps

## ---- Setup ----------------------------------------------------------------
.PHONY: install
install: ## Install Python and Node dependencies locally
	for p in $(PY_PROJECTS); do (cd $$p && uv sync); done
	cd web && pnpm install
	pre-commit install || echo "pre-commit not installed: uv tool install pre-commit"

## ---- Quality --------------------------------------------------------------
.PHONY: fmt lint test test-integration check
fmt: ## Format all code
	for p in $(PY_PROJECTS); do (cd $$p && uv run ruff format . && uv run ruff check --fix .); done
	cd web && pnpm format
	terraform fmt -recursive .

lint: ## Lint and type-check everything
	for p in $(PY_PROJECTS); do (cd $$p && uv run ruff format --check . && uv run ruff check . && uv run mypy); done
	cd web && pnpm format:check && pnpm lint && pnpm typecheck
	terraform fmt -check -recursive .

test: ## Unit tests (no database or cloud needed)
	for p in $(PY_PROJECTS); do (cd $$p && uv run pytest -m "not integration"); done
	cd web && pnpm test

test-integration: ## Integration tests against the compose Postgres (make up first)
	cd api && VENDCRAFT_DATABASE_URL=$(TEST_DB_URL) uv run alembic upgrade head
	for p in $(DB_PROJECTS); do (cd $$p && VENDCRAFT_TEST_DATABASE_URL=$(TEST_DB_URL) uv run pytest -m integration); done

check: lint test tf-test ## Everything CI runs, minus Docker builds

## ---- Terraform ------------------------------------------------------------
.PHONY: tf-test
tf-test: ## Validate and test Terraform modules (mock providers, no Azure sign-in)
	cd platform/identity && terraform init -backend=false -input=false >/dev/null && terraform validate && terraform test

## ---- Database -------------------------------------------------------------
.PHONY: migrate migration
migrate: ## Apply migrations in the running api container
	docker compose exec api alembic upgrade head

migration: ## Create a migration: make migration m="add tenants"
	docker compose exec api alembic revision --autogenerate -m "$(m)"

## ---- Worker tools ---------------------------------------------------------
.PHONY: worker-tools
worker-tools: ## Show tool versions inside the worker container
	docker compose exec worker terraform version
	docker compose exec worker pwsh -NoProfile -Command "Get-Module -ListAvailable Pester, Maester | Format-Table Name, Version"
