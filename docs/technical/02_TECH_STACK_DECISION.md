# Technical Stack Decision

## Mục lục

<!-- TOC:start -->
- [1. Quyết định tổng quan](#1-quyết-định-tổng-quan)
- [2. Tiêu chí chọn công nghệ](#2-tiêu-chí-chọn-công-nghệ)
- [3. Vì sao không dùng LLM-only](#3-vì-sao-không-dùng-llm-only)
- [4. Vì sao dùng Python pipeline custom](#4-vì-sao-dùng-python-pipeline-custom)
- [5. Thành phần được chọn](#5-thành-phần-được-chọn)
  - [5.1. Entity extraction](#51-entity-extraction)
  - [5.2. Rule engine](#52-rule-engine)
  - [5.3. Fuzzy matching](#53-fuzzy-matching)
  - [5.4. Retrieval](#54-retrieval)
  - [5.5. Reranking](#55-reranking)
  - [5.6. Assertion detection](#56-assertion-detection)
  - [5.7. Validation](#57-validation)
- [6. Công nghệ không nên dùng làm lõi](#6-công-nghệ-không-nên-dùng-làm-lõi)
- [7. Recommended repository structure](#7-recommended-repository-structure)
- [8. Baseline stack nếu ít thời gian](#8-baseline-stack-nếu-ít-thời-gian)
- [9. Full stack để tối ưu điểm](#9-full-stack-để-tối-ưu-điểm)
- [10. Runtime assumptions](#10-runtime-assumptions)
<!-- TOC:end -->

## 1. Quyết định tổng quan

Stack khuyến nghị:

```text
Python 3.11+
PyTorch
Hugging Face Transformers
SpanMarker hoặc token classification
PhoBERT/XLM-R backbone
regex + spaCy Matcher/PhraseMatcher
RapidFuzz
rank-bm25 hoặc search local tương đương
BGE-M3/SentenceTransformers embeddings
FAISS
CrossEncoder reranker
Pydantic
Hydra/OmegaConf
Docker
```

LLM local/API chỉ dùng ở vai trò verifier/fallback nếu quy định và hạ tầng cho phép.

## 2. Tiêu chí chọn công nghệ

| Tiêu chí | Ý nghĩa trong bài toán |
|---|---|
| Kiểm soát offset | Công nghệ phải cho phép map span về ký tự gốc. |
| Determinism | Cùng input/config sinh output giống nhau. |
| Dễ debug | Biết entity đến từ rule/model nào. |
| Dễ mở rộng alias/rule | Có thể bổ sung nhanh sau error analysis. |
| Không hallucinate mã | Mapping phải bị ràng buộc bởi KB. |
| Chạy batch ổn định | Không crash khi gặp format lạ. |
| Dễ đóng gói | Có thể chạy trong Docker/env reproducible. |

## 3. Vì sao không dùng LLM-only

LLM-only có điểm mạnh về hiểu ngữ cảnh nhưng có rủi ro:

- Sai offset ký tự.
- Output JSON không ổn định nếu không có guardrail.
- Tạo mã ICD/RxNorm không nằm trong KB.
- Khó đảm bảo reproducibility.
- Khó debug boundary/type conflict.
- Runtime và chi phí không ổn định.

Vai trò phù hợp của LLM:

```text
- Verifier assertion cho case khó
- Rerank candidate nhưng chỉ chọn từ danh sách có sẵn
- Gợi ý entity còn thiếu, sau đó phải align về text gốc
```

## 4. Vì sao dùng Python pipeline custom

Bài toán cần xử lý nhiều logic deterministic:

- offset conversion;
- span merge;
- regex parser;
- KB lookup;
- schema validation;
- batch file I/O;
- error logging.

Một Python pipeline custom dễ kiểm soát hơn agent framework tổng quát.

## 5. Thành phần được chọn

### 5.1. Entity extraction

Khuyến nghị:

```text
SpanMarker + PhoBERT-large/PhoBERT-base
hoặc
Hugging Face token classification + postprocess BIO
```

Lý do:

- Entity y khoa có span dài.
- Cần boundary chính xác.
- Tiếng Việt cần backbone phù hợp.

### 5.2. Rule engine

Khuyến nghị:

```text
Python regex
spaCy Matcher
spaCy PhraseMatcher
```

Dùng cho:

- lab parser;
- drug pattern;
- cue assertion;
- dictionary exact/phrase matching;
- postprocess boundary.

### 5.3. Fuzzy matching

Khuyến nghị:

```text
RapidFuzz
```

Dùng cho:

- alias match có lỗi chính tả;
- biến thể không dấu/có dấu;
- biến thể dấu câu;
- shortlist candidate trước khi rerank.

### 5.4. Retrieval

Khuyến nghị:

```text
BM25 + dense embedding + FAISS
```

Dùng cho:

- ICD candidate retrieval;
- RxNorm candidate retrieval;
- alias search.

### 5.5. Reranking

Khuyến nghị:

```text
SentenceTransformers CrossEncoder
```

Dùng khi đã có top candidates từ retriever và cần chọn top-k chính xác hơn.

### 5.6. Assertion detection

Khuyến nghị:

```text
medspaCy-style ConText rules tự Việt hóa
+ PhoBERT/XLM-R classifier
```

Dùng để xử lý:

- negation;
- family history;
- historical context;
- scope boundary.

### 5.7. Validation

Khuyến nghị:

```text
Pydantic + custom validator
```

Dùng để kiểm tra:

- JSON schema;
- enum;
- offset;
- candidates;
- duplicate.

## 6. Công nghệ không nên dùng làm lõi

| Công nghệ/cách tiếp cận | Không nên dùng làm lõi vì |
|---|---|
| LLM-only | Khó kiểm soát offset/schema/code. |
| Agent framework end-to-end | Quá mềm, khó deterministic. |
| OCR | Input là text, không cần OCR. |
| Rule-only | Precision tốt nhưng recall kém ở triệu chứng/chẩn đoán. |
| NER-only | Không đủ cho mapping và assertion. |
| Exact dictionary-only | Không chịu được biến thể ngôn ngữ. |

## 7. Recommended repository structure

```text
repo/
├── configs/
│   ├── default.yaml
│   ├── baseline.yaml
│   └── full.yaml
├── data/
│   ├── raw_kb/
│   ├── processed_kb/
│   ├── synthetic/
│   └── dev/
├── indexes/
│   ├── icd_faiss.index
│   └── rxnorm_faiss.index
├── models/
│   ├── ner/
│   ├── assertion/
│   └── reranker/
├── src/
│   ├── io/
│   ├── preprocessing/
│   ├── extraction/
│   ├── assertion/
│   ├── normalization/
│   ├── validation/
│   ├── pipeline/
│   └── utils/
├── scripts/
│   ├── build_kb.py
│   ├── generate_synthetic.py
│   ├── train_ner.py
│   ├── train_assertion.py
│   ├── build_index.py
│   ├── infer.py
│   └── validate_outputs.py
├── tests/
├── outputs/
├── logs/
└── README.md
```

## 8. Baseline stack nếu ít thời gian

```text
Python
regex + dictionary
RapidFuzz
simple BM25
manual assertion rules
Pydantic validator
```

Baseline này nên được build trước để có output hợp lệ trong thời gian ngắn.

## 9. Full stack để tối ưu điểm

```text
Baseline
+ NER fine-tuned bằng synthetic/gold data
+ assertion classifier
+ dense retrieval FAISS
+ CrossEncoder reranker
+ optional LLM verifier
```

## 10. Runtime assumptions

- Baseline bắt buộc phải chạy không cần LLM/API ngoài.
- Nếu hạ tầng GPU hạn chế, ưu tiên rule/parser + BM25/fuzzy + validator trước dense/reranker/LLM.
- Model/index lớn chỉ dùng trong full mode nếu runtime cho phép.
- Submission packaging không phụ thuộc LLM; LLM verifier là optional module.

