# MLOps & Reproducibility

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Artifact versioning](#2-artifact-versioning)
- [3. Run manifest](#3-run-manifest)
- [4. Environment management](#4-environment-management)
- [5. Randomness control](#5-randomness-control)
- [6. Logging](#6-logging)
  - [6.1. Runtime log](#61-runtime-log)
  - [6.2. Entity trace log](#62-entity-trace-log)
- [7. Experiment tracking](#7-experiment-tracking)
- [8. Model registry đơn giản](#8-model-registry-đơn-giản)
- [9. CI checks](#9-ci-checks)
- [10. Reproducible inference command](#10-reproducible-inference-command)
- [11. File locking and overwrite policy](#11-file-locking-and-overwrite-policy)
- [12. Model/data compatibility](#12-modeldata-compatibility)
- [13. Operational assumptions](#13-operational-assumptions)
<!-- TOC:end -->

## 1. Mục tiêu

Đảm bảo pipeline có thể tái chạy, debug và so sánh giữa các lần thử. Trong cuộc thi, reproducibility giúp tránh tình trạng “một lần chạy ra kết quả tốt nhưng không tái tạo được”.

## 2. Artifact versioning

Mọi artifact quan trọng cần có version:

```text
code commit hash
config version
KB version
alias version
synthetic data version
model checkpoint version
index version
output version
```

## 3. Run manifest

Mỗi lần chạy inference nên tạo `run_manifest.yaml`:

```yaml
run_id: "20260708_001_full"
created_at: "2026-07-08T10:00:00+07:00"
code_commit: "<git_commit>"
config_file: "configs/full.yaml"
kb_version: "kb_v20260708"
alias_version: "alias_v004"
ner_model: "models/ner/checkpoint-best"
assertion_model: "models/assertion/checkpoint-best"
reranker_model: "models/reranker/checkpoint-best"
internal_position_mode: "end_exclusive"
output_position_mode: "end_inclusive"
enable_llm_fallback: false
seed: 42
input_dir: "test/input"
output_dir: "outputs/run_20260708_001"
```

## 4. Environment management

Khuyến nghị:

- `requirements.txt` hoặc `pyproject.toml`.
- Pin version thư viện chính.
- Dockerfile cho môi trường chạy.
- Không phụ thuộc đường dẫn tuyệt đối local.

Ví dụ structure:

```text
requirements.txt
Dockerfile
configs/
scripts/
src/
```

## 5. Randomness control

Set seed cho:

```python
random.seed(seed)
numpy.random.seed(seed)
torch.manual_seed(seed)
torch.cuda.manual_seed_all(seed)
```

Nếu cần determinism cao, bật deterministic flags của framework, nhưng có thể làm chậm.

## 6. Logging

### 6.1. Runtime log

Ghi:

- record id;
- số entity candidates;
- số entity sau merge;
- số lỗi validator;
- runtime từng module;
- warning low-confidence.

### 6.2. Entity trace log

Dạng JSONL nội bộ:

```json
{
  "record_id": "1",
  "entity_text": "...",
  "start": 10,
  "end": 20,
  "type": "TRIỆU_CHỨNG",
  "sources": ["ner", "dictionary"],
  "confidence": 0.87,
  "assertions": [],
  "candidate_trace": []
}
```

Không nộp trace nếu schema không yêu cầu.

## 7. Experiment tracking

Có thể dùng W&B, MLflow hoặc file-based tracking đơn giản.

Metric cần lưu:

- entity F1;
- assertion F1;
- mapping Recall@k;
- validation pass rate;
- runtime;
- số entity output trung bình mỗi record.

## 8. Model registry đơn giản

Có file `models/README.md`:

```text
ner_v001:
  trained_on: synthetic_ner_v001
  base_model: <backbone>
  dev_f1: ...
  notes: baseline

assertion_v002:
  trained_on: synthetic_assertion_v003
  dev_f1: ...
  notes: added hard family cases
```

## 9. CI checks

Mỗi commit nên chạy:

- unit tests;
- lint cơ bản;
- validator trên sample;
- smoke inference trên 1-3 records;
- check import/load config.

## 10. Reproducible inference command

Chuẩn hóa một lệnh chạy:

```bash
python scripts/infer.py \
  --input_dir test/input \
  --output_dir outputs/final \
  --config configs/final.yaml \
  --manifest outputs/final/run_manifest.yaml
```

Và một lệnh validate:

```bash
python scripts/validate_outputs.py \
  --input_dir test/input \
  --output_dir outputs/final \
  --config configs/final.yaml
```

## 11. File locking and overwrite policy

Để tránh ghi đè nhầm:

- Output mỗi run vào folder riêng.
- Nếu output dir tồn tại, yêu cầu `--overwrite`.
- Ghi manifest ngay đầu run.
- Ghi validation report cuối run.

## 12. Model/data compatibility

Cần kiểm tra:

- NER label set khớp output enum.
- KB code set khớp mapper.
- FAISS index tạo từ đúng alias version.
- Reranker train với đúng format candidate.

## 13. Operational assumptions

- Pipeline baseline phải chạy offline sau khi đã chuẩn bị KB/model/index.
- Docker không bắt buộc về mặt thiết kế, nhưng khuyến nghị để tái lập môi trường.
- Nếu có giới hạn kích thước artifact, ưu tiên nộp baseline rule/BM25/fuzzy đã validator pass trước full dense/reranker.
- Không phụ thuộc internet ở bước inference final.

