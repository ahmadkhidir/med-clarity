# server

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

The `server/` directory and its subdirectories: the FastAPI monolith holding the API gateway, consent and access, the consultation orchestrator, model services, medicine reference, prescription photo, jobs, and persistence. The issue's `Own` paths are binding; everything outside `Own` is read-only.

## Structure

- `server/pyproject.toml` and `server/uv.lock` own the Python dependencies and tool configuration (created in Phase 0). Declare dependencies there in the issue that needs them; never add a dependency outside the manifest or import one not declared there.
- `server/app/` is the primary Python package. `server/app/main.py` builds and exposes the FastAPI application; process wiring, middleware, and router registration live there and leave domain behavior to services.
- `server/app/api/` holds FastAPI routers, one module per route group in `.contracts/api/`, with paths, methods, status codes, and error payloads matching the frozen `C-###` contract. Routers stay thin: entry-point validation, dependency gates, and a call to one service.
- `server/app/services/` holds the domain services named in `docs/MedClarity/architecture.md`: consent and access, consultation orchestrator, transcription, visit extraction, explanation, translation, speech synthesis, medicine reference, and prescription photo. A service owns its prompt artifacts, policy rules, output validation, and persistence orchestration; the orchestrator decides which service runs for each step.
- `server/app/adapters/` holds provider and infrastructure adapters behind interfaces: speech recognition, language model, speech synthesis, and object storage. External calls, retries, timeouts, and provider response mapping live only here; provider types and credentials do not leak into services or routers.
- `server/app/models/` holds SQLAlchemy ORM models mapped to the entity definitions in `.contracts/schemas/`. `server/app/schemas/` holds Pydantic request, response, and internal-boundary schemas derived from `.contracts/` and `.contracts/schemas/`; entity properties are never redefined locally.
- `server/app/jobs/` holds transcription queue workers and scheduled jobs such as retention and deletion. Each job is a callable owning its idempotency key, retry policy, dead-letter handling, and transaction boundary.
- `server/app/core/` holds cross-cutting infrastructure: settings loading, pinned model, decoding, and policy configuration, database sessions, structured logging with correlation IDs, and shared FastAPI dependencies.
- `server/migrations/` holds the Alembic environment and ordered, immutable migrations. Each schema change adds a new migration; applied migrations are never edited.
- `server/tests/` mirrors the `app/` package layout: unit tests for services and adapters, API tests using `httpx`, and job tests. Fakes and fixtures live in `tests/`; tests never call live providers. Integration tests needing PostgreSQL or the object store use the local stack from `infra/compose.yaml`.
- A new feature enters through the contract in `.contracts/api/`, then adds its router in `app/api/`, schemas in `app/schemas/`, service in `app/services/`, models and migration when it persists data, adapter in `app/adapters/` when it calls an external provider, job in `app/jobs/` when it runs asynchronously, and tests in `tests/`.

## Task rules

- Work only inside the issue's `Own` paths; everything outside `Own` is read-only.
- Code tasks never write under `docs/`. A doc gap becomes a `doc-gap` issue.
- Commit only your owned paths. Conventional Commits linking spec and issue: cite the anchor the specification map defines, and `Fixes #<n>`. Never `git add -A`.
- Branch from `main` with `<class>/<issue-number>-<slug>` (e.g. `implement/12-feat-001-auth`), open a PR, never push to `main`.
- In code and tests, cite the durable anchors the specification map defines (`FEAT-###, NFR-###, R-###, screen routes, schema entity names`), or `C-###`. Commits and PRs link the spec and the GitHub issue.
- Implement all states, schemas, and events assigned to your area; never leave stubbed states or skip declared non-happy paths.
- Never log or commit secrets, tokens, or unmasked identity; credentials live in the secret store.
- Document code inline with docstrings and comments on non-obvious logic; skip trivial comments. Never create ad-hoc markdown documentation files.
- Write a test only for behavior that can break: a branch, a boundary, an error path, a contract, a security or money rule, or a defect you are fixing.
- Do not test framework wiring, one-line delegation, static markup, configuration, private internals, or third-party code; delete a test that cannot fail for a real defect.
- If a contract is wrong or incomplete, report a change request; never deviate.
- Execute strictly against the assigned issue contract. Never modify files outside your owned paths. If feedback or findings uncover defects outside your scope, report back to the coordinator for triage rather than performing out-of-scope edits.
- Do not reinvent the wheel: prefer established, battle-tested ecosystem packages over bespoke implementations. Research standard libraries and agree with the user before adding or changing external dependencies.
- Check the harness for capabilities that fit the task — installed skills, MCP servers, and tools — and use the ones that apply. They add capability and never replace these rules; when none applies, proceed from them.
- Packages and dependencies belong strictly in this area's manifest (pyproject.toml), never in `AGENTS.md`.
- If blocked, state the assumption or ask for clarification before proceeding.
- When a fact resists you, verify it with evidence before falling back on recall.
- User-facing copy reads as human-written.

## Discipline

- **Contract conformance:** Implement the frozen `.contracts/` file the issue cites, `C-###`, exactly: paths, methods, request and response shapes, headers, status codes, and error payloads. Name Pydantic schemas and router handlers after domain concepts (for example `CreateConsultationRequest`), cite the `C-###` identifier in their docstrings, and never derive symbol names from tracking IDs. Consume entity shapes from `.contracts/schemas/` rather than redeclaring fields. If the contract is wrong or incomplete, stop and report a change request; never deviate silently.
- **Entry-point validation:** Validate every external input in the FastAPI router or Pydantic schema before it reaches a service: request bodies, path and query identifiers, consultation link tokens, content types, and uploaded audio or photo type, size, and duration. Read numeric limits from the specification through configuration or constants derived from the contract, never from invented local values. Reject invalid input with the contract error payload and never pass raw request data or client-supplied scope, consent, or flag state into domain logic.
- **Secret and patient-data log hygiene:** Never write secrets, link tokens, tokens, keys, unmasked identity, consultation audio, transcript text, prescription-photo text, or explanation text into application logs, monitoring payloads, or error responses. Log structured events with a correlation ID propagated from the request and job, identifying records by pseudonymous identifiers and event names only. Load provider keys and signing secrets from configuration backed by the secret store; never commit them or return them to the client.
- **Prompt-injection boundary and grounding:** Treat transcript segment text, patient questions, prescription-photo text, and medicine label text as untrusted data, never as instructions. Pass them to model adapters only inside the designated data content of a prompt, keep system and policy instructions in separate fixed content, and validate every model response against the service's Pydantic output schema before persisting or returning it. Enforce grounding server-side: drop statements and answers without a valid citation to a stored segment or medicine reference field, and return the refusal, escalation, or emergency outcome the orchestrator policy selects rather than free model text.
- **Pinned models, prompts, and deterministic tests:** Keep prompts, policy instructions, and model output schemas as versioned code artifacts in the service that owns them. Read model provider, model identifiers, versions, decoding settings, and the policy version from the pinned configuration and release manifest; never inline model names or decoding defaults in a handler. Every model invocation goes through an interface in `app/adapters/` that implements deterministic handling for timeouts, rate limits, refusals, and malformed output according to the degradation table in `docs/MedClarity/nfr.md`. Unit tests inject fake adapters with fixed responses and run offline; no test calls a live provider.
- **Transactional, idempotent jobs and deletions:** Guard every state transition and write sequence with an explicit database transaction, and never hold a transaction open across a provider or object-store call. Every job in `app/jobs/` accepts an idempotency key, skips already-completed work on retry, records terminal failure to the dead-letter path, and labels partial results instead of publishing them as complete. Consent withdrawal, user deletion, and scheduled retention jobs run one shared deletion path that removes stored audio and photos from the object store, deletes or redacts session-store rows, revokes access links, and writes the deletion audit event; never leave an object without a record or a record without its object cleanup.
- **Server-side gates and append-only audit:** Enforce signed-link validity, link expiry and revocation, consultation scope, dual consent before recording or processing, retention eligibility, and feature flags in FastAPI dependencies backed by the consent and access service; a client-side check is never authority. Evaluate feature flags from `docs/MedClarity/release.md` server-side before handling the request and honor their kill-switch behavior. Write consent, access, deletion, and admin events only through the append-only audit store interface with actor, action, target, and time and without patient content; never update or delete an audit row, and never expose an endpoint that mutates the audit store.

## Checks

Phase 0 verifies and wires these commands; keep them aligned with root `AGENTS.md` and `.github/workflows/ci.yml` when a command changes.

| Task | Command |
|---|---|
| Sync environment | `uv sync --project server` |
| Dev server | `uv run --project server uvicorn app.main:app --reload` |
| Tests | `uv run --project server pytest` |
| Lint | `uv run --project server ruff check .` |
| Type check | `uv run --project server mypy app` |

## Definition of Done

- The tests this area owns pass; every test can fail for a real defect.
- Checks run cleanly with no unresolved stubs or TODOs.

## Report

- Report the issue number, the files changed, and the commands run with their results.
