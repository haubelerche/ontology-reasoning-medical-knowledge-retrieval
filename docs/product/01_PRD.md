# Product Requirements Document: Clinical Concept Extraction & Normalization

## Mục lục

<!-- TOC:start -->
- [1. Tóm tắt sản phẩm](#1-tóm-tắt-sản-phẩm)
- [2. Vấn đề cần giải quyết](#2-vấn-đề-cần-giải-quyết)
- [3. Người dùng mục tiêu](#3-người-dùng-mục-tiêu)
- [4. Mục tiêu sản phẩm](#4-mục-tiêu-sản-phẩm)
  - [4.1. Mục tiêu bắt buộc](#41-mục-tiêu-bắt-buộc)
  - [4.2. Mục tiêu tối ưu điểm](#42-mục-tiêu-tối-ưu-điểm)
  - [4.3. Mục tiêu minh bạch](#43-mục-tiêu-minh-bạch)
- [4.4. Quyết định product đã khóa trước khi build](#44-quyết-định-product-đã-khóa-trước-khi-build)
- [5. Phạm vi trong sản phẩm](#5-phạm-vi-trong-sản-phẩm)
- [6. Non-goals](#6-non-goals)
- [7. Functional requirements](#7-functional-requirements)
  - [FR-01: Input reader](#fr-01-input-reader)
  - [FR-02: Preprocessing giữ offset](#fr-02-preprocessing-giữ-offset)
  - [FR-03: Entity candidate generation](#fr-03-entity-candidate-generation)
  - [FR-04: Entity typing](#fr-04-entity-typing)
  - [FR-05: Assertion detection](#fr-05-assertion-detection)
  - [FR-06: Candidate mapping](#fr-06-candidate-mapping)
  - [FR-07: Output writer](#fr-07-output-writer)
  - [FR-08: Validator](#fr-08-validator)
- [8. Non-functional requirements](#8-non-functional-requirements)
- [9. Success metrics](#9-success-metrics)
- [10. Product decisions đã khóa](#10-product-decisions-đã-khóa)
<!-- TOC:end -->

## 1. Tóm tắt sản phẩm

Sản phẩm là một hệ thống AI batch-processing nhận các file văn bản y khoa tự do và sinh file JSON chứa danh sách khái niệm y tế được phát hiện, loại khái niệm, vị trí trong văn bản, assertion ngữ cảnh và candidate mapping theo chuẩn tương ứng.

Mục tiêu trước mắt là đạt điểm cao trong vòng sơ loại, nhưng thiết kế cần đủ minh bạch để mở rộng thành nền tảng trích xuất dữ liệu lâm sàng từ hồ sơ phi cấu trúc.

## 2. Vấn đề cần giải quyết

Dữ liệu y khoa trong thực tế thường được nhập dưới dạng ghi chú tự do, không đồng nhất về cách viết, viết tắt, dấu câu, đơn vị và cấu trúc. Điều này làm dữ liệu khó liên thông, khó thống kê và khó dùng cho các ứng dụng AI downstream.

Hệ thống cần biến văn bản phi cấu trúc thành dữ liệu chuẩn hóa:

```text
Text lâm sàng tự do
  -> Entity y tế + type + offset
  -> Assertion/ngữ cảnh
  -> Candidate code chuẩn
  -> JSON đúng schema
```

## 3. Người dùng mục tiêu

| Vai trò | Nhu cầu |
|---|---|
| Đội thi/ML engineer | Có pipeline chính xác, dễ debug, dễ cải thiện điểm. |
| Data annotator/reviewer | Có guideline rõ để kiểm tra nhãn và lỗi. |
| Backend engineer | Có hợp đồng input/output rõ, xử lý batch ổn định. |
| Clinical domain reviewer | Có trace để hiểu vì sao hệ thống chọn entity/mã/assertion. |
| Product/PM | Có roadmap, tiêu chí thành công, phạm vi kiểm soát. |

## 4. Mục tiêu sản phẩm

### 4.1. Mục tiêu bắt buộc

- Đọc được thư mục input gồm nhiều file `.txt`.
- Sinh đúng một file `.json` tương ứng cho mỗi file `.txt`.
- Phát hiện đúng 5 loại entity:
  - `TRIỆU_CHỨNG`
  - `TÊN_XÉT_NGHIỆM`
  - `KẾT_QUẢ_XÉT_NGHIỆM`
  - `CHẨN_ĐOÁN`
  - `THUỐC`
- Trả đúng `text` và `position`.
- Gán assertion cho các type được phép.
- Trả candidate mapping cho `CHẨN_ĐOÁN` và `THUỐC`.
- Output JSON hợp lệ và qua validator nội bộ.

### 4.2. Mục tiêu tối ưu điểm

- Entity exact-match F1 cao.
- Giảm boundary error.
- Giảm nhầm type giữa triệu chứng/chẩn đoán và tên xét nghiệm/kết quả xét nghiệm.
- Candidate mapping có correct code trong top-k.
- Assertion chính xác cho negation, family, historical.
- Không output field ngoài schema nếu không được yêu cầu.

### 4.3. Mục tiêu minh bạch

- Mỗi entity có log nội bộ về nguồn phát hiện: rule, NER, dictionary, LLM fallback.
- Mỗi candidate mapping có điểm retrieval/rerank.
- Mỗi assertion có cue/scope hoặc classifier confidence.
- Có báo cáo error taxonomy để review.

## 4.4. Quyết định product đã khóa trước khi build

Các quyết định này có hiệu lực mặc định cho baseline và submission writer, trừ khi ban tổ chức công bố schema/evaluator trái ngược rõ ràng.

| Quyết định | Policy mặc định | Lý do |
|---|---|---|
| Output `position` | Ghi JSON theo `end-inclusive`: `text == raw_text[start:end+1]`. | Đề mô tả index từ `0` đến `n - 1`, nên `end-inclusive` là lựa chọn an toàn hơn cho output. |
| Offset nội bộ | Dùng `end-exclusive`: `text == raw_text[start:end]`. | Đồng bộ với Python slicing, giảm lỗi khi xử lý chuỗi. |
| Thông tin bệnh nhân | Không output nếu enum chính thức chỉ có 5 type. | Tránh type ngoài schema và false positive. |
| Relation output | Không output field `relations` nếu schema chính thức không yêu cầu. | Relation graph là cơ chế reasoning nội bộ, không phải contract nộp bài. |
| Candidate order | Sort theo `final_score` giảm dần, tie-break theo `code` tăng dần. | Reproducible và hỗ trợ evaluator nếu có xét thứ tự. |
| Candidate top-k | ICD mặc định top-3, cho phép top-5 khi hard dev set cho thấy cần recall; RxNorm top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ. | ICD có độ đặc hiệu mơ hồ hơn, RxNorm thường có cấu trúc rõ hơn. |
| LLM | Chỉ verifier/reranker có ràng buộc candidate/schema. | Không để LLM bịa mã, offset hoặc field. |

## 5. Phạm vi trong sản phẩm

| Nhóm chức năng | Trong phạm vi? | Ghi chú |
|---|---:|---|
| Batch inference từ `.txt` sang `.json` | Có | Bắt buộc. |
| Entity extraction | Có | 5 type theo đề. |
| ICD/RxNorm candidate mapping | Có | Chỉ cho chẩn đoán và thuốc. |
| Assertion detection | Có | `isNegated`, `isFamily`, `isHistorical`. |
| Relation graph nội bộ | Có | Dùng để debug/logic/ontology-aware reasoning; không output nếu schema không có field relation. |
| UI annotation | Tùy chọn | Dùng Label Studio nếu cần review. |
| API online realtime | Không bắt buộc | Có thể làm sau. |
| Chuẩn hóa xét nghiệm theo LOINC | Ngoài phạm vi | Đề không yêu cầu. |
| Sinh báo cáo y khoa cho bác sĩ | Ngoài phạm vi | Không phục vụ vòng sơ loại. |

## 6. Non-goals

- Không chẩn đoán bệnh mới cho bệnh nhân.
- Không đưa lời khuyên điều trị.
- Không tự tạo mã chuẩn không tồn tại trong KB.
- Không lưu/truyền dữ liệu ra dịch vụ ngoài nếu không được phép.
- Không dùng LLM để quyết định offset cuối cùng mà không qua alignment/validator.

## 7. Functional requirements

### FR-01: Input reader

- Đọc toàn bộ file `.txt` trong folder input.
- Giữ nguyên encoding và text gốc.
- Gán `record_id` từ tên file.

### FR-02: Preprocessing giữ offset

- Chuẩn hóa một bản phụ để matching.
- Không thay đổi bản text gốc dùng để tính `position`.
- Có `char_map` từ bản normalized về bản gốc nếu cần.

### FR-03: Entity candidate generation

- Chạy rule/dictionary/parser.
- Chạy NER model.
- Chạy LLM fallback nếu cấu hình bật.
- Hợp nhất candidate theo overlap và confidence.

### FR-04: Entity typing

- Gán type thuộc enum hợp lệ.
- Resolve conflict khi nhiều extractor đưa type khác nhau.

### FR-05: Assertion detection

- Áp dụng cho `TRIỆU_CHỨNG`, `CHẨN_ĐOÁN`, `THUỐC`.
- Không áp dụng cho `TÊN_XÉT_NGHIỆM`, `KẾT_QUẢ_XÉT_NGHIỆM` nếu schema không yêu cầu.

### FR-06: Candidate mapping

- `CHẨN_ĐOÁN` -> danh sách mã ICD.
- `THUỐC` -> danh sách mã RxNorm.
- Không có `candidates` cho type khác hoặc để list rỗng theo contract.

### FR-07: Output writer

- Ghi JSON list dictionary.
- File output có tên tương ứng với input.
- Sort entity theo vị trí xuất hiện.
- Internal span dùng `end-exclusive`; final JSON mặc định xuất `end-inclusive`.
- Không output thông tin bệnh nhân hoặc relations nếu schema chính thức không có field/type tương ứng.

### FR-08: Validator

- Kiểm tra JSON parse được.
- Kiểm tra field bắt buộc.
- Kiểm tra offset khớp text gốc theo final convention `end-inclusive`.
- Kiểm tra type/assertion/candidate hợp lệ.
- Kiểm tra candidate code tồn tại trong KB.
- Kiểm tra không có field ngoài schema ở strict mode.

## 8. Non-functional requirements

| Thuộc tính | Yêu cầu |
|---|---|
| Reproducibility | Cùng input/config/model phải sinh cùng output. |
| Explainability | Có log nội bộ cho quyết định quan trọng. |
| Robustness | Chịu được lỗi dấu câu, viết tắt, format xét nghiệm lạ. |
| Performance | Xử lý 100 records trong thời gian hợp lý trên máy thi. |
| Maintainability | Rule, alias, threshold nằm trong config/data file, không hardcode sâu. |
| Portability | Chạy được qua Docker hoặc environment setup rõ ràng. |

## 9. Success metrics

| Metric | Mục tiêu |
|---|---|
| JSON validity | 100% output parse được. |
| Offset round-trip | 100% entity output khớp substring. |
| Entity F1 | Tối đa hóa theo evaluator. |
| Assertion accuracy/F1 | Tối đa hóa cho 3 assertion. |
| Candidate Recall@k | Candidate đúng nằm trong top-k nhiều nhất có thể. |
| Candidate precision | Không trả quá nhiều mã không liên quan. |
| Runtime stability | Không crash trên bất kỳ file test nào. |

## 10. Product decisions đã khóa

| Chủ đề | Quyết định baseline | Ghi chú |
|---|---|---|
| `position` final | `end-inclusive` | Internal vẫn dùng `end-exclusive`. |
| Patient info | Không output | Chỉ dùng làm context nếu enum chính thức vẫn chỉ có 5 type. |
| Relation output | Không output | Relation graph chỉ dùng nội bộ. |
| Assertion order | Sort cố định | `isNegated -> isFamily -> isHistorical`. |
| ICD candidates | Default top-3 | Có thể thử top-5 trên hard dev set. |
| RxNorm candidates | Top-1 nếu exact structured match, tối đa top-3 nếu mơ hồ | Ưu tiên precision. |
| LLM/API ngoài | Optional theo quy định/runtime | Không phải thành phần bắt buộc của baseline. |
| Alias enrichment | Được phép nếu nguồn/phiên bản được ghi log | Alias chưa chắc chắn cần review. |

Các quyết định này được ghi chi tiết trong `02_DECISIONS_AND_ASSUMPTIONS.md` và `product/04_OUTPUT_CONTRACT.md`.
