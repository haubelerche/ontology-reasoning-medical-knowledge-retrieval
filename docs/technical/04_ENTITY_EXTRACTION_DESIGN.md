# Entity Extraction Design

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Chiến lược tổng thể](#2-chiến-lược-tổng-thể)
- [3. Extractor theo từng type](#3-extractor-theo-từng-type)
  - [3.1. `THUỐC`](#31-thuốc)
  - [3.2. `TÊN_XÉT_NGHIỆM` và `KẾT_QUẢ_XÉT_NGHIỆM`](#32-tênxétnghiệm-và-kếtquảxétnghiệm)
  - [3.3. `CHẨN_ĐOÁN`](#33-chẩnđoán)
  - [3.4. `TRIỆU_CHỨNG`](#34-triệuchứng)
- [4. NER model design](#4-ner-model-design)
  - [4.1. Input](#41-input)
  - [4.2. Labels](#42-labels)
  - [4.3. Postprocess NER](#43-postprocess-ner)
- [5. Span alignment](#5-span-alignment)
- [6. Merge logic](#6-merge-logic)
  - [6.1. Deduplicate](#61-deduplicate)
  - [6.2. Overlap cùng type](#62-overlap-cùng-type)
  - [6.3. Overlap khác type](#63-overlap-khác-type)
- [7. Confidence scoring](#7-confidence-scoring)
- [8. LLM fallback design](#8-llm-fallback-design)
- [9. Unit tests cần có](#9-unit-tests-cần-có)
- [10. Boundary policy đã khóa](#10-boundary-policy-đã-khóa)
<!-- TOC:end -->

## 1. Mục tiêu

Entity extraction cần phát hiện đúng span, type và offset của 5 loại entity. Đây là bước nền tảng; mapping và assertion chỉ tốt khi entity đúng.

## 2. Chiến lược tổng thể

Dùng ensemble nhiều nguồn:

```text
Rule/regex parser
+ Dictionary matcher
+ NER model
+ Optional LLM fallback
-> Span alignment
-> Merge/type resolver
```

Không phụ thuộc một mô hình duy nhất.

## 3. Extractor theo từng type

### 3.1. `THUỐC`

Ưu tiên rule/dictionary vì thuốc có KB chuẩn và pattern strength rõ.

Nguồn detect:

- RxNorm alias exact/fuzzy.
- Ingredient/brand alias.
- Pattern tên + strength/unit.
- Cue điều trị/dùng/uống/tiêm/sử dụng.

Pattern ví dụ dạng tổng quát:

```regex
(?P<drug>[A-Za-zÀ-ỹ0-9][A-Za-zÀ-ỹ0-9\- ]+?)\s+(?P<strength>\d+[\.,]?\d*\s*(mg|g|mcg|iu|ml|mg/ml|%))
```

Cần tune để tránh match quá tham.

### 3.2. `TÊN_XÉT_NGHIỆM` và `KẾT_QUẢ_XÉT_NGHIỆM`

Ưu tiên parser.

Pattern chính:

```text
TEST_NAME: VALUE;
TEST_NAME VALUE UNIT
TEST_NAME (description): VALUE
```

Luồng xử lý:

1. Tìm dấu phân cách `:`, `=`, newline, `;`.
2. Phía trái là candidate lab name nếu giống lab pattern.
3. Phía phải là candidate result nếu là số/unit/định tính.
4. Tách span chính xác, bỏ dấu phân cách.

### 3.3. `CHẨN_ĐOÁN`

Dùng kết hợp:

- ICD alias dictionary.
- Cue chẩn đoán/kết luận/theo dõi/nghi ngờ.
- NER model.
- Type resolver để phân biệt với triệu chứng.

Không nhận các cụm quá chung như “bệnh vài ngày” nếu không phải concept chuẩn.

### 3.4. `TRIỆU_CHỨNG`

Dùng kết hợp:

- Symptom dictionary.
- Pattern triệu chứng + vị trí/tính chất/mức độ.
- NER model.
- Cue lâm sàng: “vào viện vì”, “than”, “có biểu hiện”.

Cần ưu tiên span đầy đủ:

```text
[triệu chứng + vị trí]
[triệu chứng + tính chất]
```

## 4. NER model design

### 4.1. Input

Text segment hoặc toàn record, tùy độ dài.

Nếu record dài, nên split thành segment có overlap:

```text
max_length: 256-512 tokens
overlap: 32-64 tokens
```

### 4.2. Labels

BIO nếu dùng token classification:

```text
B-TRIỆU_CHỨNG / I-TRIỆU_CHỨNG
B-TÊN_XÉT_NGHIỆM / I-TÊN_XÉT_NGHIỆM
B-KẾT_QUẢ_XÉT_NGHIỆM / I-KẾT_QUẢ_XÉT_NGHIỆM
B-CHẨN_ĐOÁN / I-CHẨN_ĐOÁN
B-THUỐC / I-THUỐC
O
```

Nếu dùng span-based model, label trực tiếp cho span.

### 4.3. Postprocess NER

- Convert token span về char span.
- Expand/trim boundary theo rule.
- Loại span quá ngắn/rỗng.
- Loại span có ký tự chỉ punctuation.
- Align lại với raw text.

## 5. Span alignment

LLM/fuzzy/dictionary có thể trả `text` mà chưa có offset. Cần align:

1. Exact substring search trong raw text.
2. Nếu nhiều match, chọn match gần segment gốc.
3. Nếu exact fail, dùng normalized exact + char map.
4. Nếu vẫn fail, dùng fuzzy alignment với ngưỡng cao.
5. Nếu không đủ tin cậy, loại candidate.

Không output entity nếu không align được.

## 6. Merge logic

### 6.1. Deduplicate

Dedup theo:

```text
(start, end, type)
```

Gộp sources/confidence.

### 6.2. Overlap cùng type

Priority:

1. Span có source high-precision rule nếu đúng pattern.
2. Span dài hơn nếu bao gồm modifier y khoa.
3. Confidence cao hơn.
4. Span không chứa cue ngoài entity.

### 6.3. Overlap khác type

Ví dụ conflict:

- lab name vs result;
- symptom vs diagnosis;
- drug vs lab/result.

Resolver dùng:

- cue context;
- dictionary source;
- type priority theo pattern;
- classifier confidence.

## 7. Confidence scoring

Mỗi candidate nên có score:

```text
rule exact dictionary: 0.90-0.99
regex lab parser: 0.85-0.98
NER: model probability
LLM fallback: 0.50-0.80 sau alignment
fuzzy match: tùy ratio
```

Score cuối có thể là weighted max hoặc ensemble vote.

## 8. LLM fallback design

Chỉ chạy trên segment low-recall hoặc case khó.

Prompt phải yêu cầu:

- Trả text y nguyên xuất hiện trong input.
- Chỉ chọn type trong enum.
- Không trả offset.
- Không trả mã.

Sau đó hệ thống tự align và validate.

## 9. Unit tests cần có

- Tách lab name/result bằng dấu `:`.
- Tách nhiều result trong cùng dòng.
- Longest match thuốc có strength.
- Không nhận “thuốc” chung chung.
- Không nhận “bệnh” chung chung.
- Offset đúng sau Unicode normalization.
- Merge overlap triệu chứng dài/ngắn.

## 10. Boundary policy đã khóa

- Không output cụm xét nghiệm tổng quát nếu nó chỉ là ngữ cảnh và không có tên test/result cụ thể đi kèm. Ưu tiên các tên xét nghiệm cấu trúc xuất hiện cạnh kết quả.
- Với span chẩn đoán dạng “bệnh [concept]”, giữ cả tiền tố “bệnh” nếu nó là một phần tự nhiên của mention liên tục và phù hợp phong cách ví dụ đề bài; tuyệt đối không output từ “bệnh” chung chung trong câu như “bị bệnh 1 tuần”.
- Nếu cùng một entity concept lặp lại nhiều lần ở các vị trí khác nhau, output từng mention theo vị trí vì bài yêu cầu phát hiện khái niệm xuất hiện trong text.
- Internal span vẫn dùng end-exclusive; writer final convert sang end-inclusive.

