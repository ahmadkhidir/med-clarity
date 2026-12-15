# ADR-001: Technology stack and platform choices

- Status: Accepted
- Date: 2026-12-15

## Context

The MedClarity specification defines a browser SPA on a low-end Android phone and 3G connection, a single
deployable backend holding consent, orchestration, and model-call modules, and relational, object, audit,
and medicine-reference stores. Quality targets include fast first page load, WCAG 2.2 AA, pinned model
versions, strict retention and deletion, a $10 monthly prototype ceiling, and model quality bars evaluated
before release. The repository starts greenfield with specifications only.

## Decision

The following stack and platform choices are adopted:

| Layer | Choice | Version or pin |
|---|---|---|
| Client | Next.js App Router, React, TypeScript | Next.js 16.5, React 19.3, TypeScript 7.0 |
| Client styling | Tailwind CSS driven by CSS custom properties generated from branding tokens | Tailwind CSS 4.3 |
| UI design and QA | Stitch MCP for screen and design-system work; browser MCP for rendered inspection and diagnostics; Playwright for repeatable browser tests | Stitch MCP; browser MCP; Playwright 1.66 |
| Client tests | Vitest and Testing Library for logic; Playwright for browser journeys | Vitest 5.1, Testing Library, Playwright 1.66 |
| Server | Python with FastAPI and Pydantic | Python 3.14, FastAPI 0.168, Pydantic 2 |
| Server persistence | SQLAlchemy 2 with Alembic migrations | SQLAlchemy 2.14, Alembic 1 |
| Server tests and checks | pytest, httpx, Ruff, mypy | Pinned in `server/pyproject.toml` and `server/uv.lock` |
| Package management | pnpm for JavaScript and workspace scripts; uv for Python projects | `pnpm` pinned in root `package.json`; `uv` lockfiles for `server/` and `eval/` |
| Data stores | PostgreSQL 17 for session, medicine reference, append-only audit events, and the transcription job queue; S3-compatible object storage for audio and photos (MinIO locally, managed object storage in production) | PostgreSQL 17; S3 API |
| Model integrations | Provider adapters in the server; model identifiers and versions pinned in the release manifest | Pinned per release |
| Evaluation harness | Python batch runner and pytest suites | Pinned in `eval/pyproject.toml` and `eval/uv.lock` |
| Infrastructure and CI | Docker Compose for local dependencies; container deploy; GitHub Actions CI | Pinned during Phase 0 |

Stitch MCP owns the exploratory UI/UX design and design-system surface; the browser MCP and Playwright
verify the rendered implementation at every target device class and state. FastAPI keeps the backend
concise for fast development while supporting Pydantic request and response validation, async provider
calls, SQLAlchemy and Alembic persistence, and a pytest evaluation harness.

## Consequences

- Toolchains and package manifests are bootstrapped and pinned during Phase 0 (Foundation).
- Commands defined for build, test, and verification are wired into repo scripts and CI/CD.
- Code written in subsequent roadmap phases must conform to these platform choices.
- The HTTP/JSON contract in `.contracts/` is the boundary between `client/` and `server/`.
- The design tokens in `docs/MedClarity/branding.md` become the single token source for the Next.js theme.
- Model provider adapters stay behind server interfaces so pinned models can be swapped and evaluated
  without changing callers.
