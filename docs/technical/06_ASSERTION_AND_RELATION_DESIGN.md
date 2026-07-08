# Assertion & Relation Design

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Tổng quan thiết kế](#2-tổng-quan-thiết-kế)
- [3. Cue dictionaries](#3-cue-dictionaries)
  - [3.1. Negation cues](#31-negation-cues)
  - [3.2. Family cues](#32-family-cues)
  - [3.3. Historical cues](#33-historical-cues)
- [4. Scope resolution](#4-scope-resolution)
  - [4.1. Scope boundaries](#41-scope-boundaries)
  - [4.2. Direction](#42-direction)
  - [4.3. Multi-entity scope](#43-multi-entity-scope)
- [5. Rule-based assertion algorithm](#5-rule-based-assertion-algorithm)
- [6. Span-marker assertion classifier](#6-span-marker-assertion-classifier)
  - [6.1. Input](#61-input)
  - [6.2. Output](#62-output)
  - [6.3. Training data](#63-training-data)
- [7. Assertion merger](#7-assertion-merger)
- [8. Relation graph nội bộ](#8-relation-graph-nội-bộ)
- [9. Lab-result relation](#9-lab-result-relation)
- [10. LLM verifier cho assertion](#10-llm-verifier-cho-assertion)
- [11. Unit tests cần có](#11-unit-tests-cần-có)
- [12. Decisions and edge-case policies](#12-decisions-and-edge-case-policies)
<!-- TOC:end -->

## 1. Mục tiêu

Assertion detection xác định ngữ cảnh của entity trong văn bản. Trong đề, assertion gồm:

```text
isNegated
isFamily
isHistorical
```

Assertion chỉ áp dụng cho:

```text
TRIỆU_CHỨNG
CHẨN_ĐOÁN
THUỐC
```

Relation graph nội bộ giúp liên kết entity, hỗ trợ ontological reasoning và debug. Theo policy mặc định, graph này **không output** nếu schema chính thức không có field relation.

## 2. Tổng quan thiết kế

```mermaid
flowchart TD
    A[Entities + Sentences] --> B[Cue Detection]
    B --> C[Scope Resolution]
    C --> D[Rule-based Assertion]
    A --> E[Span-marker Classifier]
    D --> F[Assertion Merger]
    E --> F
    F --> G[Optional LLM Verifier]
    G --> H[Final Assertions]
    H --> I[Internal Relation Graph]
```

## 3. Cue dictionaries

### 3.1. Negation cues

Nhóm cue:

```text
không
chưa
không ghi nhận
chưa ghi nhận
không phát hiện
chưa phát hiện
không thấy
phủ nhận
âm tính
loại trừ
```

Cần phân biệt cue phủ định entity với từ phủ định trong cấu trúc khác.

### 3.2. Family cues

Nhóm cue:

```text
bố
mẹ
cha
anh
chị
em
con
ông
bà
người nhà
gia đình
tiền sử gia đình
```

Không phải mọi câu có “gia đình” đều là family assertion. Nếu “gia đình đưa bệnh nhân vào viện”, entity sau đó thường vẫn thuộc bệnh nhân.

### 3.3. Historical cues

Nhóm cue:

```text
tiền sử
trước đây
đã từng
từng mắc
đã điều trị
đã dùng
sau mổ
bệnh cũ
```

Cần phân biệt:

```text
đã dùng [THUỐC] -> historical nếu đã ngừng/quá khứ
đang dùng [THUỐC] -> hiện tại, không historical
```

## 4. Scope resolution

### 4.1. Scope boundaries

Cue thường có phạm vi đến khi gặp:

- dấu chấm;
- dấu chấm phẩy;
- xuống dòng;
- cue đảo chiều: “nhưng”, “tuy nhiên”, “còn”, “song”;
- chủ thể mới: “bệnh nhân”, “mẹ bệnh nhân”, “bố bệnh nhân”.

### 4.2. Direction

Cue có thể tác động forward hoặc backward.

Forward cue:

```text
không [ENTITY]
tiền sử [ENTITY]
người nhà có [ENTITY]
```

Backward cue:

```text
[ENTITY] âm tính
[ENTITY] trước đây
```

### 4.3. Multi-entity scope

Ví dụ cấu trúc:

```text
không [ENTITY_A], [ENTITY_B], [ENTITY_C]
```

Có thể phủ định cả danh sách nếu không có cue đảo chiều. Nhưng:

```text
không [ENTITY_A], còn [ENTITY_B]
```

Chỉ `ENTITY_A` bị phủ định.

## 5. Rule-based assertion algorithm

Pseudo-code:

```python
def detect_assertions_rule(entity, sentence, cues):
    assertions = []
    for cue in find_cues(sentence):
        scope = compute_scope(cue, sentence)
        if entity.overlaps(scope):
            if cue.category == "NEGATION":
                assertions.append("isNegated")
            elif cue.category == "FAMILY":
                assertions.append("isFamily")
            elif cue.category == "HISTORICAL":
                assertions.append("isHistorical")
    return unique_sorted(assertions)
```

## 6. Span-marker assertion classifier

### 6.1. Input

Đánh dấu entity trong câu:

```text
Bệnh nhân không [E]ENTITY[/E], còn ENTITY_KHÁC.
```

### 6.2. Output

Multi-label:

```python
{
    "isNegated": 0/1,
    "isFamily": 0/1,
    "isHistorical": 0/1
}
```

### 6.3. Training data

Nguồn:

- synthetic templates;
- rule-labeled weak data;
- manually reviewed hard cases.

Hard cases cần có:

- phủ định nhiều entity;
- cue đảo chiều;
- family cue không áp dụng;
- historical vs current medication;
- tiền sử gia đình;
- chẩn đoán nghi ngờ/theo dõi.

## 7. Assertion merger

Kết hợp rule và classifier:

| Rule | Classifier | Kết quả khuyến nghị |
|---|---|---|
| High-confidence rule positive | Any | Giữ positive trừ khi classifier rất chắc negative và có pattern ngoại lệ. |
| Rule negative | Classifier positive high | Gán positive nếu có cue gián tiếp. |
| Rule positive low | Classifier negative | Không gán hoặc đưa vào LLM verifier. |
| Conflict nghiêm trọng | LLM verifier hoặc review | Log low-confidence. |

## 8. Relation graph nội bộ

Dù output schema không yêu cầu relation field, nội bộ nên xây graph để debug và làm đầu vào cho `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`.

Output policy:

```text
relations: không ghi vào JSON nộp, trừ khi schema chính thức bổ sung field này.
```

Node:

```text
Entity node: triệu chứng/chẩn đoán/thuốc/xét nghiệm/kết quả
Context node: cue negation/family/historical
```

Edge:

```text
HAS_RESULT: TÊN_XÉT_NGHIỆM -> KẾT_QUẢ_XÉT_NGHIỆM
HAS_ASSERTION: ENTITY -> ASSERTION
MENTIONED_IN: ENTITY -> SENTENCE
MAPPED_TO: ENTITY -> CODE
SAME_CONCEPT_AS: CODE -> CODE
PARENT_OF: CODE -> CODE
HAS_INGREDIENT: RXNORM_CODE -> INGREDIENT
HAS_STRENGTH: RXNORM_CODE -> STRENGTH
HAS_DOSE_FORM: RXNORM_CODE -> DOSE_FORM
```

Các edge `SAME_CONCEPT_AS`, `PARENT_OF`, `HAS_INGREDIENT`, `HAS_STRENGTH`, `HAS_DOSE_FORM` đến từ KB/ontology metadata và chỉ dùng trong reasoning/reranking.

## 9. Lab-result relation

Parser nên liên kết:

```text
TÊN_XÉT_NGHIỆM: KẾT_QUẢ_XÉT_NGHIỆM
```

Internal relation:

```python
Relation(
    head=lab_entity_id,
    tail=result_entity_id,
    type="HAS_RESULT",
    confidence=0.95
)
```

Không output nếu schema không có field relation. Relation này chỉ ghi vào debug trace. Relation này vẫn bắt buộc lưu trong debug trace để kiểm tra parser xét nghiệm và tránh nhầm kết quả xét nghiệm thành entity khác.

## 10. LLM verifier cho assertion

Dùng khi:

- rule và classifier mâu thuẫn;
- scope phức tạp;
- nhiều chủ thể trong một câu;
- confidence thấp.

Prompt phải chỉ hỏi về entity đã xác định, không yêu cầu trích entity mới.

Output:

```json
{
  "isNegated": false,
  "isFamily": false,
  "isHistorical": true
}
```

Vẫn cần validator và threshold.

## 11. Unit tests cần có

- Negation không lan qua “còn”.
- Family cue không áp dụng khi gia đình chỉ đưa bệnh nhân đi viện.
- Historical cue áp dụng cho thuốc đã dùng.
- Current medication không bị historical.
- Tiền sử gia đình gán cả family và historical nếu policy cho phép.
- Lab-result relation đúng khi nhiều cặp trên một dòng.

## 12. Decisions and edge-case policies

- `isHistorical` và `isFamily` có thể cùng xuất hiện khi context thật sự là tiền sử gia đình, ví dụ cue tương đương `tiền sử gia đình`.
- Chẩn đoán “theo dõi” hoặc “nghi ngờ” không có assertion riêng trong đề, nên không output label mới. Ghi cue vào debug evidence nếu cần.
- Không gán assertion cho `TÊN_XÉT_NGHIỆM` và `KẾT_QUẢ_XÉT_NGHIỆM` theo policy mặc định. Kết quả định tính như “âm tính” là result span, không phải `isNegated` trừ khi schema thay đổi.
- Không output relation graph. Graph chỉ dùng nội bộ cho reasoning, pairing, conflict resolution và explainability.
