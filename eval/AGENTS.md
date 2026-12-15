# eval

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

The evaluation harness and all files under `eval/`. The issue's `Own` paths are binding; everything
outside `Own` is read-only.

## Structure

`eval/` is the Python evaluation harness package, a batch job outside the patient path. It treats
`server/` and `client/` as read-only and calls model services through their published interfaces; it
never imports server or client internals.

- `eval/pyproject.toml` and `eval/uv.lock` — harness manifest and pinned lockfile.
- `eval/harness/` — runner package: dataset loading, case execution, metric computation, regression
  comparison, and result recording. Add a new evaluation capability as a module here and register it
  in the runner entry point.
- `eval/datasets/` — golden evaluation sets, labels, and case metadata. Read-only to generation and
  prompt-tuning tasks; change a dataset only in a task whose `Own` paths include that dataset file.
- `eval/fixtures/` — synthetic inputs and recorded provider responses used by offline unit tests.
- `eval/tests/` — pytest tests, one module per harness module under test.
- `eval/results/` — recorded harness run reports and baseline results for regression comparison.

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

- **Verifier separation:** A task that writes, tunes, or changes a prompt, model service, or model
  configuration never modifies the dataset or metric code that grades it and never records its own
  passing release gate. The harness grades the pinned output of a separate generation task, and
  `eval/datasets/` stays read-only to generation tasks.
- **Pinned model and release manifest:** Read provider, model identifier, model version, decoding
  parameters, and policy version from the pinned release manifest. Fail the run before scoring when a
  pin is missing, unpinned, or differs from the manifest the dataset was evaluated against; never
  default to a provider's moving latest alias.
- **Deterministic offline tests:** Unit tests exercise the harness against recorded provider responses
  in `eval/fixtures/` or an in-process adapter. No unit test opens a live provider or network
  connection, and repeated runs on the same fixtures produce identical metrics.
- **Bars from the specification:** Each case set declares the `NFR-###` it measures and computes that
  row's metric in `docs/MedClarity/nfr.md`. Record every run with its sample size, pass rate, metric
  value against the bar, and each failing case; a run missing any of these fields is incomplete and
  does not gate a release.
- **Threshold and dataset integrity:** Never edit a quality-bar threshold, metric formula, label, or
  dataset case to turn a failing run into a pass. A failed bar is reported with its failing cases and
  blocks the release gate until the generation side is fixed.
- **De-identified evaluation data:** Load only synthetic or consented, de-identified cases from
  `eval/datasets/`. Never commit real consultation audio, prescription photos, transcripts, or
  explanation text, and never write unmasked identity or raw consultation content to logs or result
  files.
- **Versioned prompts and schemas:** Prompt text, system instructions, and structured output schemas
  evaluated by the harness are versioned artifacts addressed by version in the manifest; the runner
  records the versions it used and compares them to the previous baseline in `eval/results/`.

## Checks

- Sync dependencies: `uv sync --project eval`
- Test harness: `uv run --project eval pytest`
- Lint: `uv run --project eval ruff check .`

## Definition of Done

- The tests this area owns pass; every test can fail for a real defect.
- Checks run cleanly with no unresolved stubs or TODOs.

## Report

- Report the issue number, the files changed, and the commands run with their results.
