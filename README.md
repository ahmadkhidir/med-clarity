# MedClarity

MedClarity records a consented doctor-patient consultation and explains what the clinician said in plain language, in the patient's language, including medicines and next steps.

## Overview

MedClarity is a web chat agent for patients and caregivers in Nigeria. A patient records a consultation with the clinician's consent, or uploads a recording. The product transcribes the visit, extracts the clinician's instructions, explains the condition, tests, medicines, follow-up, and warning signs with transcript evidence, answers follow-up questions from the visit and a medicine reference, translates the explanation into five languages, and reads it aloud in English and Hausa.

The product explains the consultation. It does not diagnose, change a dose, recommend treatment, or replace the clinician or pharmacist.

## Screens

Design references from the MedClarity Stitch project (`projects/17458754848807280155`):

| Welcome | Consent | Record |
|---|---|---|
| <img src=".github/readme/screens/welcome.png" alt="Welcome screen design" width="230"> | <img src=".github/readme/screens/consent.png" alt="Consent screen design" width="230"> | <img src=".github/readme/screens/record.png" alt="Record screen design" width="230"> |

| Consultation Chat | History | Settings |
|---|---|---|
| <img src=".github/readme/screens/consultation-chat.png" alt="Consultation Chat screen design" width="230"> | <img src=".github/readme/screens/history.png" alt="History screen design" width="230"> | <img src=".github/readme/screens/settings.png" alt="Settings screen design" width="230"> |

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
PostgreSQL 17 and MinIO-compatible S3 stack.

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

The root workspace also wires aggregate `lint` and `test` scripts and matching Make targets.

Agent rules live in [`AGENTS.md`](AGENTS.md); read the nearest file at or above the paths you change.

## Status

Phases 0 through 4 are complete:

- **Phase 0 (Foundation & Tooling):** workspace manifests, pinned toolchains, client and server
  foundations, design tokens, data and storage baseline, evaluation harness, CI, containers, and
  deployment manifests.
- **Phase 1 (FEAT-001 — Capture dual consent):** consultation start and consent/access endpoints,
  session and link plumbing, and the Consent screen.
- **Phase 2 (FEAT-002 — Capture a consultation recording):** recording upload, status, and audio
  streaming endpoints, browser capture/upload flow, and the Record screen.
- **Phase 3 (FEAT-003 — Transcribe the consultation with speaker labels):** transcription queue and
  C-015/C-016 endpoints, the Consultation Chat transcript view with line playback, clarity markers,
  and transcription retry states.
- **Phase 4 (FEAT-004 — Extract the clinician's instructions):** visit extraction queue and
  C-017/C-028 summary endpoints, the five-section visit summary with source citations, flag-driven
  item states, medicine reference matching, and extraction retry states.

The remaining P0 features are planned next in priority order, beginning with **FEAT-005**
(explain the visit with transcript evidence) — see [`docs/MedClarity/features.md`](docs/MedClarity/features.md)
for the full inventory.

## License

No license has been chosen yet.
