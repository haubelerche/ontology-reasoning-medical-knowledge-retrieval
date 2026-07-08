# User & Workflow Document

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu tài liệu](#1-mục-tiêu-tài-liệu)
- [2. Các vai trò chính](#2-các-vai-trò-chính)
  - [2.1. Product Owner / PM](#21-product-owner-pm)
  - [2.2. Clinical/NLP Domain Reviewer](#22-clinicalnlp-domain-reviewer)
  - [2.3. Data Engineer / Data Scientist](#23-data-engineer-data-scientist)
  - [2.4. ML/NLP Engineer](#24-mlnlp-engineer)
  - [2.5. Backend/Platform Engineer](#25-backendplatform-engineer)
  - [2.6. QA/Reviewer](#26-qareviewer)
- [3. Workflow tổng thể](#3-workflow-tổng-thể)
- [4. Workflow theo ngày/lần lặp](#4-workflow-theo-ngàylần-lặp)
  - [Bước 1: Chạy baseline](#bước-1-chạy-baseline)
  - [Bước 2: Tăng recall entity](#bước-2-tăng-recall-entity)
  - [Bước 3: Tăng chất lượng mapping](#bước-3-tăng-chất-lượng-mapping)
  - [Bước 4: Tăng chất lượng assertion](#bước-4-tăng-chất-lượng-assertion)
  - [Bước 5: Submission hardening](#bước-5-submission-hardening)
- [5. Review workflow cho một record](#5-review-workflow-cho-một-record)
- [6. Decision log cần duy trì](#6-decision-log-cần-duy-trì)
- [7. Checklist họp kick-off](#7-checklist-họp-kick-off)
<!-- TOC:end -->

## 1. Mục tiêu tài liệu

Tài liệu này mô tả các vai trò tham gia dự án, workflow làm việc và cách các nhóm phối hợp trước khi build. Mục tiêu là tránh tình trạng ML, data, backend và product hiểu khác nhau về output, metric và trách nhiệm.

## 2. Các vai trò chính

### 2.1. Product Owner / PM

Trách nhiệm:

- Chốt phạm vi dự án theo đề bài.
- Theo dõi tiêu chí nộp bài.
- Ưu tiên task theo tác động đến điểm.
- Quản lý open questions và quyết định trade-off.

Deliverables:

- PRD.
- Output contract.
- Milestone plan.
- Risk register.

### 2.2. Clinical/NLP Domain Reviewer

Trách nhiệm:

- Kiểm tra guideline entity và assertion.
- Review lỗi type/entity boundary.
- Bổ sung alias hoặc quy tắc ngữ cảnh.
- Xác nhận trường hợp mơ hồ.

Deliverables:

- Feedback annotation.
- Error review sheet.
- Danh sách alias/cue bổ sung.

### 2.3. Data Engineer / Data Scientist

Trách nhiệm:

- Parse ICD/RxNorm KB.
- Tạo alias table.
- Tạo synthetic data.
- Chia dev/eval nội bộ.
- Chạy data validation.

Deliverables:

- KB normalized tables.
- Synthetic corpus.
- Dataset card.
- Data quality report.

### 2.4. ML/NLP Engineer

Trách nhiệm:

- Build entity extraction model.
- Build assertion classifier.
- Build retrieval/reranking mapping.
- Tune threshold và merge logic.

Deliverables:

- Model checkpoints.
- Evaluation report.
- Error analysis.
- Inference module.

### 2.5. Backend/Platform Engineer

Trách nhiệm:

- Build CLI/batch runner.
- Implement schema validator.
- Tích hợp module pipeline.
- Đóng gói Docker/environment.

Deliverables:

- Batch inference script.
- Validator.
- Output writer.
- Reproducible run script.

### 2.6. QA/Reviewer

Trách nhiệm:

- Chạy smoke test.
- Kiểm tra output JSON.
- Kiểm tra report low-confidence.
- Verify không có lỗi format trước khi nộp.

Deliverables:

- Test checklist.
- Submission readiness report.

## 3. Workflow tổng thể

```mermaid
flowchart TD
    A[Nhận đề bài và KB] --> B[Chốt schema và offset convention]
    B --> C[Parse KB ICD/RxNorm]
    C --> D[Tạo alias + synthetic data]
    D --> E[Build rule/parser baseline]
    E --> F[Train/tune NER + assertion classifier]
    F --> G[Build retrieval/reranker mapping]
    G --> H[Tích hợp pipeline]
    H --> I[Chạy batch inference]
    I --> J[Validate output]
    J --> K[Error analysis]
    K --> L[Improve rules/model/alias]
    L --> I
    J --> M[Package submission]
```

## 4. Workflow theo ngày/lần lặp

### Bước 1: Chạy baseline

- Rule/parser cho thuốc, xét nghiệm, kết quả.
- Fuzzy ICD/RxNorm mapping.
- Manual assertion rules.
- Validator.

Mục tiêu: có output hợp lệ sớm.

### Bước 2: Tăng recall entity

- Fine-tune NER bằng synthetic data.
- Merge NER với rule/dictionary.
- Review boundary error.

Mục tiêu: giảm bỏ sót entity.

### Bước 3: Tăng chất lượng mapping

- Build alias expansion.
- Add BM25/dense retrieval.
- Add reranker.
- Tune top-k.

Mục tiêu: candidate đúng nằm top-k.

### Bước 4: Tăng chất lượng assertion

- Bổ sung cue/scope rule.
- Train span-marker assertion classifier.
- Review các case phủ định/người nhà/tiền sử.

Mục tiêu: giảm sai context.

### Bước 5: Submission hardening

- Chạy validator 100%.
- Sort output.
- Loại duplicate.
- Log bản model/config.
- Đóng gói script chạy.

## 5. Review workflow cho một record

Với mỗi file input, reviewer nên xem theo thứ tự:

1. Có entity nào bị bỏ sót không?
2. Span có quá ngắn/quá dài không?
3. Type có đúng không?
4. Assertion có bị lan scope sai không?
5. Candidate mapping có mã đúng trong top-k không?
6. JSON có field thừa/thiếu không?
7. Offset có khớp substring không?

## 6. Decision log cần duy trì

| Quyết định | Owner | Tại sao cần ghi |
|---|---|---|
| Offset convention | Backend/PM | Đã khóa: internal `end-exclusive`, final JSON `end-inclusive`. |
| Top-k candidate | ML/PM | Đã khóa mặc định: ICD top-3; RxNorm top-1 đến top-3. |
| LLM có được dùng không | PM/Platform | Ảnh hưởng runtime và compliance. |
| Có output patient info không | PM/Data | Đã khóa: không output nếu enum chính thức không có type riêng. |
| Relation output | PM/Backend | Đã khóa: không output field relation nếu schema không có. |
| Rule conflict resolution | ML/Data | Ảnh hưởng entity type và boundary. |
| Threshold confidence | ML | Ảnh hưởng FP/FN. |

## 7. Checklist họp kick-off

- [ ] Team đã đọc glossary.
- [ ] Team đã chốt output contract.
- [ ] Team đã xác định nguồn KB chính thức.
- [ ] Team đã xác nhận writer/validator dùng final `end-inclusive`.
- [ ] Team đã chia owner cho module.
- [ ] Team đã có baseline plan trong 1 vòng lặp đầu.
- [ ] Team đã có format error analysis thống nhất.
