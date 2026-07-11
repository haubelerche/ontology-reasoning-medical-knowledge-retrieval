# Giải pháp trích xuất và chuẩn hóa tri thức y khoa

## 1. Context

Hồ sơ bệnh án tiếng Việt thường là văn bản bán cấu trúc: có tiêu đề, danh sách, viết tắt, lỗi chính tả, nhiều cách gọi cùng một bệnh/thuốc và thông tin ngữ cảnh như phủ định hoặc tiền sử. Nếu chỉ tìm từ khóa, hệ thống dễ coi “không ho” là bệnh nhân đang ho, gán bệnh của người thân cho bệnh nhân hoặc trả về mã chuẩn không tồn tại.

Dự án giải bài toán chuyển từng hồ sơ `.txt` thành danh sách thực thể có cấu trúc, giữ đúng vị trí trong văn bản và chuẩn hóa chẩn đoán/thuốc sang ontology được yêu cầu.

Đầu ra cần trả lời đồng thời bốn câu hỏi:

1. Cụm từ y khoa nằm ở đâu trong văn bản?
2. Cụm từ thuộc loại triệu chứng, xét nghiệm, kết quả, chẩn đoán hay thuốc?
3. Cụm từ đang được khẳng định, phủ định, nói về người thân hay thuộc tiền sử?
4. Nếu là chẩn đoán/thuốc, mã ICD-10/RxNorm phù hợp là gì?

## 2. Problem Statement

### 2.1. Hợp đồng chức năng

Mỗi file văn bản đầu vào phải tạo đúng một file JSON. Mỗi entity gồm:

- chuỗi `text` nguyên văn;
- span `position` chính xác;
- một trong năm `type` hợp lệ;
- danh sách `assertions` có kiểm soát;
- danh sách `candidates` đã được kiểm tra trong KB.

Sai một ký tự offset, một tên file hoặc một trường schema cũng có thể làm output không hợp lệ, ngay cả khi mô hình hiểu đúng nội dung.

### 2.2. Các nguồn bất định chính

| Nguồn bất định | Ví dụ | Rủi ro |
|---|---|---|
| Biến thể tiếng Việt | Có dấu/không dấu, viết tắt, lỗi OCR | Bỏ sót entity hoặc candidate |
| Span lồng/chồng lấn | Tên thuốc và hàm lượng, tên xét nghiệm dài | Trùng entity hoặc lệch boundary |
| Ngữ cảnh | “không sốt”, “mẹ bị tăng huyết áp” | Gán assertion sai |
| Chuẩn hóa | Tên thương mại, hoạt chất, hàm lượng | Trả mã RxNorm/ICD sai |
| Hồ sơ dài | Nhiều section và danh sách | Scope assertion/LLM lan sai |
| Dữ liệu nhãn nhỏ | Hard-dev chưa domain review | Overfit theo rule/alias nội bộ |

### 2.3. Yêu cầu phi chức năng theo Iron Triangle

| Trục | Yêu cầu thiết kế |
|---|---|
| Scalability | Xử lý batch, nạp KB một lần, truy hồi alias bằng SQLite thay vì quét toàn bộ KB |
| Reliability | Kết quả xác định, candidate phải tồn tại, validation fail-closed và có regression test |
| Latency | Luật/exact/FTS5 là đường chạy chính; LLM chỉ là fallback có cache |

Đối với sản phẩm hiện tại, reliability được ưu tiên trước recall tuyệt đối. False positive và output sai schema khó kiểm soát hơn một entity bị bỏ sót có thể phân tích được.

## 3. Technical Deep-Dive

### 3.1. Nguyên tắc kiến trúc

Giải pháp áp dụng chiến lược **deterministic first, local LLM fallback**:

- baseline phải tự chạy được trên CPU;
- mọi bước có hợp đồng dữ liệu rõ ràng;
- LLM không được tự sinh mã chuẩn;
- ontology và KB được dùng như ràng buộc, không chỉ là dữ liệu tham khảo;
- output luôn đi qua validator trước khi ghi.

### 3.2. Kiến trúc tổng thể

```text
File .txt
   |
   v
Record loader
   |
   v
Clinical section parser
   |
   +-------------------------------+
   |                               |
   v                               v
Rule/dictionary extractor     Local LLM extractor (hybrid)
   |                               |
   +---------------+---------------+
                   v
          Merge + span refinement
                   |
                   v
           Assertion rule engine
                   |
                   v
     Exact alias -> fuzzy -> FTS5/BM25
                   |
                   v
       Ontology-aware candidate rerank
                   |
                   v
          Schema/span/KB validation
                   |
                   v
              JSON output
```

### 3.3. Phân vùng hồ sơ

`ClinicalSectionParser` nhận diện vai trò của các vùng như bệnh sử hiện tại, tiền sử, gia đình, thuốc, xét nghiệm và thủ thuật. Section là tín hiệu quan trọng vì cùng một cụm từ có ý nghĩa khác nhau theo vị trí:

- thuốc trong “thuốc trước nhập viện” có xu hướng là `isHistorical`;
- bệnh trong “tiền sử gia đình” không thuộc trực tiếp bệnh nhân;
- số trong section xét nghiệm có khả năng là kết quả hơn là triệu chứng.

Phân vùng trước extraction làm giảm không gian tìm kiếm và giảm false positive mà không cần mô hình lớn.

### 3.4. Trích xuất thực thể

Baseline kết hợp:

- regex cho cấu trúc ổn định như giá trị xét nghiệm và hàm lượng;
- từ điển/alias y khoa;
- cue chẩn đoán và triệu chứng;
- parser cấu trúc thuốc;
- luật theo section.

Mỗi extractor trả `EntityCandidate` có span, type, confidence và nguồn. Bước merge giải quyết candidate trùng/chồng lấn; refinement loại span quá chung, span con dư thừa và thực thể không phù hợp section.

Lý do không dùng NER làm mặc định: hiện chưa có gold tiếng Việt đủ lớn và đã domain review. NER trên nhãn yếu có thể tăng recall trên tập nội bộ nhưng làm giảm reliability khi dữ liệu thay đổi.

### 3.5. Suy luận assertion

Assertion engine dùng cue và scope thay vì chỉ tìm từ khóa:

- phủ định: “không”, “chưa ghi nhận”, “âm tính”;
- gia đình: chủ thể như cha, mẹ, vợ/chồng;
- tiền sử: tiêu đề section và cue thời gian.

Scope được giới hạn theo câu, dấu phân cách và section để tránh lan assertion sang entity không liên quan. Assertion chỉ áp dụng cho triệu chứng, chẩn đoán và thuốc theo hợp đồng đầu ra.

### 3.6. Chuẩn hóa ICD-10 và RxNorm

Normalization sử dụng retrieval nhiều tầng:

1. **Exact alias:** nhanh và có precision cao.
2. **Curated clinical alias:** xử lý biến thể tiếng Việt đã kiểm soát.
3. **RapidFuzz:** chịu được lỗi chính tả và khác biệt token nhỏ.
4. **SQLite FTS5/BM25:** truy hồi candidate trên 159.591 alias mà không cần search server.
5. **Structural scoring:** dùng hoạt chất, brand, hàm lượng, dạng dùng và RxNorm TTY.
6. **Ontology reranking:** tăng nhất quán giữa candidate, section và relation nội bộ.

Candidate cuối cùng phải tồn tại trong KB. Thiết kế này ngăn hallucination mã và cho phép truy vết vì sao một candidate được chọn.

### 3.7. Vai trò ontology

Ontology không chỉ là bảng tra mã. Pipeline xây relation graph nội bộ cho:

- entity–candidate;
- entity–assertion;
- tên xét nghiệm–kết quả;
- các quan hệ hỗ trợ reranking.

Graph không được ghi vào JSON nộp bài vì schema không cho phép. Giá trị hiện tại của ontology là consistency checking và reranking; cần ablation benchmark để chứng minh mức cải thiện độc lập.

### 3.8. Hybrid LLM cục bộ

Hybrid dùng `llama.cpp` phục vụ Qwen2.5-7B-Instruct GGUF Q4_K_M tại localhost. Lựa chọn này giữ dữ liệu trên máy, không phụ thuộc API và nằm dưới giới hạn model 9B.

Các cơ chế kiểm soát:

- JSON schema ràng buộc output;
- chunking có overlap cho hồ sơ dài;
- retry và chia nhỏ chunk lỗi;
- cache để giảm latency lặp lại;
- span repair về đúng chuỗi nguồn;
- bộ lọc type/span trước khi merge;
- normalization vẫn do KB đảm nhiệm.

LLM hiện là thành phần thử nghiệm vì chưa có bằng chứng benchmark đủ mạnh rằng recall tăng bù được latency, VRAM và độ bất định.

### 3.9. Validation và failure policy

Trước khi ghi file, validator kiểm tra:

- entity có đúng năm trường;
- `text` khớp span trong văn bản;
- type/assertion hợp lệ;
- candidate đúng loại và tồn tại trong KB;
- file đầu ra tương ứng đúng input.

Batch cô lập lỗi theo record và trả danh sách lỗi. Cấu hình có thể kiểm soát fail-fast/worker, nhưng release phải coi lỗi validation là lỗi chặn đóng gói.

## 4. Lựa chọn công nghệ

### 4.1. Công nghệ đang dùng

| Công nghệ | Vai trò | Lý do chọn | Trade-off |
|---|---|---|---|
| Python 3.11–3.12 | Runtime chính | Hệ sinh thái NLP mạnh, phát triển nhanh, dễ test | Chậm hơn native code ở compute-heavy workload |
| Dataclass + type hints | Data contract nội bộ | Nhẹ, minh bạch, không ép serialization framework | Validation runtime phải viết rõ ràng |
| PyYAML | Cấu hình kế thừa | Dễ đọc và tái lập run | Cần validator config tốt hơn khi cấu hình lớn |
| Regex | Pattern extraction/assertion | Latency thấp, giải thích được | Khó mở rộng nếu luật tăng không kiểm soát |
| RapidFuzz | Fuzzy alias matching | Nhanh, phù hợp biến thể nhỏ | Có thể tăng false positive nếu threshold lỏng |
| JSONL | KB runtime tương thích | Dễ inspect, stream và version control | Kích thước/IO kém hơn Parquet |
| Parquet | Artifact release | Typed, nén tốt, đọc theo cột | Cần pandas/pyarrow |
| SQLite FTS5/BM25 | Lexical retrieval | Một file, không cần service, truy vấn nhanh | Không thay thế semantic retrieval |
| ICD-10 + RxNorm | Ontology chuẩn | Đúng yêu cầu chuẩn hóa bệnh/thuốc | Bao phủ alias tiếng Việt còn hạn chế |
| llama.cpp | LLM server cục bộ | Không gửi dữ liệu ra ngoài, hỗ trợ GGUF | Cần quản trị binary/GPU/model lớn |
| Qwen2.5-7B Q4_K_M | LLM fallback | Đa ngôn ngữ, dưới 9B, cân bằng VRAM/chất lượng | Quantization có thể giảm chất lượng |
| Pytest | Unit/integration regression | Đơn giản, fixture tốt, phù hợp CI | Không thay thế domain evaluation |

### 4.2. Công nghệ mới ở mức định hướng

`configs/full.yaml` khai báo NER, dense retrieval, cross-encoder và assertion classifier. Stack dự kiến gồm PyTorch, Transformers, SentenceTransformers và FAISS, nhưng chưa phải runtime production hiện tại.

Việc hoãn triển khai là có chủ đích: bottleneck hiện tại là chất lượng gold và hợp đồng đánh giá, không phải thiếu model phức tạp. Thêm dense/NER trước domain review sẽ tăng chi phí vận hành và khó xác định lỗi mà chưa chắc tăng chất lượng ngoài mẫu.

## 5. Strategic Recommendations

### 5.1. Chiến lược sản phẩm

Baseline nên tiếp tục là mặc định cho đến khi hybrid vượt qua ba điều kiện trên cùng benchmark:

| Điều kiện | Tiêu chí quyết định |
|---|---|
| Chất lượng | Recall/F1 tăng có ý nghĩa, precision không giảm quá acceptance gate |
| Reliability | Không tăng lỗi schema, span, timeout hoặc candidate không hợp lệ |
| Cost-to-serve | Latency/VRAM chấp nhận được hoặc LLM chỉ chạy trên subset có lợi |

### 5.2. Thứ tự đầu tư kỹ thuật

1. Khóa offset contract và domain-review hard-dev.
2. Phân tích error taxonomy của baseline.
3. Benchmark hybrid với latency p50/p95 và cache hit.
4. Ablation exact/fuzzy/BM25/ontology.
5. Chỉ sau đó mới quyết định đầu tư NER, dense retrieval hoặc cross-encoder.

### 5.3. Rủi ro còn lại

- Hard-dev nhỏ và chưa độc lập với quá trình phát triển.
- Alias ICD tiếng Việt chưa bao phủ đầy đủ thực hành lâm sàng.
- RxNorm snapshot/alias có thể không phản ánh mọi sản phẩm thuốc tại Việt Nam.
- Artifact cũ có nguy cơ dùng offset khác cấu hình hiện tại.
- Hybrid phụ thuộc GPU, model lớn và binary `llama.cpp` được tải bên ngoài.
- Chưa có CI bắt buộc lint, type-check và test trên môi trường sạch.

## 6. Tiêu chí thành công

Một giải pháp tốt không chỉ đạt F1 cao. Bản phát hành phải đồng thời:

- tạo đúng số file và đúng schema;
- không có lỗi span/boundary/containment;
- không trả mã ngoài KB;
- tái lập được từ config và manifest;
- có số liệu quality, reliability và latency;
- nêu rõ giới hạn dữ liệu và không được diễn giải như công cụ chẩn đoán.

Trạng thái thực thi và backlog cập nhật được duy trì tại [WORKLOG.md](WORKLOG.md); hướng dẫn cài đặt và vận hành nằm tại [README.md](README.md).
