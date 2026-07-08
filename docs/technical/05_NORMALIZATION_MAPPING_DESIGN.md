# Normalization & Candidate Mapping Design

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Nguyên tắc](#2-nguyên-tắc)
- [3. Pipeline mapping](#3-pipeline-mapping)
- [4. Mention context](#4-mention-context)
- [5. Ontology-aware reranking layer](#5-ontology-aware-reranking-layer)
  - [5.1. ICD ontology features](#51-icd-ontology-features)
  - [5.2. RxNorm ontology features](#52-rxnorm-ontology-features)
  - [5.3. Graph-derived features](#53-graph-derived-features)
  - [5.4. Scoring integration](#54-scoring-integration)
- [6. ICD mapping](#6-icd-mapping)
  - [6.1. Candidate retrieval sources](#61-candidate-retrieval-sources)
  - [6.2. ICD KB fields cần dùng](#62-icd-kb-fields-cần-dùng)
  - [6.3. ICD features](#63-icd-features)
  - [6.4. ICD scoring gợi ý](#64-icd-scoring-gợi-ý)
  - [6.5. ICD top-k policy](#65-icd-top-k-policy)
- [7. RxNorm mapping](#7-rxnorm-mapping)
  - [7.1. Candidate retrieval sources](#71-candidate-retrieval-sources)
  - [7.2. Structured parsing cho thuốc](#72-structured-parsing-cho-thuốc)
  - [7.3. RxNorm KB fields cần dùng](#73-rxnorm-kb-fields-cần-dùng)
  - [7.4. Unit normalization](#74-unit-normalization)
  - [7.5. RxNorm scoring gợi ý](#75-rxnorm-scoring-gợi-ý)
  - [7.6. RxNorm top-k policy](#76-rxnorm-top-k-policy)
- [8. Ontology-aware reranker design](#8-ontology-aware-reranker-design)
  - [8.1. Input format](#81-input-format)
  - [8.2. Feature vector](#82-feature-vector)
  - [8.3. Training data](#83-training-data)
  - [8.4. Output](#84-output)
- [9. LLM verifier cho mapping](#9-llm-verifier-cho-mapping)
- [10. Validation](#10-validation)
- [11. Error analysis cho mapping](#11-error-analysis-cho-mapping)
- [12. Quyết định đã khóa](#12-quyết-định-đã-khóa)
<!-- TOC:end -->

## 1. Mục tiêu

Chuẩn hóa entity `CHẨN_ĐOÁN` về ICD và entity `THUỐC` về RxNorm. Hệ thống phải chọn candidate từ KB, không tự sinh mã.

Tài liệu này mô tả retrieval/reranking ở mức mapping. Phần reasoning dựa trên ontology được mô tả sâu hơn trong `technical/13_ONTOLOGICAL_REASONING_DESIGN.md`.

## 2. Nguyên tắc

1. Mapping là retrieval/reranking, không phải generation.
2. Mọi candidate code phải tồn tại trong KB.
3. Dùng nhiều retriever để tăng recall.
4. Dùng ontology-aware features để tăng precision.
5. Dùng reranker để sắp xếp candidate cuối.
6. Có trace score/evidence cho debug.
7. Candidate list phải deterministic: cùng input/config/KB cho cùng output.

## 3. Pipeline mapping

```mermaid
flowchart TD
    A[Entity mention + local context] --> B[Normalize mention]
    B --> C1[Exact/Alias Match]
    B --> C2[Fuzzy Match]
    B --> C3[BM25 Retrieval]
    B --> C4[Dense Retrieval Optional]
    C1 --> D[Candidate Union]
    C2 --> D
    C3 --> D
    C4 --> D
    D --> E[KB Feature Extraction]
    E --> F[Ontology-Aware Scoring]
    F --> G[CrossEncoder/LLM Verifier Optional]
    G --> H[Top-k Candidate Codes]
    H --> I[Code Validator]
```

## 4. Mention context

Reranker nên nhận không chỉ mention mà cả context gần:

```python
context_window = text[max(0, start-80): min(len(text), end+80)]
```

Context giúp phân biệt:

- type cụ thể;
- tính cấp/mạn;
- vị trí;
- biến chứng;
- mức đặc hiệu của chẩn đoán;
- strength/dose form thuốc;
- cue nghi ngờ/theo dõi;
- assertion như negation/family/historical.

Assertion không ngăn mapping. Ví dụ entity bị phủ định vẫn có thể được map code, nhưng assertion phải đi kèm để downstream hiểu đó không phải tình trạng hiện tại của bệnh nhân.

## 5. Ontology-aware reranking layer

Mapping không chỉ là so khớp chuỗi. Reranker phải nhận thêm feature từ ontology/KB để tránh chọn mã đúng tên nhưng sai cấp độ, sai dạng concept hoặc sai thuộc tính cấu trúc.

### 5.1. ICD ontology features

| Feature | Nguồn | Cách dùng |
|---|---|---|
| `parent_code` | ICD KB | Gom candidate cùng nhánh, boost candidate có parent phù hợp với mention/context. |
| `chapter` / `block` | ICD KB | Penalty candidate lệch chương bệnh so với keyword/context. |
| `specificity_level` | Từ độ dài/mức chi tiết mã | Penalize mã quá chung khi mention đủ đặc hiệu; cho phép mã `.9` khi thiếu thông tin. |
| `synonym_cluster_id` | Alias curation | Gộp biến thể đồng nghĩa để tránh candidate duplicate cùng concept. |
| `context_qualifier_match` | Context window | Boost khi có từ khóa cấp/mạn, biến chứng, vị trí, tác nhân. |

### 5.2. RxNorm ontology features

| Feature | Nguồn | Cách dùng |
|---|---|---|
| `tty` | RxNorm KB | Ưu tiên concept type phù hợp với mention: ingredient, clinical drug, branded drug. |
| `ingredient` | RxNorm KB | Bắt buộc/boost mạnh nếu mention chứa hoạt chất. |
| `strength` | RxNorm KB + parser | Boost exact strength; penalty mạnh nếu strength mâu thuẫn. |
| `dose_form` | RxNorm KB + parser | Boost khi dạng dùng khớp. |
| `brand_generic_edge` | RxNorm relation | Cho phép bridge brand -> generic nếu mention là brand/alias. |

### 5.3. Graph-derived features

| Feature | Edge nội bộ | Tác động |
|---|---|---|
| `HAS_ASSERTION` | ENTITY -> ASSERTION | Không đổi code trực tiếp, nhưng log context và tránh coi family/historical là bệnh hiện tại khi downstream cần. |
| `HAS_RESULT` | LAB_NAME -> LAB_RESULT | Giữ lab-result pairing để tránh result bị nhầm thành diagnosis/drug. |
| `MAPPED_TO` | ENTITY -> CODE | Cho phép giải thích candidate cuối và detect conflict code. |
| `MENTIONED_IN` | ENTITY -> SENTENCE | Cung cấp local context ổn định cho reranker. |

### 5.4. Scoring integration

`ontology_score` là feature riêng, không thay thế lexical/dense score:

```python
final_score = (
    0.25 * lexical_score +
    0.20 * fuzzy_score +
    0.20 * dense_score +
    0.20 * reranker_score +
    0.15 * ontology_score
)
```

Weights phải tune trên hard dev set. Nếu chưa có reranker ML, dùng ontology rules làm boost/penalty deterministic.

## 6. ICD mapping

### 6.1. Candidate retrieval sources

- Exact match với `icd_aliases.alias_norm`.
- Fuzzy match với alias.
- BM25 trên alias/canonical name/description.
- Dense retrieval trên embedding của alias + canonical name nếu có runtime.
- Manual rules cho các nhóm chẩn đoán hay gặp trong dev/test review.
- Ontology expansion từ mã cha/con/sibling sau khi có raw candidate.

### 6.2. ICD KB fields cần dùng

| Field | Vai trò trong mapping |
|---|---|
| `code` | Candidate output. |
| `canonical_name` | So khớp lexical/semantic. |
| `aliases` | Tăng recall. |
| `parent_code` | Reasoning mức cha/con. |
| `chapter` | Kiểm tra consistency cấp nhóm. |
| `description` | Bổ sung ngữ nghĩa cho reranker. |
| `active` | Loại code không dùng. |

### 6.3. ICD features

| Feature | Ý nghĩa |
|---|---|
| `exact_alias` | Mention normalize trùng alias. |
| `fuzzy_ratio` | Độ giống chuỗi. |
| `bm25_score` | Điểm lexical retrieval. |
| `dense_score` | Điểm semantic retrieval. |
| `context_match` | Context có từ khóa đặc hiệu của candidate. |
| `chapter_consistency` | Candidate thuộc chapter/nhóm hợp lý với mention/context. |
| `parent_child_consistency` | Candidate là cha/con hợp lý với candidate khác. |
| `specificity_bonus` | Candidate đặc hiệu khớp thông tin mention. |
| `generic_penalty` | Candidate quá chung khi mention đủ cụ thể. |
| `sibling_penalty` | Candidate cùng cha nhưng lệch thuộc tính đặc hiệu. |
| `assertion_neutrality` | Assertion không làm loại code, chỉ ảnh hưởng trace/downstream. |

### 6.4. ICD scoring gợi ý

```python
score = (
    0.25 * lexical_score +
    0.20 * fuzzy_score +
    0.15 * bm25_or_dense_score +
    0.20 * reranker_score +
    0.20 * ontology_score
)
```

Trong baseline không có CrossEncoder/dense, có thể phân bổ lại:

```python
score = (
    0.35 * lexical_score +
    0.30 * fuzzy_score +
    0.20 * bm25_score +
    0.15 * ontology_score
)
```

Weights phải tune trên hard dev set.

### 6.5. ICD top-k policy

Quyết định baseline:

```text
icd_top_k_default = 3
icd_top_k_experimental = 5
```

Policy:

- Trả top-3 theo score giảm dần trong bản baseline.
- Chỉ dùng top-5 nếu hard dev set cho thấy recall tăng đáng kể và precision không giảm nhiều.
- Nếu mention có thông tin rất đặc hiệu và top-1 score vượt threshold cao, vẫn có thể trả 1-2 mã để giảm nhiễu.
- Nếu không có candidate đủ tin cậy, trả `[]` và log `NO_CANDIDATE`.

## 7. RxNorm mapping

### 7.1. Candidate retrieval sources

- Exact alias drug name.
- Ingredient exact/fuzzy.
- Brand exact/fuzzy.
- Ingredient + strength match.
- Ingredient + strength + dose form match.
- BM25/dense search trên RxNorm name.
- Ontology/attribute expansion theo ingredient, strength, dose form, TTY.

### 7.2. Structured parsing cho thuốc

Trước khi retrieve, parse mention thành:

```python
DrugMention(
    name="...",
    ingredient=None,
    brand=None,
    strength="...",
    dose_form=None,
    route=None
)
```

### 7.3. RxNorm KB fields cần dùng

| Field | Vai trò trong mapping |
|---|---|
| `rxcui` | Candidate output. |
| `name` | So khớp tên concept. |
| `tty` | Chọn granularity phù hợp. |
| `ingredient` | Match hoạt chất. |
| `brand` | Match tên thương mại nếu mention có. |
| `strength` | Match hàm lượng/nồng độ. |
| `dose_form` | Match dạng dùng. |
| `route` | Match đường dùng nếu có. |
| `aliases` | Tăng recall. |

### 7.4. Unit normalization

Chuẩn hóa:

```text
MG, mg -> mg
MG/ML, mg/ml, mg per ml -> mg/ml
MCG, microgram -> mcg
G, gram -> g
% -> percent
```

Cần xử lý:

- dấu phẩy thập phân;
- dấu chấm thập phân;
- khoảng trắng quanh dấu `/`;
- viết hoa/thường;
- dấu nhân hoặc ký hiệu nồng độ nếu xuất hiện.

### 7.5. RxNorm scoring gợi ý

```python
score = (
    0.35 * ingredient_or_name_match +
    0.25 * strength_match +
    0.15 * dose_form_match +
    0.10 * brand_match +
    0.10 * fuzzy_name_match +
    0.05 * tty_preference_score
)
```

Nếu mention có strength mà candidate không khớp strength, penalty mạnh hoặc loại khỏi top-k trừ khi không còn candidate nào khác.

### 7.6. RxNorm top-k policy

Quyết định baseline:

```text
rxnorm_exact_match_top_k = 1
rxnorm_ambiguous_top_k = 3
```

Policy:

- Nếu mention match chính xác name/ingredient + strength + dose form, trả top-1.
- Nếu chỉ match ingredient hoặc thiếu strength, trả tối đa top-3.
- Nếu mention chứa brand và generic cùng tồn tại, ưu tiên candidate khớp brand nhưng vẫn có thể giữ generic nếu score gần.
- Nếu không có candidate đủ tin cậy, trả `[]` và log `NO_CANDIDATE`.

## 8. Ontology-aware reranker design

### 8.1. Input format

```text
Query:
Mention: <mention>
Context: <local context>
Type: <entity type>
Assertions: <assertions>

Candidate:
Code: <code>
Name: <canonical name>
Aliases: <top aliases>
Description: <description>
Ontology fields: <parent/chapter/tty/ingredient/strength/dose_form>
```

### 8.2. Feature vector

```python
MappingFeatures(
    lexical_score: float,
    fuzzy_score: float,
    bm25_score: float,
    dense_score: float | None,
    cross_encoder_score: float | None,
    ontology_score: float,
    specificity_score: float,
    conflict_penalty: float,
    candidate_source: list[str]
)
```

### 8.3. Training data

Positive pairs:

```text
mention -> correct code
```

Hard negatives:

```text
mention -> similar but wrong code
mention -> sibling code wrong specificity
mention -> same ingredient wrong strength
mention -> same chapter wrong disease group
```

Có thể tạo hard negatives từ top retrieval results không đúng.

### 8.4. Output

Reranker trả score cho từng pair. Sau đó:

1. Loại candidate inactive hoặc ngoài KB.
2. Loại duplicate code.
3. Apply ontology conflict policy.
4. Sort score giảm dần.
5. Tie-break deterministic.
6. Lấy top-k theo policy.

## 9. LLM verifier cho mapping

Chỉ dùng nếu cần và được phép.

Ràng buộc bắt buộc:

- Chỉ chọn mã trong candidate list.
- Không tạo mã mới.
- Không sửa offset.
- Nếu không chắc, chọn candidate gần nhất hoặc trả list rỗng theo policy.
- Output JSON schema cố định.

Prompt dạng:

```text
Bạn là bộ kiểm tra mapping. Chỉ được chọn mã trong danh sách candidates.
Entity mention: <mention>
Context: <context>
Candidates:
1. <code> - <name>
2. <code> - <name>
...
Trả về JSON: {"codes": ["..."]}
```

## 10. Validation

Sau mapping:

- ICD candidate chỉ đi với `CHẨN_ĐOÁN`.
- RxNorm candidate chỉ đi với `THUỐC`.
- Code tồn tại trong KB.
- Không duplicate.
- Candidate list length <= config top-k.
- Candidate order deterministic.
- Không có mã do LLM/model tự sinh.

## 11. Error analysis cho mapping

| Lỗi | Nguyên nhân thường gặp | Cách sửa |
|---|---|---|
| Không có candidate đúng trong top retrieval | Alias thiếu, dense model kém, normalize sai | Bổ sung alias, tune retriever. |
| Candidate đúng có nhưng rerank thấp | Reranker thiếu hard negatives | Train/rule boost. |
| Thuốc sai strength | Unit parser lỗi | Sửa unit normalization. |
| ICD quá chung/quá đặc hiệu | Specificity policy chưa tốt | Bổ sung ontology-aware rules. |
| Mã cùng cha nhưng sai nhánh | Sibling penalty yếu | Tăng feature parent/child/context. |
| Mã không tồn tại | KB version mismatch | Code validator + KB sync. |

## 12. Quyết định đã khóa

- ICD default top-k: `3`.
- ICD experimental top-k: `5` trên hard dev set.
- RxNorm exact structured match: `top-1`.
- RxNorm ambiguous match: tối đa `top-3`.
- Candidate sort: score giảm dần; tie-break deterministic.
- Candidate code chỉ lấy từ KB.
- Ontology-aware score là một thành phần của final score trong full baseline.
