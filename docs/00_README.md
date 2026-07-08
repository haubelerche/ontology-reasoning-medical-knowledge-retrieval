# Bộ tài liệu dự án: Clinical Text Ontology & Normalization

## Mục lục

<!-- TOC:start -->
- [1. Mục đích](#1-mục-đích)
- [2. Nguyên tắc thiết kế](#2-nguyên-tắc-thiết-kế)
- [3. Quyết định đã khóa cho baseline](#3-quyết-định-đã-khóa-cho-baseline)
- [4. Cấu trúc tài liệu](#4-cấu-trúc-tài-liệu)
- [5. Cách đọc khuyến nghị](#5-cách-đọc-khuyến-nghị)
- [6. Quy ước trong tài liệu](#6-quy-ước-trong-tài-liệu)
- [7. Definition of Ready trước khi build](#7-definition-of-ready-trước-khi-build)
- [8. Definition of Done cho bản nộp](#8-definition-of-done-cho-bản-nộp)
- [9. Các thay đổi quan trọng ở bản v2](#9-các-thay-đổi-quan-trọng-ở-bản-v2)
<!-- TOC:end -->

## 1. Mục đích

Bộ tài liệu này giúp toàn bộ team thống nhất trước khi build hệ thống AI xử lý văn bản y khoa tự do. Hệ thống cần phát hiện khái niệm y tế, phân loại khái niệm, chuẩn hóa mã định danh, suy luận ngữ cảnh, dùng ontology để hỗ trợ mapping/reasoning, và xuất kết quả JSON đúng schema.

Tài liệu được thiết kế cho các vai trò:

- Product Owner / Project Manager: hiểu phạm vi, tiêu chí thành công, rủi ro sản phẩm.
- Data team: hiểu nhãn, schema, quy tắc gán nhãn, dữ liệu synthetic.
- ML/NLP team: hiểu pipeline, mô hình, retrieval/reranking, assertion detection và ontology-aware reasoning.
- Backend/Platform team: hiểu batch I/O, validator, logging, cấu hình chạy.
- Reviewer/QA: hiểu cách đánh giá, phân tích lỗi, checklist trước khi nộp.

## 2. Nguyên tắc thiết kế

1. **Không dùng LLM thuần để xuất kết quả cuối**: LLM có thể hỗ trợ nhưng không được tự do tạo mã hoặc offset.
2. **Offset là first-class requirement**: mọi span phải truy vết được về đoạn text gốc.
3. **Internal span dùng end-exclusive, final JSON mặc định dùng end-inclusive**: xem `product/04_OUTPUT_CONTRACT.md`.
4. **Chuẩn hóa mã dựa trên retrieval/reranking từ knowledge base**: không sinh mã ngoài danh mục.
5. **Ontology-aware reasoning là module hạng nhất**: dùng quan hệ ICD/RxNorm và graph nội bộ để rerank, prune, giải thích và phát hiện conflict.
6. **Rule + ML + LLM verifier**: kết hợp deterministic rule, NER model và reasoning có kiểm soát.
7. **Validator bắt buộc trước khi ghi file JSON**: sai schema hoặc sai offset có thể làm mất điểm dù model nhận diện đúng.
8. **Minh bạch bằng trace**: mỗi entity nên có nguồn phát hiện, confidence, rule/mô hình liên quan trong log nội bộ.

## 3. Quyết định đã khóa cho baseline

| Quyết định | Giá trị mặc định | Ghi chú |
|---|---|---|
| Internal span convention | `end-exclusive` | Python dùng `raw_text[start:end]`. |
| Final JSON `position` | `end-inclusive` | Writer xuất `[start, end_exclusive - 1]`. |
| Field `assertions` và `candidates` | Luôn có | Dùng list rỗng nếu không áp dụng. |
| Patient info | Không output | Chỉ dùng làm ngữ cảnh nếu enum chính thức vẫn chỉ có 5 type. |
| Relation output | Không output | Relation graph chỉ dùng nội bộ nếu schema không có field `relations`. |
| ICD candidate policy | Mặc định top-3, tối đa thử nghiệm top-5 | Sort theo score giảm dần. |
| RxNorm candidate policy | Top-1 nếu exact structured match; tối đa top-3 nếu mơ hồ | Sort theo score giảm dần. |
| Candidate code | Chỉ chọn từ KB | Không hallucinate, không tạo mã mới. |
| LLM | Optional verifier/fallback | Không được là nguồn duy nhất cho offset hoặc code. |

Nếu ban tổ chức công bố schema trái với các quyết định trên, chỉ thay đổi ở writer/validator/config; các module nội bộ vẫn giữ convention ổn định.

## 4. Cấu trúc tài liệu

```text
viettel_ai_race_medical_nlp_docs_v2/
├── 00_README.md
├── 01_GLOSSARY.md
├── 02_DECISIONS_AND_ASSUMPTIONS.md
├── FILES_INDEX.md
├── CHANGELOG.md
├── UPDATE_SUMMARY.md
├── product/
│   ├── 01_PRD.md
│   ├── 02_USER_AND_WORKFLOW.md
│   ├── 03_DATA_LABELING_GUIDELINES.md
│   └── 04_OUTPUT_CONTRACT.md
└── technical/
    ├── 01_SYSTEM_ARCHITECTURE.md
    ├── 02_TECH_STACK_DECISION.md
    ├── 03_DATA_AND_KB_DESIGN.md
    ├── 04_ENTITY_EXTRACTION_DESIGN.md
    ├── 05_NORMALIZATION_MAPPING_DESIGN.md
    ├── 06_ASSERTION_AND_RELATION_DESIGN.md
    ├── 07_VALIDATION_AND_EVALUATION.md
    ├── 08_IMPLEMENTATION_PLAN.md
    ├── 09_MLOPS_AND_REPRODUCIBILITY.md
    ├── 10_ERROR_ANALYSIS_PLAYBOOK.md
    ├── 11_API_AND_BATCH_IO.md
    ├── 12_TRANSPARENCY_AND_EXPLAINABILITY.md
    └── 13_ONTOLOGICAL_REASONING_DESIGN.md
```

## 5. Cách đọc khuyến nghị

1. Đọc `01_GLOSSARY.md` để thống nhất thuật ngữ.
2. Đọc `02_DECISIONS_AND_ASSUMPTIONS.md` để biết các quyết định output-critical đã khóa.
3. Product/PM đọc nhóm `product/` để hiểu mục tiêu, người dùng, workflow và output contract.
4. ML/Data/Backend đọc nhóm `technical/` theo thứ tự từ kiến trúc đến implementation.
5. Trước khi code, team phải xác nhận không còn tài liệu nào trái với `product/04_OUTPUT_CONTRACT.md`.

## 6. Quy ước trong tài liệu

- Tài liệu tránh nêu danh sách tên thuốc hoặc tên bệnh cụ thể. Khi cần minh họa, dùng placeholder như `[THUỐC_X]`, `[BỆNH_A]`, `[MÃ_ICD]`, `[MÃ_RXNORM]`.
- `position` trong JSON final được hiểu là `[start, end]` với `end` **inclusive** theo mặc định baseline.
- Các field ngoài schema chỉ dùng trong log/debug nội bộ, không ghi vào JSON nộp nếu đề không cho phép.
- Ontology/relation graph là cơ chế nội bộ để tăng độ chính xác và explainability, không đồng nghĩa với việc thêm field output.

## 7. Definition of Ready trước khi build

Team nên bắt đầu build khi đã có:

- Bản ICD/RxNorm/danh mục chuẩn được parse thành bảng tra cứu.
- Quy ước offset đã khóa: internal end-exclusive, final JSON end-inclusive.
- Output schema final theo `product/04_OUTPUT_CONTRACT.md`.
- Rule ban đầu cho thuốc, xét nghiệm, kết quả xét nghiệm, negation, family, historical.
- Bộ synthetic data tối thiểu cho 5 loại entity và 3 loại assertion.
- Hard dev set thủ công 30-50 câu gồm case khó về offset, assertion, thuốc, xét nghiệm và mapping.
- Script validator đọc input `.txt`, output `.json`, kiểm tra schema, offset và code tồn tại trong KB.

## 8. Definition of Done cho bản nộp

Một bản nộp được xem là sẵn sàng khi:

- Chạy được toàn bộ thư mục `input/` và sinh đúng số file `.json` tương ứng.
- Mọi JSON qua validator không lỗi.
- 100% `text` khớp substring theo final position mode end-inclusive.
- Không có candidate code ngoài knowledge base.
- Không có entity trùng lặp cùng `text`, `position`, `type`.
- Không output patient info hoặc relation field nếu schema chính thức không yêu cầu.
- Log error analysis có danh sách case low-confidence để review.
- Có thể tái chạy bằng cùng config và cho output giống nhau.

## 9. Các thay đổi quan trọng ở bản v2

- Khóa `position` output mặc định là `end-inclusive`.
- Giữ internal span là `end-exclusive` để code an toàn.
- Khóa policy không output thông tin bệnh nhân nếu enum chính thức chỉ có 5 type.
- Khóa policy không output relation graph nếu schema chính thức không có field `relations`.
- Bổ sung `technical/13_ONTOLOGICAL_REASONING_DESIGN.md` để thiết kế ontology-aware reasoning như module hạng nhất.
- Bổ sung candidate policy: ICD top-3 mặc định, có thể thử top-5 trên hard dev set; RxNorm top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ; sort theo score giảm dần.
- Bổ sung hard dev set protocol cho 30-50 câu case khó trước khi tune threshold/top-k.
