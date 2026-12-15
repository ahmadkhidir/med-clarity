# MedClarity

MedClarity records a consented doctor-patient consultation and explains what the clinician said in plain language, in the patient's language, including medicines and next steps.

## Overview

MedClarity is a web chat agent for patients and caregivers in Nigeria. A patient records a consultation with the clinician's consent, or uploads a recording. The product transcribes the visit, extracts the clinician's instructions, explains the condition, tests, medicines, follow-up, and warning signs with transcript evidence, answers follow-up questions from the visit and a medicine reference, translates the explanation into five languages, and reads it aloud in English and Hausa.

The product explains the consultation. It does not diagnose, change a dose, recommend treatment, or replace the clinician or pharmacist.

## Specification

The product specification is the source of truth for what to build: [`docs/MedClarity/`](docs/MedClarity/).

Start with [`overview.md`](docs/MedClarity/overview.md) for scope and boundaries, or [`screens.md`](docs/MedClarity/screens.md) for the screen map.

## Project structure

```
docs/MedClarity/   Product specification (authoring-bprd)
client/            Next.js App Router web client
server/            FastAPI monolith and persistence
eval/              Model quality evaluation harness
infra/             Container, environment, and deployment configuration
.contracts/        Frozen HTTP/JSON contract and generated entity schemas
.assets/           Visual asset ledger and source slots
.decisions/        Architecture decision records
```

The repository is greenfield: application folders and toolchains are created in Phase 0 (Foundation).

## Development

Agent rules live in [`AGENTS.md`](AGENTS.md); read the nearest file at or above the paths you change. The build order starts with Phase 0 (Foundation & Tooling), which creates the manifests, verifies the toolchains and commands, adds CI, and initializes Git and GitHub.

## Status

Pre-implementation: the specification and coordination scaffold are in place. Phase 0 has not been executed and no product code exists yet.

## License

No license has been chosen yet.
