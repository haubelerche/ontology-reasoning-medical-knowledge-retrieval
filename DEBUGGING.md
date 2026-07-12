# Điều tra và nâng chất lượng leaderboard

## 1. Context

Artifact v24 ban đầu có 1.961 entity và đạt khoảng 33 điểm. Baseline bảo thủ chỉ có
1.104 entity nhưng giảm xuống 23.09190, chứng minh việc giảm số entity hàng loạt làm
mất recall nghiêm trọng. Candidate recompute có kiểm soát sau đó đạt 34.32420 và trở
thành baseline leaderboard mới.

| Checkpoint | SHA-256 | Điểm | WER | J_assertion | J_candidates |
|---|---|---:|---:|---:|---:|
| v24 cũ | `e32381d...f838d` | ~33 | Không có breakdown lưu cục bộ | Không có | Không có |
| Baseline bảo thủ | `4c540c...fafc26` | 23.09190 | 76.7962 | 26.8885 | 20.1605 |
| Candidate recompute | `d4c1bd...595505` | 34.32420 | 64.3122 | 40.6015 | 28.5935 |

## 2. Problem Statement

Checkpoint 34.32420 vẫn mất nhiều điểm ở cả ba tầng. Candidate có phần điểm tiềm
năng lớn nhất, nhưng lỗi extraction ảnh hưởng đồng thời text, assertions và candidates.
Audit trực tiếp phát hiện metadata template bị xuất thành triệu chứng, boundary chứa
Markdown/delimiter, occurrence cùng text bị gán type không nhất quán, assertion scope
lan vào thuốc và candidate mapping chọn sai disease family hoặc RxNorm granularity.

Ontology reasoner hiện không tạo cải thiện đo được; ablation bật/tắt có delta final bằng
0 và logic scoring chưa sử dụng relations để phân biệt candidate. Vì vậy ontology được
giữ ngoài các probe submission cho đến khi có bằng chứng mới.

## 3. Technical Deep-Dive

Workflow remap đã được tách thành năm stage độc lập:

1. `boundary`: cắt Markdown và delimiter trình bày, cập nhật end-exclusive offset.
2. `suppression`: loại metadata, heading và diagnosis chung chung có độ tin cậy cao.
3. `type`: retype theo occurrence/section, tách compound diagnosis đã xác minh và cặp
   tên–giá trị xét nghiệm.
4. `assertion`: sửa negation, family và historical scope mà không đổi entity/candidate.
5. `candidate`: dùng `safe_recompute`, khóa semantic family và RxNorm granularity.

`remap_outputs.py` giờ bảo toàn candidates/assertions của source, nhận `--stages`, xuất
decision ledger JSONL và không hard-code record. `compare_outputs.py` phân biệt entity
thêm/xóa, boundary, type, assertion và candidate changes bằng full position/occurrence.

## 4. Probe 05 — Boundary cleanup

Probe 05 được sinh trực tiếp từ 100 JSON của checkpoint 34.32420:

```text
python scripts/remap_outputs.py \
  --config configs/hybrid.yaml \
  --input_dir test_data \
  --source_dir outputs/debug_33/remap_recompute \
  --output_dir outputs/debug_34/probe_05_boundary \
  --stages boundary \
  --decision_ledger outputs/debug_34/probe_05_boundary_ledger.jsonl
```

Kết quả diff contract:

| Chỉ số | Giá trị |
|---|---:|
| Boundary changes | 23 |
| Entity added/removed | 0 / 0 |
| Type changes | 0 |
| Assertion changes | 0 |
| Candidate changes | 0 |
| Validator | 100/100 |
| Span errors / containment | 0 / 0 |

ZIP được đóng gói hai lần với cùng SHA-256
`26D15B476E66C7E4B843671308DB84B029EE9A8D1C0EA2E5E8587CE7B83ACCC3`.
Root `output.zip` và `res/05_pending_boundary_cleanup_26d15b.zip` là hai bản sao
byte-level của artifact này.

## 5. Strategic Recommendations

Nộp checkpoint 05 và ghi lại đủ ba component. Chỉ promote nếu final score vượt
34.32420 và WER giảm. Sau đó tạo probe 06 suppression từ checkpoint tốt nhất. Assertion
và candidate probe chỉ được chạy khi entity set đã được khóa; checkpoint candidate v15
cũ không được nộp vì thay quá nhiều biến không có semantic verification.

## 6. Verification

- 69 test pass với pytest plugin autoload bị tắt để tránh plugin ngoài dự án.
- `compileall` pass.
- Probe 05 validator đạt 100/100.
- Diff contract không có thay đổi ngoài boundary.
- Deterministic package tạo cùng hash ở hai lần chạy.
