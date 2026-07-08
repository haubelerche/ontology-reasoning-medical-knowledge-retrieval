# Data & Knowledge Base Design

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Nguồn dữ liệu chính](#2-nguồn-dữ-liệu-chính)
- [3. Data model cho ICD KB](#3-data-model-cho-icd-kb)
- [4. Data model cho RxNorm KB](#4-data-model-cho-rxnorm-kb)
- [5. Text normalization strategy](#5-text-normalization-strategy)
- [6. Alias generation](#6-alias-generation)
  - [6.1. Alias chung](#61-alias-chung)
  - [6.2. Alias ICD](#62-alias-icd)
  - [6.3. Alias RxNorm](#63-alias-rxnorm)
- [7. Synthetic data generation](#7-synthetic-data-generation)
  - [7.1. Nguyên tắc](#71-nguyên-tắc)
  - [7.2. Template entity cơ bản](#72-template-entity-cơ-bản)
  - [7.3. Template assertion](#73-template-assertion)
  - [7.4. Template hard cases](#74-template-hard-cases)
- [8. Hard dev set bắt buộc](#8-hard-dev-set-bắt-buộc)
- [9. Dataset splits](#9-dataset-splits)
- [10. Data validation](#10-data-validation)
- [11. Versioning](#11-versioning)
- [12. Assumptions đã khóa](#12-assumptions-đã-khóa)
<!-- TOC:end -->

## 1. Mục tiêu

Thiết kế dữ liệu và knowledge base quyết định trực tiếp chất lượng entity normalization. Tài liệu này mô tả cách ingest ICD/RxNorm, tạo alias, tạo synthetic data và quản lý version dữ liệu.

## 2. Nguồn dữ liệu chính

| Nguồn | Vai trò |
|---|---|
| Input `.txt` test | Văn bản cần xử lý. |
| ICD KB | Mapping cho `CHẨN_ĐOÁN`. |
| RxNorm KB | Mapping cho `THUỐC`. |
| Alias tự tạo | Tăng recall retrieval/matching. |
| Synthetic data | Train/tune NER, assertion, reranker. |
| Dev set nội bộ | Đánh giá và tune threshold/top-k. |
| Ontology graph tables | Lưu quan hệ cha-con, alias, ingredient/strength/dose form. |

## 3. Data model cho ICD KB

Bảng `icd_concepts`:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `code` | string | Mã ICD. |
| `canonical_name` | string | Tên chuẩn. |
| `vi_name` | string/null | Tên tiếng Việt nếu có. |
| `en_name` | string/null | Tên tiếng Anh nếu có. |
| `parent_code` | string/null | Mã cha nếu có. |
| `chapter` | string/null | Nhóm/chapter. |
| `description` | string/null | Mô tả bổ sung. |
| `active` | bool | Có dùng cho mapping hay không. |

Bảng `icd_aliases`:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `code` | string | Mã ICD. |
| `alias` | string | Biến thể tên. |
| `alias_norm` | string | Alias đã normalize. |
| `source` | string | Nguồn alias: official, generated, manual, llm_suggested_reviewed. |
| `confidence` | float | Độ tin cậy alias. |

Bảng `icd_edges` phục vụ ontology-aware reasoning:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `source_code` | string | Mã nguồn. |
| `target_code` | string | Mã đích. |
| `edge_type` | string | `HAS_PARENT_CODE`, `IN_CHAPTER`, `SIBLING_OF`, `ALIAS_OF`. |
| `confidence` | float | Độ tin cậy edge. |
| `source` | string | official/generated/manual. |

## 4. Data model cho RxNorm KB

Bảng `rxnorm_concepts`:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `rxcui` | string | Mã RxNorm/RxCUI. |
| `name` | string | Tên concept. |
| `tty` | string/null | Term type nếu có. |
| `ingredient` | string/null | Hoạt chất. |
| `brand` | string/null | Tên thương mại nếu có. |
| `strength` | string/null | Hàm lượng/nồng độ. |
| `dose_form` | string/null | Dạng dùng. |
| `route` | string/null | Đường dùng nếu có. |
| `active` | bool | Có dùng cho mapping hay không. |

Bảng `rxnorm_aliases`:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `rxcui` | string | Mã RxNorm. |
| `alias` | string | Biến thể tên thuốc. |
| `alias_norm` | string | Alias normalize. |
| `ingredient_norm` | string/null | Hoạt chất normalize. |
| `strength_norm` | string/null | Strength normalize. |
| `source` | string | official/generated/manual. |

Bảng `rxnorm_edges` phục vụ ontology-aware reasoning:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `source_rxcui` | string | RxCUI nguồn. |
| `target_value` | string | Giá trị đích hoặc node thuộc tính. |
| `edge_type` | string | `HAS_INGREDIENT`, `HAS_STRENGTH`, `HAS_DOSE_FORM`, `HAS_BRAND`, `HAS_ROUTE`, `TTY_IS`. |
| `confidence` | float | Độ tin cậy edge. |
| `source` | string | official/generated/manual. |

## 5. Text normalization strategy

Tạo function normalize dùng chung:

```python
def normalize_for_match(text: str) -> str:
    text = unicode_normalize(text)
    text = text.lower()
    text = normalize_punctuation(text)
    text = normalize_spaces(text)
    text = normalize_units(text)
    return text
```

Tùy use case có thể thêm:

```python
def remove_vietnamese_diacritics(text: str) -> str:
    ...
```

Không dùng normalized text để output `text` hoặc tính offset cuối.

## 6. Alias generation

### 6.1. Alias chung

Với mỗi canonical name:

- lowercase;
- không dấu;
- bỏ/chuẩn hóa dấu gạch ngang;
- bỏ/chuẩn hóa ngoặc;
- chuẩn hóa khoảng trắng;
- biến thể viết tắt nếu có;
- biến thể tiếng Việt/tiếng Anh nếu có.

### 6.2. Alias ICD

Nguồn alias:

- tên chính thức từ KB;
- tên dịch nếu có;
- tên rút gọn;
- biến thể không dấu;
- biến thể có/không có tiền tố chung như “bệnh”, “hội chứng”, “rối loạn” nếu hợp lý;
- alias do domain reviewer duyệt.

Không thêm alias mơ hồ chưa được review vì có thể tăng false positive.

### 6.3. Alias RxNorm

Nguồn alias:

- tên chính thức;
- ingredient;
- brand;
- ingredient + strength;
- brand + strength;
- biến thể đơn vị;
- biến thể dấu phẩy/chấm thập phân;
- biến thể viết hoa/thường.

## 7. Synthetic data generation

### 7.1. Nguyên tắc

- Tạo câu bằng template có marker.
- Tính offset từ marker, không để LLM tính offset.
- Sinh đủ case cho từng type và assertion.
- Review một phần synthetic để giảm label noise.

### 7.2. Template entity cơ bản

```text
Bệnh nhân có <SYM>[TRIỆU_CHỨNG]</SYM>.
Chẩn đoán: <DX>[CHẨN_ĐOÁN]</DX>.
Điều trị bằng <DRUG>[THUỐC]</DRUG>.
Xét nghiệm <LAB>[TÊN_XÉT_NGHIỆM]</LAB>: <RES>[KẾT_QUẢ]</RES>.
```

### 7.3. Template assertion

```text
Bệnh nhân không <SYM>[TRIỆU_CHỨNG]</SYM>.
Người nhà bệnh nhân có <DX>[CHẨN_ĐOÁN]</DX>.
Bệnh nhân có tiền sử <DX>[CHẨN_ĐOÁN]</DX>.
Bệnh nhân từng dùng <DRUG>[THUỐC]</DRUG>.
```

### 7.4. Template hard cases

```text
Bệnh nhân không <SYM>[TRIỆU_CHỨNG_A]</SYM>, còn <SYM>[TRIỆU_CHỨNG_B]</SYM>.
Gia đình đưa bệnh nhân vào viện vì <SYM>[TRIỆU_CHỨNG]</SYM>.
Tiền sử gia đình có <DX>[CHẨN_ĐOÁN]</DX>.
Bệnh nhân đang dùng <DRUG>[THUỐC]</DRUG>, trước đây từng dùng <DRUG>[THUỐC_KHÁC]</DRUG>.
```

## 8. Hard dev set bắt buộc

Vì test chỉ có số lượng nhỏ và không có gold label công khai, cần tạo hard dev set thủ công 30-50 câu để tune threshold/top-k. Hard dev set nên lưu ở dạng JSONL có raw text và entity gold theo cùng schema nội bộ.

Hard dev set phải bao phủ:

- offset với dấu ngoặc, dấu gạch ngang, dấu hai chấm, xuống dòng;
- triệu chứng/chẩn đoán dễ nhầm type;
- xét nghiệm nhiều cặp tên-kết quả trên cùng câu;
- phủ định có cue đảo chiều;
- family cue thật và family cue giả;
- historical medication vs current medication;
- `tiền sử gia đình` để kiểm tra multi-assertion;
- ICD candidate cha/con/sibling;
- RxNorm same ingredient nhưng khác strength/dose form.

Không tune trực tiếp theo cảm tính trên 100 test records nếu không có nhãn.

## 9. Dataset splits

Nếu có dữ liệu gán nhãn nội bộ:

```text
train: 70-80%
dev: 10-15%
test_internal: 10-15%
```

Nếu chỉ có synthetic:

- Tạo dev synthetic riêng với template khác train.
- Tạo hard-case set thủ công để đánh giá assertion/scope.
- Không tune quá mức trên 100 test record nếu không có nhãn.

## 10. Data validation

Kiểm tra synthetic/gold data:

- Marker hợp lệ.
- Offset khớp text sau khi xóa marker.
- Type hợp lệ.
- Assertion hợp lệ.
- Candidate code tồn tại.
- Không có span rỗng.
- Không có overlap bất thường nếu guideline không cho phép.

## 11. Versioning

Mỗi artifact dữ liệu cần version:

```text
kb_icd_vYYYYMMDD.parquet
kb_rxnorm_vYYYYMMDD.parquet
aliases_icd_vYYYYMMDD.csv
aliases_rxnorm_vYYYYMMDD.csv
synthetic_ner_v001.jsonl
synthetic_assertion_v001.jsonl
```

Log metadata:

```yaml
data_version: synthetic_ner_v003
kb_version: kb_v20260708
alias_version: alias_v004
created_by: data_team
created_at: 2026-07-08
notes: "Added hard negation and family history cases"
```

## 12. Assumptions đã khóa

- KB chính thức của BTC là nguồn code hợp lệ cuối cùng.
- Alias enrichment được phép nếu lưu nguồn/version và không tạo mã mới.
- Candidate mapping trong baseline dùng ICD top-3 và RxNorm top-1 đến top-3.
- Ontology fields thiếu thì pipeline fallback về lexical/fuzzy/BM25, nhưng phải log `ONTOLOGY_FEATURE_MISSING`.
- Deprecated/inactive code chỉ dùng nếu KB chính thức đánh dấu vẫn hợp lệ cho đề.
