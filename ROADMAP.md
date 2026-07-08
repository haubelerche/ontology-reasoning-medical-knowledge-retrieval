# Lộ trình triển khai dự án xử lý văn bản y khoa và suy luận bản thể học

## Mục lục

- [1. Mục đích tài liệu](#1-mục-đích-tài-liệu)
- [2. Phạm vi hệ thống](#2-phạm-vi-hệ-thống)
  - [2.1. Đầu vào](#21-đầu-vào)
  - [2.2. Đầu ra](#22-đầu-ra)
  - [2.3. Các loại khái niệm được xuất ra](#23-các-loại-khái-niệm-được-xuất-ra)
  - [2.4. Các nhãn ngữ cảnh được xuất ra](#24-các-nhãn-ngữ-cảnh-được-xuất-ra)
  - [2.5. Các mã chuẩn được xuất ra](#25-các-mã-chuẩn-được-xuất-ra)
- [3. Luồng xử lý mục tiêu](#3-luồng-xử-lý-mục-tiêu)
- [4. Các quyết định kỹ thuật đã chốt](#4-các-quyết-định-kỹ-thuật-đã-chốt)
- [5. Thứ tự triển khai tổng quát](#5-thứ-tự-triển-khai-tổng-quát)
  - [Giai đoạn 1: Xây khung hợp lệ từ đầu đến cuối](#giai-đoạn-1-xây-khung-hợp-lệ-từ-đầu-đến-cuối)
  - [Giai đoạn 2: Xây nền tảng xác định khái niệm và ánh xạ bằng luật](#giai-đoạn-2-xây-nền-tảng-xác-định-khái-niệm-và-ánh-xạ-bằng-luật)
  - [Giai đoạn 3: Tạo bộ kiểm thử khó và cải thiện theo lỗi thật](#giai-đoạn-3-tạo-bộ-kiểm-thử-khó-và-cải-thiện-theo-lỗi-thật)
  - [Giai đoạn 4: Bổ sung học máy và truy hồi nâng cao](#giai-đoạn-4-bổ-sung-học-máy-và-truy-hồi-nâng-cao)
  - [Giai đoạn 5: Hoàn thiện bản nộp cuối](#giai-đoạn-5-hoàn-thiện-bản-nộp-cuối)
- [6. Cấu trúc thư mục khuyến nghị](#6-cấu-trúc-thư-mục-khuyến-nghị)
- [7. Danh mục công việc chi tiết](#7-danh-mục-công-việc-chi-tiết)
  - [7.1. Chốt phạm vi và contract đầu ra](#71-chốt-phạm-vi-và-contract-đầu-ra)
  - [7.2. Thiết lập dự án và môi trường](#72-thiết-lập-dự-án-và-môi-trường)
  - [7.3. Mô hình dữ liệu nội bộ](#73-mô-hình-dữ-liệu-nội-bộ)
  - [7.4. Đọc dữ liệu, ghi dữ liệu và chạy hàng loạt](#74-đọc-dữ-liệu-ghi-dữ-liệu-và-chạy-hàng-loạt)
  - [7.5. Kiểm tra hợp lệ và ghi đầu ra cuối](#75-kiểm-tra-hợp-lệ-và-ghi-đầu-ra-cuối)
  - [7.6. Tiền xử lý và bảo toàn vị trí ký tự](#76-tiền-xử-lý-và-bảo-toàn-vị-trí-ký-tự)
  - [7.7. Nạp cơ sở tri thức ICD và RxNorm](#77-nạp-cơ-sở-tri-thức-icd-và-rxnorm)
  - [7.8. Phát hiện khái niệm y tế bằng luật và từ điển](#78-phát-hiện-khái-niệm-y-tế-bằng-luật-và-từ-điển)
    - [7.8.1. Phát hiện thuốc](#781-phát-hiện-thuốc)
    - [7.8.2. Phát hiện xét nghiệm và kết quả xét nghiệm](#782-phát-hiện-xét-nghiệm-và-kết-quả-xét-nghiệm)
    - [7.8.3. Phát hiện chẩn đoán](#783-phát-hiện-chẩn-đoán)
    - [7.8.4. Phát hiện triệu chứng](#784-phát-hiện-triệu-chứng)
  - [7.9. Xác định ngữ cảnh lâm sàng](#79-xác-định-ngữ-cảnh-lâm-sàng)
  - [7.10. Ánh xạ ICD và RxNorm bằng phương pháp nền tảng](#710-ánh-xạ-icd-và-rxnorm-bằng-phương-pháp-nền-tảng)
    - [7.10.1. Ánh xạ riêng cho ICD](#7101-ánh-xạ-riêng-cho-icd)
    - [7.10.2. Ánh xạ riêng cho RxNorm](#7102-ánh-xạ-riêng-cho-rxnorm)
  - [7.11. Suy luận bản thể học](#711-suy-luận-bản-thể-học)
  - [7.12. Điều phối luồng xử lý hoàn chỉnh](#712-điều-phối-luồng-xử-lý-hoàn-chỉnh)
  - [7.13. Bộ kiểm thử khó và đánh giá nội bộ](#713-bộ-kiểm-thử-khó-và-đánh-giá-nội-bộ)
  - [7.14. Bản nộp nền tảng đầu tiên](#714-bản-nộp-nền-tảng-đầu-tiên)
  - [7.15. Rà soát thủ công và hoàn thiện trên 100 bản ghi](#715-rà-soát-thủ-công-và-hoàn-thiện-trên-100-bản-ghi)
  - [7.16. Mô hình học máy cho nhận diện khái niệm và ngữ cảnh](#716-mô-hình-học-máy-cho-nhận-diện-khái-niệm-và-ngữ-cảnh)
  - [7.17. Truy hồi theo vector, xếp hạng lại và kiểm chứng bằng mô hình ngôn ngữ lớn](#717-truy-hồi-theo-vector-xếp-hạng-lại-và-kiểm-chứng-bằng-mô-hình-ngôn-ngữ-lớn)
  - [7.18. Kiểm thử](#718-kiểm-thử)
  - [7.19. Tài liệu cho nhóm phát triển](#719-tài-liệu-cho-nhóm-phát-triển)
  - [7.20. Tái lập kết quả và vận hành nhẹ](#720-tái-lập-kết-quả-và-vận-hành-nhẹ)
  - [7.21. Hoàn thiện bản nộp cuối](#721-hoàn-thiện-bản-nộp-cuối)
- [8. Đường triển khai ngắn nhất để có bản nộp hợp lệ](#8-đường-triển-khai-ngắn-nhất-để-có-bản-nộp-hợp-lệ)
- [9. Tiêu chí hoàn thành toàn dự án](#9-tiêu-chí-hoàn-thành-toàn-dự-án)
- [10. Rủi ro chính và cách kiểm soát](#10-rủi-ro-chính-và-cách-kiểm-soát)
- [11. Nguyên tắc quản trị triển khai](#11-nguyên-tắc-quản-trị-triển-khai)
- [12. Kết luận](#12-kết-luận)

---

## 1. Mục đích tài liệu

Tài liệu này gộp toàn bộ lộ trình công việc cần thực hiện để hoàn thành dự án xử lý văn bản y khoa tự do. Mục tiêu là giúp toàn bộ nhóm phát triển hiểu rõ phải làm gì, làm theo thứ tự nào, sản phẩm bàn giao là gì và tiêu chí nghiệm thu ra sao.

Dự án cần xây dựng một hệ thống có khả năng biến các tệp văn bản y khoa dạng tự do thành các tệp kết quả có cấu trúc. Hệ thống phải phát hiện khái niệm y tế, phân loại khái niệm, xác định ngữ cảnh lâm sàng, ánh xạ bệnh sang ICD, ánh xạ thuốc sang RxNorm và tạo đầu ra JSON hợp lệ.

Tài liệu dùng tiếng Việt thống nhất. Một số thuật ngữ kỹ thuật như JSON, ICD, RxNorm, BM25, FAISS, API, CLI được giữ nguyên vì đó là tên chuẩn hoặc tên công nghệ phổ biến. Khi cần, tài liệu có diễn giải vai trò của các thuật ngữ này trong ngữ cảnh dự án.

---

## 2. Phạm vi hệ thống

### 2.1. Đầu vào

Hệ thống nhận một thư mục chứa các tệp văn bản:

```text
test/input/*.txt
```

Mỗi tệp chứa một đoạn văn bản y khoa tự do, ví dụ: ghi chú bác sĩ, giấy ra viện, kết quả xét nghiệm, mô tả triệu chứng hoặc hồ sơ bệnh án điện tử.

### 2.2. Đầu ra

Với mỗi tệp đầu vào, hệ thống sinh một tệp JSON tương ứng:

```text
1.txt  -> 1.json
2.txt  -> 2.json
...
100.txt -> 100.json
```

Mỗi tệp JSON là một danh sách các khái niệm y tế được phát hiện. Mỗi phần tử có các trường:

```json
{
  "text": "cụm từ trong văn bản gốc",
  "position": [0, 10],
  "type": "TRIỆU_CHỨNG",
  "assertions": [],
  "candidates": []
}
```

### 2.3. Các loại khái niệm được xuất ra

Chỉ xuất năm loại khái niệm sau nếu đề bài chính thức không bổ sung loại mới:

| Loại | Ý nghĩa |
|---|---|
| `TRIỆU_CHỨNG` | Triệu chứng hoặc biểu hiện lâm sàng của bệnh nhân. |
| `TÊN_XÉT_NGHIỆM` | Tên xét nghiệm, chỉ số xét nghiệm hoặc xét nghiệm cận lâm sàng. |
| `KẾT_QUẢ_XÉT_NGHIỆM` | Giá trị kết quả xét nghiệm, bao gồm số, đơn vị hoặc kết quả định tính. |
| `CHẨN_ĐOÁN` | Tên bệnh hoặc chẩn đoán của bác sĩ. |
| `THUỐC` | Tên thuốc, hoạt chất, thuốc kèm hàm lượng hoặc nồng độ. |

### 2.4. Các nhãn ngữ cảnh được xuất ra

Chỉ áp dụng cho `TRIỆU_CHỨNG`, `CHẨN_ĐOÁN` và `THUỐC`:

| Nhãn | Ý nghĩa |
|---|---|
| `isNegated` | Khái niệm bị phủ định trong văn bản, ví dụ: “không sốt”. |
| `isFamily` | Khái niệm thuộc về người nhà hoặc tiền sử gia đình, không phải tình trạng trực tiếp của bệnh nhân. |
| `isHistorical` | Khái niệm thuộc tiền sử hoặc việc đã xảy ra trước thời điểm hiện tại. |

### 2.5. Các mã chuẩn được xuất ra

| Loại khái niệm | Hệ mã chuẩn | Quy tắc |
|---|---|---|
| `CHẨN_ĐOÁN` | ICD | Chỉ xuất mã tồn tại trong cơ sở tri thức ICD được cung cấp. |
| `THUỐC` | RxNorm | Chỉ xuất mã tồn tại trong cơ sở tri thức RxNorm được cung cấp. |
| Các loại khác | Không áp dụng | `candidates` phải là danh sách rỗng. |

---

## 3. Luồng xử lý mục tiêu

Luồng xử lý hoàn chỉnh của hệ thống:

```text
Tệp .txt đầu vào
  -> đọc văn bản gốc
  -> tiền xử lý nhưng vẫn giữ ánh xạ vị trí ký tự
  -> phát hiện khái niệm y tế
  -> hợp nhất và xử lý xung đột giữa các khái niệm
  -> xác định ngữ cảnh: phủ định, người nhà, tiền sử
  -> ánh xạ bệnh sang ICD và thuốc sang RxNorm
  -> suy luận bản thể học để xếp hạng lại và loại bỏ mã không phù hợp
  -> kiểm tra hợp lệ đầu ra
  -> ghi tệp .json cuối cùng
```

Nguyên tắc quan trọng: hệ thống phải có một luồng chạy hợp lệ từ đầu đến cuối trước khi huấn luyện mô hình học máy. Không nên huấn luyện mô hình khi chưa có lược đồ dữ liệu, bộ ghi đầu ra và bộ kiểm tra hợp lệ.

---

## 4. Các quyết định kỹ thuật đã chốt

| Mã | Quyết định | Lý do |
|---|---|---|
| QĐ-01 | Bên trong hệ thống dùng quy ước vị trí `[start, end)`; `end` không thuộc đoạn trích. | Đây là quy ước phổ biến trong xử lý chuỗi và Python, giúp cắt chuỗi an toàn. |
| QĐ-02 | Khi ghi JSON cuối, xuất `position` dạng `[start, end - 1]`, tức vị trí kết thúc là vị trí ký tự cuối cùng thuộc đoạn trích. | Đề bài mô tả chỉ số từ `0` đến `n - 1`, nên khả năng cao bộ chấm hiểu vị trí kết thúc là bao gồm. |
| QĐ-03 | Không xuất thông tin bệnh nhân nếu lược đồ chính thức chỉ có năm loại khái niệm. | Tránh xuất loại ngoài danh sách hợp lệ. |
| QĐ-04 | Không xuất trường `relations` nếu lược đồ chính thức không yêu cầu. | Quan hệ giữa khái niệm chỉ dùng nội bộ để hỗ trợ suy luận. |
| QĐ-05 | Không sinh mã ICD hoặc RxNorm ngoài cơ sở tri thức được cung cấp. | Tránh mất điểm vì mã không hợp lệ hoặc mô hình tự bịa mã. |
| QĐ-06 | ICD mặc định trả tối đa 3 mã ứng viên, chỉ thử tối đa 5 mã trên bộ kiểm thử khó nội bộ. | Cân bằng giữa khả năng chứa mã đúng và giảm nhiễu. |
| QĐ-07 | RxNorm trả 1 mã nếu khớp rõ theo tên thuốc và hàm lượng; tối đa 3 mã nếu còn mơ hồ. | Thuốc thường có cấu trúc rõ hơn bệnh nên không nên trả quá nhiều mã. |
| QĐ-08 | Mô hình ngôn ngữ lớn chỉ dùng để kiểm chứng hoặc hỗ trợ trường hợp khó, không phải nguồn tạo kết quả cuối tự do. | Giảm rủi ro sai vị trí ký tự, sai lược đồ hoặc sinh mã không tồn tại. |

---

## 5. Thứ tự triển khai tổng quát

### Giai đoạn 1: Xây khung hợp lệ từ đầu đến cuối

Mục tiêu: tạo được đầu ra JSON hợp lệ dù nội dung ban đầu còn đơn giản.

Các việc chính:

1. Chốt contract đầu ra.
2. Tạo mô hình dữ liệu nội bộ.
3. Tạo bộ đọc tệp văn bản.
4. Tạo bộ ghi JSON.
5. Tạo bộ kiểm tra hợp lệ.
6. Tạo bộ chạy hàng loạt trên thư mục đầu vào.

Tiêu chí hoàn thành:

```text
scripts/infer.py --input test/input --output submission
```

Lệnh trên phải chạy được, tạo đủ tệp JSON và tất cả tệp phải qua kiểm tra hợp lệ.

### Giai đoạn 2: Xây nền tảng xác định khái niệm và ánh xạ bằng luật

Mục tiêu: có bản dự thi đầu tiên không dùng mô hình học máy nhưng đã có kết quả thực.

Các việc chính:

1. Tiền xử lý văn bản nhưng giữ nguyên khả năng truy vết vị trí ký tự.
2. Nạp cơ sở tri thức ICD và RxNorm.
3. Tạo bộ phát hiện thuốc, xét nghiệm, kết quả xét nghiệm bằng luật và biểu thức chính quy.
4. Tạo bộ phát hiện triệu chứng và chẩn đoán bằng từ điển, luật và so khớp gần đúng.
5. Tạo bộ ánh xạ ICD/RxNorm bằng khớp chính xác, khớp gần đúng và BM25.
6. Tạo luật xác định phủ định, người nhà và tiền sử.
7. Tạo lớp suy luận bản thể học tối thiểu để xếp hạng lại mã ứng viên.

Tiêu chí hoàn thành:

```text
100% tệp đầu ra qua kiểm tra hợp lệ.
Không có mã ICD/RxNorm ngoài cơ sở tri thức.
Không có trường ngoài lược đồ.
Không có lỗi vị trí ký tự.
```

### Giai đoạn 3: Tạo bộ kiểm thử khó và cải thiện theo lỗi thật

Mục tiêu: không điều chỉnh ngưỡng và luật theo cảm tính.

Các việc chính:

1. Tạo 30 đến 50 câu kiểm thử khó có nhãn nội bộ.
2. Bao phủ các ca phủ định, người nhà, tiền sử, xét nghiệm, thuốc có hàm lượng, bệnh mơ hồ.
3. Tạo bộ chấm nội bộ cho vị trí, loại khái niệm, ngữ cảnh và mã ứng viên.
4. Sinh báo cáo lỗi.
5. Cập nhật luật, từ điển và bí danh dựa trên lỗi thật.

Tiêu chí hoàn thành:

```text
Có bộ kiểm thử khó.
Có báo cáo lỗi.
Mỗi thay đổi luật hoặc ngưỡng đều có kiểm thử hồi quy.
```

### Giai đoạn 4: Bổ sung học máy và truy hồi nâng cao

Chỉ thực hiện sau khi nền tảng bằng luật đã ổn định.

Các việc chính:

1. Huấn luyện mô hình nhận diện khái niệm y tế nếu cần tăng độ bao phủ.
2. Huấn luyện hoặc dùng bộ phân loại ngữ cảnh cho phủ định, người nhà, tiền sử.
3. Bổ sung truy hồi theo vector bằng FAISS nếu ánh xạ ICD/RxNorm bằng luật chưa đủ tốt.
4. Bổ sung bộ xếp hạng lại nếu danh sách mã ứng viên còn nhiễu.
5. Dùng mô hình ngôn ngữ lớn làm bộ kiểm chứng cho ca khó nếu có lợi.

Tiêu chí hoàn thành:

```text
Mô-đun học máy chỉ được giữ lại nếu cải thiện kết quả trên bộ kiểm thử khó hoặc qua rà soát thủ công.
Nếu không cải thiện, tắt bằng cấu hình.
```

### Giai đoạn 5: Hoàn thiện bản nộp cuối

Mục tiêu: bảo đảm bản nộp sạch, đúng cấu trúc và tái tạo được.

Các việc chính:

1. Chạy lại toàn bộ luồng từ đầu bằng cấu hình cuối.
2. Kiểm tra số tệp JSON bằng số tệp TXT.
3. Kiểm tra toàn bộ JSON bằng chế độ nghiêm ngặt.
4. Kiểm tra không có trường gỡ lỗi trong đầu ra.
5. Kiểm tra toàn bộ mã ICD/RxNorm tồn tại trong cơ sở tri thức.
6. Đóng gói bản nộp.
7. Lưu cấu hình, phiên bản mã nguồn và báo cáo chạy.

Tiêu chí hoàn thành:

```text
100% JSON hợp lệ.
100% vị trí ký tự hợp lệ.
100% mã ứng viên nằm trong cơ sở tri thức.
Không có trường ngoài lược đồ.
Cấu trúc tệp nộp đúng yêu cầu.
```

---

## 6. Cấu trúc thư mục khuyến nghị

```text
src/medical_kb_reasoning/
├── schemas/          # Mô hình dữ liệu và kiểu dữ liệu nội bộ
├── io/               # Đọc tệp đầu vào và ghi tệp đầu ra
├── validation/       # Kiểm tra hợp lệ lược đồ, vị trí, mã và trường dữ liệu
├── preprocessing/    # Tiền xử lý văn bản và bảo toàn vị trí ký tự
├── extraction/       # Phát hiện khái niệm y tế
├── normalization/    # Ánh xạ ICD/RxNorm
├── assertion/        # Xác định phủ định, người nhà, tiền sử
├── ontology/         # Suy luận bản thể học và xếp hạng lại
├── pipeline/         # Điều phối toàn bộ luồng xử lý
├── evaluation/       # Chấm nội bộ và phân tích lỗi
└── utils/            # Tiện ích chung
```

Các thư mục phụ trợ:

```text
configs/              # Cấu hình chạy hệ thống
data/dev/             # Bộ kiểm thử khó nội bộ
resources/            # Từ điển triệu chứng, bí danh, luật
scripts/              # Lệnh chạy suy luận, kiểm tra, tạo báo cáo
reports/              # Báo cáo kiểm tra và phân tích lỗi
submission/           # Đầu ra cuối để nộp
artifacts/            # Mô hình, chỉ mục, dữ liệu trung gian; không đưa vào git nếu lớn
```

---

## 7. Danh mục công việc chi tiết

### 7.1. Chốt phạm vi và contract đầu ra

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 0.1 | Chốt lược đồ JSON đầu ra | P0 | Tài liệu contract đầu ra | Chỉ có các trường hợp lệ: `text`, `position`, `type`, `assertions`, `candidates`. |
| 0.2 | Chốt quy ước vị trí ký tự | P0 | Cấu hình `output_position_mode=end_inclusive` | Bên trong dùng `[start, end)`, khi ghi ra dùng `[start, end - 1]`. |
| 0.3 | Chốt danh sách loại khái niệm | P0 | Kiểu liệt kê trong mã nguồn | Chỉ nhận năm loại khái niệm hợp lệ. |
| 0.4 | Chốt chính sách thông tin bệnh nhân | P0 | Ghi chú quyết định | Không xuất thông tin bệnh nhân nếu không có loại riêng trong đề. |
| 0.5 | Chốt chính sách quan hệ giữa khái niệm | P0 | Ghi chú quyết định | Không xuất `relations`; chỉ dùng nội bộ. |
| 0.6 | Chốt chính sách số lượng mã ứng viên | P1 | Cấu hình ánh xạ | ICD tối đa 3 mã mặc định; RxNorm từ 1 đến 3 mã. |
| 0.7 | Chốt chính sách không sinh mã ngoài cơ sở tri thức | P0 | Luật kiểm tra hợp lệ | Mã ngoài ICD/RxNorm được cung cấp phải bị loại. |

### 7.2. Thiết lập dự án và môi trường

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 1.1 | Tạo môi trường Python riêng | P0 | `.venv/` | Cài được thư viện cần thiết. |
| 1.2 | Cài danh sách thư viện | P0 | `requirements.txt` hoạt động | Lệnh cài đặt chạy không lỗi. |
| 1.3 | Tạo cấu trúc gói mã nguồn | P0 | `src/medical_kb_reasoning/` | Nhập được gói chính trong Python. |
| 1.4 | Tạo khung cấu hình | P0 | `configs/*.yaml` | Có cấu hình cho đường dẫn, ánh xạ, kiểm tra, đầu ra. |
| 1.5 | Tạo ghi nhật ký chạy | P1 | `utils/logging.py` | Ghi được lỗi theo tệp và theo mô-đun. |
| 1.6 | Tạo lệnh chạy chính | P0 | `scripts/infer.py` | Chạy được từ dòng lệnh. |
| 1.7 | Tạo `.gitignore` | P0 | `.gitignore` | Không đưa môi trường, bộ nhớ đệm, đầu ra tạm vào git. |
| 1.8 | Tạo lệnh tiện ích | P2 | `Makefile` hoặc tập lệnh PowerShell | Có lệnh chuẩn để chạy kiểm tra, suy luận và dọn tệp tạm. |
| 1.9 | Tạo kiểm thử khói | P0 | `tests/test_smoke.py` | Luồng tối thiểu chạy không lỗi. |

### 7.3. Mô hình dữ liệu nội bộ

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 2.1 | Tạo mô hình bản ghi | P0 | `schemas/record.py` | Lưu được mã bản ghi, văn bản và đường dẫn nguồn. |
| 2.2 | Tạo mô hình vị trí ký tự | P0 | `schemas/span.py` | Vị trí bên trong luôn dùng `[start, end)`. |
| 2.3 | Tạo mô hình khái niệm y tế | P0 | `schemas/entity.py` | Có văn bản, vị trí, loại, độ tin cậy và nguồn phát hiện. |
| 2.4 | Tạo mô hình mã ứng viên | P0 | `schemas/candidate.py` | Có mã, hệ mã, điểm, siêu dữ liệu và lý do chọn. |
| 2.5 | Tạo mô hình nhãn ngữ cảnh | P0 | `schemas/assertion.py` | Chỉ nhận ba nhãn hợp lệ. |
| 2.6 | Tạo mô hình quan hệ nội bộ | P1 | `schemas/relation.py` | Hỗ trợ quan hệ nội bộ như ánh xạ, có kết quả, có ngữ cảnh. |
| 2.7 | Tạo mô hình phần tử đầu ra | P0 | `schemas/output.py` | Chuyển được sang JSON cuối. |
| 2.8 | Tạo danh sách kiểu liệt kê | P0 | `schemas/enums.py` | Không chấp nhận giá trị ngoài danh sách. |
| 2.9 | Tạo bộ chuyển đổi mô hình | P0 | `schemas/converters.py` | Chuyển khái niệm nội bộ sang phần tử JSON cuối. |

### 7.4. Đọc dữ liệu, ghi dữ liệu và chạy hàng loạt

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 3.1 | Đọc tệp văn bản | P0 | `io/readers.py` | Đọc ổn định tệp UTF-8. |
| 3.2 | Quét thư mục đầu vào | P0 | `io/dataset.py` | Tìm được tất cả tệp `test/input/*.txt`. |
| 3.3 | Xác định đường dẫn đầu ra | P0 | `io/writers.py` | `1.txt` tạo `1.json`. |
| 3.4 | Ghi tệp JSON | P0 | `io/writers.py` | Ghi đúng danh sách các đối tượng JSON. |
| 3.5 | Tạo bộ chạy hàng loạt | P0 | `pipeline/batch.py` | Xử lý được toàn bộ thư mục đầu vào. |
| 3.6 | Ghi tiến độ chạy | P1 | Nhật ký chạy | Biết tệp nào thành công, tệp nào lỗi. |
| 3.7 | Tạo chế độ chịu lỗi | P1 | Tùy chọn dòng lệnh | Một tệp lỗi không làm dừng toàn bộ lô chạy. |
| 3.8 | Tạo tệp mô tả lần chạy | P3 | `manifest.json` | Ghi số bản ghi, số khái niệm, số lỗi kiểm tra. |

### 7.5. Kiểm tra hợp lệ và ghi đầu ra cuối

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 4.1 | Kiểm tra lược đồ JSON | P0 | `validation/schema.py` | Bắt thiếu trường, thừa trường và sai kiểu dữ liệu. |
| 4.2 | Kiểm tra vị trí nội bộ | P0 | `validation/span.py` | Kiểm tra đoạn trích khớp văn bản gốc. |
| 4.3 | Kiểm tra vị trí đầu ra cuối | P0 | `validation/output.py` | Kiểm tra `[start, end_inclusive]` hợp lệ. |
| 4.4 | Kiểm tra danh sách giá trị hợp lệ | P0 | `validation/enums.py` | Bắt loại khái niệm hoặc nhãn ngữ cảnh ngoài danh sách. |
| 4.5 | Kiểm tra mã ứng viên theo loại khái niệm | P0 | `validation/candidates.py` | ICD chỉ cho chẩn đoán, RxNorm chỉ cho thuốc. |
| 4.6 | Kiểm tra mã có trong cơ sở tri thức | P0 | `validation/kb_codes.py` | Mọi mã ứng viên phải tồn tại trong ICD hoặc RxNorm đã nạp. |
| 4.7 | Kiểm tra nhãn ngữ cảnh | P0 | `validation/assertions.py` | Nhãn ngữ cảnh chỉ áp dụng cho triệu chứng, chẩn đoán và thuốc. |
| 4.8 | Loại bỏ trùng lặp | P1 | `validation/dedup.py` | Không còn bản ghi trùng cùng văn bản, loại và vị trí. |
| 4.9 | Kiểm tra chồng lấn bất thường | P1 | `validation/overlap.py` | Phát hiện các khái niệm chồng lấn có nguy cơ sai. |
| 4.10 | Sắp xếp đầu ra | P0 | `validation/sort.py` | Khái niệm được sắp theo vị trí bắt đầu tăng dần. |
| 4.11 | Tạo báo cáo kiểm tra hợp lệ | P1 | `reports/validation_report.json` | Báo cáo lỗi theo tệp và theo loại lỗi. |
| 4.12 | Tạo chế độ nghiêm ngặt và chế độ tự sửa an toàn | P1 | Tùy chọn dòng lệnh | Chế độ nghiêm ngặt dừng khi lỗi; chế độ tự sửa chỉ sửa lỗi an toàn. |

### 7.6. Tiền xử lý và bảo toàn vị trí ký tự

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 5.1 | Chuẩn hóa Unicode | P0 | `preprocessing/unicode.py` | Chuẩn hóa bản phụ, không làm mất văn bản gốc. |
| 5.2 | Tạo bản văn bản thường hóa | P1 | `preprocessing/normalize.py` | Có bản chữ thường, bỏ dấu để phục vụ so khớp. |
| 5.3 | Tạo ánh xạ vị trí ký tự | P0 | `preprocessing/charmap.py` | Từ bản thường hóa truy ngược được về văn bản gốc. |
| 5.4 | Tách câu hoặc đoạn | P1 | `preprocessing/segmentation.py` | Tách được theo dấu câu, dấu chấm phẩy, xuống dòng và giữ vị trí. |
| 5.5 | Tạo tiện ích tách từ | P2 | `preprocessing/tokenization.py` | Phục vụ luật và bộ phân loại nếu cần. |
| 5.6 | Chuẩn hóa số và đơn vị | P1 | `preprocessing/units.py` | Chuẩn hóa các dạng như `mg/ml`, `MG / ML`, `%`, dấu phẩy thập phân. |
| 5.7 | Chuẩn hóa dấu câu | P1 | `preprocessing/punctuation.py` | Xử lý các dạng gạch ngang, ngoặc, dấu hai chấm. |
| 5.8 | Kiểm thử truy vết vị trí | P0 | `tests/test_offsets.py` | Mọi đoạn trích tìm được đều khớp lại văn bản gốc. |

### 7.7. Nạp cơ sở tri thức ICD và RxNorm

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 6.1 | Xác định định dạng tệp ICD/RxNorm được cung cấp | P0 | Ghi chú định dạng cơ sở tri thức | Biết cột nào là mã, tên, bí danh và siêu dữ liệu. |
| 6.2 | Tạo bộ nạp ICD | P1 | `normalization/kb/icd_loader.py` | Nạp được mã, tên, mã cha và chương nếu có. |
| 6.3 | Tạo bộ nạp RxNorm | P1 | `normalization/kb/rxnorm_loader.py` | Nạp được mã RxNorm, tên, loại khái niệm, hoạt chất, hàm lượng nếu có. |
| 6.4 | Tạo mô hình cơ sở tri thức | P1 | `normalization/kb/schema.py` | Có đối tượng chuẩn cho khái niệm ICD và RxNorm. |
| 6.5 | Tạo bảng bí danh | P1 | `normalization/kb/aliases.py` | Mỗi mã có danh sách tên gọi và biến thể. |
| 6.6 | Tạo bí danh bỏ dấu | P1 | Tệp bí danh | So khớp được văn bản mất dấu hoặc khác hoa thường. |
| 6.7 | Tạo bí danh biến thể dấu câu | P1 | Tệp bí danh | So khớp được các biến thể có gạch ngang, khoảng trắng, dấu ngoặc. |
| 6.8 | Tạo bí danh viết tắt | P2 | Tệp bí danh | Hỗ trợ viết tắt y khoa phổ biến nếu có đủ thông tin. |
| 6.9 | Loại bỏ bí danh trùng lặp | P1 | Báo cáo bí danh | Không có trùng lặp nghiêm trọng làm lệch điểm so khớp. |
| 6.10 | Tạo tra cứu mã | P0 | Hàm tra cứu mã | Kiểm tra nhanh mã có tồn tại hay không. |
| 6.11 | Tạo tra cứu bí danh | P1 | Hàm tra cứu bí danh | Tìm được mã từ bí danh đã thường hóa. |
| 6.12 | Tạo báo cáo thống kê cơ sở tri thức | P2 | `reports/kb_stats.json` | Có số mã, số bí danh, số trùng lặp và thiếu dữ liệu. |

### 7.8. Phát hiện khái niệm y tế bằng luật và từ điển

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 7.1 | Tạo giao diện chung cho bộ phát hiện | P0 | `extraction/base.py` | Mọi bộ phát hiện trả về danh sách khái niệm thống nhất. |
| 7.2 | Tạo danh mục bộ phát hiện | P1 | `extraction/registry.py` | Có thể bật hoặc tắt từng bộ phát hiện bằng cấu hình. |
| 7.3 | Ghi nguồn phát hiện và độ tin cậy | P1 | Siêu dữ liệu khái niệm | Biết khái niệm đến từ luật, từ điển, biểu thức chính quy hay mô hình. |
| 7.4 | Tạo tiện ích căn chỉnh đoạn trích | P0 | `extraction/alignment.py` | Căn chỉnh được đoạn trích về văn bản gốc. |
| 7.5 | Tạo bộ giữ đoạn trích dài nhất | P1 | `extraction/merge.py` | Khi trùng loại và chồng lấn, ưu tiên cụm đầy đủ hơn. |
| 7.6 | Tạo bộ xử lý xung đột loại | P1 | `extraction/type_resolution.py` | Xử lý trường hợp cùng đoạn bị gán nhiều loại khác nhau. |

#### 7.8.1. Phát hiện thuốc

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 7.8.1.1 | So khớp tên thuốc từ RxNorm | P1 | `extraction/drug_dictionary.py` | Phát hiện được tên thuốc hoặc hoạt chất có trong cơ sở tri thức. |
| 7.8.1.2 | Nhận diện hàm lượng và nồng độ | P1 | `extraction/drug_patterns.py` | Phát hiện được dạng như `0.4 MG/ML`, `500 mg`, `%`. |
| 7.8.1.3 | Mở rộng đoạn trích thuốc | P1 | Bộ phát hiện thuốc | Ghép tên thuốc với hàm lượng thành một khái niệm. |
| 7.8.1.4 | Dùng tín hiệu ngữ cảnh thuốc | P1 | Bộ phát hiện thuốc | Nhận diện theo các từ như dùng, uống, tiêm, sử dụng, điều trị bằng. |
| 7.8.1.5 | Chặn nhận diện sai | P1 | Bộ phát hiện thuốc | Không nhận nhầm các cụm như “thuốc lá” hoặc “không dùng thuốc gì”. |
| 7.8.1.6 | Kiểm thử phát hiện thuốc | P1 | `tests/test_drug_extraction.py` | Qua các ca thuốc mẫu. |

#### 7.8.2. Phát hiện xét nghiệm và kết quả xét nghiệm

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 7.8.2.1 | Phân tích mẫu `TÊN: GIÁ_TRỊ` | P1 | `extraction/lab_parser.py` | Phát hiện được ví dụ như `WBC:14,43`. |
| 7.8.2.2 | Phân tích mẫu có mô tả trong ngoặc | P1 | Bộ phân tích xét nghiệm | Phát hiện được `NEUT% (...) : 76,4`. |
| 7.8.2.3 | Nhận diện giá trị kết quả | P1 | Bộ phân tích xét nghiệm | Phát hiện số, đơn vị, âm tính, dương tính. |
| 7.8.2.4 | Tạo từ điển tên xét nghiệm | P2 | Từ điển xét nghiệm nhỏ | Phát hiện thêm xét nghiệm không có dấu hai chấm rõ ràng. |
| 7.8.2.5 | Tạo quan hệ nội bộ giữa xét nghiệm và kết quả | P1 | Cạnh `HAS_RESULT` nội bộ | Ghép đúng tên xét nghiệm với kết quả gần nhất. |
| 7.8.2.6 | Chốt chính sách ranh giới xét nghiệm | P1 | Cấu hình luật | Không nuốt cả đoạn dài không phải tên xét nghiệm. |
| 7.8.2.7 | Kiểm thử bộ phân tích xét nghiệm | P1 | `tests/test_lab_parser.py` | Qua các định dạng xét nghiệm chính. |

#### 7.8.3. Phát hiện chẩn đoán

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 7.8.3.1 | So khớp bí danh ICD | P1 | `extraction/diagnosis_dictionary.py` | Phát hiện bệnh có bí danh trong ICD. |
| 7.8.3.2 | Dùng tín hiệu ngữ cảnh chẩn đoán | P1 | Bộ phát hiện chẩn đoán | Nhận diện theo các cụm như chẩn đoán, kết luận, mắc, theo dõi. |
| 7.8.3.3 | Làm sạch đoạn trích chẩn đoán | P1 | Hậu xử lý chẩn đoán | Loại phần tín hiệu nếu không thuộc tên bệnh. |
| 7.8.3.4 | Chặn từ bệnh chung chung | P1 | Bộ phát hiện chẩn đoán | Không nhận nhầm “bị bệnh 1 tuần nay”. |
| 7.8.3.5 | Xử lý nhầm lẫn triệu chứng và chẩn đoán | P1 | Bộ xử lý xung đột | Không nhận nhầm các cụm như “đau thượng vị” thành chẩn đoán. |
| 7.8.3.6 | Kiểm thử phát hiện chẩn đoán | P1 | `tests/test_diagnosis_extraction.py` | Qua các ca chẩn đoán mẫu. |

#### 7.8.4. Phát hiện triệu chứng

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 7.8.4.1 | Tạo từ điển triệu chứng | P1 | `resources/symptom_aliases.csv` | Có các triệu chứng phổ biến. |
| 7.8.4.2 | So khớp cụm triệu chứng | P1 | `extraction/symptom_dictionary.py` | Phát hiện cụm đầy đủ như “ho đờm xanh”, “đau thượng vị”. |
| 7.8.4.3 | Mở rộng theo tính chất và vị trí | P1 | Bộ phát hiện triệu chứng | Giữ mức độ, vị trí và tính chất trong đoạn trích. |
| 7.8.4.4 | Dùng tín hiệu ngữ cảnh triệu chứng | P2 | Bộ phát hiện triệu chứng | Nhận diện theo cụm như vào viện vì, than, có biểu hiện. |
| 7.8.4.5 | Chặn nhận diện quá rộng | P1 | Bộ phát hiện triệu chứng | Không bắt các từ quá chung nếu thiếu ngữ cảnh. |
| 7.8.4.6 | Kiểm thử phát hiện triệu chứng | P1 | `tests/test_symptom_extraction.py` | Qua các ca triệu chứng mẫu. |

### 7.9. Xác định ngữ cảnh lâm sàng

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 8.1 | Tạo giao diện xác định ngữ cảnh | P1 | `assertion/base.py` | Nhận khái niệm và ngữ cảnh, trả danh sách nhãn. |
| 8.2 | Tạo từ điển tín hiệu phủ định | P1 | `assertion/cues.py` | Có các cụm như không, chưa ghi nhận, không thấy, phủ nhận. |
| 8.3 | Tạo từ điển tín hiệu người nhà | P1 | `assertion/cues.py` | Có các từ như bố, mẹ, gia đình, tiền sử gia đình. |
| 8.4 | Tạo từ điển tín hiệu tiền sử | P1 | `assertion/cues.py` | Có các cụm như tiền sử, trước đây, đã từng, đã dùng. |
| 8.5 | Tạo logic phạm vi tác động | P1 | `assertion/scope.py` | Tín hiệu chỉ tác động lên khái niệm trong phạm vi hợp lý. |
| 8.6 | Tạo luật dừng phạm vi | P1 | `assertion/scope.py` | Dừng tại dấu câu hoặc từ chuyển ý như nhưng, tuy nhiên, còn. |
| 8.7 | Tạo bộ phát hiện phủ định | P1 | `assertion/negation.py` | “Không sốt, còn ho” chỉ phủ định “sốt”. |
| 8.8 | Tạo bộ phát hiện người nhà | P1 | `assertion/family.py` | “Mẹ bệnh nhân bị X” gán `isFamily` cho X. |
| 8.9 | Tạo bộ phát hiện tiền sử | P1 | `assertion/historical.py` | “Tiền sử hen” hoặc “đã dùng thuốc X” được gán `isHistorical`. |
| 8.10 | Xử lý xung đột ngữ cảnh | P1 | `assertion/resolve.py` | Xử lý trường hợp một khái niệm vừa có dấu hiệu cũ vừa hiện tại. |
| 8.11 | Kiểm thử ngữ cảnh | P1 | `tests/test_assertion.py` | Qua các ca phủ định, người nhà và tiền sử khó. |
| 8.12 | Tạo báo cáo ngữ cảnh | P2 | Báo cáo gỡ lỗi | Thống kê số khái niệm có nhãn ngữ cảnh theo từng tệp. |

### 7.10. Ánh xạ ICD và RxNorm bằng phương pháp nền tảng

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 9.1 | Tạo giao diện chung cho bộ ánh xạ | P1 | `normalization/base.py` | Nhận khái niệm, trả mã ứng viên. |
| 9.2 | Tạo đối tượng điểm mã ứng viên | P1 | `CandidateCode` | Điểm số có thể tái lập, có lý do chọn. |
| 9.3 | Hợp nhất mã ứng viên từ nhiều nguồn | P1 | `normalization/merge.py` | Gộp mã từ khớp chính xác, gần đúng và BM25 mà không trùng. |
| 9.4 | Sắp xếp mã ứng viên | P0 | Đầu ra bộ ánh xạ | Mã được sắp theo điểm giảm dần. |
| 9.5 | Cắt số lượng mã ứng viên | P1 | Đầu ra bộ ánh xạ | Tuân thủ chính sách số lượng mã cho ICD và RxNorm. |
| 9.6 | Khớp chính xác sau thường hóa | P1 | `normalization/exact.py` | Khớp được bí danh sau khi thường hóa. |
| 9.7 | Khớp gần đúng | P1 | `normalization/fuzzy.py` | Xử lý lỗi dấu, hoa thường, khoảng trắng và dấu câu. |
| 9.8 | Tạo chỉ mục BM25 | P1 | `normalization/bm25.py` | Tạo được chỉ mục từ các bí danh trong cơ sở tri thức. |
| 9.9 | Truy hồi bằng BM25 | P1 | Bộ ánh xạ BM25 | Lấy được danh sách mã ứng viên ban đầu. |
| 9.10 | Hiệu chỉnh ngưỡng nền tảng | P1 | Cấu hình ngưỡng | Có ngưỡng riêng cho ICD và RxNorm. |
| 9.11 | Kiểm thử ánh xạ nền tảng | P1 | `tests/test_mapping_baseline.py` | Không sinh mã ngoài cơ sở tri thức. |

#### 7.10.1. Ánh xạ riêng cho ICD

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 9.10.1 | Tạo bộ ánh xạ ICD | P1 | `normalization/icd_mapper.py` | Chỉ chạy cho loại `CHẨN_ĐOÁN`. |
| 9.10.2 | Tăng điểm theo mã cha và chương bệnh | P1 | Đặc trưng điểm ICD | Ứng viên cùng nhóm bệnh phù hợp được ưu tiên. |
| 9.10.3 | Chốt chính sách mức độ đặc hiệu | P1 | Bộ ánh xạ ICD | Nếu văn bản thiếu chi tiết, cho phép mã không đặc hiệu phù hợp. |
| 9.10.4 | Cấu hình số lượng ICD | P1 | Cấu hình | Mặc định tối đa 3 mã, có thể thử 5 mã khi đánh giá. |
| 9.10.5 | Tạo vết giải thích ICD | P2 | Báo cáo gỡ lỗi nội bộ | Biết mã thắng nhờ khớp chính xác, gần đúng, BM25 hay bản thể học. |

#### 7.10.2. Ánh xạ riêng cho RxNorm

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 9.10.6 | Tạo bộ ánh xạ RxNorm | P1 | `normalization/rxnorm_mapper.py` | Chỉ chạy cho loại `THUỐC`. |
| 9.10.7 | Tách hoạt chất | P1 | Bộ ánh xạ RxNorm | Tách được hoạt chất nếu cơ sở tri thức có siêu dữ liệu. |
| 9.10.8 | Tách hàm lượng hoặc nồng độ | P1 | Bộ ánh xạ RxNorm | Tách được các dạng như `0.4 MG/ML`, `500 mg`. |
| 9.10.9 | Tách dạng bào chế nếu có | P2 | Bộ ánh xạ RxNorm | Nhận diện viên, dung dịch, tiêm nếu cơ sở tri thức có thông tin. |
| 9.10.10 | Tạo điểm có cấu trúc | P1 | Bộ ánh xạ RxNorm | Ưu tiên khớp đúng hoạt chất và hàm lượng. |
| 9.10.11 | Chốt số lượng RxNorm | P1 | Cấu hình | Khớp rõ trả 1 mã; mơ hồ tối đa 3 mã. |
| 9.10.12 | Kiểm thử ánh xạ RxNorm | P1 | `tests/test_rxnorm_mapping.py` | Khớp đúng các thuốc mẫu nếu cơ sở tri thức có mã. |

### 7.11. Suy luận bản thể học

Lớp suy luận bản thể học không nhất thiết xuất thêm trường trong JSON. Vai trò chính là hỗ trợ xếp hạng lại mã ứng viên, loại bỏ mã không phù hợp và tạo vết giải thích nội bộ.

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 10.1 | Tạo mô hình đồ thị nội bộ | P1 | `ontology/graph.py` | Có nút cho khái niệm, mã, ngữ cảnh và kết quả xét nghiệm. |
| 10.2 | Tạo danh sách loại nút | P1 | Lược đồ đồ thị | Có nút khái niệm, mã ICD, mã RxNorm, nhãn ngữ cảnh, kết quả xét nghiệm. |
| 10.3 | Tạo danh sách loại cạnh | P1 | Lược đồ đồ thị | Có cạnh ánh xạ, có kết quả, có ngữ cảnh, cùng mã cha, cùng hoạt chất. |
| 10.4 | Thêm đặc trưng ICD | P1 | `ontology/icd_features.py` | Dùng mã cha, chương bệnh và mức độ đặc hiệu. |
| 10.5 | Thêm đặc trưng RxNorm | P1 | `ontology/rxnorm_features.py` | Dùng loại khái niệm thuốc, hoạt chất, hàm lượng, dạng bào chế. |
| 10.6 | Thêm quan hệ xét nghiệm-kết quả | P1 | Bộ tạo đồ thị | Ghép đúng tên xét nghiệm với kết quả. |
| 10.7 | Thêm quan hệ khái niệm-ngữ cảnh | P1 | Bộ tạo đồ thị | Gắn khái niệm với nhãn phủ định, người nhà hoặc tiền sử. |
| 10.8 | Tạo bộ xếp hạng lại theo bản thể học | P1 | `ontology/rerank.py` | Điểm mã ứng viên được điều chỉnh bằng đặc trưng bản thể học. |
| 10.9 | Tạo bộ xử lý xung đột | P1 | `ontology/conflicts.py` | Giảm điểm hoặc loại mã không phù hợp với ngữ cảnh và siêu dữ liệu. |
| 10.10 | Cắt mã ứng viên theo bản thể học | P1 | Tích hợp vào bộ ánh xạ | Loại ứng viên sai loại, sai hàm lượng hoặc sai nhóm rõ ràng. |
| 10.11 | Tạo giải thích gỡ lỗi | P2 | `reports/reasoning_trace.json` | Có lý do vì sao mã được chọn hoặc bị loại. |
| 10.12 | Kiểm thử suy luận bản thể học | P1 | `tests/test_ontology_reasoning.py` | Xếp hạng lại và loại mã có thể tái lập. |

### 7.12. Điều phối luồng xử lý hoàn chỉnh

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 11.1 | Tạo luồng xử lý cho một bản ghi | P0 | `pipeline/record_pipeline.py` | Nhận văn bản, trả kết quả JSON nội bộ. |
| 11.2 | Thêm bước tiền xử lý | P0 | Luồng xử lý | Có bản thường hóa, ánh xạ vị trí và các đoạn văn bản. |
| 11.3 | Thêm bước phát hiện khái niệm | P1 | Luồng xử lý | Trả danh sách khái niệm thô. |
| 11.4 | Thêm bước hợp nhất và xử lý loại | P1 | Luồng xử lý | Danh sách khái niệm sạch hơn, ít chồng lấn. |
| 11.5 | Thêm bước xác định ngữ cảnh | P1 | Luồng xử lý | Gán nhãn ngữ cảnh phù hợp. |
| 11.6 | Thêm bước ánh xạ mã | P1 | Luồng xử lý | Gán mã ICD/RxNorm cho đúng loại. |
| 11.7 | Thêm bước suy luận bản thể học | P1 | Luồng xử lý | Xếp hạng lại và cắt mã ứng viên. |
| 11.8 | Thêm bước kiểm tra hợp lệ | P0 | Luồng xử lý | Kết quả trước khi ghi phải qua kiểm tra. |
| 11.9 | Thêm bước ghi đầu ra | P0 | Luồng xử lý | Vị trí cuối được chuyển đúng sang dạng bao gồm ký tự cuối. |
| 11.10 | Thêm tệp gỡ lỗi tùy chọn | P2 | Cấu hình gỡ lỗi | Tệp gỡ lỗi không được trộn vào JSON cuối. |
| 11.11 | Kiểm thử toàn luồng trên ví dụ mẫu | P0 | `tests/test_e2e_sample.py` | Văn bản mẫu sinh JSON hợp lệ. |

### 7.13. Bộ kiểm thử khó và đánh giá nội bộ

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 12.1 | Thiết kế định dạng bộ kiểm thử khó | P2 | `data/dev/hard_cases.jsonl` | Có văn bản và nhãn mong đợi. |
| 12.2 | Tạo 30 đến 50 câu khó | P2 | Bộ kiểm thử khó | Bao phủ triệu chứng, chẩn đoán, thuốc, xét nghiệm và ngữ cảnh. |
| 12.3 | Tạo ca phủ định | P2 | Bộ kiểm thử khó | Có các câu như “không sốt, còn ho”. |
| 12.4 | Tạo ca người nhà | P2 | Bộ kiểm thử khó | Có các câu như “mẹ bệnh nhân bị X”. |
| 12.5 | Tạo ca tiền sử | P2 | Bộ kiểm thử khó | Có các câu như “tiền sử X”, “đã dùng thuốc Y”. |
| 12.6 | Tạo ca xét nghiệm-kết quả | P2 | Bộ kiểm thử khó | Có các dạng `TÊN: GIÁ_TRỊ` và tên có mô tả trong ngoặc. |
| 12.7 | Tạo ca thuốc có hàm lượng | P2 | Bộ kiểm thử khó | Có hoạt chất, nồng độ và đơn vị. |
| 12.8 | Tạo ca chẩn đoán mơ hồ | P2 | Bộ kiểm thử khó | Kiểm tra chính sách số lượng mã ICD. |
| 12.9 | Tạo bộ chấm vị trí và loại khái niệm | P2 | `evaluation/entity_scorer.py` | Tính được độ chính xác, độ bao phủ và điểm F1 nếu có nhãn. |
| 12.10 | Tạo bộ chấm ngữ cảnh | P2 | `evaluation/assertion_scorer.py` | Đánh giá nhãn phủ định, người nhà và tiền sử. |
| 12.11 | Tạo bộ chấm mã ứng viên | P2 | `evaluation/mapping_scorer.py` | Tính được độ đúng trong danh sách mã ứng viên nếu có nhãn. |
| 12.12 | Tạo báo cáo lỗi | P2 | `reports/error_analysis.md` | Liệt kê bỏ sót, nhận nhầm, sai ranh giới, sai mã, sai ngữ cảnh. |
| 12.13 | Điều chỉnh ngưỡng trên bộ kiểm thử khó | P2 | Cập nhật cấu hình | Ngưỡng và số lượng mã không còn dựa vào phỏng đoán. |

### 7.14. Bản nộp nền tảng đầu tiên

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 13.1 | Chạy luồng trên ví dụ mẫu | P0 | Kết quả mẫu | JSON qua kiểm tra hợp lệ. |
| 13.2 | Chạy luồng trên 100 bản ghi kiểm thử | P0 | Thư mục `submission/*.json` | Ghi đủ 100 tệp. |
| 13.3 | Chạy kiểm tra nghiêm ngặt toàn bộ | P0 | Báo cáo kiểm tra | 100% JSON hợp lệ. |
| 13.4 | Kiểm tra không có trường gỡ lỗi | P0 | JSON cuối | Không có trường ngoài lược đồ. |
| 13.5 | Kiểm tra mã trong cơ sở tri thức | P0 | Báo cáo kiểm tra | Không có mã ngoài ICD/RxNorm. |
| 13.6 | Kiểm tra vị trí ký tự | P0 | Báo cáo kiểm tra | Không có vị trí không hợp lệ. |
| 13.7 | Đóng gói bản nộp | P3 | Tệp nén bản nộp | Đúng cấu trúc ban tổ chức yêu cầu. |
| 13.8 | Tạo tệp mô tả bản nộp | P3 | `manifest.json` | Ghi cấu hình, phiên bản và thống kê chạy. |

### 7.15. Rà soát thủ công và hoàn thiện trên 100 bản ghi

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 14.1 | Tạo báo cáo khái niệm theo từng bản ghi | P1 | `reports/entities_by_record.md` | Dễ đọc từng bản ghi. |
| 14.2 | Tạo báo cáo chẩn đoán chưa ánh xạ | P1 | `reports/unmapped_diagnoses.md` | Biết chẩn đoán nào chưa có mã. |
| 14.3 | Tạo báo cáo thuốc chưa ánh xạ | P1 | `reports/unmapped_drugs.md` | Biết thuốc nào chưa có RxNorm. |
| 14.4 | Tạo báo cáo mã ứng viên độ tin cậy thấp | P2 | Báo cáo rà soát | Xác định các ca ánh xạ mơ hồ. |
| 14.5 | Tạo báo cáo chồng lấn và xung đột | P1 | Báo cáo rà soát | Phát hiện lỗi ranh giới và loại khái niệm. |
| 14.6 | Rà soát thủ công 100 tệp đầu ra | P1 | Ghi chú lỗi | Bổ sung luật và bí danh cho lỗi rõ ràng. |
| 14.7 | Bổ sung bí danh ICD | P1 | Cập nhật bí danh | Tăng độ bao phủ chẩn đoán. |
| 14.8 | Bổ sung bí danh RxNorm | P1 | Cập nhật bí danh | Tăng độ chính xác ánh xạ thuốc. |
| 14.9 | Bổ sung bí danh triệu chứng | P1 | Cập nhật bí danh | Tăng độ bao phủ triệu chứng. |
| 14.10 | Bổ sung mẫu xét nghiệm | P1 | Cập nhật bộ phân tích | Giảm lỗi bỏ sót tên xét nghiệm và kết quả. |
| 14.11 | Chạy kiểm thử hồi quy sau mỗi sửa đổi | P0 | Báo cáo kiểm thử | Sửa lỗi mới không phá các ca đã đúng. |

### 7.16. Mô hình học máy cho nhận diện khái niệm và ngữ cảnh

Chỉ thực hiện sau khi bản nền tảng bằng luật đã chạy ổn định và qua kiểm tra hợp lệ.

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 15.1 | Chuẩn hóa định dạng dữ liệu huấn luyện | P2 | `data/train/*.jsonl` | Có văn bản, vị trí và nhãn. |
| 15.2 | Tạo bộ sinh dữ liệu tổng hợp | P2 | `data_generation/templates.py` | Sinh câu có đánh dấu vị trí chính xác. |
| 15.3 | Tạo mẫu cho triệu chứng, chẩn đoán, thuốc, xét nghiệm | P2 | Tệp mẫu dữ liệu | Bao phủ các loại khái niệm chính. |
| 15.4 | Tạo mẫu cho ca ngữ cảnh khó | P2 | Tệp mẫu dữ liệu | Bao phủ phủ định, người nhà và tiền sử. |
| 15.5 | Diễn đạt lại bằng mô hình ngôn ngữ nếu cần | P3 | Dữ liệu sinh thêm | Mô hình phải giữ dấu đánh dấu; không được tự tạo vị trí. |
| 15.6 | Chuyển dấu đánh dấu thành vị trí ký tự | P2 | Bộ chuyển đổi | Vị trí được tính tự động và chính xác. |
| 15.7 | Huấn luyện mô hình nhận diện khái niệm | P2 | Mô hình đã huấn luyện | Cải thiện độ bao phủ trên bộ kiểm thử khó. |
| 15.8 | Tạo bộ suy luận cho mô hình nhận diện | P2 | `extraction/model_ner.py` | Trả về khái niệm theo giao diện chung. |
| 15.9 | Hợp nhất kết quả mô hình và luật | P2 | Chính sách hợp nhất | Mô hình không phá các đoạn luật có độ chính xác cao. |
| 15.10 | Huấn luyện bộ phân loại ngữ cảnh | P2 | Mô hình ngữ cảnh | Cải thiện các ca khó so với luật đơn thuần. |
| 15.11 | Tạo bộ suy luận cho phân loại ngữ cảnh | P2 | `assertion/model_classifier.py` | Chỉ dùng khi luật có độ tin cậy thấp hoặc khi cấu hình bật. |
| 15.12 | Điều chỉnh ngưỡng mô hình | P2 | Cấu hình cập nhật | Ngưỡng dựa trên bộ kiểm thử khó. |
| 15.13 | Tạo báo cáo so sánh có và không có mô hình | P3 | `reports/ablation.md` | Biết mô hình có cải thiện thật hay không. |

### 7.17. Truy hồi theo vector, xếp hạng lại và kiểm chứng bằng mô hình ngôn ngữ lớn

Đây là nhóm tăng điểm, không phải xương sống của hệ thống.

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 16.1 | Tạo tập văn bản biểu diễn cho ICD/RxNorm | P2 | Kho văn bản mã và bí danh | Mỗi bí danh liên kết được về mã chuẩn. |
| 16.2 | Sinh vector biểu diễn | P2 | Tệp vector hoặc chỉ mục | Có thể tái tạo từ cấu hình. |
| 16.3 | Tạo chỉ mục FAISS | P2 | `indexes/faiss_*` | Truy vấn trả về danh sách gần nhất. |
| 16.4 | Tạo bộ truy hồi theo vector | P2 | `normalization/dense.py` | Gộp được với ứng viên từ phương pháp chữ. |
| 16.5 | Tạo định dạng cặp để xếp hạng lại | P2 | Bộ tạo đầu vào xếp hạng | Kết hợp khái niệm, ngữ cảnh và mô tả mã ứng viên. |
| 16.6 | Tạo bộ xếp hạng lại | P2 | `normalization/reranker.py` | Xếp hạng lại danh sách mã ổn định. |
| 16.7 | Điều chỉnh ngưỡng và số lượng mã sau xếp hạng | P2 | Cấu hình cập nhật | Cải thiện ánh xạ trên bộ kiểm thử khó. |
| 16.8 | Tạo mẫu yêu cầu kiểm chứng bằng mô hình ngôn ngữ lớn | P3 | Mẫu yêu cầu | Mô hình chỉ được chọn mã trong danh sách ứng viên. |
| 16.9 | Kiểm tra định dạng đầu ra của mô hình ngôn ngữ lớn | P3 | Bộ phân tích kết quả | Kết quả sai định dạng bị loại. |
| 16.10 | Tạo hàng rào an toàn cho mô hình ngôn ngữ lớn | P3 | Cấu hình bảo vệ | Không cho mô hình tự sinh mã hoặc khái niệm vào kết quả cuối. |
| 16.11 | Đo thời gian chạy | P3 | Báo cáo tốc độ | Biết hệ thống có chạy kịp 100 bản ghi hay không. |
| 16.12 | So sánh các cấu hình ánh xạ | P3 | Báo cáo so sánh | Chỉ giữ mô-đun nâng cao nếu cải thiện rõ. |

### 7.18. Kiểm thử

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 17.1 | Kiểm thử mô hình dữ liệu | P0 | `tests/test_schemas.py` | Mô hình kiểm tra dữ liệu đúng. |
| 17.2 | Kiểm thử bộ ghi đầu ra | P0 | `tests/test_writer.py` | Chuyển `[start, end)` sang `[start, end - 1]` đúng. |
| 17.3 | Kiểm thử bộ kiểm tra hợp lệ | P0 | `tests/test_validator.py` | Bắt được lỗi lược đồ, vị trí và mã. |
| 17.4 | Kiểm thử tiền xử lý | P0 | `tests/test_preprocessing.py` | Truy vết vị trí ký tự chính xác. |
| 17.5 | Kiểm thử nạp cơ sở tri thức | P1 | `tests/test_kb_loader.py` | Nạp đúng mã và bí danh. |
| 17.6 | Kiểm thử bộ phát hiện khái niệm | P1 | Các tệp kiểm thử bộ phát hiện | Qua các ca thuốc, xét nghiệm, chẩn đoán và triệu chứng. |
| 17.7 | Kiểm thử xác định ngữ cảnh | P1 | `tests/test_assertion.py` | Qua các ca phạm vi khó. |
| 17.8 | Kiểm thử ánh xạ | P1 | `tests/test_mapping.py` | Mã đúng loại và nằm trong cơ sở tri thức. |
| 17.9 | Kiểm thử tích hợp một bản ghi | P0 | `tests/test_pipeline_single.py` | Toàn luồng một bản ghi chạy được. |
| 17.10 | Kiểm thử tích hợp hàng loạt | P0 | `tests/test_pipeline_batch.py` | Nhiều tệp đầu vào sinh nhiều tệp JSON. |
| 17.11 | Kiểm thử hồi quy trên bộ kiểm thử khó | P2 | `tests/test_hard_dev.py` | Sửa mới không làm giảm chất lượng ca cũ. |
| 17.12 | Kiểm thử định dạng bản nộp | P0 | `tests/test_submission_format.py` | Thư mục đầu ra cuối qua kiểm tra nghiêm ngặt. |

### 7.19. Tài liệu cho nhóm phát triển

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 18.1 | Cập nhật hướng dẫn chạy nền tảng | P0 | `00_README.md` | Thành viên mới chạy được hệ thống. |
| 18.2 | Cập nhật tài liệu quyết định | P0 | `02_DECISIONS_AND_ASSUMPTIONS.md` | Không còn câu hỏi mở liên quan đến đầu ra. |
| 18.3 | Mô tả kiến trúc hệ thống | P1 | `technical/01_SYSTEM_ARCHITECTURE.md` | Nhóm hiểu các bước xử lý. |
| 18.4 | Mô tả contract đầu ra | P0 | `product/04_OUTPUT_CONTRACT.md` | Nhóm không xuất sai trường hoặc sai loại. |
| 18.5 | Mô tả nạp cơ sở tri thức | P1 | `technical/03_DATA_AND_KB_DESIGN.md` | Nhóm hiểu định dạng ICD/RxNorm và chính sách bí danh. |
| 18.6 | Mô tả luật phát hiện khái niệm | P1 | `technical/04_ENTITY_EXTRACTION_DESIGN.md` | Nhóm biết luật nào đang chạy và vì sao. |
| 18.7 | Mô tả ánh xạ và xếp hạng lại | P1 | `technical/05_NORMALIZATION_MAPPING_DESIGN.md` | Nhóm hiểu điểm số và số lượng mã ứng viên. |
| 18.8 | Mô tả xác định ngữ cảnh | P1 | `technical/06_ASSERTION_AND_RELATION_DESIGN.md` | Nhóm hiểu phạm vi tác động và tín hiệu ngữ cảnh. |
| 18.9 | Mô tả suy luận bản thể học | P1 | `technical/13_ONTOLOGICAL_REASONING_DESIGN.md` | Vai trò của bản thể học được thể hiện rõ. |
| 18.10 | Mô tả đánh giá và phân tích lỗi | P2 | `technical/07_VALIDATION_AND_EVALUATION.md` | Nhóm biết cách đánh giá và gỡ lỗi. |
| 18.11 | Mô tả kế hoạch triển khai | P1 | `technical/08_IMPLEMENTATION_PLAN.md` | Nhóm biết thứ tự xây dựng. |
| 18.12 | Mô tả giới hạn đã biết | P2 | `docs/LIMITATIONS.md` | Nhóm hiểu rủi ro và giới hạn còn lại. |

### 7.20. Tái lập kết quả và vận hành nhẹ

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 19.1 | Quản lý phiên bản cấu hình | P1 | `configs/*.yaml` | Mỗi lần chạy biết dùng cấu hình nào. |
| 19.2 | Cố định hạt giống ngẫu nhiên | P2 | Tiện ích cấu hình | Kết quả học máy và xếp hạng có thể tái lập ở mức hợp lý. |
| 19.3 | Ghi siêu dữ liệu lần chạy | P2 | `run_manifest.json` | Ghi mã phiên bản, cấu hình và phiên bản cơ sở tri thức. |
| 19.4 | Quy ước thư mục hiện vật | P1 | `artifacts/` | Không lẫn mô hình, chỉ mục và đầu ra. |
| 19.5 | Tạo bộ nhớ đệm cho cơ sở tri thức và chỉ mục | P2 | Tệp bộ nhớ đệm | Không tạo lại chỉ mục nếu không cần. |
| 19.6 | Tạo Dockerfile nếu cần | P3 | `Dockerfile` | Có thể tái tạo môi trường chạy trên máy khác. |
| 19.7 | Tạo kiểm tra tự động cơ bản nếu cần | P3 | Cấu hình kiểm tra tự động | Chạy được kiểm thử cơ bản và kiểm tra định dạng. |

### 7.21. Hoàn thiện bản nộp cuối

| Mã việc | Công việc | Ưu tiên | Sản phẩm bàn giao | Tiêu chí nghiệm thu |
|---|---:|---:|---|---|
| 20.1 | Dọn thư mục đầu ra cuối | P0 | `submission/` sạch | Chỉ chứa tệp JSON cần nộp. |
| 20.2 | Chạy lại suy luận từ đầu | P0 | Tệp JSON cuối | Không dùng lẫn kết quả cũ. |
| 20.3 | Kiểm tra nghiêm ngặt toàn bộ | P0 | Báo cáo qua kiểm tra | Không có lỗi lược đồ, vị trí hoặc mã. |
| 20.4 | So sánh số lượng tệp | P0 | Kịch bản kiểm tra | Số tệp JSON bằng số tệp TXT. |
| 20.5 | Kiểm tra tên tệp | P0 | Kịch bản kiểm tra | `1.txt` tương ứng `1.json`. |
| 20.6 | Kiểm tra mã hóa JSON | P0 | Kịch bản kiểm tra | Tệp đọc được bằng thư viện JSON của Python. |
| 20.7 | Kiểm tra không có trường thừa | P0 | Kịch bản kiểm tra | Không có trường gỡ lỗi, quan hệ hoặc thông tin bệnh nhân ngoài lược đồ. |
| 20.8 | Kiểm tra thứ tự mã ứng viên | P1 | Kịch bản kiểm tra | Mã ứng viên sắp theo điểm giảm dần. |
| 20.9 | Nén đúng cấu trúc | P3 | Tệp nộp | Mở tệp nén thấy đúng thư mục và tệp. |
| 20.10 | Lưu lại thông tin tái lập | P3 | Lưu trữ nội bộ | Có thể tái tạo bản nộp nếu cần. |

---

## 8. Đường triển khai ngắn nhất để có bản nộp hợp lệ

Nếu thời gian hạn chế, ưu tiên chuỗi công việc sau:

1. Tạo kiểu dữ liệu và danh sách giá trị hợp lệ.
2. Tạo bộ đọc văn bản và bộ ghi JSON.
3. Áp dụng quy ước vị trí nội bộ `[start, end)` và đầu ra `[start, end - 1]`.
4. Tạo bộ kiểm tra hợp lệ nghiêm ngặt.
5. Tạo bộ chạy hàng loạt.
6. Nạp ICD và RxNorm.
7. Tạo luật phát hiện thuốc, xét nghiệm và kết quả xét nghiệm.
8. Tạo từ điển phát hiện chẩn đoán và triệu chứng.
9. Tạo ánh xạ chính xác, gần đúng và BM25.
10. Tạo luật xác định phủ định, người nhà và tiền sử.
11. Tạo suy luận bản thể học tối thiểu để cắt và xếp hạng lại mã.
12. Chạy toàn bộ trên 100 tệp.
13. Kiểm tra nghiêm ngặt và đóng gói bản nộp.

Đây là đường ngắn nhất để có một hệ thống nộp được, ổn định và có điểm thực. Sau đó mới mở rộng bằng mô hình học máy, truy hồi theo vector, xếp hạng lại nâng cao hoặc kiểm chứng bằng mô hình ngôn ngữ lớn.

---

## 9. Tiêu chí hoàn thành toàn dự án

Dự án được xem là hoàn thành khi đáp ứng tất cả điều kiện sau:

1. Chạy được toàn bộ thư mục đầu vào và sinh đủ tệp JSON tương ứng.
2. Toàn bộ tệp JSON qua kiểm tra hợp lệ nghiêm ngặt.
3. Không có trường ngoài lược đồ chính thức.
4. Không có loại khái niệm ngoài năm loại được phép.
5. Không có nhãn ngữ cảnh ngoài ba nhãn được phép.
6. Không có mã ICD hoặc RxNorm ngoài cơ sở tri thức được cung cấp.
7. Vị trí ký tự trong đầu ra trỏ đúng vào văn bản gốc.
8. Có khả năng tái tạo bản nộp từ cấu hình và mã nguồn hiện tại.
9. Có báo cáo phân tích lỗi và ít nhất một vòng cải thiện dựa trên lỗi thật.
10. Các mô-đun học máy hoặc mô hình ngôn ngữ lớn, nếu dùng, không phá vỡ contract đầu ra.

---

## 10. Rủi ro chính và cách kiểm soát

| Rủi ro | Mức độ | Cách kiểm soát |
|---|---:|---|
| Sai vị trí ký tự | Rất cao | Dùng quy ước nội bộ rõ ràng, kiểm tra truy vết vị trí và kiểm tra trước khi ghi. |
| Xuất sai lược đồ JSON | Rất cao | Dùng bộ kiểm tra hợp lệ nghiêm ngặt và không cho trường ngoài danh sách. |
| Sinh mã ICD/RxNorm không tồn tại | Rất cao | Mọi mã ứng viên phải đi qua kiểm tra tồn tại trong cơ sở tri thức. |
| Nhầm triệu chứng với chẩn đoán | Cao | Dùng luật xử lý xung đột, tín hiệu ngữ cảnh và bộ kiểm thử khó. |
| Phủ định sai phạm vi | Cao | Dùng luật phạm vi, luật dừng phạm vi và kiểm thử ca khó. |
| Nhầm bệnh của người nhà thành bệnh nhân | Cao | Dùng tín hiệu người nhà và phạm vi ngữ cảnh. |
| Mô hình ngôn ngữ lớn tạo kết quả không kiểm soát | Cao | Chỉ dùng làm bộ kiểm chứng hoặc chọn trong danh sách ứng viên. |
| Thêm học máy quá sớm | Trung bình đến cao | Chỉ huấn luyện sau khi hệ thống nền tảng chạy ổn định. |
| Không có bộ kiểm thử khó | Cao | Tạo 30 đến 50 câu khó trước khi điều chỉnh ngưỡng. |
| Sửa luật làm hỏng ca cũ | Trung bình | Chạy kiểm thử hồi quy sau mỗi thay đổi. |

---

## 11. Nguyên tắc quản trị triển khai

1. Không thay đổi contract đầu ra nếu không có quyết định rõ ràng.
2. Mỗi luật mới phải có ví dụ đúng và ví dụ phản ví dụ.
3. Mỗi thay đổi ngưỡng ánh xạ phải được ghi trong cấu hình.
4. Không đưa thông tin gỡ lỗi vào JSON cuối.
5. Không dựa vào mô hình ngôn ngữ lớn để tự tạo vị trí ký tự hoặc mã chuẩn.
6. Mọi thay đổi ảnh hưởng đến bản nộp phải chạy kiểm tra nghiêm ngặt toàn bộ.
7. Ưu tiên độ ổn định và khả năng nộp bài trước khi tối ưu độ bao phủ.
8. Nếu một mô-đun nâng cao không cải thiện kết quả, tắt bằng cấu hình thay vì giữ vì lý do kỹ thuật.

---

## 12. Kết luận

Chiến lược triển khai đúng cho dự án này là xây dựng một luồng xử lý hợp lệ từ đầu đến cuối trước, sau đó cải thiện dần bằng luật, từ điển, ánh xạ, suy luận bản thể học và cuối cùng mới bổ sung học máy. Trọng tâm không phải là tạo một mô hình phức tạp ngay từ đầu, mà là bảo đảm mọi kết quả đều đúng lược đồ, đúng vị trí ký tự, đúng loại khái niệm và không chứa mã ngoài cơ sở tri thức.

Lộ trình tối ưu là:

```text
contract đầu ra
-> mô hình dữ liệu
-> kiểm tra hợp lệ
-> ghi đầu ra
-> chạy hàng loạt
-> nạp cơ sở tri thức
-> phát hiện khái niệm bằng luật
-> ánh xạ ICD/RxNorm
-> xác định ngữ cảnh
-> suy luận bản thể học
-> bộ kiểm thử khó
-> cải thiện bằng lỗi thật
-> học máy nếu thật sự cần
-> hoàn thiện bản nộp cuối
```

Nếu nhóm tuân thủ thứ tự này, dự án sẽ giảm rủi ro sai định dạng, sai vị trí và sai mã chuẩn; đồng thời vẫn có đường mở rộng rõ ràng để tăng điểm khi nền tảng đã ổn định.
