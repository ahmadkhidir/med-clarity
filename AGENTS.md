# MedClarity — build guide

This repository is built from its specification by whichever coding agent is working in it. The rules
live with the code: this file coordinates the build, and the nearest `AGENTS.md` in a folder governs
work in that folder.

## Source of truth

The specification lives at `docs/MedClarity/` in this repository. The product owner and specification
authors own it; every coding and verification task treats it as read-only.

A build task never edits the specification. A gap in it becomes a `doc-gap` issue, not an assumption
and not a silent change.

### Specification modifications & subagent isolation

The specification is modified only in these situations:
1. **Unsettled requirement (`doc-gap`):** An implementation or verification task discovers an unhandled
   edge case, missing data field, ambiguous behavior, or conflicting requirement. The worker pauses, logs
   the `doc-gap` issue, and halts implementation on that path.
2. **User-directed change:** The user requests a scope adjustment, new feature addition, or requirement revision.
3. **Architectural or platform shift:** Structural, scaling, or environmental changes require updating
   the architecture, data, or quality document the specification map names.

**Mandatory subagent isolation:** Spec modifications must **never** run inside an active coding or
debugging session. Mixing compiler logs, code diffs, and stack traces into specification writing
contaminates the product requirements. The coordinator dispatches a dedicated, isolated subagent
targeting `docs/` with a clean context window. That subagent loads `docs/AGENTS.md`,
aligns with the user, updates the specification under `docs/MedClarity/`, and commits the changes.
The implementation session resumes only after the specification is committed, reading the updated
documents as its single source of truth.

## Specification Map

- **Specification:** docs/MedClarity/
- **Docs root:** docs
- **Product:** MedClarity
- **Authoring:** authoring-bprd
- **Anchors:** FEAT-###, NFR-###, R-###, screen routes, schema entity names

| Purpose | Document | Read it for |
|---|---|---|
| scope | `docs/MedClarity/overview.md` | Product definition, market, target audience, scope and non-goals, success metrics, assumptions and dependencies |
| users | `docs/MedClarity/user-personas.md` | Patients, caregivers, community health workers, and what blocks them |
| design | `docs/MedClarity/branding.md` | Brand identity, design character, color and type tokens, spacing, shadows, responsive device classes, accessibility, asset style guide |
| behavior | `docs/MedClarity/features.md` | Feature inventory, priorities, and acceptance-criteria index |
| behavior | `docs/MedClarity/features/` | Per-feature user story, description, model behavior, acceptance criteria, edge cases and failure states |
| flow | `docs/MedClarity/user-flow.md` | Six user journeys, alternate paths, and referenced states and overlays |
| screens | `docs/MedClarity/screens.md` | Six screen routes, navigation map, and shared component library |
| screens | `docs/MedClarity/screens/` | Per-screen purpose, visual focus, components, states, and declared assets |
| architecture | `docs/MedClarity/architecture.md` | Components, data stores, integrations, deployment topology, cross-cutting concerns, and NFR coverage |
| data | `docs/MedClarity/schema.md` | Entities as JSON Schema, relationships, personal-data marks, and retention fields |
| interfaces | `docs/MedClarity/architecture.md` | System boundaries, protocols, and data flow patterns between the web client and services |
| quality | `docs/MedClarity/nfr.md` | Performance, availability, security, privacy, WCAG 2.2 AA, model quality bars, cost ceilings, and verification ownership |
| release | `docs/MedClarity/release.md` | Environments, promotion gates, rollout phases, feature flags, rollback triggers, and go-live checklist |
| risks | `docs/MedClarity/risk-log.md` | Scored risks, mitigations, contingency, owners, and review cadence |
| assets | `docs/MedClarity/branding.md` | Iconography, illustration, motion, and brand-mark style directions |
| assets | `docs/MedClarity/screens.md` | Screen-declared asset slots and their purposes |

## Where truth lives

| Question | Source | How to read it |
|---|---|---|
| What to build | the `## Specification Map` | the document its purpose row names |
| Current phase | Lowest open `phase` issue | `gh issue list --label phase --state open` |
| Task scope | Issue body | `gh issue view <n>` |
| Ready work | Blocked-by links | `gh issue list --state open`, then `gh issue view <n> --json blockedBy` |
| Task status | Issue state | `gh issue view <n> --json state` |
| In flight | Pull requests | `gh pr list --state open` |
| Why a choice | `.decisions/` | `ls .decisions/`, `git log -- .decisions/` |
| Interfaces | `.contracts/` | the `C-###` file and its index row |
| Asset paths | `.assets/ASSETS.md` | the family section and its slot table |
| Area rules | nearest `AGENTS.md` | `git ls-files '*AGENTS.md'` |
| Done | this file | Definition of Done and Verification |

State that changes per task or phase lives in GitHub. Decisions that outlive a task live in this
repository. Never copy live state into a file.

## Stack

| Layer | Choice | Version or pin |
|---|---|---|
| Client | Next.js App Router, React, TypeScript | Next.js 16.5, React 19.3, TypeScript 7.0 |
| Client styling | Tailwind CSS driven by CSS custom properties generated from branding tokens | Tailwind CSS 4.3 |
| Motion assets | Rive CLI builds the processing motion `.riv` from `.assets/processing-motion/rive/scene.rml`; the client renders it through the Rive web runtime | Rive CLI 1.12 |
| UI design and QA | Stitch MCP holds the completed MedClarity UI design (project `projects/17458754848807280155`: its Design System and every screen); browser MCP for rendered inspection and diagnostics; Playwright for repeatable browser tests | Stitch MCP; browser MCP; Playwright 1.66 |
| Client tests | Vitest and Testing Library for logic; Playwright for browser journeys | Vitest 5.1, Testing Library, Playwright 1.66 |
| Server | Python with FastAPI and Pydantic | Python 3.14, FastAPI 0.168, Pydantic 2 |
| Server persistence | SQLAlchemy 2 with Alembic migrations | SQLAlchemy 2.1, Alembic 1 |
| Server tests and checks | pytest, httpx, Ruff, mypy | Pinned in `server/pyproject.toml` and `server/uv.lock` |
| Package management | pnpm for JavaScript and workspace scripts; uv for Python projects | `pnpm` pinned in root `package.json`; `uv` lockfiles for `server/` and `eval/` |
| Data stores | PostgreSQL 17 for session, medicine reference, append-only audit events, and the transcription job queue; S3-compatible object storage for audio and photos (MinIO locally, managed object storage in production) | PostgreSQL 17; S3 API |
| Model integrations | Provider adapters in the server; model identifiers and versions pinned in the release manifest | Pinned per release |
| Evaluation harness | Python batch runner and pytest suites | Pinned in `eval/pyproject.toml` and `eval/uv.lock` |
| Infrastructure and CI | Docker Compose for local dependencies; container deploy; GitHub Actions CI | Pinned during Phase 0 |

Changing a stack choice is a decision: record it in `.decisions/` and update this table.

## Repository structure

```
docs/MedClarity/   Specification; authoring-bprd; read-only to code tasks
docs/AGENTS.md     Docs router for specification work
client/            Next.js App Router web SPA and UI area
server/            FastAPI monolith: API gateway, consent and access,
                   orchestrator, model services, medicine reference,
                   prescription photo, and persistence
eval/              Evaluation harness for model quality bars and regression comparison
infra/             Container, environment, CI/CD, and deployment configuration
.contracts/        HTTP/JSON contract, manual, index, and generated entity schemas
.assets/           Asset ledger and source asset slots
.decisions/        Architecture decision records
.github/           Issue templates, PR template, CI workflows
```

## Area rules

Area rules live in the nearest `AGENTS.md`: any coding agent working in the area loads them.
Read the nearest `AGENTS.md` at or above the issue's `Own` paths. List them with
`git ls-files '*AGENTS.md'` or `find . -name AGENTS.md`.

## Work classes

Every task is exactly one class:

- `implement` — writes product code, assets, and configuration under the issue's `Own` paths.
- `verify` — writes test files and test configuration only, under the phase gate.
- `spec` — writes only under `docs/MedClarity/`, governed by `docs/AGENTS.md`. Always executed in an isolated subagent.
- `asset` — writes asset paths only, governed by `.assets/AGENTS.md` and `.assets/ASSETS.md`.

## Build workflow

1. **Read the specification.** Resolve the `## Specification Map` and read the documents it names at
   plan level: scope, users, behavior, design, architecture, data, interfaces, quality, risks, and
   any other purpose the map declares. The docs are the authority; recall is not.
2. **Adopt the feature order.** There is no roadmap document; features are delivered one at a time
   in priority and dependency order from `docs/MedClarity/features.md` (P0 before P1), unless the
   user directs a different next feature. Do not bundle unrelated features into one phase.
3. **Phase 0: Foundation.** Before any feature phase is implemented, Phase 0 (Foundation) must
   be drafted, executed, and verified. Foundation sets up:
   - Root pnpm workspace manifest (`package.json`), `pnpm-workspace.yaml`, and `pnpm-lock.yaml`; `client/package.json`;
     `server/pyproject.toml` with `server/uv.lock`; `eval/pyproject.toml` with `eval/uv.lock`; container and
     environment manifests under `infra/`;
   - Verified Git and GitHub infrastructure (repository initialized on `main`, remote configured, `phase` label created,
     `gh` CLI operational with sub-issues and blocked-by dependencies, and default branch protection enabled);
   - Verified commands (build, test, boot, lint in scripts or Makefile);
   - Root `README.md` updated with the verified build, test, lint, and run commands, and a badge only
     when the check it reports exists;
   - CI/CD workflow (`.github/workflows/ci.yml`) ensuring clean build and test runs;
   - Base test harness and verification boot check;
   - The theme and design tokens generated from `docs/MedClarity/branding.md`: every colour family and shade in
     both modes, the type scale per device class, spacing and sizing, radii, shadows, and component tokens; a token
     audit proves no screen inlines a value;
   - Operational and data baseline from `docs/MedClarity/architecture.md`, `docs/MedClarity/schema.md`, and
     `docs/MedClarity/nfr.md`: health check endpoint, structured logging with correlation IDs, PostgreSQL connection
     and Alembic migration harness, object-store adapter, and append-only audit store;
   - Foundational assets: generate on disk every pending core brand asset defined in `.assets/ASSETS.md`;
   Feature phases (Phase 1..N) are strictly blocked by Phase 0.
4. **Confirm frozen contracts.** When interfaces exist, verify that every `.contracts/` file a task cites
   is `frozen` before feature tasks dispatch. Any interface modification requires an approved
   `change-request` issue.
5. **Draft the dispatch plan.** One phase issue per feature phase from the phase template, each
   parented with child task issues from the task template. Phase 0 (Foundation) is closed.
   - **Declare the Phase Specification Slice:** In each phase issue, record the complete slice the
     phase delivers, using the purposes the specification map declares: behavior, design, screens,
     data, interfaces, analytics, quality, monetization, and any other purpose the phase covers. Cite
     the anchors the map defines; cite `C-###` when contracts exist.
   - **Decompose features across declared areas for parallel dispatch:** Slices features by area and frozen contract (`C-###`) so workers execute concurrently:
     - *Client and presentation:* Tasks in `client/` map to the screen and design documents the map names, and to theme tokens, wired to frozen contracts (`C-###`). The complete screen and Design System designs live in the Stitch project `projects/17458754848807280155`; implement from those designs and their exports, and use browser MCP and Playwright to verify the rendered build.
     - *Services and data:* Tasks in `server/` map to contract files (`.contracts/`), `docs/MedClarity/schema.md`, and `docs/MedClarity/nfr.md`.
     - *Model and intelligence:* Tasks in `eval/` map to model behaviors, prompt definitions, and golden-set evaluation bars in `docs/MedClarity/nfr.md`.
     - *Platform:* Tasks in `infra/` map to `docs/MedClarity/architecture.md` and `docs/MedClarity/release.md`.
   Every task carries `Depends on` — the issue numbers that must close first, or `none`. Tasks in different areas
   bound to a frozen contract run concurrently. Present the tree — phases, tasks, edges — and create nothing yet.
6. **Create the plan on agreement.** After the user agrees, create the `phase` label if it is missing
   (`gh label create phase`), then the phase issues in order with `gh issue create --label phase`, then
   each task with `gh issue create --parent <phase>`, then every dependency with
   `gh issue edit <n> --add-blocked-by <dep>`. Change the draft when the user asks.
7. **Ask about dispatch.** With the issues in GitHub, ask once whether to dispatch subagents or work
   them in this session. Follow Dispatch below.
8. **Gate each phase.** The gate is a `verify` task, parented to the phase and blocked by every other
   task in it. When those tasks are closed, verify the deliverable against the phase's full Specification
   Slice (contracts, acceptance criteria, screen completeness, schema migrations, telemetry events, and
   NFR budgets) and full regression suite. Close the phase issue only when the gate passes.

## Dispatch

The user decides who does the work. Once the plan exists, ask once whether to dispatch subagents or
work the issues in this session. Either answer is valid, the answer holds for the plan, and the user
can stop it at any point.

- **Draft, approve, then create.** The phase issues, the task issues, and their dependencies are a
  draft. Create them only after the user agrees, and change the draft when they ask.
- **The graph is the schedule.** A task is ready when it is in the lowest open phase and every issue
  blocking it is closed. Tasks with no edge between them may run at the same time and in any order.
  The parent phase groups its tasks; it does not order them.
- **A frozen contract is a precondition.** When interfaces exist, an issue whose `C-###` is not
  `frozen` is not ready, even with its blockers closed.
- **Subagent dispatch prompt.** When dispatching a subagent for a task, the subagent prompt is strictly
  the issue identifier:
  ```
  Issue: #<number>
  ```
  Never restate the issue description, acceptance criteria, or boundaries in the dispatch prompt. The
  subagent runs `gh issue view <number>` to read the task contract (`Class`, `Own`, `Depends on`,
  `Contract`, `Specification`, `Criteria`).
- **Task execution.** A worker focuses on its assigned issue, reads the nearest `AGENTS.md` at or above its
  `Own` paths and the documents it names, stays within its owned paths, and reports back upon completion.
- **Tasks are leaves.** Only a phase issue has sub-issues. Never nest a task under a task.
- **A phase issue is never dispatched.** It groups its tasks and parents the gate.
- **The coordinating session works too.** When the user keeps the work here, do it under the same
  dependency rule.
- **Spec task isolation.** When dispatching a `spec` task or resolving a `doc-gap`, always run it in an
  isolated subagent targeting `docs/`. Never execute spec tasks in an active implementation
  session.
- **The phase gate.** Verify the phase with a clean test and boot sweep against the criteria before
  closing the phase issue.

## In-flight feedback and defect triage

When the user points out a defect, missing behavior, or desired change in conversation—whether during an
active phase or after earlier tasks have closed—never jump directly into editing code. Impromptu edits bypass
verification, violate path boundaries, and create fragmented issue churn.

Follow this triage protocol:

1. **Inspect and trace first.** Before proposing a fix or opening an issue, inspect the relevant codebase,
   test suites, and specification. Identify the true root cause and trace all affected surfaces (client UI states,
   service endpoints, data models, contracts when present).
2. **Conduct a diagnostic interview.** Ask targeted, clarifying questions to establish complete intent:
   - Determine whether the feedback reflects an implementation bug against the existing specification or an
     intentional shift in product requirements.
   - Clarify edge-case behavior and inquire whether adjacent screens, commands, or workflows should follow
     the same pattern.
3. **Consolidate and propose the scope.** Synthesize the findings into a clear diagnosis. Present a single,
   comprehensive plan to the user rather than opening fragmented, symptom-by-symptom issues.
4. **Contract-first execution:**
   - For defects or implementation gaps against existing requirements: draft a `Class: fix` task parented
     to the active phase issue, establish exact `Own` boundaries, confirm with the user, create the issue,
     and dispatch.
   - For requirement shifts or new features: dispatch an isolated subagent under `docs/AGENTS.md`
     to update the specification under `docs/MedClarity/` first, commit it separately, and then draft the
     implementation task(s).
   - For a boundary change: file a `change-request` issue for the `C-###` and update its contract file
     before the application code.
   - For a data model change: update `docs/MedClarity/schema.md` through a `spec` task under
     `docs/AGENTS.md` first; regenerate `.contracts/schemas/`; then update any contract that selects the
     changed property.

## Task contract

Every task is an issue from `.github/ISSUE_TEMPLATE/task.md`, parented to its phase issue, with:

- `Class` — implement, fix, refactor, verify, spec, asset, or chore.
- `Own` — the paths the task may write; everything outside `Own` is read-only. The nearest `AGENTS.md` at or above `Own` governs the work.
- `Depends on` — the issue numbers that must close first, or `none`. The issue's blocked-by links
  mirror this line; when they disagree, the issue body is the record and the coordinator fixes the
  links.
- `Contract` — the `C-###` it implements, or `none`.
- `Specification` — the purposes and anchors the specification map defines for this task: behavior, design, screens, data, interfaces, quality, or another declared purpose.
- `Criteria` — where the acceptance criteria live in the documents the map names.
  A screen task's `Criteria` names the screen's declared focus, its declared states, and the design direction the map names.

A task closes when its PR merges and the issue closes. There is no route file and no separate
delivery board.

## Contracts

`.contracts/` holds one file per interface, `C-###-<slug>.<ext>`, with one index row in
`.contracts/README.md`. The file format is the profile for its surface, and only the surfaces this
product ships exist. `.contracts/AGENTS.md` carries the profile table and the conformance command for
each.

A contract is a specification, not code: it states shape, transport, status codes, and guarantees, and
contains no behavior. Generated clients, stubs, types, and mocks are derived output that lives in the
consuming area. Entity properties come from `docs/MedClarity/schema.md`; a contract never
redefines one.

`frozen` means both sides agree; `implemented` means it shipped and conforms; `frozen-revision-N`
means it changed after freezing. A change after `frozen` is a `change-request` issue and a PR that
updates both sides. Never deviate silently.

## Assets

`.assets/ASSETS.md` is the ledger: one section per asset family. The section carries the prompt block —
source, prompt, and variants — followed by the family's slot table (`Slot | File | Status`).
`.assets/AGENTS.md` is the asset area's manual and names the prompt skill. The user is the sole
authority on what exists and where; agents read the ledger and never invent a missing asset. Asset work
writes only the asset paths its issue owns.

## Definition of Done

A task is done when:

- the tests covering its behavior pass, and coverage percentage is never a gate;
- it conforms to the frozen contract;
- only its owned paths changed;
- all states and specifications assigned to the task are fully implemented;
- when the task renders a visual interface, every declared screen and state was rendered and viewed
  at each declared target, including the narrowest; the screen's declared focus owns the first view,
  and the narrowest target carries only its declared content;
- no placeholder, stub, or `TODO` remains;
- the build and boot still work;
- user-facing copy reads as human-written.

A phase is done when its gate task passes and the phase issue closes.

## Verification

A phase is verified after all its tasks are done.

Inputs: the phase's tasks, `.contracts/`, the acceptance criteria those issues name,
the parent phase's Specification Slice, the quality bar in `docs/MedClarity/nfr.md`, the
nearest `AGENTS.md` for each area the phase touched, and the commands in this file.

1. Build the deliverable the way it ships and boot it. A green suite is not proof it runs; the build
   and the boot are. On failure, report the log.
2. Run the full suite, not the slice.
3. Write the integration, end-to-end, and acceptance tests the criteria require. Unit tests belong to
   the implementers; never duplicate one at another layer.
4. Verify behavior against the criteria and contracts.
5. Verify screen completeness: confirm that all declared screen states (empty, loading, error, submitting,
   success, offline, and every state the screen document declares) are implemented and functional rather
   than stubbed.
6. Verify appearance: render every declared screen and state at every declared target, including the
   narrowest. Judge each against the screen's declared focus, the UI area's target-window, element-fitness,
   composition and craft rules, the design direction the map names, and the completed Stitch design for
   that screen (`projects/17458754848807280155`). Use Stitch MCP design references, the browser MCP, and
   Playwright screenshots. Report what reads wrong — hierarchy, spacing, type,
   colour, depth, overflow, a missing state treatment, or content that should be dropped at a narrower
   target — with the screen, state, and target.
7. Verify quantitative NFRs from `docs/MedClarity/nfr.md`: test password hashing standards,
   session TTLs, rate limits, retention and deletion jobs, and latency budgets.
8. When the product has model-backed behavior, run the golden set against the pinned model, compute
   the metric, and compare it to the quality anchor the map defines. Report the metric, sample size,
   pass rate, and failing cases. Run the `eval/` harness for NFR-024 through NFR-031.
9. Treat placeholders, stubs, `TODO`s, and "just for now" shortcuts as Definition-of-Done failures.
10. Report each failure with file/line and expected vs actual. Never fix it.

Write only test files and test configuration; feature code is read-only. Never tune a threshold or
the evaluation set to make a run pass. Never disable the build check to reach a green gate. If a
requirement has no acceptance criterion, report a doc gap; do not invent the test. Behaviour is
verified by tests; appearance is verified by the rendered screen. Judge appearance against the stated
criteria, not taste.

## Git and GitHub

- `main` is protected. Work on a short-lived branch and open a PR.
- Branch naming: `<class>/<issue-number>-<slug>` where `<class>` matches the task class (`implement`, `fix`, `refactor`, `verify`, `spec`, `asset`, `chore`), `<issue-number>` is the GitHub issue number without `#`, and `<slug>` is a short kebab-case description or spec anchor (e.g. `implement/12-feat-001-consent`, `fix/45-session-ttl`, `verify/60-phase-0-gate`).
- Conventional Commits. Commits link the spec and the issue: cite the anchor the map defines
  (e.g. `FEAT-001`, `NFR-020`), and `Fixes #<n>`.
- Commit only the paths the issue owns. Never `git add -A`.
- A PR carries the issue number, the `C-###` it conforms to, and the checks run.
- A phase issue closes only after its gate task passes.
- Sub-issues and dependencies need GitHub CLI 2.94.0 or newer: `--parent`, `--add-sub-issue`, and
  `--blocked-by`.
- The specification lives in this repository. Spec changes commit under `docs(medclarity): ...` on
  their own branch and PR after the isolated spec subagent completes.

## Decisions

`.decisions/ADR-###-<slug>.md`, one decision per file, append-only. A decision records the choice,
the reason, and the consequences. Supersede a decision with a new file; never rewrite an accepted
one.

## Commands

Phase 0 verifies and wires these commands into the root scripts and CI; keep this table, `README.md`, and
`.github/workflows/ci.yml` aligned when a command changes.

| Task | Command |
|---|---|
| Install JavaScript dependencies | `pnpm install` |
| Sync Python environments | `uv sync --project server` and `uv sync --project eval` |
| Client dev server | `pnpm --dir client dev` |
| Client production build | `pnpm --dir client build` |
| Client logic tests | `pnpm --dir client test` |
| Client browser tests | `pnpm --dir client test:e2e` |
| Client lint | `pnpm --dir client lint` |
| Server dev server | `uv run --directory server uvicorn app.main:app --reload` |
| Server tests | `uv run --directory server pytest` |
| Server lint and type check | `uv run --directory server ruff check .` and `uv run --directory server mypy app` |
| Evaluation harness tests | `uv run --directory eval pytest` |
| Contract lint | `pnpm --package=@redocly/cli dlx redocly lint .contracts/api/openapi.yaml` |
| Entity schema regeneration | `node /home/ahmadkhidir/.agents/skills/vanguard-scaffold/scripts/scaffold.mjs entities --emit` |
| Local dependency stack | `docker compose -f infra/compose.yaml up` |

## Boundaries

- Never write under `docs/MedClarity/` from an implementation task.
- Never invent a requirement. A missing answer is a doc gap.
- Never log or commit secrets, tokens, or unmasked identity.
- Never log consultation audio, transcript, prescription-photo, or explanation text.
- Never tune a test, threshold, or evaluation set to make a run pass.
- Never add a markdown document where inline documentation is enough.
- In durable code comments and tests, cite `FEAT-###`, `NFR-###`, `R-###`, screen routes, or entity names, and `C-###` for contracts. Commits and PRs link the spec and the GitHub issue.
