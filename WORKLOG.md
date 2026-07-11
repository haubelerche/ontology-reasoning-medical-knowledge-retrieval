# Nhật ký tiến độ dự án

**12/07/2026**
## 1. Context

Tài liệu này là snapshot kỹ thuật của repository tại ngày 12/07/2026, bao gồm cả các thay đổi chưa commit. Một hạng mục chỉ được đánh dấu hoàn thành khi đã có code/tài nguyên tương ứng và có kiểm tra thực thi; cấu hình định hướng không được tính là implementation hoàn chỉnh.

| Thuộc tính | Giá trị hiện tại |
|---|---|
| Package | `ontology-reasoning-medical-knowledge-retrieval` `0.1.0` |
| Python hỗ trợ | `>=3.11,<3.13` |
| Đường chạy mặc định | Baseline xác định, không cần GPU |
| Đường chạy thử nghiệm | Hybrid LLM cục bộ |
| Test tự động | 37/37 thành công |
| Input thực tế trong repo | 100 file tại `test_data/` |
| Hard-dev | 50 record, đang chờ domain review |
| Synthetic | 800 train + 200 dev |
| KB release | `kb_20260710_v001`, QA `pass_with_warnings` |

## 2. Problem Statement

Mục tiêu hiện tại là xây dựng pipeline tái lập được để đọc bệnh án tiếng Việt dạng tự do, trích xuất năm loại thực thể, nhận biết phủ định/gia đình/tiền sử, ánh xạ chẩn đoán sang ICD-10 và thuốc sang RxNorm, rồi xuất đúng JSON theo hợp đồng bài toán.

Thứ tự ưu tiên sản phẩm:

1. Không sai schema, offset và tập file đầu ra.
2. Baseline phải nhanh, xác định, giải thích được và chạy không cần GPU.
3. Candidate ICD/RxNorm phải tồn tại trong KB phát hành.
4. LLM chỉ được bổ sung recall; không được bỏ qua validation hoặc tự sinh mã chuẩn.
5. Mọi cải tiến phải được đo trên cùng tập regression và có phân tích false positive/false negative.

## 3. Technical Deep-Dive: tiến độ đã hoàn thành

### 3.1. Nền tảng và cấu hình

- [x] Tổ chức Python package theo layout `src/`.
- [x] Khai báo package, dependency runtime, full ML và development trong `pyproject.toml`.
- [x] Khóa Python ở 3.11–3.12 để giảm rủi ro wheel/dependency.
- [x] Cài cơ chế config YAML kế thừa `default -> baseline -> hybrid`.
- [x] Tách rõ đường dẫn KB, index, alias, cache và output khỏi logic xử lý.
- [x] Cấu hình seed và chế độ offset nội bộ/đầu ra.

### 3.2. Input, schema và validation

- [x] Đọc batch `.txt` UTF-8 và sinh JSON cùng tên.
- [x] Mô hình nội bộ cho record, entity, candidate và relation.
- [x] Output giới hạn đúng năm trường: `text`, `position`, `type`, `assertions`, `candidates`.
- [x] Validate span-text, type, assertion, candidate và tập file đầu ra.
- [x] Writer hỗ trợ chuyển đổi offset theo config; cấu hình hiện tại dùng end-exclusive.
- [x] CLI đóng gói kiểm tra cấu trúc ZIP `output/<record_id>.json`.

### 3.3. Trích xuất baseline

- [x] Trích xuất bằng regex, từ điển, cue lâm sàng và parser thuốc/xét nghiệm.
- [x] Phân vùng section: bệnh sử hiện tại, tiền sử, gia đình, thuốc, xét nghiệm, thủ thuật và narrative.
- [x] Hợp nhất candidate trùng/chồng lấn theo confidence và IoU.
- [x] Refinement loại span con, thực thể chung chung, sai section và nhầm loại.
- [x] Xử lý hồ sơ dài và structured long-dev.

### 3.4. Assertion và ngữ cảnh

- [x] Luật phủ định với scope theo câu/cụm.
- [x] Nhận biết chủ thể gia đình và tránh lan scope sang bệnh nhân.
- [x] Nhận biết tiền sử từ cue và vai trò section.
- [x] Chỉ gắn assertion vào triệu chứng, chẩn đoán và thuốc.
- [x] Giữ thứ tự assertion xác định.

### 3.5. Knowledge base và normalization

- [x] Tích hợp release ICD-10/RxNorm có manifest, checksum và QA report.
- [x] Nạp KB JSONL; hỗ trợ đọc artifact CSV/Parquet khi cần.
- [x] Chuẩn hóa Unicode, khoảng trắng, dấu câu và biến thể bỏ dấu.
- [x] Exact alias, curated clinical alias và RapidFuzz.
- [x] SQLite FTS5/BM25 với 159.591 alias row.
- [x] Phân tích cấu trúc thuốc: hoạt chất, brand, hàm lượng, dạng dùng và RxNorm TTY.
- [x] Kiểm tra candidate bắt buộc tồn tại trong KB.

Thống kê release:

| Artifact | Số lượng |
|---|---:|
| ICD-10 concepts | 12.542 |
| ICD aliases | 12.677 |
| ICD edges | 12.520 |
| RxNorm concepts | 55.869 |
| RxNorm aliases | 146.914 |
| RxNorm edges | 142.442 |
| FTS5 rows | 159.591 |

### 3.6. Ontology reasoning

- [x] Xây relation graph nội bộ giữa entity, assertion, candidate và cặp xét nghiệm–kết quả.
- [x] Rerank candidate bằng tín hiệu ontology/section.
- [x] Giữ graph ở nội bộ, không làm sai schema đầu ra.
- [ ] Chưa có ablation benchmark để định lượng riêng đóng góp của ontology.

### 3.7. Hybrid LLM cục bộ

- [x] Adapter gọi `llama.cpp` qua HTTP localhost.
- [x] Constrained JSON schema và prompt giới hạn năm loại entity.
- [x] Chunking có overlap, retry, split chunk lỗi và cache.
- [x] Span repair về đúng chuỗi nguồn và lọc span không hợp lý.
- [x] Script tải/chạy Qwen2.5-7B-Instruct GGUF Q4_K_M trên Windows/CUDA.
- [x] LLM chỉ trích xuất entity; normalization vẫn do KB quyết định.
- [ ] Chưa hoàn tất benchmark baseline/hybrid về F1, latency, VRAM và cache hit.

### 3.8. Dữ liệu và đánh giá

- [x] Hard-dev 50 record: 35 development + 15 regression locked.
- [x] Synthetic 1.000 record: 800 train + 200 dev, seed cố định.
- [x] Fixture input/gold để chạy end-to-end.
- [x] Evaluator đo precision, recall, F1, text score, assertion/candidate Jaccard và lỗi span.
- [x] Acceptance gates tùy chọn qua `--enforce_gates`.
- [ ] Hard-dev chưa được chuyên gia y khoa review độc lập.

### 3.9. CLI và vận hành

- [x] `infer.py`: inference batch và tạo ZIP tùy chọn.
- [x] `validate_outputs.py`: validate toàn bộ output.
- [x] `audit_outputs.py`: thống kê section/type/candidate và span.
- [x] `evaluate_hard_dev.py`: đánh giá regression.
- [x] `package_outputs.py`: kiểm tra đủ file và đóng gói.
- [x] `remap_outputs.py`: refinement/normalization lại output end-exclusive.
- [x] `build_kb.py` và `build_index.py`: kiểm tra tài nguyên release.

### 3.10. Chất lượng code và tài liệu

- [x] Dọn tooling release cũ, hard-code đường dẫn ngoài repo và script trùng trách nhiệm.
- [x] Loại dead import, silent parsing branch và `type: ignore` trong `src/`/`scripts`.
- [x] Sửa ký tự điều khiển trong regex nhận biết thuốc phối hợp và thêm regression test.
- [x] Toàn bộ CLI có argument parser đều import và hiển thị `--help` thành công.
- [x] Viết README runbook tiếng Việt và tài liệu giải pháp riêng.
- [ ] Chưa có CI tự động chạy test/lint/type-check trên mỗi pull request.

## 4. Baseline đo tại snapshot này

### 4.1. Regression trên hard-dev

Phép đo được chạy lại ngày 12/07/2026 với `configs/baseline.yaml`, hard-dev end-exclusive và cùng Python environment hiện tại.

| Chỉ số | Giá trị |
|---|---:|
| Record xử lý/validate | 50/50 |
| Thời gian CLI end-to-end tham khảo | 2,77 giây |
| Gold entities | 86 |
| Predicted entities | 83 |
| True positive / false positive / false negative | 80 / 3 / 6 |
| Entity precision | 0,9639 |
| Entity recall | 0,9302 |
| Entity F1 | 0,9467 |
| Text score | 0,9467 |
| Assertion Jaccard trên entity match | 1,0000 |
| Candidate Jaccard trên entity match | 1,0000 |
| Word-boundary violations | 0 |
| Same-type containments | 0 |

Diễn giải:

- Thời gian trên chỉ là phép đo một lần, gồm khởi động Python và nạp KB/index; chưa phải benchmark latency chuẩn hóa.
- Hard-dev nhỏ và được xây dựng trong cùng repository nên kết quả chỉ có giá trị regression nội bộ.
- Gold có trạng thái `machine_validated_pending_domain_review`.
- Assertion/candidate Jaccard chỉ tính trên entity khớp hoàn toàn, không thay thế precision/recall entity.
- Artifact cũ trong `outputs/debug_hard_dev` có thể dùng quy ước offset khác; không dùng trực tiếp để so với evaluator hiện tại.

### 4.2. Acceptance flow trên 100 hồ sơ

Luồng `infer -> validate -> audit -> package` đã được chạy lại trên toàn bộ `test_data/`:

| Kiểm tra | Kết quả |
|---|---:|
| Input đã xử lý/JSON đã ghi | 100/100 |
| Lỗi inference | 0 |
| File vượt qua validator | 100/100 |
| Tổng entity | 1.104 |
| Span errors | 0 |
| Same-type containments | 0 |
| Candidate coverage chẩn đoán | 139/144 (96,53%) |
| Candidate coverage thuốc | 153/153 (100%) |
| ZIP file count | 100 |
| Cấu trúc ZIP | Hợp lệ |

Kết quả trên xác nhận pipeline vận hành đầy đủ, nhưng chưa chứng minh độ chính xác trên 100 hồ sơ vì `test_data/` không có gold độc lập.

## 5. Strategic Recommendations: backlog và rủi ro

| Ưu tiên | Hạng mục | Lý do |
|---|---|---|
| P0 | Khóa một submission offset contract duy nhất | Tránh sai lệch một ký tự giữa inference, evaluator và artifact cũ |
| P0 | Domain review hard-dev | Loại rủi ro tối ưu theo nhãn do máy tạo |
| P0 | Chạy inference–validate–audit–package trên đủ 100 input trước release | Ngăn thiếu file, span lỗi và ZIP sai cấu trúc |
| P1 | Phân tích 3 FP và 6 FN hiện tại | Tăng recall có kiểm soát, không hy sinh precision |
| P1 | Đo candidate coverage riêng ICD/RxNorm | Phát hiện thực thể đúng nhưng normalization thiếu |
| P1 | Benchmark hybrid so với baseline | Xác định lợi ích LLM có bù latency/VRAM/cost-to-serve hay không |
| P1 | Thêm CI cho pytest, Ruff và mypy | Ngăn regression trong phát triển nhóm |
| P2 | Ablation ontology/exact/fuzzy/BM25 | Định lượng đóng góp của từng tầng retrieval |
| P2 | Chỉ triển khai `full` mode sau khi có gold đã review | Tránh xây NER/dense stack trên nhãn chưa đáng tin cậy |
| P2 | Quản trị model/output artifact | `models/` khoảng 6,5 GB và `outputs/` có hàng nghìn file cục bộ |

## 6. Kế hoạch tiếp theo

### Giai đoạn A — khóa baseline

1. Xác nhận quy ước offset chính thức từ đề bài và cố định trong release config.
2. Tái sinh hoặc loại artifact debug khác quy ước.
3. Review 15 regression record trước, sau đó 35 development record.
4. Lập error taxonomy cho 3 FP, 6 FN và các candidate bị thiếu.
5. Chạy acceptance gates trên đủ 100 input trước mỗi lần đóng gói.

### Giai đoạn B — đánh giá hybrid

1. Khóa phiên bản `llama.cpp`, checksum GGUF và tham số server.
2. Chạy baseline/hybrid trên cùng hard-dev và structured long-dev.
3. So sánh F1, latency p50/p95, VRAM, cache hit và chunk failure.
4. Chỉ bật LLM cho section hoặc record có bằng chứng cải thiện recall ròng.

### Giai đoạn C — mở rộng ML

1. Chỉ huấn luyện NER/assertion classifier sau khi có gold đã review.
2. So sánh exact, fuzzy, BM25, dense, cross-encoder và ontology bằng ablation.
3. Chọn cấu hình theo chất lượng, reliability, latency và cost-to-serve.
4. Đóng băng environment, data manifest, config và model checksum cho release.

## 7. Definition of Done cho release

- [x] 100 input tạo đúng 100 JSON, không thiếu và không thừa.
- [x] Mọi output vượt qua `validate_outputs.py`.
- [ ] Audit không có span error, word-boundary violation hoặc same-type containment.
- [x] Mọi candidate ICD/RxNorm được phát ra đều tồn tại trong KB release; coverage chẩn đoán còn 96,53%.
- [ ] Test, Ruff và mypy thành công trong environment sạch.
- [ ] Offset mode nhất quán với submission contract.
- [ ] Config, KB manifest, index manifest và model checksum được lưu cùng release.
- [x] ZIP mở lại có đúng cấu trúc `output/<record_id>.json`.
- [x] README đủ hướng dẫn một máy khác cài đặt và chạy baseline.
