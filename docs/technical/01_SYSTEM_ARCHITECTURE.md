# System Architecture

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu kiến trúc](#1-mục-tiêu-kiến-trúc)
- [2. Kiến trúc tổng thể](#2-kiến-trúc-tổng-thể)
- [3. Module responsibilities](#3-module-responsibilities)
- [4. Data flow chi tiết](#4-data-flow-chi-tiết)
  - [4.1. Input loading](#41-input-loading)
  - [4.2. Preprocessing](#42-preprocessing)
  - [4.3. Candidate generation](#43-candidate-generation)
  - [4.4. Merge and type resolution](#44-merge-and-type-resolution)
  - [4.5. Assertion detection](#45-assertion-detection)
  - [4.6. Mapping](#46-mapping)
  - [4.7. Ontology-aware reasoning](#47-ontology-aware-reasoning)
- [5. Internal data models](#5-internal-data-models)
  - [5.1. Record](#51-record)
  - [5.2. EntityCandidate](#52-entitycandidate)
  - [5.3. Entity](#53-entity)
  - [5.4. CandidateCode](#54-candidatecode)
  - [5.5. InternalRelation](#55-internalrelation)
- [6. Configuration design](#6-configuration-design)
- [7. Deployment modes](#7-deployment-modes)
  - [7.1. Baseline mode](#71-baseline-mode)
  - [7.2. Full ML mode](#72-full-ml-mode)
  - [7.3. LLM-assisted mode](#73-llm-assisted-mode)
- [8. Failure handling](#8-failure-handling)
- [9. Quyết định output-critical](#9-quyết-định-output-critical)
- [10. Output boundary rules](#10-output-boundary-rules)
<!-- TOC:end -->

## 1. Mục tiêu kiến trúc

Kiến trúc được thiết kế để đạt bốn mục tiêu:

1. **Chính xác**: entity, offset, type, assertion, mapping.
2. **Ổn định**: output JSON hợp lệ, không hallucinate mã, chạy batch không crash.
3. **Minh bạch**: mỗi quyết định có trace/log để debug.
4. **Ontology-aware**: dùng quan hệ trong ICD/RxNorm và relation graph nội bộ để cải thiện mapping, conflict resolution và explainability.

## 2. Kiến trúc tổng thể

```mermaid
flowchart TD
    A[Input .txt] --> B[Raw Text Loader]
    B --> C[Preprocessor + Char Map]
    C --> D[Candidate Generators]
    D --> D1[Rule/Regex Parser]
    D --> D2[Dictionary Matcher]
    D --> D3[NER Model]
    D --> D4[LLM Fallback Optional]
    D1 --> E[Span Alignment]
    D2 --> E
    D3 --> E
    D4 --> E
    E --> F[Span Merge + Type Resolver]
    F --> G[Assertion Detector]
    F --> H[Lab-Result Pairer]
    G --> I[Internal Relation Graph]
    H --> I
    I --> J[Ontology-Aware Reasoner]
    J --> K[ICD/RxNorm Candidate Retrieval]
    K --> L[Ontology-Aware Reranker/Verifier]
    L --> M[Schema Builder]
    M --> N[Final Writer: end-inclusive position]
    N --> O[Validator]
    O --> P[Output .json]
    O --> Q[Debug Logs]
```

## 3. Module responsibilities

| Module | Input | Output | Trách nhiệm |
|---|---|---|---|
| Raw Text Loader | `.txt` file | `Record` | Đọc text gốc, giữ encoding, record id. |
| Preprocessor | raw text | normalized views, char map | Tạo bản normalized phục vụ matching nhưng bảo toàn offset. |
| Rule/Regex Parser | text | entity candidates | Bắt thuốc, xét nghiệm, kết quả, cue assertion. |
| Dictionary Matcher | normalized text + KB alias | entity candidates | Bắt ICD/RxNorm/lab/symptom alias. |
| NER Model | text | entity candidates | Tăng recall cho span tự nhiên. |
| LLM Fallback | selected segments | entity candidates/verdicts | Chỉ xử lý low-confidence hoặc case khó. |
| Span Alignment | candidates | aligned candidates | Đảm bảo span map về text gốc. |
| Span Merge | candidates | entities | Deduplicate, resolve overlap/type conflict. |
| Assertion Detector | entities + context | entities with assertions | Gán `isNegated`, `isFamily`, `isHistorical`. |
| Lab-Result Pairer | lab/result entities | internal relations | Tạo edge `HAS_RESULT`. |
| Internal Relation Graph | entities + KB candidates + context | graph | Liên kết mention, assertion, result, code, evidence. |
| Ontology-Aware Reasoner | graph + KB ontology | reasoning features/conflict decisions | Dùng parent/child/chapter/TTY/ingredient/strength để hỗ trợ quyết định. |
| Candidate Retrieval | diagnosis/drug entities | top raw candidates | Lấy ICD/RxNorm candidates từ KB. |
| Ontology-Aware Reranker | mention + candidates + graph features | ranked candidates | Xếp hạng/prune candidate cuối. |
| Schema Builder | internal entities | output dicts | Chuyển object nội bộ sang JSON schema. |
| Final Writer | output dicts internal span | JSON-ready dicts | Convert position từ internal end-exclusive sang final end-inclusive. |
| Validator | output dicts + text | validated output | Chặn lỗi schema/offset/code. |

## 4. Data flow chi tiết

### 4.1. Input loading

```python
Record(
    id="1",
    text="...",
    path="input/1.txt"
)
```

Không thay đổi `text` trước khi lưu vào `Record`.

### 4.2. Preprocessing

Sinh nhiều view:

```text
raw_text            -> dùng cho output/offset
normalized_text     -> lowercase, normalize Unicode, normalize punctuation
ascii_folded_text   -> bỏ dấu để fuzzy match
sentence_segments   -> segment phục vụ assertion scope
```

Mỗi view có thể làm thay đổi số ký tự phải có `char_map` để align ngược về raw text.

### 4.3. Candidate generation

Mỗi extractor trả về object cùng interface:

```python
EntityCandidate(
    text: str,
    start: int,
    end: int,          # end-exclusive internally
    type: str,
    confidence: float,
    source: str,
    evidence: dict
)
```

### 4.4. Merge and type resolution

Luồng xử lý:

1. Validate candidate span thô.
2. Normalize span boundary.
3. Deduplicate exact candidates.
4. Resolve overlap.
5. Resolve type conflict.
6. Tạo internal relation graph.
7. Sort entities.

### 4.5. Assertion detection

Kết hợp:

- Rule scope dựa trên cue.
- Classifier có marker entity.
- LLM verifier nếu confidence thấp.

Assertion chỉ ghi vào output cho:

```text
TRIỆU_CHỨNG
CHẨN_ĐOÁN
THUỐC
```

### 4.6. Mapping

Chỉ map:

```text
CHẨN_ĐOÁN -> ICD KB
THUỐC -> RxNorm KB
```

Không map:

```text
TRIỆU_CHỨNG
TÊN_XÉT_NGHIỆM
KẾT_QUẢ_XÉT_NGHIỆM
```

trừ khi đề chính thức thay đổi.

### 4.7. Ontology-aware reasoning

Ontology-aware reasoning nhận:

- entity đã merge;
- assertion đã gán;
- relation graph nội bộ;
- ICD KB với `parent_code`, `chapter`, alias;
- RxNorm KB với `tty`, `ingredient`, `strength`, `dose_form`, alias;
- raw candidates từ retriever.

Module này trả về:

- feature cho reranker;
- quyết định prune candidate bất hợp lý;
- conflict resolution giữa code cha/con hoặc ingredient/clinical drug;
- explanation trace cho mỗi mapping.

Chi tiết nằm trong `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`.

## 5. Internal data models

### 5.1. Record

```python
@dataclass
class Record:
    record_id: str
    text: str
    path: str
```

### 5.2. EntityCandidate

```python
@dataclass
class EntityCandidate:
    text: str
    start: int
    end: int  # end-exclusive internally
    type: str
    confidence: float
    source: str
    evidence: dict
```

### 5.3. Entity

```python
@dataclass
class Entity:
    text: str
    start: int
    end: int  # end-exclusive internally
    type: str
    assertions: list[str]
    candidates: list[str]
    confidence: float
    sources: list[str]
    evidence: dict
```

### 5.4. CandidateCode

```python
@dataclass
class CandidateCode:
    code: str
    name: str
    score: float
    source: str
    evidence: dict
```

### 5.5. InternalRelation

```python
@dataclass
class InternalRelation:
    head_id: str
    tail_id: str
    type: str  # HAS_RESULT, HAS_ASSERTION, MAPPED_TO, MENTIONED_IN, IS_A, etc.
    confidence: float
    evidence: dict
```

## 6. Configuration design

Nên dùng YAML:

```yaml
runtime:
  internal_position_mode: "end_exclusive"
  output_position_mode: "end_inclusive"
  enable_llm_fallback: false
  seed: 42

entity_extraction:
  ner_threshold: 0.55
  rule_threshold: 0.90
  merge_overlap_iou: 0.5

normalization:
  icd_top_k: 3
  icd_top_k_experimental: 5
  rxnorm_top_k: 3
  rxnorm_exact_match_top_k: 1
  bm25_weight: 0.25
  fuzzy_weight: 0.25
  dense_weight: 0.20
  reranker_weight: 0.20
  ontology_weight: 0.10

assertion:
  classifier_threshold: 0.60
  enable_llm_verifier: false

output:
  include_relations: false
  include_patient_info: false
  strict_schema: true
```

## 7. Deployment modes

### 7.1. Baseline mode

```text
Rules + dictionary + fuzzy/BM25 mapping + ontology-aware rules + validator
```

Dùng để có output sớm và ổn định.

### 7.2. Full ML mode

```text
Rules + dictionary + NER + retrieval/reranker + assertion classifier + ontology-aware reasoner + validator
```

Dùng cho bản nộp chính.

### 7.3. LLM-assisted mode

```text
Full ML mode + LLM verifier cho low-confidence
```

Chỉ dùng nếu runtime và quy định cho phép.

## 8. Failure handling

| Lỗi | Cách xử lý |
|---|---|
| File đọc lỗi | Log lỗi, fail-fast trong validation final. |
| Model load lỗi | Fail fast trước khi chạy batch. |
| KB index thiếu | Fail fast, không tự map bằng LLM. |
| Candidate span sai offset | Loại candidate hoặc realign nếu exact/fuzzy match rõ. |
| Output validation fail | Không ghi output final; ghi file debug và lỗi. |
| LLM timeout | Bỏ qua fallback, giữ kết quả deterministic. |
| Ontology feature thiếu | Fallback về lexical/reranker score nhưng log `ONTOLOGY_FEATURE_MISSING`. |

## 9. Quyết định output-critical

- Internal span dùng `end-exclusive`.
- Final JSON position dùng `end-inclusive`.
- Không output patient info nếu enum chính thức không có type riêng.
- Không output relation field nếu schema chính thức không yêu cầu.
- Candidate code chỉ được chọn từ KB.
- Candidate order deterministic.

## 10. Output boundary rules

- Writer xuất `position` theo `end-inclusive` mặc định.
- Không serialize relation graph vào JSON nộp nếu schema không có field `relations`.
- Không serialize thông tin bệnh nhân nếu enum chính thức không có patient-info type.
- Ontological reasoning chỉ tác động gián tiếp qua candidate score, assertion/conflict resolution và debug trace.
