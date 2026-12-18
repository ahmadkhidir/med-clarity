.DEFAULT_GOAL := help

.PHONY: help install client-dev client-run client-build client-lint client-test client-test-e2e \
	server-dev server-run server-workers server-lint server-type server-test eval-test eval-lint contracts-lint lint test

help:
	@printf '%s\n' \
		'install            Install JavaScript dependencies and sync Python environments' \
		'client-dev         Start the Next.js dev server' \
		'client-run         Build and run the production client' \
		'client-build       Build the Next.js client for production' \
		'client-lint        Run client ESLint' \
		'client-test        Run client Vitest logic tests' \
		'client-test-e2e    Run Playwright browser tests' \
		'server-dev         Start the FastAPI dev server' \
		'server-run         Start the dev server with background workers' \
		'server-workers     Start server background workers only' \
		'server-lint        Run server Ruff checks' \
		'server-type        Run server mypy type checks' \
		'server-test        Run server pytest suite' \
		'eval-test          Run evaluation harness pytest suite' \
		'eval-lint          Run evaluation harness Ruff checks' \
		'contracts-lint     Lint the OpenAPI contract' \
		'lint               Run all linters' \
		'test               Run client, server, and eval unit tests'

install:
	pnpm install
	uv sync --project server
	uv sync --project eval

client-dev:
	pnpm --dir client dev

client-run:
	pnpm --dir client build
	pnpm --dir client start

client-build:
	pnpm --dir client build

client-lint:
	pnpm --dir client lint

client-test:
	pnpm --dir client test

client-test-e2e:
	pnpm --dir client test:e2e

server-dev:
	uv run --directory server uvicorn app.main:app --reload

server-run:
	@trap 'kill $$(jobs -p) 2>/dev/null || true' 0 INT TERM; \
	uv run --directory server python -m app.jobs.transcription & \
	uv run --directory server python -m app.jobs.extraction & \
	uv run --directory server python -m app.jobs.explanation & \
	uv run --directory server uvicorn app.main:app --reload

server-workers:
	@trap 'kill $$(jobs -p) 2>/dev/null || true' 0 INT TERM; \
	uv run --directory server python -m app.jobs.transcription & \
	uv run --directory server python -m app.jobs.extraction & \
	uv run --directory server python -m app.jobs.explanation & \
	wait

server-lint:
	uv run --directory server ruff check .

server-type:
	uv run --directory server mypy app

server-test:
	uv run --directory server pytest

eval-test:
	uv run --directory eval pytest

eval-lint:
	uv run --directory eval ruff check .

contracts-lint:
	pnpm --package=@redocly/cli dlx redocly lint .contracts/api/openapi.yaml

lint: client-lint server-lint eval-lint contracts-lint

test: client-test server-test eval-test
