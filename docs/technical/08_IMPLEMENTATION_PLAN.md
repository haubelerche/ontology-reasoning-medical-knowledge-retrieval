# Implementation Plan

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Milestone overview](#2-milestone-overview)
- [3. M0: Decision lock + project setup + validator](#3-m0-decision-lock-project-setup-validator)
  - [Tasks](#tasks)
  - [Deliverables](#deliverables)
  - [Acceptance criteria](#acceptance-criteria)
- [4. M1: KB ingestion + baseline extraction](#4-m1-kb-ingestion-baseline-extraction)
  - [Tasks](#tasks-1)
  - [Deliverables](#deliverables-1)
  - [Acceptance criteria](#acceptance-criteria-1)
- [5. M2: Candidate mapping baseline](#5-m2-candidate-mapping-baseline)
  - [Tasks](#tasks-2)
  - [Deliverables](#deliverables-2)
  - [Acceptance criteria](#acceptance-criteria-2)
- [6. M3: Ontological reasoning baseline](#6-m3-ontological-reasoning-baseline)
  - [Tasks](#tasks-3)
  - [Deliverables](#deliverables-3)
  - [Acceptance criteria](#acceptance-criteria-3)
- [7. M4: Synthetic data + NER](#7-m4-synthetic-data-ner)
  - [Tasks](#tasks-4)
  - [Deliverables](#deliverables-4)
  - [Acceptance criteria](#acceptance-criteria-4)
- [8. M5: Assertion detection](#8-m5-assertion-detection)
  - [Tasks](#tasks-5)
  - [Deliverables](#deliverables-5)
  - [Acceptance criteria](#acceptance-criteria-5)
- [9. M6: Reranker + dense retrieval](#9-m6-reranker-dense-retrieval)
  - [Tasks](#tasks-6)
  - [Deliverables](#deliverables-6)
  - [Acceptance criteria](#acceptance-criteria-6)
- [10. M7: Full integration + error analysis](#10-m7-full-integration-error-analysis)
  - [Tasks](#tasks-7)
  - [Deliverables](#deliverables-7)
  - [Acceptance criteria](#acceptance-criteria-7)
- [11. M8: Submission hardening](#11-m8-submission-hardening)
  - [Tasks](#tasks-8)
  - [Deliverables](#deliverables-8)
  - [Acceptance criteria](#acceptance-criteria-8)
- [12. Task ownership matrix](#12-task-ownership-matrix)
- [13. Risk-based prioritization](#13-risk-based-prioritization)
- [14. Remaining resource questions](#14-remaining-resource-questions)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này chia quá trình build thành các milestone rõ ràng để team triển khai song song nhưng vẫn tích hợp được. Ưu tiên lớn nhất là có baseline chạy end-to-end sớm, sau đó cải thiện điểm bằng vòng lặp error analysis.

## 2. Milestone overview

```text
M0: Decision lock + project setup + schema validator
M1: KB ingestion + baseline rule extraction
M2: Candidate mapping baseline
M3: Ontological reasoning baseline
M4: NER + synthetic data
M5: Assertion detection
M6: Reranker + mapping improvements
M7: Full integration + error analysis
M8: Submission hardening
```

## 3. M0: Decision lock + project setup + validator

### Tasks

- Khóa output policy: internal `end-exclusive`, output `end-inclusive`.
- Khóa policy không output patient info và không output relations nếu schema không có field tương ứng.
- Khóa candidate policy: ICD top-3 mặc định, có thể thử top-5 trên hard dev set; RxNorm top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ; sort theo score.
- Tạo repo structure.
- Tạo config YAML.
- Tạo `Record`, `EntityCandidate`, `Entity` models.
- Tạo output schema Pydantic.
- Implement validator offset/schema/type/candidate.
- Tạo CLI skeleton:

```bash
python scripts/infer.py --input_dir test/input --output_dir outputs --config configs/baseline.yaml
```

### Deliverables

- Repo chạy được.
- Validator chạy được trên JSON giả.
- Unit tests cho offset convention, bao gồm conversion internal `end-exclusive` -> output `end-inclusive`.

### Acceptance criteria

- Có thể đọc 1 file `.txt`, sinh JSON rỗng hợp lệ.
- Validator phát hiện sai offset.

## 4. M1: KB ingestion + baseline extraction

### Tasks

- Parse ICD KB.
- Parse RxNorm KB.
- Tạo alias tables.
- Implement lab parser.
- Implement drug dictionary/pattern matcher.
- Implement diagnosis/symptom dictionary matcher cơ bản.

### Deliverables

- `processed_kb/*.parquet` hoặc `.jsonl`.
- `aliases/*.csv`.
- Baseline entity extraction.

### Acceptance criteria

- Bắt được các pattern xét nghiệm dạng `TEST: VALUE`.
- Bắt được thuốc có strength nếu có trong alias/rule.
- Không output entity sai offset.

## 5. M2: Candidate mapping baseline

### Tasks

- Implement exact/fuzzy retrieval.
- Implement BM25 retrieval.
- Implement candidate union/dedup.
- Implement top-k policy.
- Validate code existence.

### Deliverables

- `normalization/icd_mapper.py`.
- `normalization/rxnorm_mapper.py`.
- Mapping debug report.

### Acceptance criteria

- Mọi `CHẨN_ĐOÁN` có candidate ICD nếu match được.
- Mọi `THUỐC` có candidate RxNorm nếu match được.
- Không có mã ngoài KB.

## 6. M3: Ontological reasoning baseline

### Tasks

- Build internal relation graph schema.
- Load ICD metadata: `parent_code`, `chapter`, block/specificity nếu có.
- Load RxNorm metadata: `tty`, ingredient, strength, dose form, route nếu có.
- Implement ontology feature extractor cho candidate mapping.
- Implement deterministic boost/penalty rules trước khi có ML reranker.
- Ghi reasoning trace vào debug log.

### Deliverables

- `reasoning/ontology_features.py`.
- `reasoning/relation_graph.py`.
- Ontology feature debug report.

### Acceptance criteria

- Candidate mapping có thêm `ontology_score` trong debug trace.
- Lab-result relation không bị serialize vào JSON nộp.
- Patient info không bị serialize vào JSON nộp.

## 7. M4: Synthetic data + NER

### Tasks

- Tạo synthetic template có marker.
- Convert marker thành BIO hoặc span labels.
- Train NER model.
- Implement inference và postprocess.
- Merge NER với rule candidates.

### Deliverables

- Synthetic dataset versioned.
- NER checkpoint.
- Entity extraction evaluation report.

### Acceptance criteria

- NER tăng recall trên dev/hard cases.
- Không làm tăng quá nhiều false positives sau merge.

## 8. M5: Assertion detection

### Tasks

- Implement cue dictionary.
- Implement scope resolver.
- Tạo synthetic assertion data.
- Train assertion classifier.
- Merge rule/classifier assertion.

### Deliverables

- `assertion/context_rules.py`.
- `assertion/classifier.py`.
- Assertion evaluation report.

### Acceptance criteria

- Xử lý đúng các hard cases phủ định, family, historical cơ bản.
- Assertion không áp dụng cho lab/result nếu schema không yêu cầu.

## 9. M6: Reranker + dense retrieval

### Tasks

- Build embedding index cho ICD/RxNorm aliases.
- Add FAISS retrieval.
- Create hard negatives.
- Train/tune CrossEncoder reranker hoặc dùng pretrained reranker.
- Tune scoring weights.

### Deliverables

- FAISS indexes.
- Reranker module.
- Mapping evaluation report.

### Acceptance criteria

- Recall@k tăng so với baseline.
- Top-1 hoặc top-3 mapping cải thiện trên dev/hard set.

## 10. M7: Full integration + error analysis

### Tasks

- Tích hợp pipeline full.
- Chạy trên toàn bộ input test.
- Sinh debug logs.
- Review lỗi low-confidence.
- Bổ sung rule/alias.
- Regression test.

### Deliverables

- Full output candidate.
- Error analysis sheet/report.
- Updated rules/aliases.

### Acceptance criteria

- 100% file output pass validator.
- Không crash.
- Có danh sách lỗi ưu tiên đã xử lý.

## 11. M8: Submission hardening

### Tasks

- Freeze config.
- Freeze KB/model versions.
- Tắt debug field trong output final.
- Chạy validator strict.
- Zip output theo format yêu cầu.
- Ghi run manifest.

### Deliverables

- Submission zip.
- `run_manifest.yaml`.
- Final validation report.

### Acceptance criteria

- Re-run từ clean environment cho cùng output.
- Không còn lỗi schema/offset/code.

## 12. Task ownership matrix

| Workstream | Owner chính | Hỗ trợ |
|---|---|---|
| Output schema/validator | Backend | ML, QA |
| KB ingestion | Data Engineer | ML |
| Rule/parser | ML/Data | Domain reviewer |
| Synthetic data | Data/ML | Domain reviewer |
| NER model | ML | Data |
| Assertion | ML | Domain reviewer |
| Mapping/reranker | ML | Data |
| Batch runner | Backend | ML |
| Error analysis | ML/Data | QA/Domain |
| Packaging | Backend/PM | QA |

## 13. Risk-based prioritization

Ưu tiên theo tác động đến điểm:

1. Validator và offset.
2. Lab/drug parser rule.
3. ICD/RxNorm retrieval baseline.
4. Ontology-aware candidate boost/penalty.
5. Assertion scope hard cases.
6. Hard dev set 30-50 câu và regression tests.
7. NER recall.
8. Reranker.
9. LLM fallback.

## 14. Remaining resource questions

- Team có bao nhiêu thời gian/GPU?
- Có domain reviewer không?
- Có nhãn mẫu/evaluator local không?
- Có giới hạn external model không?
