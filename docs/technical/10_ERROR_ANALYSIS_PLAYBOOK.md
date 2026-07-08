# Error Analysis Playbook

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Khi nào chạy error analysis](#2-khi-nào-chạy-error-analysis)
- [3. Artifact cần sinh](#3-artifact-cần-sinh)
- [4. Error taxonomy](#4-error-taxonomy)
  - [4.1. Entity errors](#41-entity-errors)
  - [4.2. Assertion errors](#42-assertion-errors)
  - [4.3. Mapping errors](#43-mapping-errors)
  - [4.4. Output errors](#44-output-errors)
- [5. Triage priority](#5-triage-priority)
- [6. Debug workflow cho một lỗi](#6-debug-workflow-cho-một-lỗi)
  - [6.1. Entity bị bỏ sót](#61-entity-bị-bỏ-sót)
  - [6.2. Sai offset](#62-sai-offset)
  - [6.3. Sai assertion](#63-sai-assertion)
  - [6.4. Sai mapping](#64-sai-mapping)
- [7. Error review table template](#7-error-review-table-template)
- [8. Regression test policy](#8-regression-test-policy)
- [9. Summary report template](#9-summary-report-template)
- [10. Review notes còn phụ thuộc evaluator](#10-review-notes-còn-phụ-thuộc-evaluator)
- [11. P0/P1 review checklist sau bản baseline](#11-p0p1-review-checklist-sau-bản-baseline)
<!-- TOC:end -->

## 1. Mục tiêu

Error analysis là cách tăng điểm nhanh nhất sau khi đã có baseline. Tài liệu này định nghĩa quy trình phát hiện, phân loại và sửa lỗi.

## 2. Khi nào chạy error analysis

- Sau mỗi thay đổi lớn về rule/model.
- Trước khi freeze submission.
- Khi validator pass nhưng kết quả nhìn không hợp lý.
- Khi thêm alias/rule mới để đảm bảo không gây regression.

## 3. Artifact cần sinh

Mỗi run nên sinh:

```text
outputs/run_xxx/
├── predictions/
├── validation_report.json
├── entity_trace.jsonl
├── low_confidence_cases.jsonl
├── overlap_warnings.jsonl
├── unmapped_entities.jsonl
└── summary.md
```

## 4. Error taxonomy

### 4.1. Entity errors

| Code | Mô tả | Ví dụ dạng lỗi |
|---|---|---|
| `MISSED_ENTITY` | Bỏ sót entity | Không phát hiện một triệu chứng. |
| `SPURIOUS_ENTITY` | Dự đoán thừa | Nhận cụm không phải entity. |
| `SPAN_TOO_SHORT` | Span thiếu phần quan trọng | Lấy head word nhưng thiếu vị trí/tính chất. |
| `SPAN_TOO_LONG` | Span chứa cue/dấu câu/thông tin thừa | Lấy cả “chẩn đoán” vào span nếu không cần. |
| `SPAN_SPLIT_ERROR` | Đáng ra một entity nhưng bị tách | Thuốc + strength bị tách. |
| `SPAN_MERGE_ERROR` | Đáng ra nhiều entity nhưng bị gộp | Hai triệu chứng gộp thành một. |
| `TYPE_CONFUSION` | Sai nhãn type | Nhầm triệu chứng với chẩn đoán. |

### 4.2. Assertion errors

| Code | Mô tả |
|---|---|
| `NEGATION_MISSING` | Bỏ sót phủ định. |
| `NEGATION_SPURIOUS` | Gán phủ định thừa. |
| `FAMILY_MISSING` | Bỏ sót người nhà. |
| `FAMILY_SPURIOUS` | Gán người nhà thừa. |
| `HISTORICAL_MISSING` | Bỏ sót tiền sử. |
| `HISTORICAL_SPURIOUS` | Gán tiền sử thừa. |
| `SCOPE_TOO_WIDE` | Cue lan quá xa. |
| `SCOPE_TOO_NARROW` | Cue không phủ đủ danh sách. |

### 4.3. Mapping errors

| Code | Mô tả |
|---|---|
| `NO_CANDIDATE` | Không trả candidate. |
| `CORRECT_NOT_RETRIEVED` | Candidate đúng không nằm trong retrieval top-k. |
| `CORRECT_RETRIEVED_RERANK_LOW` | Candidate đúng có nhưng bị xếp thấp. |
| `WRONG_SPECIFICITY` | Mã quá chung/quá cụ thể. |
| `WRONG_CODE_SYSTEM` | Dùng sai hệ mã cho type. |
| `CODE_NOT_IN_KB` | Mã không tồn tại trong KB. |

### 4.4. Output errors

| Code | Mô tả |
|---|---|
| `JSON_INVALID` | File JSON không parse được. |
| `SCHEMA_INVALID` | Thiếu/sai field. |
| `OFFSET_MISMATCH` | Position không khớp text. |
| `DUPLICATE_ENTITY` | Entity trùng lặp. |
| `FIELD_NOT_ALLOWED` | Có field ngoài schema. |

## 5. Triage priority

Ưu tiên sửa theo thứ tự:

1. JSON/schema/offset errors.
2. Entity false negatives ở type dễ bắt bằng rule.
3. Entity boundary errors có pattern rõ.
4. Mapping no-candidate/correct-not-retrieved.
5. Assertion scope errors.
6. Reranking specificity errors.
7. Các case hiếm hoặc mơ hồ.

## 6. Debug workflow cho một lỗi

### 6.1. Entity bị bỏ sót

Check:

- Có trong dictionary/alias không?
- NER có thấy nhưng bị threshold loại không?
- Regex/parser có pattern chưa?
- Span có bị merge loại không?
- Text normalize có mất ký tự không?

Action:

- Thêm alias/rule.
- Thêm synthetic hard case.
- Giảm threshold có kiểm soát.
- Sửa merge logic.

### 6.2. Sai offset

Check:

- Text có normalize trước khi tính offset không?
- Có strip whitespace không?
- Có chuyển line endings không?
- Có dùng sai conversion internal `end-exclusive` -> final `end-inclusive` không?
- Có ký tự Unicode tổ hợp không?

Action:

- Luôn tính offset trên raw text.
- Thêm round-trip unit test.
- Kiểm tra config `output_position_mode=end_inclusive` và writer conversion `[start, end - 1]`.

### 6.3. Sai assertion

Check:

- Cue có trong dictionary không?
- Scope có dừng đúng tại dấu câu/cue đảo chiều không?
- Chủ thể là bệnh nhân hay người nhà?
- Classifier có mâu thuẫn rule không?

Action:

- Thêm cue hoặc boundary cue.
- Thêm hard case synthetic.
- Điều chỉnh merger rule/classifier.

### 6.4. Sai mapping

Check:

- Mention normalize đúng không?
- Alias có chứa biến thể tương ứng không?
- Candidate đúng có trong top retrieval không?
- Reranker có hard negative tương tự không?
- Code có tồn tại trong đúng KB version không?

Action:

- Thêm alias.
- Tune retrieval weights.
- Train reranker với hard negatives.
- Bổ sung specificity rule.

## 7. Error review table template

| record_id | text_span | predicted | expected | error_code | root_cause | fix | owner | status |
|---|---|---|---|---|---|---|---|---|
| 1 | ... | ... | ... | OFFSET_MISMATCH | inclusive/exclusive | fix writer | Backend | Open |

## 8. Regression test policy

Mỗi lỗi quan trọng sau khi sửa phải thêm test:

- Unit test nếu lỗi thuộc function cụ thể.
- Integration test nếu lỗi do merge/pipeline.
- Synthetic sample nếu lỗi thuộc data/model.

Không merge fix nếu làm fail regression test cũ.

## 9. Summary report template

```markdown
# Error Analysis Summary - run_id

## Validation
- JSON pass: .../... files
- Offset pass: .../... entities
- Code existence pass: .../... candidates

## Entity counts by type
...

## Top error categories
1. ...
2. ...

## Fixes applied
- ...

## Remaining risks
- ...
```

## 10. Review notes còn phụ thuộc evaluator

- Có gold/dev labels đủ để tính metric không?
- Có domain reviewer duyệt lỗi mapping không?
- Các lỗi mơ hồ nên ưu tiên theo strategy precision hay recall?

## 11. P0/P1 review checklist sau bản baseline

Sau khi baseline đầu tiên chạy được trên toàn bộ test/input, review theo thứ tự:

1. **Offset/schema**: tất cả output pass validator `end-inclusive`.
2. **Patient leakage**: không có item nào là tên, tuổi, giới, địa chỉ, số điện thoại nếu enum chỉ có 5 type.
3. **Relation leakage**: không có field `relations` trong JSON nộp.
4. **Lab/drug parser**: kiểm tra mọi dòng có dấu `:` hoặc đơn vị thuốc/xét nghiệm.
5. **Candidate mapping**: kiểm tra các entity không có candidate, candidate sai KB, candidate quá nhiều.
6. **Ontology ranking**: kiểm tra lỗi mã quá chung/quá đặc hiệu, RxNorm sai strength/dose form/TTY.
7. **Assertion scope**: kiểm tra cue phủ định, family, historical và cue đảo chiều.

Mọi lỗi sửa bằng rule/alias/config phải chạy lại hard dev set trước khi chấp nhận.
