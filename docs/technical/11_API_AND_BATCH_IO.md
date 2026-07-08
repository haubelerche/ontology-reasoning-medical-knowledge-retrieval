# API & Batch I/O Contract

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Batch input](#2-batch-input)
- [3. Batch output](#3-batch-output)
- [4. CLI command](#4-cli-command)
  - [4.1. Inference](#41-inference)
  - [4.2. Validation](#42-validation)
  - [4.3. Build KB](#43-build-kb)
  - [4.4. Build indexes](#44-build-indexes)
- [5. CLI arguments](#5-cli-arguments)
- [6. Exit codes](#6-exit-codes)
- [7. Runtime outputs](#7-runtime-outputs)
- [8. Main pipeline interface](#8-main-pipeline-interface)
- [9. Batch runner pseudocode](#9-batch-runner-pseudocode)
- [10. JSON writer rules](#10-json-writer-rules)
- [11. Packaging submission](#11-packaging-submission)
- [12. Remaining packaging risks](#12-remaining-packaging-risks)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này định nghĩa cách chạy hệ thống ở chế độ batch, cấu trúc thư mục input/output, CLI arguments và file log/report.

## 2. Batch input

Cấu trúc:

```text
test/
└── input/
    ├── 1.txt
    ├── 2.txt
    └── ...
```

Reader cần:

- Duyệt file `.txt`.
- Sort theo tên số tự nhiên nếu cần reproducible.
- Đọc UTF-8.
- Không sửa raw text dùng cho offset.

## 3. Batch output

Output writer mặc định ghi `position` theo `end-inclusive`. Internal pipeline dùng `end-exclusive` và chỉ chuyển ở writer. Không ghi field `relations`, `patient_info`, `confidence`, `source`, `evidence` vào JSON nộp.

Cấu trúc khuyến nghị:

```text
outputs/final/
├── 1.json
├── 2.json
└── ...
```

Mỗi output là JSON list dictionary.

## 4. CLI command

### 4.1. Inference

```bash
python scripts/infer.py \
  --input_dir test/input \
  --output_dir outputs/final \
  --config configs/final.yaml
```

### 4.2. Validation

```bash
python scripts/validate_outputs.py \
  --input_dir test/input \
  --output_dir outputs/final \
  --config configs/final.yaml
```

### 4.3. Build KB

```bash
python scripts/build_kb.py \
  --icd_raw data/raw_kb/icd \
  --rxnorm_raw data/raw_kb/rxnorm \
  --output_dir data/processed_kb
```

### 4.4. Build indexes

```bash
python scripts/build_index.py \
  --kb_dir data/processed_kb \
  --index_dir indexes
```

## 5. CLI arguments

| Argument | Required | Mô tả |
|---|---:|---|
| `--input_dir` | Yes | Folder chứa `.txt`. |
| `--output_dir` | Yes | Folder ghi `.json`. |
| `--config` | Yes | File YAML config. |
| `--overwrite` | No | Cho phép ghi đè output dir. |
| `--debug_dir` | No | Folder ghi trace/log. |
| `--limit` | No | Chạy thử N file đầu. |
| `--record_ids` | No | Chỉ chạy một số record. |

## 6. Exit codes

| Code | Ý nghĩa |
|---:|---|
| 0 | Thành công. |
| 1 | Lỗi config/input. |
| 2 | Lỗi load model/KB/index. |
| 3 | Lỗi inference không recover được. |
| 4 | Validation fail. |

## 7. Runtime outputs

Ngoài JSON nộp, có thể sinh:

```text
logs/run.log
logs/entity_trace.jsonl
logs/validation_report.json
logs/low_confidence_cases.jsonl
logs/run_manifest.yaml
```

Các file log không đưa vào submission nếu đề chỉ yêu cầu JSON.

## 8. Main pipeline interface

```python
def process_record(record: Record, resources: Resources, config: Config) -> list[dict]:
    ...
```

Trong đó:

```python
@dataclass
class Resources:
    icd_kb: ICDKnowledgeBase
    rxnorm_kb: RxNormKnowledgeBase
    ner_model: Optional[Any]
    assertion_model: Optional[Any]
    retriever: Any
    reranker: Optional[Any]
```

## 9. Batch runner pseudocode

```python
def run_batch(input_dir, output_dir, config):
    resources = load_resources(config)
    records = load_records(input_dir)

    for record in records:
        try:
            items = process_record(record, resources, config)
            validate_record_output(record.text, items, resources, config)
            write_json(output_dir / f"{record.record_id}.json", items)
        except Exception as e:
            log_exception(record.record_id, e)
            if config.runtime.fail_fast:
                raise
            write_json(output_dir / f"{record.record_id}.json", [])
```

Trong submission final, nên bật fail-fast trong validation trước khi package, không âm thầm ghi JSON rỗng nếu có lỗi.

## 10. JSON writer rules

- Convert internal span `[start, end_exclusive]` sang output `[start, end_exclusive - 1]`.
- Validate `item["text"] == raw_text[start:end + 1]` sau khi convert.
- Không ghi field ngoài schema.
- Không ghi patient info nếu enum không có patient type.
- Không ghi relation graph nếu schema không có field `relations`.
- Candidate sort theo `final_score DESC`, tie-break `code ASC`.
- ICD candidate length mặc định <= 3, experimental <= 5; RxNorm candidate length <= 3.
- `ensure_ascii=False` để giữ tiếng Việt.
- Indent tùy yêu cầu; compact hoặc pretty đều parse được.
- Sort entity trước khi ghi.
- Convert internal span `end-exclusive` sang final position `end-inclusive`.
- Không ghi NaN/Infinity.
- Không ghi patient info hoặc relation field nếu schema không yêu cầu.

Ví dụ:

```python
# items đã được writer convert sang final schema và final end-inclusive position
json.dump(items, f, ensure_ascii=False, indent=2)
```

## 11. Packaging submission

Nếu cần zip:

```text
submission.zip
└── output/
    ├── 1.json
    ├── 2.json
    └── ...
```

Cần kiểm tra format BTC yêu cầu. Không tự thêm log/model vào zip nộp nếu không được yêu cầu.

## 12. Remaining packaging risks

- Output folder trong zip có cần tên `output/` hay chỉ chứa file JSON? Cần check format BTC trước khi nộp.
- Có yêu cầu file order/filename format đặc biệt không? Runner vẫn sort tự nhiên theo record id.
- Pretty-print JSON thường parse được, nhưng submission final nên ưu tiên compact hoặc indent ổn định theo config.
