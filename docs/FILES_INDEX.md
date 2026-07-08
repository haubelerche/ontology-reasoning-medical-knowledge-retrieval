# Files Index

## Mục lục

<!-- TOC:start -->
- [Root documents](#root-documents)
- [Product documents](#product-documents)
- [Technical documents](#technical-documents)
<!-- TOC:end -->

## Root documents

| File | Mục đích |
|---|---|
| `00_README.md` | Tổng quan tài liệu, nguyên tắc thiết kế, quyết định đã khóa và Definition of Ready/Done. |
| `01_GLOSSARY.md` | Giải thích thuật ngữ cần nắm trong dự án, không liệt kê tên thuốc/bệnh cụ thể. |
| `02_DECISIONS_AND_ASSUMPTIONS.md` | Khóa các quyết định P0/P1 về offset, schema, candidate policy, patient info, relation output. |
| `FILES_INDEX.md` | Mục lục ngắn cho toàn bộ bộ tài liệu. |
| `CHANGELOG.md` | Lịch sử thay đổi ở bản v2. |
| `UPDATE_SUMMARY.md` | Tóm tắt các cập nhật chính và file nên đọc trước khi implement. |

## Product documents

| File | Mục đích |
|---|---|
| `product/01_PRD.md` | Product requirements, phạm vi, functional/non-functional requirements, success metrics. |
| `product/02_USER_AND_WORKFLOW.md` | Vai trò người dùng, workflow build/review, decision log, kickoff checklist. |
| `product/03_DATA_LABELING_GUIDELINES.md` | Quy tắc gán nhãn entity, boundary, assertion, candidate mapping và hard dev set. |
| `product/04_OUTPUT_CONTRACT.md` | Contract input/output, schema JSON, convention offset end-inclusive, policy candidates/relations/patient info. |

## Technical documents

| File | Mục đích |
|---|---|
| `technical/01_SYSTEM_ARCHITECTURE.md` | Kiến trúc pipeline end-to-end và module ontology-aware reasoner. |
| `technical/02_TECH_STACK_DECISION.md` | Lựa chọn stack công nghệ và runtime assumptions. |
| `technical/03_DATA_AND_KB_DESIGN.md` | Thiết kế dữ liệu, KB, alias, ontology edge tables, synthetic data và hard dev set. |
| `technical/04_ENTITY_EXTRACTION_DESIGN.md` | Thiết kế trích xuất entity, rule/parser/NER/LLM fallback và boundary policy. |
| `technical/05_NORMALIZATION_MAPPING_DESIGN.md` | Thiết kế mapping ICD/RxNorm, retrieval, ontology-aware reranking và candidate policy. |
| `technical/06_ASSERTION_AND_RELATION_DESIGN.md` | Thiết kế assertion, scope, relation graph nội bộ và policy multi-assertion. |
| `technical/07_VALIDATION_AND_EVALUATION.md` | Validator, metric nội bộ, hard dev set checklist và final end-inclusive validation. |
| `technical/08_IMPLEMENTATION_PLAN.md` | Milestone build theo thứ tự ưu tiên, từ validator đến submission hardening. |
| `technical/09_MLOPS_AND_REPRODUCIBILITY.md` | Versioning, manifest, logging, CI, reproducibility. |
| `technical/10_ERROR_ANALYSIS_PLAYBOOK.md` | Taxonomy lỗi, checklist debug và reporting format. |
| `technical/11_API_AND_BATCH_IO.md` | Batch I/O, CLI, writer rules, packaging assumptions. |
| `technical/12_TRANSPARENCY_AND_EXPLAINABILITY.md` | Trace, explanation, audit log, anti-hallucination guardrails. |
| `technical/13_ONTOLOGICAL_REASONING_DESIGN.md` | Thiết kế chi tiết ontology graph, ICD/RxNorm reasoning, conflict resolution và trace. |
