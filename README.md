# Ontology Reasoning Medical Knowledge Retrieval

This repository contains the documentation and implementation scaffold for a clinical text processing system that extracts medical concepts, assigns contextual assertions, maps diagnoses to ICD and drugs to RxNorm, and uses ontology-aware reasoning to improve retrieval and validation.

## Start Here

- [Project documentation](docs/00_README.md)
- [Decisions and assumptions](docs/02_DECISIONS_AND_ASSUMPTIONS.md)
- [Output contract](docs/product/04_OUTPUT_CONTRACT.md)
- [System architecture](docs/technical/01_SYSTEM_ARCHITECTURE.md)
- [Ontological reasoning design](docs/technical/13_ONTOLOGICAL_REASONING_DESIGN.md)

## Locked Baseline Decisions

| Area | Decision |
|---|---|
| Internal span | `end-exclusive` |
| Final JSON span | `end-inclusive` |
| Patient info | Do not output unless the official schema adds a patient-info type. |
| Relation graph | Internal only unless the official schema adds `relations`. |
| ICD candidates | Default top-3; test top-5 only with hard dev validation. |
| RxNorm candidates | Top-1 for exact structured match; up to top-3 when ambiguous. |

## Repository Layout

```text
configs/      Runtime configuration files.
data/         Local KB, synthetic, and dev data placeholders.
docs/         Product and technical documentation.
indexes/      Local retrieval indexes.
logs/         Runtime logs.
models/       Local model checkpoints.
outputs/      Generated outputs and run artifacts.
scripts/      CLI entry points.
src/          Python package source.
tests/        Unit and integration tests.
```

Large data, model, index, log, and output artifacts are intentionally ignored by Git. Use `.gitkeep` files only to preserve the expected directory structure.
