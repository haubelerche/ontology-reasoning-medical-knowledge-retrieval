# Trích xuất và chuẩn hóa thực thể y khoa tiếng Việt

Repository này triển khai pipeline đọc hồ sơ y khoa dạng văn bản `.txt`, trích xuất thực thể lâm sàng, suy luận ngữ cảnh và chuẩn hóa chẩn đoán/thuốc sang ICD-10/RxNorm. Đường chạy mặc định là baseline xác định, không cần GPU; chế độ hybrid có thể dùng LLM cục bộ qua `llama.cpp` để bổ sung recall.

> Hệ thống phục vụ xử lý dữ liệu và nghiên cứu. Kết quả không phải chẩn đoán, chỉ định điều trị hoặc tư vấn y khoa.

## 1. Khả năng hiện tại

Hệ thống nhận diện năm loại thực thể:

| Nhãn | Ý nghĩa | Chuẩn hóa |
|---|---|---|
| `TRIỆU_CHỨNG` | Triệu chứng hoặc biểu hiện lâm sàng | Không |
| `TÊN_XÉT_NGHIỆM` | Tên xét nghiệm hoặc chỉ số | Không |
| `KẾT_QUẢ_XÉT_NGHIỆM` | Giá trị, đơn vị hoặc kết quả định tính | Không |
| `CHẨN_ĐOÁN` | Bệnh hoặc chẩn đoán | ICD-10 |
| `THUỐC` | Thuốc, hàm lượng và dạng dùng | RxNorm |

Với triệu chứng, chẩn đoán và thuốc, hệ thống có thể gắn ba assertion: `isNegated` (phủ định), `isFamily` (thuộc người thân) và `isHistorical` (tiền sử).

Luồng xử lý chính:

```text
Văn bản UTF-8
  -> phân vùng hồ sơ lâm sàng
  -> trích xuất thực thể bằng luật/từ điển
  -> LLM cục bộ bổ sung (chỉ khi dùng hybrid)
  -> hợp nhất và lọc span
  -> suy luận assertion
  -> ánh xạ ICD-10/RxNorm
  -> ontology reranking
  -> kiểm tra và ghi JSON
```

Mô tả bài toán, kiến trúc và quyết định công nghệ nằm trong [SOLUTION.md](SOLUTION.md). Tiến độ và backlog nằm trong [WORKLOG.md](WORKLOG.md).

## 2. Yêu cầu hệ thống

### Baseline

- Python `3.11` hoặc `3.12`;
- khoảng 100 MB dung lượng cho KB và chỉ mục hiện có;
- không yêu cầu GPU hoặc dịch vụ bên ngoài.

### Hybrid LLM

Ngoài yêu cầu baseline, chế độ hybrid cần:

- Windows, PowerShell và GPU NVIDIA tương thích CUDA;
- `uv`/`uvx` để tải model từ Hugging Face;
- khoảng 7 GB dung lượng cho runtime và model;
- kết nối mạng trong bước cài `llama.cpp` và model.

## 3. Cài đặt

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

Cài thêm công cụ phát triển và kiểm thử:

```powershell
python -m pip install -e ".[dev]"
```

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

Không nên dùng trực tiếp `requirements.txt` cho baseline tối thiểu vì file này bao gồm cả stack ML thử nghiệm. Chỉ cài stack đó khi cần phát triển `full` mode:

```powershell
python -m pip install -e ".[full,dev]"
```

## 4. Kiểm tra tài nguyên trước khi chạy

Baseline hiện yêu cầu bốn file KB JSONL và một chỉ mục SQLite FTS5 được khai báo trong `configs/baseline.yaml`:

```text
data/processed_kb/icd_concepts.jsonl
data/processed_kb/icd_aliases.jsonl
data/processed_kb/rxnorm_concepts.jsonl
data/processed_kb/rxnorm_aliases.jsonl
indexes/kb_20260710_v001/lexical_index.sqlite
```

Hai lệnh sau chỉ kiểm tra khả năng nạp KB và truy vấn index; chúng không tải hoặc tái tạo dữ liệu:

```powershell
python scripts/build_kb.py --config configs/baseline.yaml
python scripts/build_index.py --config configs/baseline.yaml
```

Nếu một tài nguyên bị thiếu, cần khôi phục đúng payload release `kb_20260710_v001` trước khi chạy inference.

## 5. Chạy baseline

Đầu vào là một thư mục chứa các file `.txt` UTF-8. Tên file không cần là số, nhưng mỗi tên phải duy nhất.

```powershell
python scripts/infer.py `
  --input_dir test_data `
  --output_dir outputs/final `
  --config configs/baseline.yaml
```

Tạo đồng thời ZIP nộp bài:

```powershell
python scripts/infer.py `
  --input_dir test_data `
  --output_dir outputs/final `
  --config configs/baseline.yaml `
  --zip_output output.zip
```

Pipeline tạo một file JSON cùng tên cho mỗi file đầu vào, ví dụ `test_data/1.txt` tạo `outputs/final/1.json`.

## 6. Hợp đồng đầu ra

Mỗi JSON là một danh sách entity:

```json
[
  {
    "text": "ho",
    "position": [16, 18],
    "type": "TRIỆU_CHỨNG",
    "assertions": ["isNegated"],
    "candidates": []
  }
]
```

| Trường | Quy ước |
|---|---|
| `text` | Chuỗi nguyên văn trong hồ sơ đầu vào |
| `position` | `[start, end)` theo chỉ số ký tự, bắt đầu từ 0; `end` không thuộc span |
| `type` | Một trong năm nhãn được hỗ trợ |
| `assertions` | Danh sách assertion hợp lệ, có thể rỗng |
| `candidates` | ICD-10 cho chẩn đoán, RxNorm cho thuốc; loại khác để rỗng |

`configs/default.yaml` và các bộ dữ liệu phát triển hiện dùng `end_exclusive`. Không trộn kết quả cũ dùng `end_inclusive` với evaluator hiện tại.

## 7. Chạy hybrid với LLM cục bộ

Baseline nên được chạy và đo trước để có mốc so sánh. Sau đó cài runtime/model trên Windows:

```powershell
.\scripts\setup_llama_cpp.ps1
```

Khởi động server ở terminal thứ nhất:

```powershell
.\scripts\run_llama_server.ps1
```

Server chỉ lắng nghe tại `127.0.0.1:8080`. Ở terminal thứ hai:

```powershell
python scripts/infer.py `
  --input_dir test_data `
  --output_dir outputs/hybrid `
  --config configs/hybrid.yaml
```

Hybrid dùng Qwen2.5-7B-Instruct GGUF Q4_K_M, xử lý theo chunk, cache response và sửa span về chuỗi gốc. LLM không tự quyết định mã ICD-10/RxNorm; candidate vẫn phải được tìm và xác thực qua KB.

## 8. Kiểm thử và kiểm soát chất lượng

### Entity-first proposal verification

Pipeline xác nhận proposal sau merge/refinement và trước assertion/mapping. Mặc định tầng này
dùng hard-negative, bằng chứng KB, cặp xét nghiệm–giá trị, consistency cùng surface form và
no-overlap constraints. Mọi thay đổi type đều xóa candidate cũ để mapper chạy lại.

Tạo packet gán nhãn độc lập, không kèm prediction:

```powershell
python scripts/build_diagnostic_annotation_packet.py `
  --input_dir test_data `
  --output_dir data/dev/diagnostic_review `
  --records 30
```

Annotator phải tuân theo [ANNOTATION_POLICY.md](ANNOTATION_POLICY.md). Sau khi adjudication có
`review_status=adjudicated`, huấn luyện proposal verifier cục bộ:

```powershell
python scripts/train_proposal_verifier.py `
  --gold data/dev/diagnostic_review/adjudicated.jsonl `
  --proposal_dir outputs/proposals `
  --output models/proposal_verifier.pkl
```

Đặt `entity_verification.model_path` tới artifact và chỉ bật `model_required: true` sau khi model
vượt locked holdout. Runtime fail-closed nếu model bắt buộc bị thiếu.

### Chạy test

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"
python -m pytest -q
```

Biến môi trường trên ngăn pytest tự nạp plugin toàn cục không thuộc dự án. Trong virtual environment sạch, có thể chạy trực tiếp `python -m pytest -q`.

### Validate output

```powershell
python scripts/validate_outputs.py `
  --input_dir test_data `
  --output_dir outputs/final `
  --config configs/baseline.yaml
```

### Audit phân bố và span

```powershell
python scripts/audit_outputs.py `
  --input_dir test_data `
  --output_dir outputs/final
```

### Đánh giá hard-dev

```powershell
python scripts/infer.py `
  --input_dir data/dev/hard_dev_fixture/input `
  --output_dir outputs/hard_dev `
  --config configs/baseline.yaml

python scripts/evaluate_hard_dev.py `
  --gold data/dev/hard_dev.jsonl `
  --output_dir outputs/hard_dev `
  --json_report outputs/debug/hard_dev_score.json `
  --error_ledger outputs/debug/hard_dev_errors.jsonl
```

`--enforce_gates` chỉ chấp nhận gold đã được domain-review/adjudicate. Tạo packet review mù,
tách diagnostic/holdout và so sánh ablation bằng:

```powershell
python scripts/prepare_gold_review.py `
  --gold data/dev/hard_dev.jsonl `
  --output_dir data/dev/review

python scripts/compare_outputs.py `
  --left outputs/baseline `
  --right outputs/experiment `
  --gold data/dev/review/adjudicated_holdout.jsonl
```

Xem [DEBUGGING.md](DEBUGGING.md) để đọc phân tích artifact 33 điểm, candidate/ontology
ablation và release gates.

### Release 40+ fail-closed

Artifact 38.3696 và SHA-256 của `output.zip` được khóa tại
`outputs/leaderboard_state/baseline_38_3696.json`. Packet duy nhất gồm 25 development và 15 locked
holdout, loại toàn bộ 60 record của hai vòng AI review trước:

```powershell
python scripts/build_diagnostic_annotation_packet.py `
  --input_dir test_data `
  --baseline_dir outputs/v5_dev20_triple_consensus_final `
  --output_dir data/dev/release_40plus_review `
  --records 40 --locked_records 15 --seed 4015 `
  --exclude_manifest data/dev/full_gold_review_v3/manifest.json `
  --exclude_manifest data/dev/full_gold_review_v5/manifest.json
```

Hai reviewer phải điền danh tính thật, hoàn tất độc lập; adjudication phải giữ nguyên hai tập evidence.
Sau adjudication, finalize và huấn luyện hai model trên development, chỉ calibration/evaluate trên locked
holdout:

```powershell
python scripts/finalize_review_corpus.py `
  --review_packet data/dev/release_40plus_review/adjudication.jsonl `
  --reviewer_a data/dev/release_40plus_review/reviewer_a.jsonl `
  --reviewer_b data/dev/release_40plus_review/reviewer_b.jsonl `
  --source_manifest data/dev/release_40plus_review/manifest.json `
  --output_dir data/dev/release_40plus_gold

python scripts/train_span_selector.py `
  --gold data/dev/release_40plus_gold/reviewed_all.jsonl `
  --proposal_dir outputs/v5_dev20_triple_consensus_final `
  --proposal_dir outputs/ai_entity_proposals_v4 `
  --proposal_dir outputs/phobert_nbest_proposals_release_850 `
  --proposal_dir outputs/qwen_cached_proposals_v1 `
  --output models/release_40plus/entity_selector

python scripts/train_candidate_reranker.py `
  --gold data/dev/release_40plus_gold/reviewed_all.jsonl `
  --output models/release_40plus/candidate_reranker

python scripts/materialize_release_40plus_config.py `
  --gold_manifest data/dev/release_40plus_gold/manifest.json
```

`configs/release_40plus.yaml` chủ động fail-closed khi model/hash/calibration chưa hợp lệ. Chỉ lệnh sau
được phép ghi đè `output.zip`; nó chạy holdout và full inference hai lần, áp gate, kiểm tra runtime,
integrity và hash determinism trước packaging:

```powershell
python scripts/release_40plus.py `
  --gold_dir data/dev/release_40plus_gold `
  --baseline_holdout outputs/release_40plus_baseline_holdout
```

Với AI-adjudicated weak gold, provenance không được giả thành human review. Tái chia record bằng
optimizer deterministic và finalize bằng explicit opt-in:

```powershell
python scripts/rebuild_review_split.py `
  --input full_gold_ai_expert_review_bundle/adjudication_ai_expert.jsonl `
  --source_manifest full_gold_ai_expert_review_bundle/manifest_ai_expert.json `
  --output_dir data/dev/ai_expert_review_v4 `
  --holdout_records 10 `
  --seed 4207

python scripts/finalize_review_corpus.py `
  --review_packet data/dev/ai_expert_review_v4/adjudication_resplit.jsonl `
  --source_manifest data/dev/ai_expert_review_v4/manifest_resplit.json `
  --output_dir data/dev/reviewed_ai_v4 `
  --allow_ai_adjudicated `
  --invalid_candidate_policy drop
```

Policy `drop` chỉ loại candidate không tồn tại trong KB release và bắt buộc tạo
`invalid_candidate_ledger.jsonl`; entity, type và span không bị sửa.

### Đóng gói độc lập

```powershell
python scripts/package_outputs.py `
  --input_dir test_data `
  --output_dir outputs/final `
  --archive output.zip
```

Script đóng gói kiểm tra đủ/đúng tập file và cấu trúc `output/<record_id>.json` trong ZIP.

## 9. Cấu hình runtime

| File | Trạng thái | Mục đích |
|---|---|---|
| `configs/default.yaml` | Đang dùng | Giá trị mặc định và hợp đồng schema |
| `configs/baseline.yaml` | Ổn định nhất | Luật, từ điển, fuzzy matching, BM25 và ontology |
| `configs/hybrid.yaml` | Đã tích hợp, cần benchmark thêm | Baseline cộng LLM cục bộ |
| `configs/full.yaml` | Định hướng, chưa production | NER, dense retrieval, cross-encoder và assertion classifier |
| `configs/entity_matching_v2.yaml` | Fail-closed, chờ full-gold | Proposal union, boundary variants và learned span selector |

Config dùng cơ chế kế thừa qua khóa `defaults`. Tham số CLI `--input_dir` và `--output_dir` ghi đè đường dẫn I/O trong config.

## 10. Cấu trúc repository

```text
configs/                    Cấu hình runtime và alias lâm sàng
data/                       KB, hard-dev và dữ liệu synthetic
indexes/                    Chỉ mục SQLite FTS5
models/                     llama.cpp và GGUF cục bộ
scripts/                    CLI inference, validation, audit và packaging
src/medical_kb_reasoning/   Mã nguồn pipeline
tests/                      Unit test và integration test
test_data/                  100 hồ sơ đầu vào hiện có
outputs/                    Kết quả, báo cáo và cache cục bộ
```

## 11. Xử lý lỗi thường gặp

| Lỗi | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `Required knowledge base files are missing` | Chưa có payload KB hoặc chạy sai thư mục | Chạy từ repository root và khôi phục release KB |
| `Required lexical index is missing` | Thiếu file SQLite | Kiểm tra `indexes/kb_20260710_v001/` |
| `llama.cpp server is unavailable` | Chưa khởi động server hoặc sai port | Chạy `run_llama_server.ps1`, kiểm tra port `8080` |
| Pytest lỗi do plugin ngoài dự án | Global environment tự nạp plugin | Dùng virtual environment sạch hoặc đặt `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` |
| Span lệch một ký tự | Trộn end-inclusive và end-exclusive | Dùng thống nhất `configs/default.yaml` và tái sinh output cũ |

## 12. Trạng thái và giới hạn

- Baseline đã chạy end-to-end trên đủ 100 hồ sơ: ghi 100/100 JSON, validation không lỗi và đóng gói ZIP hợp lệ.
- Hybrid đã được tích hợp nhưng chưa có benchmark chất lượng/độ trễ đủ để thay baseline mặc định.
- Hard-dev gồm 50 bản ghi và còn chờ domain review; chỉ số hiện tại là regression nội bộ, không phải đánh giá độc lập.
- Alias ICD tiếng Việt và RxNorm chưa thể bao phủ toàn bộ ngôn ngữ lâm sàng thực tế.
- `full` mode mới thể hiện kiến trúc mục tiêu, chưa phải đường chạy hoàn chỉnh.

Xem số liệu và các việc còn mở tại [WORKLOG.md](WORKLOG.md).
