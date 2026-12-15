# MedClarity

MedClarity records a consented doctor-patient consultation and explains what the clinician said in plain language, in the patient's language, including medicines and next steps.

## Overview

MedClarity is a web chat agent for patients and caregivers in Nigeria. A patient records a consultation with the clinician's consent, or uploads a recording. The product transcribes the visit, extracts the clinician's instructions, explains the condition, tests, medicines, follow-up, and warning signs with transcript evidence, answers follow-up questions from the visit and a medicine reference, translates the explanation into five languages, and reads it aloud in English and Hausa.

The product explains the consultation. It does not diagnose, change a dose, recommend treatment, or replace the clinician or pharmacist.

## Specification

The product specification is the source of truth for what to build: [`docs/MedClarity/`](docs/MedClarity/).

Start with [`overview.md`](docs/MedClarity/overview.md) for scope and boundaries, or [`screens.md`](docs/MedClarity/screens.md) for the screen map.

## Project structure

```
docs/MedClarity/   Product specification (authoring-bprd)
client/            Next.js App Router web client
server/            FastAPI monolith and persistence
eval/              Model quality evaluation harness
infra/             Container, environment, and deployment configuration
.contracts/        Frozen HTTP/JSON contract and generated entity schemas
.assets/           Visual asset ledger and source slots
.decisions/        Architecture decision records
```

## Development

Requirements: Node.js 24.20 with pnpm 9.15.9, Python 3.14 with uv, and optionally Docker for the local
PostgreSQL 17 and MinIO stack.

### Quick start

Install the JavaScript workspace and both Python environments:

```sh
pnpm install
uv sync --project server
uv sync --project eval
```

The same sequence is available as `make install` (or `pnpm run install:all`). Copy `.env.example` to a
local `.env` and fill in local values; `.env` is ignored by Git.

### Commands

Each command is available as a root script (`pnpm run <script>`) and mirrored by a `make` target
(`make <target>`, such as `make client-dev` and `make server-test`). Run them from the repository root;
the raw commands are listed below.

| Task | Command | Make target |
|---|---|---|
| Install and sync | `pnpm install && uv sync --project server && uv sync --project eval` | `install` |
| Client dev server | `pnpm --dir client dev` | `client-dev` |
| Client production build | `pnpm --dir client build` | `client-build` |
| Client lint | `pnpm --dir client lint` | `client-lint` |
| Client logic tests | `pnpm --dir client test` | `client-test` |
| Client browser tests | `pnpm --dir client test:e2e` | `client-test-e2e` |
| Server dev server | `uv run --directory server uvicorn app.main:app --reload` | `server-dev` |
| Server lint | `uv run --directory server ruff check .` | `server-lint` |
| Server type check | `uv run --directory server mypy app` | `server-type` |
| Server tests | `uv run --directory server pytest` | `server-test` |
| Evaluation harness tests | `uv run --directory eval pytest` | `eval-test` |
| Evaluation harness lint | `uv run --directory eval ruff check .` | `eval-lint` |
| Contract lint | `pnpm --package=@redocly/cli dlx redocly lint .contracts/api/openapi.yaml` | `contracts-lint` |

The root workspace also wires aggregate `lint` and `test` scripts and matching Make targets. Client,
server, and evaluation source trees are added by the remaining Phase 0 tasks, so the application
commands become available as those areas land.

Agent rules live in [`AGENTS.md`](AGENTS.md); read the nearest file at or above the paths you change.

## Status

Phase 0 (Foundation) is in progress: the workspace manifests, pinned toolchains, lockfiles, command
wiring, and environment template are in place. Product features are not implemented yet.

## License

No license has been chosen yet.
