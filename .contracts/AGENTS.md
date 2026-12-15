# .contracts

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

The frozen boundaries between parties. A contract describes a boundary — its shape, transport, codes,
and guarantees. It never carries behavior, and it never carries an entity definition that
`docs/MedClarity/schema.md` owns.

## Structure

- `README.md` — the index: one row per contract, the surface it belongs to, and the file that defines it.
- `AGENTS.md` — this manual.
- One folder per surface this product ships, named by its profile.
- `schemas/<Entity>.json` — entity schemas emitted from `docs/MedClarity/schema.md`. Generated, never
  edited by hand.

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
- Packages and dependencies belong strictly in this area's coordinating manifest, never in `AGENTS.md`.
- If blocked, state the assumption or ask for clarification before proceeding.
- When a fact resists you, verify it with evidence before falling back on recall.
- User-facing copy reads as human-written.

## Profiles

One row per surface this product declares, and no other. Each row names the folder, format, metadata,
lint, breaking-change, and conformance tooling this product uses for that surface.

| Surface | Folder | Format | Metadata | Lint | Breaking change | Conformance |
|---|---|---|---|---|---|---|
| HTTP / JSON | `api/` | OpenAPI 3.1 | `x-contract-*` keys | `pnpm dlx @redocly/cli lint .contracts/api/openapi.yaml` (use `pnpm --package=@redocly/cli dlx redocly lint .contracts/api/openapi.yaml` when pnpm cannot pick a binary) | `npx oasdiff breaking` | Schemathesis or Prism |

## Writing a contract

1. Read the specification: `schema.md` for entities, `architecture.md` for the boundary and its
   protocol, `overview.md` for the surfaces the product ships, and `screens.md` plus `features/` for the
   behaviors the boundary serves.
2. Write one file per interface at `C-###-<slug>.<ext>`, and one row in `README.md`.
3. Carry metadata in the profile's own form: `x-contract-id`, `x-contract-status`, and
   `x-contract-entities`, as keys or as comments. List every entity the interface reads or writes by its
   exact `title` in `schema.md`.
4. Take each projected entity property from `schema.md` by reference where the profile allows it. Never
   retype a property's name, type, enum, format, or constraint.
5. Label every field that no entity defines as transport-only, so the next reader knows it is an
   envelope rather than data.
6. Run the profile's lint and fix until it is clean. Leave no placeholder token, `TODO`, or `C-###`
   stub behind.
7. Report back with the contract IDs, the files, and the lint result.

## Rules

- **A contract is a specification, not code.** No handler, resolver, query, or runtime. Generated
  clients, stubs, types, and mocks are derived output that lives in the consuming area, never here.
- **One interface, one file.** The `C-###` in the filename is the durable anchor that issues, pull
  requests, and code docstrings cite.
- **IDs are permanent.** Never renumber or reuse a `C-###`. A retired contract keeps its number.
- **Entity names come from `schema.md`.** Use the exact `title`; a new or renamed property is a
  specification change first, then a contract change.
- **`frozen` is a promise.** Implemented code conforms to it. A change after freezing is a
  `change-request` issue and a pull request that updates both sides.
- **The index never drifts.** Every contract file has a row; every row has a file.
- **`schemas/` is generated.** Regenerate from `schema.md` with the scaffold script's `entities --emit`;
  a stale file is a check failure, not a hand edit.
- **Declared surfaces only.** Every row, folder, and command here exists because this product ships
  that surface. A profile the product does not use has no place in this manual.

## Status

- `frozen` — both sides agree; implementation may start.
- `implemented` — shipped and conforms.
- `frozen-revision-N` — changed after freezing; the revision number is permanent.

## Definition of Done

- Every touched interface has one file and one index row, and the profile's lint passes.
- Every entity name resolves to a `title` in `docs/MedClarity/schema.md`.
- Generated entity schemas are current.
- No placeholder token, `TODO`, or stub remains.
- A post-freeze change has its `change-request` issue recorded.
