# infra

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

`infra/` and its subdirectories cover container images, the local dependency stack, environment
manifests, deployment configuration, and CI/CD wiring. The issue's `Own` paths are binding;
everything outside `Own` is read-only.

## Structure

- `infra/compose.yaml` — local dependency stack running PostgreSQL 17 and MinIO S3-compatible object
  storage for development and tests. Named volumes persist only what the local stack needs; reset
  returns to an empty store.
- `infra/Dockerfile.client` — production container image for the Next.js client built from the
  root pnpm workspace and its lockfile.
- `infra/Dockerfile.server` — production container image for the FastAPI server built from
  `server/pyproject.toml` and `server/uv.lock`.
- `infra/deploy/` — deployment manifests per environment (development, staging, production),
  including service definitions, health checks, scheduled jobs, feature-flag configuration, and
  secret-store references. Production manifests pin the EU Frankfurt region.
- Database migration and object-store bucket initialization scripts live under `infra/` and run as
  one-shot services from `infra/compose.yaml`; they initialize the local PostgreSQL schema and
  object-store buckets before the application services start.
- Repository-level coordination points: `.env.example` at the repository root documents environment
  variables for every local and deployed service, and `.github/workflows/ci.yml` runs the CI checks
  from root `AGENTS.md` § Commands. Change these only when the issue's `Own` includes them.

Phase 0 creates these manifests and wires them to the root workspace commands.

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
- Packages and dependencies belong strictly in this area's manifest (package.json), never in `AGENTS.md`.
- If blocked, state the assumption or ask for clarification before proceeding.
- When a fact resists you, verify it with evidence before falling back on recall.
- User-facing copy reads as human-written.

## Discipline

- **Single-source environment configuration:** Declare every environment variable a service reads in
  root `.env.example` with a descriptive placeholder and the service that consumes it; never commit a
  real credential, token, provider key, or unmasked identity. Production values resolve from the
  hosting secret store through references in `infra/deploy/`, never from checked-in files or CI
  literals.
- **Pinned toolchains and reproducible commands:** Pin Node, pnpm, Python, uv, and container base
  image versions and install from the committed lockfiles (`pnpm-lock.yaml`, `server/uv.lock`,
  `eval/uv.lock`) matching root `AGENTS.md` § Stack; never build against floating `latest` tags.
  Keep Compose, container build, test, and deploy commands idempotent, runnable from the repository
  root, and non-zero on failure without manual steps.
- **Lean fail-fast CI:** Wire `.github/workflows/ci.yml` to run the checks from root `AGENTS.md` §
  Commands once per change set in an order that fails fast on lint, type, or build errors before
  slower browser and model-evaluation suites. Do not duplicate one layer's assertion in another
  layer's job. The build and release pipeline produces the release SBOM, runs the dependency
  vulnerability scan, and blocks deployment when the evaluation harness has not recorded a passing
  result for the pinned model set.
- **Application code boundary:** Treat `client/`, `server/`, `eval/`, `.contracts/`,
  `.assets/`, and `docs/MedClarity/` as read-only from `infra/` tasks. When deployment needs an
  application change, report it to the coordinator instead of editing the owning area.
- **Data residency, backups, and deletion:** Pin production containers, session-store backups, and
  object storage to the EU Frankfurt region named in `docs/MedClarity/architecture.md`; never
  back up, replicate, or snapshot consultation audio or prescription photos because they are
  excluded from backup. Schedule the retention and deletion jobs declared in
  `docs/MedClarity/architecture.md` and `docs/MedClarity/nfr.md` from deployment configuration,
  read retention periods from those documents rather than copying them into manifests, and verify
  each job purges eligible records and appends an audit event before promotion.
- **Flags and kill switches in one source:** Define each feature flag's default, audience rule, and
  rollback kill-switch path once in the deployment configuration that client and server read; never
  restate a flag default in a Compose file, Dockerfile, CI job, or container environment override.
  Rehearse disabling each flag from the rollback procedure in `docs/MedClarity/release.md` and make
  the deployment revert path scriptable.
- **Reversible migrations:** Run Alembic migrations against PostgreSQL in CI before promotion and
  test the down-migration. A migration without a tested down-migration must stay backward-compatible
  for one release as `docs/MedClarity/release.md` requires; a one-way migration needs the Release
  owner's sign-off recorded on its issue or in `.decisions/`.

## Checks

Local dependency stack (Phase 0 verifies these into root scripts):

```sh
docker compose -f infra/compose.yaml config
docker compose -f infra/compose.yaml up
docker compose -f infra/compose.yaml down
```

CI runs the exact client lint/build/test/e2e, server lint/type/test, evaluation harness test, and
contract lint commands in root `AGENTS.md` § Commands, plus Compose validation and migration
upgrade/down tests.

## Definition of Done

- The tests this area owns pass; every test can fail for a real defect.
- Checks run cleanly with no unresolved stubs or TODOs.

## Report

- Report the issue number, the files changed, and the commands run with their results.
