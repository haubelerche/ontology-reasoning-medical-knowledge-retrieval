# Output Contract

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Input contract](#2-input-contract)
- [3. Output contract](#3-output-contract)
- [4. Field definitions](#4-field-definitions)
  - [4.1. `text`](#41-text)
  - [4.2. `position`](#42-position)
  - [4.3. `type`](#43-type)
  - [4.4. `assertions`](#44-assertions)
  - [4.5. `candidates`](#45-candidates)
- [5. Relation output policy](#5-relation-output-policy)
- [6. Internal entity object](#6-internal-entity-object)
- [7. Sorting and deduplication](#7-sorting-and-deduplication)
- [8. Conflict resolution rules](#8-conflict-resolution-rules)
- [9. Validator requirements](#9-validator-requirements)
- [10. Example with placeholders](#10-example-with-placeholders)
- [11. Final writer pseudocode](#11-final-writer-pseudocode)
- [12. Final validation pseudocode](#12-final-validation-pseudocode)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này định nghĩa hợp đồng input/output để backend, ML và QA thống nhất. Đây là tài liệu quan trọng nhất để tránh lỗi nộp bài do JSON sai schema, sai offset hoặc field không hợp lệ.

## 2. Input contract

Input của mỗi record là một file `.txt` chứa văn bản y khoa tự do.

Quy ước:

```text
test/
└── input/
    ├── 1.txt
    ├── 2.txt
    └── ...
```

Yêu cầu khi đọc input:

- Giữ nguyên nội dung text gốc trong `Record.text`.
- Không strip toàn bộ file trước khi tính offset nếu strip làm thay đổi index.
- Đọc UTF-8.
- Không sửa dấu câu, Unicode, xuống dòng hoặc khoảng trắng trong raw text dùng cho offset.
- Các bản normalized chỉ dùng cho matching/retrieval, không dùng để ghi output.

## 3. Output contract

Với mỗi file input `N.txt`, sinh file output `N.json` tương ứng.

Mỗi file JSON là một list dictionary:

```json
[
  {
    "text": "...",
    "position": [0, 10],
    "type": "TRIỆU_CHỨNG",
    "assertions": [],
    "candidates": []
  }
]
```

Final output **không thêm field ngoài 5 field trên** nếu schema chính thức không yêu cầu.

## 4. Field definitions

### 4.1. `text`

Kiểu dữ liệu: string.

Yêu cầu:

- Là cụm từ xuất hiện nguyên văn trong input.
- Giữ nguyên chính tả, dấu, viết hoa/thường như input.
- Không normalize trong output.
- Không tự sửa lỗi chính tả ở output.

### 4.2. `position`

Kiểu dữ liệu: list gồm 2 số nguyên.

```json
"position": [start, end]
```

Quyết định baseline:

```text
Final JSON dùng end-inclusive.
```

Nghĩa là:

```python
item["text"] == raw_text[start:end + 1]
```

Ràng buộc:

- `start >= 0`.
- `end >= start`.
- `end < len(raw_text)`.
- `raw_text[start:end + 1] == item["text"]`.

Quy ước triển khai nội bộ:

```python
internal_start = start
internal_end = end_exclusive
internal_text = raw_text[internal_start:internal_end]
```

Writer final chuyển:

```python
output_position = [internal_start, internal_end - 1]
```

Nếu sau này evaluator chính thức xác nhận `end-exclusive`, chỉ đổi writer/validator bằng config; không đổi object nội bộ.

### 4.3. `type`

Enum hợp lệ:

```text
TRIỆU_CHỨNG
TÊN_XÉT_NGHIỆM
KẾT_QUẢ_XÉT_NGHIỆM
CHẨN_ĐOÁN
THUỐC
```

Không output type khác nếu đề không cho phép.

Thông tin bệnh nhân như tên, tuổi, giới tính, địa chỉ, số điện thoại:

```text
Không output trong baseline nếu enum chính thức vẫn chỉ có 5 type trên.
```

Các thông tin này chỉ được dùng làm ngữ cảnh nội bộ, ví dụ phân biệt bệnh nhân với người nhà.

### 4.4. `assertions`

Kiểu dữ liệu: list string.

Giá trị hợp lệ:

```text
isNegated
isFamily
isHistorical
```

Quy tắc:

- Chỉ áp dụng cho `TRIỆU_CHỨNG`, `CHẨN_ĐOÁN`, `THUỐC`.
- Với `TÊN_XÉT_NGHIỆM` và `KẾT_QUẢ_XÉT_NGHIỆM`, để list rỗng.
- Không lặp lại cùng assertion.
- Cho phép nhiều assertion trên cùng entity.
- Sort theo thứ tự cố định để reproducible:

```text
isNegated -> isFamily -> isHistorical
```

Ví dụ chính sách:

| Ngữ cảnh | Assertion |
|---|---|
| Không/chưa/không ghi nhận entity | `isNegated` |
| Entity thuộc bố/mẹ/người nhà/gia đình | `isFamily` |
| Entity thuộc tiền sử/trước đây/đã từng | `isHistorical` |
| Entity trong “tiền sử gia đình” | `isFamily`, `isHistorical` |
| Kết quả xét nghiệm “âm tính” | Không gán assertion vì type là `KẾT_QUẢ_XÉT_NGHIỆM` |

### 4.5. `candidates`

Kiểu dữ liệu: list string.

Quy tắc:

- `CHẨN_ĐOÁN`: mã ICD từ ICD KB.
- `THUỐC`: mã RxNorm/RxCUI từ RxNorm KB.
- Type khác: list rỗng.
- Mã phải tồn tại trong KB được dùng.
- Không có duplicate.
- Sort theo `final_score` giảm dần; nếu bằng điểm, sort theo `code` tăng dần để reproducible.

Chính sách top-k mặc định:

| Type | Policy |
|---|---|
| `CHẨN_ĐOÁN` | Default top-3; có thể thử top-5 trên hard dev set nếu evaluator thiên về recall. |
| `THUỐC` | Top-1 nếu exact structured match; nếu mơ hồ thì tối đa top-3. |
| Type khác | `[]` |

Không tăng top-k chỉ để “trông đầy đủ hơn”. Mọi thay đổi top-k phải dựa trên hard dev set hoặc evidence từ sample/evaluator.

Nếu không có candidate đủ tin cậy:

```json
"candidates": []
```

Không output mã placeholder, mã ngoài KB hoặc mã do LLM tự sinh.

## 5. Relation output policy

Baseline không output field `relations` nếu schema chính thức không có field này.

Relation graph vẫn được xây nội bộ để hỗ trợ:

- liên kết `TÊN_XÉT_NGHIỆM -> KẾT_QUẢ_XÉT_NGHIỆM`;
- gán `HAS_ASSERTION`;
- truy vết `MAPPED_TO`;
- ontology-aware reranking;
- debug và explainability.

Các relation nội bộ chỉ ghi vào debug log, không ghi vào JSON final.

## 6. Internal entity object

Trong code nội bộ có thể dùng object giàu thông tin hơn:

```python
class InternalEntity:
    text: str
    start: int
    end: int  # end-exclusive internally
    type: str
    assertions: list[str]
    candidates: list[str]
    confidence: float
    source: list[str]
    evidence: dict
```

Output nộp chỉ chứa field trong schema chính thức.

## 7. Sorting and deduplication

Trước khi ghi JSON:

1. Deduplicate theo `(start, end, type, text)` trên internal span.
2. Nếu hai entity overlap cùng type, dùng conflict resolver.
3. Sort entity theo:

```text
start ASC, end ASC, type ASC
```

Sau khi convert sang inclusive position, thứ tự vẫn phải giữ nguyên.

## 8. Conflict resolution rules

| Conflict | Cách xử lý khuyến nghị |
|---|---|
| Cùng span, khác type | Dùng priority theo cue/context/model confidence. |
| Overlap cùng type | Giữ span dài hơn nếu span dài là entity tự nhiên. |
| Thuốc có/không có strength overlap | Giữ span có strength. |
| Tên xét nghiệm overlap với kết quả | Tách theo dấu phân cách. |
| Chẩn đoán và triệu chứng overlap | Dựa vào cue `chẩn đoán`, `theo dõi`, `triệu chứng`, context và ontology-aware resolver. |
| Candidate cha/con cùng xuất hiện | Ontology-aware reranker chọn mức đặc hiệu phù hợp, vẫn có thể trả thêm mã gần nếu policy top-k cho phép. |

## 9. Validator requirements

Validator phải kiểm tra:

- JSON parse được.
- Mỗi item là dictionary.
- Có đủ field bắt buộc.
- Không có field sai nếu strict mode bật.
- `position` hợp lệ theo final end-inclusive convention.
- `text` khớp substring input: `raw_text[start:end + 1]`.
- `type` thuộc enum.
- `assertions` thuộc enum assertion.
- `assertions` chỉ áp dụng cho type được phép.
- `candidates` là list string.
- Candidate code tồn tại trong đúng KB.
- Candidate chỉ xuất hiện với `CHẨN_ĐOÁN` hoặc `THUỐC`.
- Không duplicate.
- Không output patient info nếu enum không có type này.
- Không output relation field nếu schema không có field này.

## 10. Example with placeholders

Input:

```text
Bệnh nhân có [TRIỆU_CHỨNG_A]. Chẩn đoán [BỆNH_A]. Đã dùng [THUỐC_X] 10 mg. Xét nghiệm TEST_A: 12,3 mg/L.
```

Output dạng minh họa:

```json
[
  {
    "text": "[TRIỆU_CHỨNG_A]",
    "position": [13, 27],
    "type": "TRIỆU_CHỨNG",
    "assertions": [],
    "candidates": []
  },
  {
    "text": "[BỆNH_A]",
    "position": [40, 47],
    "type": "CHẨN_ĐOÁN",
    "assertions": [],
    "candidates": ["[MÃ_ICD]"]
  },
  {
    "text": "[THUỐC_X] 10 mg",
    "position": [58, 72],
    "type": "THUỐC",
    "assertions": ["isHistorical"],
    "candidates": ["[MÃ_RXNORM]"]
  },
  {
    "text": "TEST_A",
    "position": [86, 91],
    "type": "TÊN_XÉT_NGHIỆM",
    "assertions": [],
    "candidates": []
  },
  {
    "text": "12,3 mg/L",
    "position": [94, 102],
    "type": "KẾT_QUẢ_XÉT_NGHIỆM",
    "assertions": [],
    "candidates": []
  }
]
```

Lưu ý: position trong ví dụ chỉ minh họa convention end-inclusive; khi viết test thật phải dùng script tính offset tự động.

## 11. Final writer pseudocode

```python
def to_output_item(entity, raw_text, output_position_mode="end_inclusive"):
    assert raw_text[entity.start:entity.end] == entity.text

    if output_position_mode == "end_inclusive":
        position = [entity.start, entity.end - 1]
    elif output_position_mode == "end_exclusive":
        position = [entity.start, entity.end]
    else:
        raise ValueError(output_position_mode)

    return {
        "text": entity.text,
        "position": position,
        "type": entity.type,
        "assertions": sort_assertions(entity.assertions),
        "candidates": sort_candidates(entity.candidates),
    }
```

## 12. Final validation pseudocode

```python
def validate_item(raw_text, item, icd_codes, rxnorm_codes):
    start, end = item["position"]
    assert 0 <= start <= end < len(raw_text)
    assert raw_text[start:end + 1] == item["text"]

    assert item["type"] in ENTITY_TYPES
    assert set(item["assertions"]).issubset(ASSERTION_TYPES)

    if item["type"] == "CHẨN_ĐOÁN":
        assert all(code in icd_codes for code in item["candidates"])
    elif item["type"] == "THUỐC":
        assert all(code in rxnorm_codes for code in item["candidates"])
    else:
        assert item["candidates"] == []
```
