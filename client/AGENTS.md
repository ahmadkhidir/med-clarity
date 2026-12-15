# client

This file is authoritative for work in this directory and its subdirectories. Root
`AGENTS.md` is the coordinator's manual: read it for repository-wide workflow, dispatch,
and verification gates.

## Scope

`client/` and its subdirectories: the Next.js App Router web client that renders every MedClarity screen. The
issue's `Own` paths are binding; everything outside `Own` is read-only.

## Structure

- `client/app/`: Next.js App Router routes, one route folder per screen route `docs/MedClarity/screens.md`
  declares, with `layout.tsx` mounting the shared App header and each route folder owning its screen composition.
- `client/components/`: shared components from the component library in `docs/MedClarity/screens.md`, named for the
  library entries (App header, Evidence sheet, Language picker, Prescription photo, Delete confirmation). Screen-local
  components live inside their route folder.
- `client/lib/`: API client, contract-derived request/response types, formatting and state-transition logic. All
  calls to the server go through this module and conform to the frozen `C-###` contract the task cites.
- `client/theme/`: the token module generated from `docs/MedClarity/branding.md` and its CSS custom properties.
  Screens and components consume tokens only through this module and the Tailwind theme built from it.
- `client/public/`: assets referenced at `.assets/ASSETS.md` paths; never invent an asset outside the ledger.
- `client/tests/`: Playwright browser specs for screen journeys and states. Vitest logic tests sit beside the module
  they test (`*.test.ts` / `*.test.tsx`).

New files go into the folder matching their role; a new shared component is added to `client/components/` only when
two or more routes use it. Create a new route folder only for a screen route the specification declares.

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

- **Token and theme fidelity:** Build exclusively through the tokens in `client/theme/`. The theme implements every
  token `docs/MedClarity/branding.md` declares: every colour family and shade in light and dark mode, the type scale
  per device class, spacing and sizing, radii, shadows, and component tokens. Never hardcode a raw value at a call
  site; a missing token is reported to the coordinator, never inlined.
- **Target window and density:** Compose for the device classes the specification names — Mobile, Phablet, Tablet,
  Desktop — using those class names and their declared layout posture. The narrower the target, the less the screen
  shows: the narrowest target (Mobile) carries the screen's Visual Focus and its primary action, and secondary content
  appears only where there is room. Never scale a wide layout down and never drop a required action at any target. A
  missing product target is a doc gap; an implementation breakpoint is a decision record.
- **Composition and screen focus:** Before composing a screen, read its document under `docs/MedClarity/screens/` for
  purpose, Visual Focus, design note, components, and states. The screen document states requirements, not a layout.
  Compose arrangement, hierarchy, spacing, type, and colour so the screen's declared Visual Focus owns the first view;
  every other component is quieter. A stack of the Components table in order is not the screen.
- **Design direction and craft:** Read `docs/MedClarity/branding.md` Design Character before composing, take the
  qualities it asks for, and refuse the ones it rules out. One dominant element; space and type from the scales;
  shade tokens and token elevation; fewer borders; no element stretched to fill.
- **Design source:** The complete UI design for every screen already exists in the Stitch MCP project MedClarity (project ID `17458754848807280155`, resource `projects/17458754848807280155`): its Design System and screen instances are the authoritative visual reference. Before composing a screen, read the matching Stitch screen and the Design System through Stitch MCP. Implement from those designs through `client/theme/` tokens and the screen document's declared states; do not redesign a screen without user direction recorded through the specification process. When Stitch MCP is unavailable, report blocked to the coordinator instead of inventing a divergent design.
- **Every state is composed:** Implement every state each screen document declares, plus the shared empty, loading,
  success, validation, offline, and submitting states. Each state gets a designed treatment, not a bare message.
- **Platform craft, element fitness, and accessibility:** Adhere to the platform kit before custom drawing: minimum
  touch targets on touch and coarse-pointer devices, WCAG AA colour contrast, keyboard and focus navigation, screen
  reader labels, and `prefers-reduced-motion` with the declared reduce-motion control. Use the control the component
  library assigns to the decision the user is making: visible options for a few, search for a long list, confirmation
  before destruction, a bottom sheet or slide-over to keep context. Never choose a dialog, table, or card grid because
  it is easier to build; when no kit control fits, state the case before composing.
- **Navigation and lifecycle:** Follow the Navigation Map in `docs/MedClarity/screens.md`: drill-down pushes, a tab
  switch selects, return-to-landing resets, and a modal or sheet is dismissed by the scope that opened it. Clean up
  listeners, timers, and audio controls on unmount. Never autoplay audio before a tap.
- **Look at the rendered result:** Verify rendered screens with browser MCP and Playwright at every declared state and
  every declared device class, including Mobile. Fix what reads weak — hierarchy, spacing, contrast, overflow, a broken
  layout, content that should be dropped at a narrower target — and look again. A green build and passing tests are the
  floor, not the bar.
- **UI test scope:** A component earns a test only for the logic it holds — state transitions, formatting, validation.
  Appearance is verified by the rendered screen, never by DOM, class, or snapshot assertions.

> Before composing, answer:
> 1. What is the one job this screen does, and what owns the first view?
> 2. Which target does the specification name, and what did I leave out for the narrowest one?
> 3. For each control, what decision does the user make here, and what does it show for none, one, and many?
> 4. Where does the eye go second and third, and is that the intended order?
> 5. What does this screen look like with the longest label, a missing image, an error, and a slow network?

## Checks

- Dev server: `pnpm --dir client dev`
- Production build: `pnpm --dir client build`
- Logic tests: `pnpm --dir client test`
- Browser tests: `pnpm --dir client test:e2e`
- Lint: `pnpm --dir client lint`

## Definition of Done

- The tests this area owns pass; every test can fail for a real defect.
- Checks run cleanly with no unresolved stubs or TODOs.
- Every declared state was rendered and viewed at every declared target, including the narrowest; the screen's declared focus owns the first view, the narrowest target carries only its declared content, and the result reads the design direction the map names.

## Report

- Report the issue number, the files changed, and the commands run with their results.
