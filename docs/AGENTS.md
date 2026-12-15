# docs — specification

This file governs specification work only. Coding, build, test, and deployment rules belong to the
nearest area `AGENTS.md`.

## Scope

Write only under `docs/MedClarity/`. Every other path is read-only.

## Approved inputs & raw material

- The user's direct answers, feedback, and decisions. The product is decided in conversation with the
  user, not by the agent.
- `doc-gap` issues raised by implementation or verification tasks.
- External evidence verified before it carries weight: APIs, platform constraints, market or regulatory
  facts. Label unverified claims as unverified.

**Raw material rule:** Whatever the input is — a `doc-gap` issue, build failure log, stack trace,
bug report, sprint note, or code snippet — treat it strictly as raw material to extract missing product
requirements. Never carry implementation plans, code snippets, file paths, commit hashes, or build
output into a specification document. Every document must read as a pure business and product
specification.

## Specification discipline

- **Confirm before writing.** Before adding or changing any document under `docs/MedClarity/`,
  present the proposed addition, amendment, or outline to the user and obtain explicit confirmation.
  Never write or rewrite documents without checking in.
- **Canonical schema.** Load and follow the `authoring-bprd` skill. It defines the document set,
  order, sections, and validation. Author each document only from the sections its reference states, in
  the reference's order. Never invent ad-hoc sections, copy sections from other documents, or pad with
  filler. If `authoring-bprd` is unavailable, stop and report; never author a specification from memory.

- **Grounding and evidence.** If the user's direction conflicts with verified external constraints,
  state it plainly and let the user decide. Never resolve the conflict silently or present an
  unverified claim as settled fact.
- **Cross-document consistency.** When a requirement changes, update every affected document so the
  specification set remains internally consistent and passes its validation.

## Validation

- Run the validator that ships with the `authoring-bprd` skill: invoke `scripts/validate_bprd.py`
  from the installed skill directory, passing `docs/MedClarity` as the product path.

- Confirm every document reads as a specification, without implementation commentary or code traces.

## Definition of Done

- Every change was explicitly confirmed with the user.
- The document set is internally consistent and passes its validation.
- All doc-gap questions are settled with permanent specification text, not conversational assumptions.

