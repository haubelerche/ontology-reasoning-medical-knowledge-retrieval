# Transparency & Explainability

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Nguyên tắc](#2-nguyên-tắc)
- [3. Explainability theo module](#3-explainability-theo-module)
  - [3.1. Entity extraction trace](#31-entity-extraction-trace)
  - [3.2. Assertion trace](#32-assertion-trace)
  - [3.3. Mapping trace](#33-mapping-trace)
- [4. Debug views](#4-debug-views)
  - [4.1. Human-readable markdown per run](#41-human-readable-markdown-per-run)
  - [4.2. Low-confidence cases](#42-low-confidence-cases)
  - [4.3. Overlap warnings](#43-overlap-warnings)
- [5. Decision trace schema](#5-decision-trace-schema)
- [6. Transparency for LLM usage](#6-transparency-for-llm-usage)
- [7. Reporting to team](#7-reporting-to-team)
- [8. Explainability limitations](#8-explainability-limitations)
- [9. Notes còn phụ thuộc runtime/evaluator](#9-notes-còn-phụ-thuộc-runtimeevaluator)
- [10. Ontological reasoning trace](#10-ontological-reasoning-trace)
<!-- TOC:end -->

## 1. Mục tiêu

Hệ thống cần minh bạch để team hiểu, debug và tin tưởng kết quả. Explainability ở đây không nhằm giải thích y khoa cho bệnh nhân, mà nhằm giải thích kỹ thuật: vì sao pipeline trích entity, gán assertion, chọn candidate code và áp dụng ontology-aware reasoning.

## 2. Nguyên tắc

1. Output nộp phải sạch và đúng schema.
2. Trace/debug log có thể giàu thông tin hơn nhưng chỉ dùng nội bộ.
3. Mọi quyết định quan trọng nên có evidence.
4. LLM nếu dùng phải có prompt, input, output và guardrail log.
5. Không log dữ liệu nhạy cảm ra nơi không kiểm soát.

## 3. Explainability theo module

### 3.1. Entity extraction trace

Nên lưu:

```json
{
  "record_id": "1",
  "start": 10,
  "end": 20,
  "text": "...",
  "type": "TRIỆU_CHỨNG",
  "sources": ["dictionary", "ner"],
  "source_scores": {
    "dictionary": 0.95,
    "ner": 0.82
  },
  "merge_decision": "kept_longest_overlap"
}
```

### 3.2. Assertion trace

Nên lưu:

```json
{
  "entity_text": "...",
  "assertions": ["isNegated"],
  "cue": "không",
  "scope_start": 5,
  "scope_end": 30,
  "classifier_score": {
    "isNegated": 0.91,
    "isFamily": 0.02,
    "isHistorical": 0.01
  }
}
```

### 3.3. Mapping trace

Nên lưu:

```json
{
  "entity_text": "...",
  "type": "CHẨN_ĐOÁN",
  "ontology_trace": {"features": ["parent_child_consistency", "specificity_match"]},
  "candidates": [
    {
      "code": "[MÃ_ICD]",
      "score": 0.88,
      "sources": ["bm25", "dense", "reranker"],
      "matched_alias": "..."
    }
  ]
}
```

## 4. Debug views

Tạo các file tiện review:

### 4.1. Human-readable markdown per run

```markdown
# Record 1

## Text
...

## Entities
| span | type | assertions | candidates | source | confidence |
|---|---|---|---|---|---|
```

### 4.2. Low-confidence cases

Chỉ gồm entity hoặc mapping có confidence thấp:

```jsonl
{"record_id":"1","issue":"low_mapping_score","entity":"...","top_candidates":[...]}
```

### 4.3. Overlap warnings

```jsonl
{"record_id":"1","issue":"overlap","entity_a":...,"entity_b":...}
```

## 5. Decision trace schema

```python
@dataclass
class DecisionTrace:
    record_id: str
    decision_type: str  # entity/assertion/mapping/merge
    target: dict
    evidence: dict
    confidence: float
    selected: bool
    notes: str
```

## 6. Transparency for LLM usage

Nếu dùng LLM, log nội bộ:

- model name/version;
- prompt template id;
- input segment id;
- candidate list nếu là rerank;
- raw output;
- parsed output;
- validation result;
- fallback decision.

Không để LLM:

- tự tạo candidate code ngoài KB;
- tự quyết offset cuối;
- ghi field ngoài schema;
- thay thế validator.

## 7. Reporting to team

Sau mỗi run, gửi summary:

```markdown
## Run summary
- Config: full_v003
- Files processed: 100/100
- Validator pass: 100/100
- Entities by type:
  - TRIỆU_CHỨNG: ...
  - CHẨN_ĐOÁN: ...
  - THUỐC: ...
  - TÊN_XÉT_NGHIỆM: ...
  - KẾT_QUẢ_XÉT_NGHIỆM: ...
- Low-confidence mappings: ...
- Main risks: ...
- Changes since previous run: ...
```

## 8. Explainability limitations

- Rule evidence dễ hiểu nhưng có thể thiếu recall.
- Model confidence không phải xác suất đúng tuyệt đối.
- Reranker score chỉ so sánh trong candidate set, không chứng minh candidate đúng nếu retrieval đã bỏ sót mã đúng.
- LLM explanation có thể nghe hợp lý nhưng sai; chỉ dùng như signal phụ.

## 9. Notes còn phụ thuộc runtime/evaluator

- Team có cần dashboard review hay chỉ file markdown/JSONL?
- Có cần lưu raw LLM prompts trong artifact không?
- Có giới hạn lưu log chứa text input không?

## 10. Ontological reasoning trace

Mỗi entity `CHẨN_ĐOÁN` hoặc `THUỐC` nên có debug trace riêng cho mapping:

```json
{
  "entity_id": "...",
  "mention": "...",
  "type": "CHẨN_ĐOÁN",
  "retrieved_candidates": ["..."],
  "selected_candidates": ["..."],
  "scores": {
    "lexical": 0.0,
    "fuzzy": 0.0,
    "dense": 0.0,
    "reranker": 0.0,
    "ontology": 0.0,
    "final": 0.0
  },
  "ontology_evidence": [
    "same_parent_branch",
    "specificity_matches_context",
    "strength_exact_match"
  ]
}
```

Trace này không ghi vào JSON nộp. Nó phục vụ review, regression test và giải thích tại sao hệ thống chọn hoặc loại một candidate.
