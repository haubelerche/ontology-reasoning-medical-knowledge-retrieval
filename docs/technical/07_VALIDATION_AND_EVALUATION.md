# Validation & Evaluation

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Validator layers](#2-validator-layers)
- [3. Schema validation](#3-schema-validation)
- [4. Offset validation](#4-offset-validation)
  - [4.1. Internal and output convention](#41-internal-and-output-convention)
  - [4.2. Offset checks](#42-offset-checks)
- [5. Enum validation](#5-enum-validation)
- [6. Candidate validation](#6-candidate-validation)
- [7. Duplicate and overlap checks](#7-duplicate-and-overlap-checks)
  - [7.1. Duplicate](#71-duplicate)
  - [7.2. Suspicious overlap](#72-suspicious-overlap)
- [8. Evaluation metrics](#8-evaluation-metrics)
  - [8.1. Entity extraction](#81-entity-extraction)
  - [8.2. Assertion](#82-assertion)
  - [8.3. Mapping](#83-mapping)
  - [8.4. End-to-end](#84-end-to-end)
- [9. Error taxonomy](#9-error-taxonomy)
- [10. Submission readiness checklist](#10-submission-readiness-checklist)
- [11. Pseudocode validator](#11-pseudocode-validator)
- [12. Evaluation protocol nội bộ](#12-evaluation-protocol-nội-bộ)
- [13. Hard dev set protocol](#13-hard-dev-set-protocol)
  - [13.1. Nhóm case bắt buộc](#131-nhóm-case-bắt-buộc)
  - [13.2. Tuning rule](#132-tuning-rule)
- [14. Remaining evaluator risks](#14-remaining-evaluator-risks)
<!-- TOC:end -->

## 1. Mục tiêu

Validation đảm bảo output hợp lệ trước khi nộp. Evaluation giúp đo chất lượng và định hướng cải thiện. Trong bài này, validator quan trọng ngang model vì sai schema/offset có thể làm mất điểm nặng.

## 2. Validator layers

```mermaid
flowchart TD
    A[Raw output entities] --> B[Schema Validation]
    B --> C[Offset Validation]
    C --> D[Enum Validation]
    D --> E[Candidate Code Validation]
    E --> F[Duplicate/Overlap Checks]
    F --> G[Sorting]
    G --> H[Final JSON]
```

## 3. Schema validation

Mỗi item phải có:

```text
text: str
position: list[int] length 2
type: enum
assertions: list[str]
candidates: list[str]
```

Strict mode:

- Không cho field ngoài schema.
- Không cho `null` ở field bắt buộc.
- Không cho string thay list.

## 4. Offset validation

### 4.1. Internal and output convention

Code nội bộ dùng `end-exclusive`:

```python
substring = raw_text[start:end_exclusive]
assert substring == entity.text
```

Output JSON mặc định dùng `end-inclusive`:

```python
output_position = [start, end_exclusive - 1]
assert raw_text[start:output_position[1] + 1] == item["text"]
```

Validator final phải chạy theo `output.position_mode = "end_inclusive"` trừ khi ban tổ chức xác nhận ngược lại.

### 4.2. Offset checks

- Với output `end-inclusive`: `0 <= start <= end < len(text)`.
- Với internal `end-exclusive`: `0 <= start < end <= len(text)`.
- Span không vượt chiều dài text.
- Substring khớp `item["text"]`.
- Không có leading/trailing whitespace ngoài ý muốn.

## 5. Enum validation

Type hợp lệ:

```text
TRIỆU_CHỨNG
TÊN_XÉT_NGHIỆM
KẾT_QUẢ_XÉT_NGHIỆM
CHẨN_ĐOÁN
THUỐC
```

Assertion hợp lệ:

```text
isNegated
isFamily
isHistorical
```

Rules:

- Assertion chỉ cho `TRIỆU_CHỨNG`, `CHẨN_ĐOÁN`, `THUỐC`.
- Candidates chỉ cho `CHẨN_ĐOÁN`, `THUỐC`.
- Không cho field/type patient info nếu enum chính thức không có.
- Không cho field `relations` nếu schema chính thức không có.

## 6. Candidate validation

Với mỗi entity:

```python
if type == "CHẨN_ĐOÁN":
    assert all(code in icd_codes for code in candidates)
elif type == "THUỐC":
    assert all(code in rxnorm_codes for code in candidates)
else:
    assert candidates == []
```

Candidate rỗng được phép khi không đủ tin cậy, nhưng phải log `NO_CANDIDATE` trong debug report. Candidate list phải tuân thủ top-k policy: ICD tối đa 5, RxNorm tối đa 3, sort theo `final_score DESC` và tie-break `code ASC`.

## 7. Duplicate and overlap checks

### 7.1. Duplicate

Duplicate nếu cùng:

```text
text + position + type
```

Loại duplicate trước khi output.

### 7.2. Suspicious overlap

Không nhất thiết cấm mọi overlap, nhưng cần log:

- cùng type overlap mạnh;
- drug overlap với diagnosis;
- lab name overlap với result;
- span chứa span khác.

## 8. Evaluation metrics

Nếu có gold labels nội bộ:

### 8.1. Entity extraction

- Exact span + type precision.
- Exact span + type recall.
- Exact span + type F1.
- Boundary-only error rate.
- Type-only error rate.

### 8.2. Assertion

Tính trên entity đúng hoặc entity matched:

- Multi-label precision/recall/F1.
- Per-label F1 cho `isNegated`, `isFamily`, `isHistorical`.

### 8.3. Mapping

- Recall@k.
- Top-1 accuracy.
- MRR.
- Candidate precision nếu evaluator phạt candidate thừa.

### 8.4. End-to-end

Entity đúng chỉ khi:

```text
span đúng + type đúng + assertion đúng + candidate đúng
```

Metric này khắt khe nhất và gần với điểm thật.

## 9. Error taxonomy

| Nhóm lỗi | Mô tả |
|---|---|
| `SPAN_TOO_SHORT` | Entity bị cắt thiếu modifier. |
| `SPAN_TOO_LONG` | Entity chứa cue/dấu câu/text thừa. |
| `TYPE_CONFUSION` | Đúng span nhưng sai type. |
| `MISSED_ENTITY` | Bỏ sót entity. |
| `SPURIOUS_ENTITY` | Dự đoán entity không tồn tại. |
| `ASSERTION_SCOPE_ERROR` | Cue áp dụng sai phạm vi. |
| `ASSERTION_MISSING` | Bỏ sót assertion. |
| `ASSERTION_SPURIOUS` | Gán assertion thừa. |
| `CODE_NOT_FOUND` | Candidate không có trong KB. |
| `CODE_WRONG_SPECIFICITY` | Mã quá chung/quá cụ thể. |
| `CODE_WRONG_CONCEPT` | Mã sai concept. |
| `JSON_SCHEMA_ERROR` | Sai field/type/schema. |
| `OFFSET_ERROR` | Text không khớp position. |

## 10. Submission readiness checklist

- [ ] Tất cả file `.txt` có file `.json` tương ứng.
- [ ] Mọi JSON parse được.
- [ ] Mọi item có đủ field.
- [ ] Không có field ngoài schema nếu strict.
- [ ] 100% offset round-trip pass theo output `end-inclusive`.
- [ ] Mọi type/assertion hợp lệ.
- [ ] Mọi candidate code tồn tại trong KB.
- [ ] Không có duplicate.
- [ ] Output sort ổn định.
- [ ] Runtime không crash.
- [ ] Config/model/KB version được ghi log.

## 11. Pseudocode validator

```python
def validate_record_output(raw_text, items, icd_codes, rxnorm_codes, position_mode):
    seen = set()
    for item in items:
        validate_schema(item)
        start, end = item["position"]

        if position_mode == "end_inclusive":
            substring = raw_text[start:end + 1]
        else:
            substring = raw_text[start:end]

        if substring != item["text"]:
            raise ValueError("Offset mismatch")

        key = (item["text"], start, end, item["type"])
        if key in seen:
            raise ValueError("Duplicate entity")
        seen.add(key)

        if item["type"] == "CHẨN_ĐOÁN":
            for code in item["candidates"]:
                assert code in icd_codes
        elif item["type"] == "THUỐC":
            for code in item["candidates"]:
                assert code in rxnorm_codes
        else:
            assert item["candidates"] == []

    return True
```

## 12. Evaluation protocol nội bộ

1. Chạy pipeline trên dev set.
2. Sinh `pred.jsonl` và `gold.jsonl` cùng format.
3. Tính metric theo từng type.
4. Xuất confusion table.
5. Xuất top 50 lỗi ưu tiên theo tác động:
   - offset lỗi;
   - entity bị bỏ sót;
   - mapping sai;
   - assertion sai.
6. Sửa rule/alias/model.
7. Chạy regression test.

## 13. Hard dev set protocol

Vì test chỉ có 100 records và thiếu gold chính thức, team cần tạo hard dev set thủ công 30-50 câu trước khi tune threshold/top-k.

### 13.1. Nhóm case bắt buộc

| Nhóm | Ví dụ dạng template | Mục tiêu test |
|---|---|---|
| Offset | Entity đầu câu/cuối câu, có dấu ngoặc, dấu gạch ngang, xuống dòng | Round-trip offset. |
| Negation scope | `không [ENTITY_A], còn [ENTITY_B]` | Không lan phủ định qua cue đảo chiều. |
| Family | `mẹ bệnh nhân có [ENTITY]`; `gia đình đưa bệnh nhân vào viện vì [ENTITY]` | Phân biệt chủ thể. |
| Historical | `tiền sử [ENTITY]`; `đang dùng [THUỐC]`; `đã dùng [THUỐC]` | Phân biệt quá khứ/hiện tại. |
| Lab-result | `TEST_A: 12,3; TEST_B: âm tính` | Pairing và span boundary. |
| Drug strength | `[THUỐC] 0,5 mg/ml`; `[THUỐC] 0.5 MG / ML` | Unit normalization và RxNorm mapping. |
| ICD specificity | Mention chung vs mention có qualifier | Candidate top-k và ontology boost. |

### 13.2. Tuning rule

- Không tune threshold trên test output chưa review.
- Mọi thay đổi rule/alias phải chạy lại hard dev set.
- Nếu sửa một lỗi làm phát sinh regression ở nhóm khác, ưu tiên policy có lợi cho exact span/schema trước.

## 14. Remaining evaluator risks

- Evaluator có thể dùng exact-match hoặc partial-match; baseline vẫn tối ưu exact span.
- Candidate list có thể hoặc không tính thứ tự; output vẫn sort theo score để an toàn.
- Assertion list order có thể không quan trọng; output vẫn sort cố định để reproducible.
