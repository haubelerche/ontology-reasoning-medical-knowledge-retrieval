# Update Summary v2

## Mục lục

<!-- TOC:start -->
- [Mục tiêu cập nhật](#mục-tiêu-cập-nhật)
- [Thay đổi chính](#thay-đổi-chính)
- [Quyết định đã khóa](#quyết-định-đã-khóa)
- [File mới](#file-mới)
- [File nên đọc trước khi implement](#file-nên-đọc-trước-khi-implement)
<!-- TOC:end -->

## Mục tiêu cập nhật

Bản v2 khóa các quyết định output-critical và bổ sung thiết kế ontological reasoning để bộ tài liệu đủ chặt hơn trước khi team bắt đầu build baseline.

## Thay đổi chính

| Nhóm | File | Thay đổi |
|---|---|---|
| Output convention | `product/04_OUTPUT_CONTRACT.md`, `technical/07_VALIDATION_AND_EVALUATION.md`, `technical/11_API_AND_BATCH_IO.md` | Chốt output JSON dùng `end-inclusive`, internal code dùng `end-exclusive`. |
| Schema safety | `product/01_PRD.md`, `product/04_OUTPUT_CONTRACT.md`, `technical/11_API_AND_BATCH_IO.md` | Chốt không output patient info và không output `relations` nếu schema không có field tương ứng. |
| Ontological reasoning | `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`, `technical/01_SYSTEM_ARCHITECTURE.md`, `technical/05_NORMALIZATION_MAPPING_DESIGN.md`, `technical/06_ASSERTION_AND_RELATION_DESIGN.md` | Thêm ontology-aware reasoning engine, graph edges, ICD/RxNorm metadata, ontology score, conflict policy. |
| Candidate policy | `product/04_OUTPUT_CONTRACT.md`, `technical/05_NORMALIZATION_MAPPING_DESIGN.md`, `technical/07_VALIDATION_AND_EVALUATION.md` | ICD top-3 mặc định, có thể thử top-5 trên hard dev set; RxNorm top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ; sort theo `final_score DESC`, tie-break `code ASC`. |
| Evaluation readiness | `technical/07_VALIDATION_AND_EVALUATION.md`, `technical/08_IMPLEMENTATION_PLAN.md`, `technical/10_ERROR_ANALYSIS_PLAYBOOK.md` | Thêm hard dev set 30-50 câu và checklist P0/P1. |
| Minh bạch | `technical/12_TRANSPARENCY_AND_EXPLAINABILITY.md`, `01_GLOSSARY.md` | Thêm ontology trace và thuật ngữ v2. |

## Quyết định đã khóa

1. Internal span: `end-exclusive`.
2. Output span: `end-inclusive`.
3. Không output patient info nếu enum chỉ có 5 type.
4. Không output relation graph nếu schema không có `relations`.
5. `assertions` sort theo `isNegated`, `isFamily`, `isHistorical`.
6. Candidate sort theo `final_score DESC`, tie-break `code ASC`.
7. ICD top-k mặc định: 3; top-5 chỉ dùng khi hard dev set/evaluator thiên về recall.
8. RxNorm top-k mặc định: top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ.
9. LLM chỉ dùng làm verifier/reranker có ràng buộc.

## File mới

- `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`

## File nên đọc trước khi implement

1. `product/04_OUTPUT_CONTRACT.md`
2. `technical/01_SYSTEM_ARCHITECTURE.md`
3. `technical/05_NORMALIZATION_MAPPING_DESIGN.md`
4. `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`
5. `technical/07_VALIDATION_AND_EVALUATION.md`
6. `technical/08_IMPLEMENTATION_PLAN.md`
