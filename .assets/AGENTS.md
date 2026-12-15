# .assets

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

The canonical source for every visual asset the product ships. Files here are generated from
`ASSETS.md`, and the application copies or imports them from here; no path in this directory is served
directly.

Prompt blocks are compiled with `generating-asset-prompts` when it is installed. When it is not, ask the
user for the block.

## Structure

- `AGENTS.md` — this manual.
- `ASSETS.md` — the ledger: one section per asset family. The section carries the family's prompt
  block and its slot table `Slot | File | Status`.
- `<family>/<slot>.<ext>` — generated output, written at the path its slot's `File` cell names,
  relative to this directory.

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

## Authoring the ledger

`.assets/ASSETS.md` is one section per asset family. The family is the asset; a slot is a variant
inside it. Write one section per family:

````markdown
## brand — Brand Mark

**Source:** branding.md → Brand Mark & Logo System

**Prompt:**
```text
...
```

**Variants:**
- **dark:** recolor to the dark tokens; keep the form.

| Slot | File | Status |
|---|---|---|
| master | brand/master.svg | Pending |
| dark | brand/dark.svg | Pending |
````

- The heading is `## <family> — <category>`. The family is a unique asset slug, not a category:
  `empty-pantry` is a family; `illustrations` is a category.
- `**Source:**` names the document the values came from; omit it when there is none.
- `**Prompt:**` is the family block compiled with the prompt skill named above. It carries the frame,
  size, palette, and output hygiene; do not add separate Palette, Settings, or Invariants fields.
- `**Variants:**` lists the follow-up prompts. The master is the prompt itself; each variant states
  only its delta.
- The slot table follows the variants: `master` plus every variant named above, one row per file.
- `File` is relative to `.assets/`: `<family>/<slot>.<ext>`. `Status` is `Pending` until the file
  exists, then `Done`.

The user is the sole authority on what exists and where. Ask before writing, and record what they
point to as `Done`. No placeholder tokens, no unpopulated rows.

## Generating an asset

1. Read the family section in `ASSETS.md`: the prompt block gives the asset, the slot table gives the
   file path and status.
2. Take the prompt from the family block. Compile or confirm it with the installed prompt skill
   (`generating-asset-prompts` where available); the block's text is the source, and a rewrite belongs
   in the ledger, not in a one-off session.
3. Render with the installed generator that fits the family's category — image generation for raster
   art, vector authoring for marks, logos, and icons. The prompt states the frame, size, and palette;
   when it cannot be reconciled with the generator, stop and report rather than improvising.
4. Write the file to the slot's `File` path, at the extension the generator produced.
5. Flip that slot's `Status` from `Pending` to `Done`, and change nothing else in `ASSETS.md`.

## Discipline

- **The ledger is the specification; the file is output.** Never invent a palette, composition, or
  variant the family block does not carry.
- **One slot, one file.** Do not add slots or families. A new asset is a new family; a new variant is a
  new slot; both are authored upstream in the specification.
- **Never edit a family block to match a render.** If the prompt cannot be satisfied, report it; the
  block changes only through the specification.
- **No application code.** SVG components, markup, and styles belong to the app area that renders them.
- **Regeneration is a design change.** Overwriting a file marked `Done` changes the product's
  appearance; confirm before replacing it.
- **Respect the brand.** The mark and its forms come from the branding document through the ledger;
  never redesign them here.

## Definition of Done

- Every touched slot's file exists at its recorded path.
- The slot reads `Done`; untouched slots are unchanged.
- No placeholder tokens remain in `ASSETS.md`.

