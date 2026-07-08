# Decisions & Assumptions

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Quyết định P0](#2-quyết-định-p0)
- [3. Quyết định P1](#3-quyết-định-p1)
- [4. Chính sách khi thiếu thông tin](#4-chính-sách-khi-thiếu-thông-tin)
  - [4.1. Không map được code](#41-không-map-được-code)
  - [4.2. Schema chính thức thay đổi](#42-schema-chính-thức-thay-đổi)
  - [4.3. Entity có nhiều assertion](#43-entity-có-nhiều-assertion)
- [5. Những việc không làm trong baseline](#5-những-việc-không-làm-trong-baseline)
- [6. Checklist khóa trước khi implement](#6-checklist-khóa-trước-khi-implement)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này khóa các quyết định có ảnh hưởng trực tiếp đến schema, offset, scoring và cách implement baseline. Khi có mâu thuẫn giữa tài liệu khác và tài liệu này, ưu tiên theo thứ tự:

```text
Đề bài chính thức / evaluator > product/04_OUTPUT_CONTRACT.md > 02_DECISIONS_AND_ASSUMPTIONS.md > các tài liệu còn lại
```

## 2. Quyết định P0

| ID | Quyết định | Giá trị áp dụng | Lý do |
|---|---|---|---|
| D-P0-01 | Internal offset convention | `end-exclusive` | Khớp convention Python, giảm lỗi khi slicing. |
| D-P0-02 | Final output `position` convention | `end-inclusive` | Đề mô tả index từ `0` đến `n - 1`; baseline mặc định xuất inclusive để giảm rủi ro. |
| D-P0-03 | Writer conversion | `[start, end_exclusive - 1]` | Cách duy nhất đổi internal sang final. |
| D-P0-04 | Final validator | `raw_text[start:end_inclusive + 1] == item["text"]` | Bắt lỗi offset trước khi nộp. |
| D-P0-05 | Patient information | Không output | Enum chính thức hiện chỉ có 5 type y khoa; thông tin bệnh nhân chỉ dùng làm context. |
| D-P0-06 | Relation output | Không output | Nếu schema không có field relation, thêm field sẽ gây rủi ro invalid JSON. |
| D-P0-07 | Relation graph | Có nhưng chỉ nội bộ | Dùng cho lab-result pairing, assertion trace, mapping reasoning, debug. |
| D-P0-08 | Field presence | Luôn có đủ `text`, `position`, `type`, `assertions`, `candidates` | Output thống nhất và dễ validate. |
| D-P0-09 | Candidate source | Chỉ từ KB | Không cho LLM hoặc model tạo mã ngoài KB. |

## 3. Quyết định P1

| ID | Quyết định | Giá trị áp dụng | Lý do |
|---|---|---|---|
| D-P1-01 | ICD candidate policy | Default top-3 | Cân bằng recall và nhiễu. |
| D-P1-02 | ICD experimental policy | Có thể thử top-5 trên dev set | Dùng nếu scoring thiên về contains-correct. |
| D-P1-03 | RxNorm candidate policy | Top-1 nếu exact name/ingredient/strength match; nếu mơ hồ top-3 | Thuốc có cấu trúc rõ, trả nhiều candidate dễ nhiễu. |
| D-P1-04 | Candidate order | `final_score` giảm dần, tie-break theo `code` tăng dần | Reproducible và hợp lý nếu evaluator xét thứ tự. |
| D-P1-05 | Ontology-aware reranking | Bắt buộc có trong full baseline | Dùng parent/child/chapter/TTY/ingredient/strength để rerank/prune. |
| D-P1-06 | Hard dev set | 30-50 câu tối thiểu | Dùng để tune threshold, top-k và scope assertion. |
| D-P1-07 | LLM role | Verifier/fallback có ràng buộc | Không dùng làm generator tự do cho final output. |

## 4. Chính sách khi thiếu thông tin

### 4.1. Không map được code

Nếu entity `CHẨN_ĐOÁN` hoặc `THUỐC` được phát hiện nhưng không có candidate đủ tin cậy:

```json
"candidates": []
```

Đồng thời ghi log nội bộ:

```text
NO_CANDIDATE
LOW_MAPPING_SCORE
CORRECT_NOT_RETRIEVED nếu có gold/dev label
```

Không được tự tạo mã placeholder.

### 4.2. Schema chính thức thay đổi

Nếu ban tổ chức công bố thêm field hoặc đổi convention:

- Không thay đổi internal span object nếu không cần.
- Chỉ cập nhật writer, validator và config.
- Ghi lại quyết định mới vào tài liệu này.

### 4.3. Entity có nhiều assertion

Cho phép multi-label assertion. Sort theo thứ tự cố định:

```text
isNegated -> isFamily -> isHistorical
```

Với cụm kiểu “tiền sử gia đình”, mặc định gán cả:

```text
isFamily, isHistorical
```

nếu entity thật sự thuộc tình trạng người nhà/họ hàng.

## 5. Những việc không làm trong baseline

- Không output thông tin bệnh nhân nếu chưa có enum chính thức.
- Không output relation field nếu chưa có schema chính thức.
- Không để LLM tạo mã ICD/RxNorm mới.
- Không dùng normalized text để ghi `text` output.
- Không tự động sửa raw text đầu vào trước khi tính offset.
- Không để validation fail nhưng vẫn package submission final.

## 6. Checklist khóa trước khi implement

- [ ] Config mặc định `internal_position_mode=end_exclusive`.
- [ ] Config mặc định `output_position_mode=end_inclusive`.
- [ ] Writer có unit test cho inclusive conversion.
- [ ] Validator final dùng inclusive slicing.
- [ ] Candidate order deterministic.
- [ ] Relation graph không rò rỉ vào JSON final.
- [ ] Patient info không rò rỉ vào JSON final.
- [ ] Hard dev set đã có ít nhất 30 câu.
