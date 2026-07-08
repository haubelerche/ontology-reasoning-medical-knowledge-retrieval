# Data Labeling Guidelines

## Mục lục

<!-- TOC:start -->
- [1. Mục tiêu](#1-mục-tiêu)
- [2. Nguyên tắc chung](#2-nguyên-tắc-chung)
- [3. Entity type definitions](#3-entity-type-definitions)
  - [3.1. `TRIỆU_CHỨNG`](#31-triệuchứng)
  - [3.2. `TÊN_XÉT_NGHIỆM`](#32-tênxétnghiệm)
  - [3.3. `KẾT_QUẢ_XÉT_NGHIỆM`](#33-kếtquảxétnghiệm)
  - [3.4. `CHẨN_ĐOÁN`](#34-chẩnđoán)
  - [3.5. `THUỐC`](#35-thuốc)
- [4. Boundary rules](#4-boundary-rules)
  - [4.1. Không lấy dấu câu ngoài entity](#41-không-lấy-dấu-câu-ngoài-entity)
  - [4.2. Ưu tiên span dài nếu modifier là một phần y khoa của khái niệm](#42-ưu-tiên-span-dài-nếu-modifier-là-một-phần-y-khoa-của-khái-niệm)
  - [4.3. Không gộp nhiều entity độc lập](#43-không-gộp-nhiều-entity-độc-lập)
  - [4.4. Tách tên xét nghiệm và kết quả](#44-tách-tên-xét-nghiệm-và-kết-quả)
- [5. Assertion labeling](#5-assertion-labeling)
  - [5.1. `isNegated`](#51-isnegated)
  - [5.2. `isFamily`](#52-isfamily)
  - [5.3. `isHistorical`](#53-ishistorical)
- [6. Candidate mapping guideline](#6-candidate-mapping-guideline)
  - [6.1. Cho `CHẨN_ĐOÁN`](#61-cho-chẩnđoán)
  - [6.2. Cho `THUỐC`](#62-cho-thuốc)
- [7. Các case dễ sai](#7-các-case-dễ-sai)
- [8. Annotation QA checklist](#8-annotation-qa-checklist)
- [9. Hard dev set tối thiểu](#9-hard-dev-set-tối-thiểu)
<!-- TOC:end -->

## 1. Mục tiêu

Tài liệu này thống nhất cách gán nhãn entity, boundary, assertion và candidate mapping. Guideline dùng cho annotation thủ công, review synthetic data và debug output model.

Tài liệu dùng placeholder cho tên thuốc/bệnh cụ thể để tránh tập trung vào danh sách tên riêng.

## 2. Nguyên tắc chung

1. Gán nhãn đúng cụm từ xuất hiện trong text, không sửa chính tả trong `text` output.
2. Span nên đủ nghĩa nhưng không kéo theo cue không cần thiết.
3. Không gán nhãn/output thông tin bệnh nhân trong baseline nếu schema final không có type tương ứng.
4. Assertion chỉ gán cho entity thuộc nhóm được phép.
5. Candidate mapping chỉ gán cho `CHẨN_ĐOÁN` và `THUỐC`.
6. Nếu không chắc boundary, ưu tiên span tự nhiên mà bác sĩ/người đọc xem là một khái niệm hoàn chỉnh.

## 3. Entity type definitions

### 3.1. `TRIỆU_CHỨNG`

Là biểu hiện, dấu hiệu, than phiền, tình trạng lâm sàng của bệnh nhân.

Nên lấy:

```text
[triệu chứng + tính chất]
[triệu chứng + vị trí]
[triệu chứng + mức độ]
[triệu chứng + thời gian nếu là một cụm tự nhiên]
```

Không nên lấy:

- Từ quá chung không phải triệu chứng riêng.
- Cụm chỉ thời gian đơn độc.
- Cụm hành chính như “vào viện”, “khám lại”.

Ví dụ dạng placeholder:

```text
"Bệnh nhân [TRIỆU_CHỨNG_A], [TRIỆU_CHỨNG_B] kéo dài 3 ngày."
```

Output span là cụm triệu chứng, không bao gồm dấu phẩy nếu không thuộc entity.

### 3.2. `TÊN_XÉT_NGHIỆM`

Là tên xét nghiệm, chỉ số xét nghiệm, chỉ số sinh hóa/huyết học/miễn dịch hoặc nhãn đo lường.

Nên lấy:

```text
TEST_NAME
TEST_NAME (diễn giải)
Tên xét nghiệm đầy đủ
```

Không nên lấy:

- Giá trị số hoặc đơn vị nếu thuộc kết quả.
- Dấu hai chấm phân cách.
- Cụm chỉ hành động như “đã xét nghiệm”, trừ khi đề/evaluator mong lấy tên xét nghiệm tổng quát.

Ví dụ:

```text
"[TÊN_XÉT_NGHIỆM]: [KẾT_QUẢ_XÉT_NGHIỆM];"
```

### 3.3. `KẾT_QUẢ_XÉT_NGHIỆM`

Là kết quả đi kèm tên xét nghiệm, gồm giá trị số, đơn vị, hoặc trạng thái định tính.

Nên lấy:

```text
14,2
5 mg/L
âm tính
dương tính
bình thường
tăng
giảm
```

Không nên lấy:

- Tên xét nghiệm.
- Dấu phân cách.
- Diễn giải dài nếu không phải kết quả trực tiếp.

### 3.4. `CHẨN_ĐOÁN`

Là tên tình trạng/bệnh/chẩn đoán mà bác sĩ ghi nhận, nghi ngờ, theo dõi hoặc xác định.

Nên lấy:

```text
[BỆNH_A]
chẩn đoán [BỆNH_A] -> span thường chỉ là [BỆNH_A] hoặc cụm bệnh nếu sample yêu cầu bao gồm từ "bệnh"
```

Không nên lấy:

- Từ “chẩn đoán”, “mắc”, “theo dõi” nếu không thuộc tên concept.
- Cụm chung như “bệnh 1 tuần nay”.
- Triệu chứng đơn thuần nếu không được ghi như chẩn đoán.

### 3.5. `THUỐC`

Là thuốc/hoạt chất/dạng thuốc được nhắc trong văn bản.

Nên lấy span đầy đủ nếu có strength/dose form:

```text
[THUỐC_X] 10 mg
[THUỐC_X] 5 mg/ml
[THUỐC_X] dạng viên
```

Không nên lấy:

- Từ “thuốc” chung chung khi không có tên thuốc.
- “thuốc lá” nếu không phải thuốc điều trị.
- Liều dùng chung không gắn với tên thuốc nếu schema không yêu cầu.

## 4. Boundary rules

### 4.1. Không lấy dấu câu ngoài entity

```text
Text: "... [entity], ..."
Đúng: entity
Sai: entity,
```

### 4.2. Ưu tiên span dài nếu modifier là một phần y khoa của khái niệm

```text
Đúng: [triệu chứng + vị trí]
Sai: chỉ lấy head word nếu làm mất nghĩa
```

### 4.3. Không gộp nhiều entity độc lập

```text
Text: "[TRIỆU_CHỨNG_A], [TRIỆU_CHỨNG_B]"
Đúng: 2 entity riêng
Sai: 1 entity chứa cả hai nếu không phải cụm cố định
```

### 4.4. Tách tên xét nghiệm và kết quả

```text
Text: "TEST_A: 12,3"
Đúng:
- TEST_A -> TÊN_XÉT_NGHIỆM
- 12,3 -> KẾT_QUẢ_XÉT_NGHIỆM
Sai:
- TEST_A: 12,3 -> một entity duy nhất
```

## 5. Assertion labeling

### 5.1. `isNegated`

Gán khi văn bản phủ định entity.

Dạng thường gặp:

```text
không [ENTITY]
chưa ghi nhận [ENTITY]
không thấy [ENTITY]
âm tính với [ENTITY]
loại trừ [ENTITY]
```

Cần chú ý scope:

```text
"không [ENTITY_A], còn [ENTITY_B]"
ENTITY_A -> isNegated
ENTITY_B -> không isNegated
```

### 5.2. `isFamily`

Gán khi entity thuộc người nhà/họ hàng, không phải bệnh nhân.

Dạng thường gặp:

```text
bố/mẹ/anh/chị/em/con/người nhà/gia đình + [ENTITY]
tiền sử gia đình + [ENTITY]
```

Không gán khi “gia đình” chỉ là người đưa bệnh nhân đi khám.

### 5.3. `isHistorical`

Gán khi entity thuộc tiền sử/quá khứ.

Dạng thường gặp:

```text
tiền sử [ENTITY]
trước đây [ENTITY]
đã từng [ENTITY]
từng mắc [ENTITY]
đã dùng [THUỐC]
```

Không gán nếu text nói tình trạng/thuốc đang diễn ra hiện tại.

## 6. Candidate mapping guideline

### 6.1. Cho `CHẨN_ĐOÁN`

- Tìm mã ICD phù hợp nhất trong KB.
- Nếu text đủ chi tiết, ưu tiên mã đặc hiệu.
- Nếu text thiếu chi tiết, có thể trả mã không đặc hiệu hoặc mã cha/con phù hợp theo chiến lược top-k.
- Không trả mã nếu không có trong KB.

### 6.2. Cho `THUỐC`

- Tìm RxNorm/RxCUI phù hợp với tên thuốc/hoạt chất.
- Nếu mention có nồng độ/hàm lượng, ưu tiên candidate khớp strength.
- Nếu chỉ có hoạt chất, trả concept phù hợp nhất theo KB.
- Không map supplement/thiết bị/từ “thuốc” chung chung nếu không có concept trong KB.

## 7. Các case dễ sai

| Case | Lỗi thường gặp | Quy tắc đúng |
|---|---|---|
| Nhiều triệu chứng trong một câu | Gộp thành một span dài | Tách từng triệu chứng độc lập. |
| Dấu hai chấm xét nghiệm | Gộp tên và kết quả | Tách tên xét nghiệm và kết quả. |
| Phủ định có nhiều vế | Lan phủ định quá xa | Dừng scope tại dấu câu/cue đảo chiều. |
| Người nhà được nhắc | Gán entity cho bệnh nhân | Gán `isFamily` nếu entity thuộc người nhà. |
| Tiền sử dùng thuốc | Bỏ `isHistorical` | Thuốc trong tiền sử cũng cần assertion. |
| Tên bệnh/thuốc có strength/dạng dùng | Span quá ngắn | Lấy span đầy đủ nếu giúp mapping. |
| Cụm “bệnh nhân” | Nhận nhầm entity | Không output nếu không thuộc enum. |

## 8. Annotation QA checklist

- [ ] Mọi entity có text đúng với substring gốc.
- [ ] Không có dấu câu thừa ở span.
- [ ] Không có entity trùng lặp.
- [ ] Type thuộc enum hợp lệ.
- [ ] Assertion chỉ áp dụng cho type được phép.
- [ ] Candidate mapping chỉ áp dụng cho chẩn đoán/thuốc.
- [ ] Không có mã candidate ngoài KB.
- [ ] Các case phủ định/người nhà/tiền sử được review riêng.


## 9. Hard dev set tối thiểu

Trước khi tune threshold hoặc candidate top-k, cần tạo hard dev set thủ công 30-50 câu. Hard dev set phải có ít nhất:

- câu có phủ định lan phạm vi và cue đảo chiều;
- câu có người nhà nhưng entity thuộc bệnh nhân;
- câu có `tiền sử gia đình` để kiểm tra multi-assertion;
- câu có thuốc hiện tại và thuốc trong quá khứ;
- câu có xét nghiệm nhiều cặp tên-kết quả trên cùng dòng;
- câu có chẩn đoán mơ hồ cần chọn mã cha/con hoặc mã không đặc hiệu;
- câu có span chứa dấu ngoặc, dấu hai chấm, dấu gạch ngang, đơn vị và số thập phân.

Hard dev set dùng để chọn:

```text
ICD top-k
RxNorm top-k
assertion threshold
span merge policy
ontology-aware reranking weight
```
