# ADR-002: Workspace lockfile pins and uv working-directory commands

- Status: Accepted
- Date: 2026-12-15

## Context

Phase 0 resolved the workspace manifests against the live package registries. SQLAlchemy 2.14 named
in ADR-001 is not a published release; the published 2 line is 2.1.x. In addition, `uv run --project
server <tool>` does not change the tool's working directory, so path-sensitive commands (`pytest`,
`ruff check .`, `mypy app`, and `uvicorn`) must select the project directory explicitly.

## Decision

- Server persistence pins the SQLAlchemy 2.1 series with Alembic 1 and a committed `server/uv.lock`.
- Client, server, and eval commands run through `pnpm --dir client ...` and `uv run --directory
  <area> ...`; root `package.json` scripts and `Makefile` targets mirror these commands.
- The client keeps the confirmed TypeScript 7.0 pin. The `eslint-config-next`/`typescript-eslint`
  peer range warning during install is accepted until those packages support TypeScript 7; lint
  behavior is verified in CI.

## Consequences

- Root `AGENTS.md` § Stack and § Commands, `README.md`, and `.github/workflows/ci.yml` use the
  working-directory form for Python commands.
- Package versions of record are the committed `pnpm-lock.yaml`, `server/uv.lock`, and
  `eval/uv.lock`; re-resolving a lockfile requires re-verifying the affected commands.
