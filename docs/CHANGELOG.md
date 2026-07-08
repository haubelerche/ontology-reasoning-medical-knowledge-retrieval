# Changelog

## Mục lục

<!-- TOC:start -->
- [v2 - Output-Critical Decisions and Ontological Reasoning](#v2-output-critical-decisions-and-ontological-reasoning)
  - [Added](#added)
  - [Changed](#changed)
  - [Validation Impact](#validation-impact)
- [v1 - Initial Documentation Baseline](#v1-initial-documentation-baseline)
  - [Added](#added-1)
<!-- TOC:end -->

## v2 - Output-Critical Decisions and Ontological Reasoning

### Added

- Added `02_DECISIONS_AND_ASSUMPTIONS.md` to centralize P0/P1 decisions.
- Added `technical/13_ONTOLOGICAL_REASONING_DESIGN.md` as the primary design for ontology-aware reasoning.
- Added hard dev set requirements for offset, assertion, mapping, lab-result pairing, and ontology-aware reranking.
- Added ontology-aware trace requirements for mapping and debug workflows.

### Changed

- Locked internal span convention as `end-exclusive`.
- Locked final JSON `position` convention as `end-inclusive`.
- Locked baseline policy to avoid outputting patient information unless the official enum adds a patient-info type.
- Locked baseline policy to avoid outputting `relations` unless the official schema adds a relation field.
- Updated candidate policy: ICD default top-3, optional top-5 only after hard dev validation; RxNorm top-1 for exact structured match and up to top-3 for ambiguous cases.
- Updated implementation plan to include an ontological reasoning baseline milestone.

### Validation Impact

- Final writer must convert `[start, end_exclusive]` to `[start, end_exclusive - 1]`.
- Final validator must check `raw_text[start:end_inclusive + 1] == item["text"]`.
- Final output must not serialize debug fields, patient-info fields, or relation graph fields.

## v1 - Initial Documentation Baseline

### Added

- Added product requirements, output contract, data labeling guidelines, architecture, mapping, assertion, evaluation, MLOps, batch I/O, transparency, and error analysis documents.
- Established the initial hybrid approach: rule/parser, dictionary matching, NER, retrieval/reranking, optional LLM verifier, and strict validation.
