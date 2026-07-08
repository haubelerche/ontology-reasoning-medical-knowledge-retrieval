# Ontological Reasoning Design

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Phạm vi](#2-phạm-vi)
  - [2.1. Trong phạm vi](#21-trong-phạm-vi)
  - [2.2. Ngoài phạm vi baseline](#22-ngoài-phạm-vi-baseline)
- [3. Khác biệt giữa ontology reasoning và assertion detection](#3-khác-biệt-giữa-ontology-reasoning-và-assertion-detection)
- [4. Internal ontology graph](#4-internal-ontology-graph)
  - [4.1. Node types](#41-node-types)
  - [4.2. Edge types](#42-edge-types)
  - [4.3. Graph object gợi ý](#43-graph-object-gợi-ý)
- [5. Inputs và outputs của module](#5-inputs-và-outputs-của-module)
  - [5.1. Input](#51-input)
  - [5.2. Output](#52-output)
- [6. ICD ontology-aware reasoning](#6-icd-ontology-aware-reasoning)
  - [6.1. ICD graph fields](#61-icd-graph-fields)
  - [6.2. Reasoning tasks cho ICD](#62-reasoning-tasks-cho-icd)
  - [6.3. Specificity policy](#63-specificity-policy)
  - [6.4. ICD ontology score gợi ý](#64-icd-ontology-score-gợi-ý)
- [7. RxNorm ontology-aware reasoning](#7-rxnorm-ontology-aware-reasoning)
  - [7.1. RxNorm graph fields](#71-rxnorm-graph-fields)
  - [7.2. Reasoning tasks cho RxNorm](#72-reasoning-tasks-cho-rxnorm)
  - [7.3. TTY preference policy](#73-tty-preference-policy)
  - [7.4. RxNorm ontology score gợi ý](#74-rxnorm-ontology-score-gợi-ý)
- [8. Assertion-aware reasoning](#8-assertion-aware-reasoning)
  - [8.1. Principle](#81-principle)
  - [8.2. Context gating](#82-context-gating)
- [9. Lab-result reasoning](#9-lab-result-reasoning)
  - [9.1. Relation policy](#91-relation-policy)
  - [9.2. Pairing rules](#92-pairing-rules)
  - [9.3. Conflict examples cần test](#93-conflict-examples-cần-test)
- [10. Conflict resolution bằng ontology](#10-conflict-resolution-bằng-ontology)
  - [10.1. Entity type conflict](#101-entity-type-conflict)
  - [10.2. Candidate conflict](#102-candidate-conflict)
- [11. Trace và explainability](#11-trace-và-explainability)
- [12. Unit tests bắt buộc](#12-unit-tests-bắt-buộc)
  - [12.1. ICD reasoning tests](#121-icd-reasoning-tests)
  - [12.2. RxNorm reasoning tests](#122-rxnorm-reasoning-tests)
  - [12.3. Relation graph tests](#123-relation-graph-tests)
- [13. Integration với mapping pipeline](#13-integration-với-mapping-pipeline)
- [14. Fallback policy](#14-fallback-policy)
- [15. Acceptance criteria](#15-acceptance-criteria)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này thiết kế module **Ontology-Aware Reasoning** cho bài toán xử lý văn bản y khoa. Module này không phải là LLM reasoning tự do. Đây là lớp suy luận có kiểm soát dựa trên:

- entity đã trích xuất;
- assertion/ngữ cảnh;
- relation graph nội bộ;
- ICD KB;
- RxNorm KB;
- candidate mapping scores.

Mục tiêu chính:

1. Cải thiện độ chính xác mapping ICD/RxNorm.
2. Giải quyết conflict giữa các entity/candidate.
3. Hỗ trợ pair xét nghiệm-kết quả.
4. Tạo trace minh bạch để team debug.
5. Thể hiện đúng bản chất “Ontological Reasoning in Medical Knowledge Retrieval” mà không phá output schema.

## 2. Phạm vi

### 2.1. Trong phạm vi

- Xây graph nội bộ giữa mention, entity, assertion, lab result và candidate code.
- Dùng quan hệ ICD `parent_code`, `chapter`, alias để rerank/prune candidate.
- Dùng thuộc tính RxNorm `tty`, `ingredient`, `strength`, `dose_form`, `brand`, `route` để rerank/prune candidate.
- Dùng assertion để phân biệt tình trạng hiện tại, phủ định, người nhà, tiền sử.
- Dùng relation graph để liên kết `TÊN_XÉT_NGHIỆM -> KẾT_QUẢ_XÉT_NGHIỆM`.
- Sinh explanation trace nội bộ.

### 2.2. Ngoài phạm vi baseline

- Không output field `relations` nếu schema chính thức không có field này.
- Không xây ontology y khoa đầy đủ như SNOMED CT.
- Không suy luận chẩn đoán mới từ triệu chứng.
- Không thay thế bác sĩ hoặc đưa khuyến nghị điều trị.
- Không tạo mã ICD/RxNorm ngoài KB.

## 3. Khác biệt giữa ontology reasoning và assertion detection

| Thành phần | Nhiệm vụ | Output trực tiếp |
|---|---|---|
| Assertion detection | Gán `isNegated`, `isFamily`, `isHistorical` cho entity. | Có, trong field `assertions`. |
| Relation extraction nội bộ | Liên kết entity với result/assertion/code/sentence. | Không output nếu schema không yêu cầu. |
| Ontology-aware reasoning | Dùng KB relation và graph để rerank, prune, resolve conflict, explain. | Tác động gián tiếp lên `candidates`, type/span resolution và debug trace. |

## 4. Internal ontology graph

### 4.1. Node types

```text
DOCUMENT
SENTENCE
MENTION
ENTITY
ASSERTION
LAB_RESULT
ICD_CODE
RXNORM_CODE
KB_CONCEPT
```

### 4.2. Edge types

```text
CONTAINS: DOCUMENT -> SENTENCE
MENTIONED_IN: ENTITY -> SENTENCE
REALIZED_AS: ENTITY -> MENTION
HAS_ASSERTION: ENTITY -> ASSERTION
HAS_RESULT: TÊN_XÉT_NGHIỆM -> KẾT_QUẢ_XÉT_NGHIỆM
MAPPED_TO: ENTITY -> ICD_CODE/RXNORM_CODE
HAS_PARENT_CODE: ICD_CODE -> ICD_CODE
IN_CHAPTER: ICD_CODE -> ICD_CHAPTER
HAS_INGREDIENT: RXNORM_CODE -> INGREDIENT
HAS_STRENGTH: RXNORM_CODE -> STRENGTH
HAS_DOSE_FORM: RXNORM_CODE -> DOSE_FORM
ALIAS_OF: ALIAS -> ICD_CODE/RXNORM_CODE
CONFLICTS_WITH: CANDIDATE -> CANDIDATE
SUPPORTS: EVIDENCE -> CANDIDATE
```

### 4.3. Graph object gợi ý

```python
@dataclass
class GraphNode:
    node_id: str
    node_type: str
    payload: dict

@dataclass
class GraphEdge:
    source_id: str
    target_id: str
    edge_type: str
    confidence: float
    evidence: dict

@dataclass
class ReasoningGraph:
    nodes: dict[str, GraphNode]
    edges: list[GraphEdge]
```

## 5. Inputs và outputs của module

### 5.1. Input

```python
ReasonerInput(
    raw_text: str,
    entities: list[Entity],
    assertions: dict[entity_id, list[str]],
    lab_pairs: list[Relation],
    raw_icd_candidates: dict[entity_id, list[CandidateCode]],
    raw_rxnorm_candidates: dict[entity_id, list[CandidateCode]],
    icd_kb: ICDKnowledgeBase,
    rxnorm_kb: RxNormKnowledgeBase,
)
```

### 5.2. Output

```python
ReasonerOutput(
    graph: ReasoningGraph,
    mapping_features: dict[entity_id, list[CandidateFeature]],
    conflict_decisions: list[ConflictDecision],
    ranked_candidates: dict[entity_id, list[CandidateCode]],
    trace: dict
)
```

Final JSON chỉ dùng:

```text
ranked_candidates[entity_id].code
```

và không ghi graph nếu schema không yêu cầu.

## 6. ICD ontology-aware reasoning

### 6.1. ICD graph fields

ICD KB cần expose tối thiểu:

```python
ICDConcept(
    code: str,
    canonical_name: str,
    aliases: list[str],
    parent_code: str | None,
    chapter: str | None,
    description: str | None,
    active: bool,
)
```

### 6.2. Reasoning tasks cho ICD

| Task | Mô tả | Tác động |
|---|---|---|
| Parent expansion | Nếu candidate con/cha gần nhau, thêm hoặc xét cả hai. | Tăng recall. |
| Specificity selection | Chọn mã đặc hiệu khi mention/context có chi tiết. | Tăng precision. |
| Generic fallback | Chọn mã không đặc hiệu khi mention thiếu chi tiết. | Giảm sai specificity. |
| Sibling penalty | Phạt candidate cùng cha nhưng lệch thuộc tính. | Giảm nhầm mã gần. |
| Chapter consistency | Ưu tiên candidate thuộc nhóm phù hợp với mention. | Giảm nhầm concept. |
| Assertion preservation | Không loại code chỉ vì entity bị phủ định/family/historical. | Giữ entity + code nhưng đúng context. |

### 6.3. Specificity policy

```text
Nếu mention/context có modifier đặc hiệu:
    ưu tiên candidate đặc hiệu khớp modifier.
Nếu mention/context thiếu modifier:
    ưu tiên candidate không đặc hiệu hoặc candidate cha/con phổ biến theo policy top-k.
Nếu candidate đặc hiệu và không đặc hiệu đều hợp lý:
    trả cả hai nếu nằm trong top-k và score gần nhau.
```

### 6.4. ICD ontology score gợi ý

```python
def icd_ontology_score(mention, context, candidate, kb):
    score = 0.0

    if candidate.active:
        score += 0.10
    if alias_exact_or_high_confidence(mention, candidate):
        score += 0.25
    if chapter_matches_context(context, candidate.chapter):
        score += 0.10
    if specificity_matches_context(context, candidate):
        score += 0.25
    if candidate_is_parent_or_child_of_top_candidate(candidate):
        score += 0.10
    if sibling_conflict(candidate):
        score -= 0.20
    if generic_but_context_specific(candidate, context):
        score -= 0.15

    return clamp(score, 0.0, 1.0)
```

## 7. RxNorm ontology-aware reasoning

### 7.1. RxNorm graph fields

RxNorm KB cần expose tối thiểu:

```python
RxNormConcept(
    rxcui: str,
    name: str,
    tty: str | None,
    aliases: list[str],
    ingredient: str | None,
    brand: str | None,
    strength: str | None,
    dose_form: str | None,
    route: str | None,
    active: bool,
)
```

### 7.2. Reasoning tasks cho RxNorm

| Task | Mô tả | Tác động |
|---|---|---|
| Ingredient consistency | Candidate phải khớp hoạt chất/tên chính. | Giảm sai thuốc. |
| Strength consistency | Candidate khớp hàm lượng/nồng độ nếu mention có. | Giảm sai RxCUI. |
| Dose form consistency | Candidate khớp dạng dùng nếu mention có. | Tăng precision. |
| Brand/generic handling | Ưu tiên brand nếu mention là brand, nhưng giữ generic nếu score gần. | Giảm mất recall. |
| TTY preference | Chọn granularity concept phù hợp với thông tin mention. | Giảm trả mã quá chung/quá cụ thể. |
| Current vs historical medication | Assertion chỉ gắn context, không đổi RxCUI. | Đúng clinical context. |

### 7.3. TTY preference policy

Vì đề có thể chấp nhận RxCUI ở nhiều mức concept khác nhau, baseline dùng policy thực dụng:

```text
Nếu mention có name + strength + dose form:
    ưu tiên concept clinical/branded drug tương ứng nếu có trong KB.
Nếu mention chỉ có ingredient:
    ưu tiên ingredient-level hoặc concept gần nhất được KB/evaluator dùng.
Nếu mention có brand:
    ưu tiên brand-level trước, generic-level sau nếu score gần.
```

Policy này phải tune theo ví dụ chính thức và hard dev set.

### 7.4. RxNorm ontology score gợi ý

```python
def rxnorm_ontology_score(drug_mention, candidate):
    score = 0.0

    if candidate.active:
        score += 0.05
    if ingredient_matches(drug_mention, candidate):
        score += 0.30
    if strength_matches(drug_mention, candidate):
        score += 0.30
    elif drug_mention.strength is not None:
        score -= 0.30
    if dose_form_matches(drug_mention, candidate):
        score += 0.10
    if brand_matches(drug_mention, candidate):
        score += 0.10
    if tty_preferred(drug_mention, candidate):
        score += 0.15

    return clamp(score, 0.0, 1.0)
```

## 8. Assertion-aware reasoning

### 8.1. Principle

Assertion không xóa entity và không xóa mapping. Assertion mô tả ngữ cảnh.

Ví dụ policy:

| Entity context | Có output entity? | Có mapping? | Assertion |
|---|---:|---:|---|
| Hiện tại của bệnh nhân | Có | Có nếu type cho phép | `[]` |
| Bị phủ định | Có | Có nếu type cho phép | `isNegated` |
| Người nhà | Có | Có nếu type cho phép | `isFamily` |
| Tiền sử bệnh nhân | Có | Có nếu type cho phép | `isHistorical` |
| Tiền sử gia đình | Có | Có nếu type cho phép | `isFamily`, `isHistorical` |

### 8.2. Context gating

Reasoner dùng assertion để:

- không suy luận entity bị phủ định thành tình trạng hiện tại;
- không dùng entity người nhà để resolve chẩn đoán của bệnh nhân;
- không nhầm thuốc tiền sử với thuốc đang dùng;
- ghi trace rõ cho downstream.

Nhưng final JSON vẫn giữ entity nếu đề yêu cầu phát hiện khái niệm xuất hiện trong văn bản.

## 9. Lab-result reasoning

### 9.1. Relation policy

Lab-result relation chỉ dùng nội bộ:

```text
TÊN_XÉT_NGHIỆM --HAS_RESULT--> KẾT_QUẢ_XÉT_NGHIỆM
```

Không output field relation nếu schema không có.

### 9.2. Pairing rules

Ưu tiên pair khi:

- cùng câu/dòng;
- có dấu `:` giữa lab name và result;
- result nằm ngay sau lab name;
- result có dạng số, đơn vị hoặc định tính;
- nhiều cặp trên một dòng được tách bằng `;`, `,`, xuống dòng.

### 9.3. Conflict examples cần test

```text
<LAB_A>: <RES_A>; <LAB_B>: <RES_B>
<LAB_A> (<mô tả>): <RES_A>
Kết quả <LAB_A> là <RES_A>
```

## 10. Conflict resolution bằng ontology

### 10.1. Entity type conflict

| Conflict | Reasoning signal | Policy |
|---|---|---|
| Triệu chứng vs chẩn đoán | Cue `chẩn đoán`, ICD alias, symptom dictionary | Ưu tiên chẩn đoán nếu có cue chẩn đoán và ICD match mạnh. |
| Tên xét nghiệm vs kết quả | Dấu `:`, unit/value pattern | Tách thành lab name và result. |
| Thuốc vs text không phải thuốc | RxNorm ingredient/strength/alias | Chỉ giữ thuốc nếu match KB/rule đủ mạnh. |

### 10.2. Candidate conflict

| Conflict | Policy |
|---|---|
| ICD cha và con cùng score cao | Trả con trước nếu context đặc hiệu; trả cha/không đặc hiệu trước nếu context thiếu chi tiết. |
| ICD sibling cùng cha | Phạt sibling lệch modifier/context. |
| RxNorm same ingredient wrong strength | Loại hoặc phạt mạnh. |
| RxNorm brand vs generic | Ưu tiên theo mention; giữ cả hai nếu evaluator/dev set cho thấy cần. |

## 11. Trace và explainability

Mỗi entity nên có trace nội bộ dạng JSONL:

```json
{
  "record_id": "1",
  "entity_id": "e_001",
  "text": "[BỆNH_A]",
  "type": "CHẨN_ĐOÁN",
  "span_internal": [10, 18],
  "assertions": [],
  "candidate_trace": [
    {
      "code": "[MÃ_ICD]",
      "final_score": 0.91,
      "lexical_score": 0.88,
      "reranker_score": 0.90,
      "ontology_score": 0.95,
      "evidence": ["exact_alias", "chapter_consistency", "specificity_match"]
    }
  ],
  "relations": [
    {"type": "MAPPED_TO", "target": "[MÃ_ICD]"}
  ]
}
```

Trace không ghi vào JSON nộp.

## 12. Unit tests bắt buộc

### 12.1. ICD reasoning tests

- Candidate cha/con: chọn đúng mức đặc hiệu theo context.
- Candidate sibling: phạt candidate lệch modifier.
- Candidate quá chung: bị phạt khi mention có modifier rõ.
- Candidate không đặc hiệu: được ưu tiên khi mention thiếu thông tin.
- Entity bị phủ định vẫn giữ mapping nhưng có assertion.

### 12.2. RxNorm reasoning tests

- Ingredient đúng, strength đúng: top-1.
- Ingredient đúng, strength sai: bị loại/phạt mạnh.
- Mention chỉ có ingredient: không ép clinical drug quá cụ thể.
- Brand mention: ưu tiên brand-level nếu KB có.
- Thuốc trong tiền sử: giữ RxCUI và gán `isHistorical`.

### 12.3. Relation graph tests

- `HAS_RESULT` đúng với nhiều cặp lab/result trên cùng dòng.
- `HAS_ASSERTION` đúng với negation/family/historical.
- Không output relation field trong JSON final.

## 13. Integration với mapping pipeline

```python
def normalize_entity(entity, context, kb, graph):
    raw_candidates = retrieve_candidates(entity, kb)
    candidates = expand_with_ontology(raw_candidates, kb)
    features = build_mapping_features(entity, context, candidates, graph, kb)
    scored = score_candidates(features)
    resolved = resolve_conflicts(scored, kb)
    ranked = sort_and_prune(resolved, entity.type)
    return ranked
```

## 14. Fallback policy

Nếu ontology fields thiếu:

- Không crash.
- Dùng lexical/fuzzy/BM25/reranker score.
- Log `ONTOLOGY_FEATURE_MISSING`.
- Không hallucinate quan hệ hoặc code.

## 15. Acceptance criteria

Module đạt yêu cầu khi:

- Có graph nội bộ cho mỗi record.
- Có edge `MAPPED_TO` cho candidate đã chọn.
- Có edge `HAS_RESULT` cho lab/result pair parser phát hiện.
- Có edge `HAS_ASSERTION` cho entity có assertion.
- Candidate code sau reasoning vẫn tồn tại trong KB.
- Candidate order deterministic.
- Không có relation/patient field rò rỉ vào final JSON.
- Hard dev set cho thấy mapping specificity tốt hơn hoặc không kém baseline lexical-only.
