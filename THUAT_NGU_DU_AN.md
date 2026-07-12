# Từ điển thuật ngữ dự án trích xuất và chuẩn hóa tri thức y khoa

## 1. Context

Tài liệu này giải thích các thuật ngữ y khoa, dữ liệu, NLP, truy hồi thông tin, ontology, LLM, đánh giá và vận hành được dùng trong đề bài hoặc mã nguồn. Mục tiêu là giúp người mới đọc được toàn bộ luồng:

```text
Bệnh án tự do
  -> tìm cụm từ y khoa và vị trí của chúng
  -> phân loại thực thể
  -> suy luận phủ định/gia đình/tiền sử
  -> ánh xạ chẩn đoán và thuốc sang mã chuẩn
  -> kiểm tra, chấm điểm và đóng gói kết quả
```

Ba trạng thái dưới đây được dùng để tránh nhầm giữa yêu cầu, chức năng đang chạy và kiến trúc dự kiến:

| Trạng thái | Ý nghĩa |
|---|---|
| **Đang dùng** | Có trong đường chạy `baseline` hoặc `hybrid` hiện tại |
| **Có trong đề bài** | Cần hiểu để đọc yêu cầu, nhưng không nhất thiết được triển khai thành một mô-đun riêng |
| **Định hướng** | Được cấu hình trong `full` mode hoặc dependencies, chưa phải đường chạy production hoàn chỉnh |

> Phạm vi an toàn: đây là tài liệu kỹ thuật về xử lý dữ liệu y khoa, không phải hướng dẫn chẩn đoán hay điều trị.

## 2. Problem Statement: dự án đang giải bài toán gì?

### 2.1. Năm loại thực thể đầu ra

| Nhãn | Giải thích | Ví dụ | Có mã chuẩn trong đầu ra? |
|---|---|---|---|
| `TRIỆU_CHỨNG` | Biểu hiện chủ quan hoặc dấu hiệu lâm sàng của người bệnh | ho, sốt, tức ngực | Không |
| `TÊN_XÉT_NGHIỆM` | Tên phép đo, xét nghiệm hoặc chỉ số | WBC, CRP, SpO2 | Không |
| `KẾT_QUẢ_XÉT_NGHIỆM` | Giá trị định lượng hoặc kết luận định tính của xét nghiệm | `14,43`, `âm tính`, `76,4%` | Không |
| `CHẨN_ĐOÁN` | Bệnh hoặc kết luận chẩn đoán | trào ngược dạ dày–thực quản | ICD-10 |
| `THUỐC` | Thuốc; span có thể gồm tên, hàm lượng, dạng và cách dùng | amlodipine 10 mg po daily | RxNorm |

Các khái niệm gần nhau nhưng không đồng nhất:

- **Triệu chứng (symptom)** là điều bệnh nhân cảm nhận hoặc biểu hiện, còn **chẩn đoán (diagnosis)** là kết luận bệnh lý.
- **Tên xét nghiệm** trả lời “đo cái gì”, còn **kết quả xét nghiệm** trả lời “giá trị/kết luận là gì”.
- **Thuốc (drug/medication)** có thể được mô tả ở nhiều mức: hoạt chất, biệt dược, hàm lượng, dạng bào chế và đường dùng.

### 2.2. Hợp đồng của một entity

| Thuật ngữ/trường | Giải thích trong dự án |
|---|---|
| **Concept / khái niệm** | Một ý niệm y khoa như “tăng huyết áp” hoặc “amlodipine”. |
| **Mention / lần nhắc** | Một lần concept xuất hiện trong văn bản; cùng một concept có thể xuất hiện nhiều lần. |
| **Entity / thực thể** | Mention đã được hệ thống xác định span, type và các thuộc tính đầu ra. |
| `text` | Chuỗi nguyên văn được cắt từ hồ sơ; không phải chuỗi đã bỏ dấu hoặc sửa chính tả. |
| `position` | Cặp offset `[start, end)` xác định vị trí `text`. |
| `type` | Một trong năm nhãn ở trên. |
| `assertions` | Các thuộc tính ngữ cảnh: phủ định, gia đình, tiền sử. |
| `candidates` | Các mã ICD-10 hoặc RxNorm mà entity được ánh xạ tới. |
| **Candidate / ứng viên** | Một mã chuẩn có khả năng tương ứng với mention; trước khi ghi, mã phải tồn tại trong KB. |
| **Normalization / chuẩn hóa** | Biến cách viết tự do thành concept/mã chuẩn, ví dụ “cao huyết áp” -> `I10`. |
| **Entity linking / concept mapping** | Tên khác của bài toán nối mention trong văn bản với một concept trong KB. |

### 2.3. Assertion và ngữ cảnh lâm sàng

**Assertion** cho biết một entity có được khẳng định là tình trạng hiện tại của chính bệnh nhân hay không. Nó không phải “độ tin cậy” của mô hình.

| Assertion | Ý nghĩa | Ví dụ |
|---|---|---|
| `isNegated` | Entity bị phủ định | “không ho” |
| `isFamily` | Entity nói về người thân/gia đình | “mẹ bị tăng huyết áp” |
| `isHistorical` | Entity thuộc tiền sử hoặc thuốc trước đây | “tiền sử hen”, “thuốc trước nhập viện” |
| Danh sách rỗng `[]` | Không phát hiện ba ngữ cảnh đặc biệt trên | “bệnh nhân đang sốt” |

Các thuật ngữ liên quan:

- **Negation cue**: từ/cụm từ báo phủ định, như “không”, “chưa ghi nhận”, “loại trừ”.
- **Scope / phạm vi tác động**: phần văn bản mà cue chi phối. Trong “không sốt nhưng ho”, phủ định chỉ nên gắn vào “sốt”.
- **Contrast cue**: từ chuyển ý như “nhưng”, giúp chặn scope lan sang mệnh đề sau.
- **Temporality**: quan hệ thời gian của tình trạng; dự án rút gọn thành hiện tại so với `isHistorical`.
- **Experiencer**: chủ thể trải nghiệm tình trạng; dự án phân biệt bệnh nhân với gia đình qua `isFamily`.

## 3. Technical Deep-Dive

### 3.1. Chuẩn và cơ sở tri thức y khoa

| Thuật ngữ | Tên đầy đủ và ý nghĩa | Vai trò trong dự án | Trạng thái |
|---|---|---|---|
| **ICD** | *International Classification of Diseases*: hệ thống phân loại bệnh quốc tế của WHO | Họ tiêu chuẩn dùng cho chẩn đoán | Có trong đề bài |
| **ICD-10** | Phiên bản sửa đổi lần thứ 10 của ICD; mã thường có dạng chữ + số, ví dụ `I10`, `K21.9` | Chuẩn hóa entity `CHẨN_ĐOÁN` | Đang dùng |
| **RxNorm** | Thuật ngữ thuốc chuẩn hóa do U.S. National Library of Medicine duy trì | Chuẩn hóa entity `THUỐC` | Đang dùng |
| **RxCUI** | *RxNorm Concept Unique Identifier*: định danh duy nhất của một concept RxNorm, ví dụ `308135` | Giá trị mã được ghi trong `candidates` cho thuốc | Đang dùng |
| **TTY** | *Term Type*: loại concept trong RxNorm, cho biết mã là hoạt chất, biệt dược hay sản phẩm có hàm lượng | Dùng để ưu tiên/kiểm tra candidate thuốc | Đang dùng |
| **UMLS** | *Unified Medical Language System*: hệ thống tích hợp nhiều bộ thuật ngữ y sinh | Được đề bài nêu như chuẩn liên thông; không phải KB ánh xạ đầu ra hiện tại | Có trong đề bài |
| **SNOMED CT** | *Systematized Nomenclature of Medicine—Clinical Terms*: thuật ngữ lâm sàng chi tiết | Được đề bài nêu làm ví dụ; đầu ra không yêu cầu mã SNOMED CT | Có trong đề bài |
| **LOINC** | *Logical Observation Identifiers Names and Codes*: chuẩn mã hóa xét nghiệm và quan sát lâm sàng | Được đề bài nêu làm ví dụ; tên/kết quả xét nghiệm hiện không được ánh xạ LOINC | Có trong đề bài |
| **KB** | *Knowledge Base / cơ sở tri thức*: tập concept, tên chuẩn, alias và quan hệ | Xác thực ICD/RxNorm và cung cấp dữ liệu truy hồi | Đang dùng |
| **Ontology** | Mô hình khái niệm có cấu trúc và quan hệ, ví dụ cha–con hoặc “entity ánh xạ tới code” | Bổ sung tín hiệu rerank và dựng relation graph nội bộ | Đang dùng |
| **Taxonomy** | Phân loại phân cấp, thường hẹp hơn ontology vì tập trung vào quan hệ lớp/cha–con | ICD có cấu trúc chương và mã cha | Đang dùng gián tiếp |
| **Canonical name** | Tên chuẩn đại diện của concept | Một điểm tựa để so mention với KB | Đang dùng |
| **Alias / synonym** | Tên thay thế, đồng nghĩa, tên tiếng Việt, viết tắt hoặc biến thể | Tăng khả năng tìm đúng concept | Đang dùng |
| **Parent code** | Mã cha của một mã ICD cụ thể hơn | Tín hiệu cấu trúc cho ontology reasoner | Đang dùng |
| **Chapter** | Chương ICD gom các nhóm bệnh lớn | Metadata dùng khi chấm ontology | Đang dùng |

#### Các TTY RxNorm quan trọng trong code

| TTY | Tên tiếng Anh | Cách hiểu ngắn |
|---|---|---|
| `IN` | Ingredient | Một hoạt chất, ví dụ acetaminophen |
| `PIN` | Precise Ingredient | Hoạt chất ở dạng hóa học chính xác hơn, như một dạng muối |
| `MIN` | Multiple Ingredients | Tổ hợp nhiều hoạt chất |
| `BN` | Brand Name | Tên biệt dược/nhãn hiệu |
| `SCD` | Semantic Clinical Drug | Thuốc lâm sàng có hoạt chất + hàm lượng + dạng bào chế, không gắn hãng |
| `SBD` | Semantic Branded Drug | Thuốc có cấu trúc như SCD nhưng gắn biệt dược |

Một mention thuốc có thể chứa:

- **ingredient**: hoạt chất;
- **brand**: biệt dược/nhãn hiệu;
- **strength**: hàm lượng hoặc nồng độ, như `10 mg`, `0.4 mg/ml`;
- **dose form / formulation**: dạng bào chế, như tablet, capsule, suspension, injection;
- **route**: đường dùng, như uống hoặc tĩnh mạch;
- **frequency**: tần suất dùng;
- **SIG**: chỉ dẫn sử dụng thuốc, thường gồm liều, đường dùng, tần suất và khi-cần.

### 3.2. Viết tắt thuốc và đơn vị thường gặp

Các token dưới đây được parser thuốc hiện tại nhận diện. Chúng mô tả cách dùng, không phải một phần của tên hoạt chất.

| Viết tắt | Nghĩa | Diễn giải tiếng Việt |
|---|---|---|
| `PO` | *per os* | đường uống |
| `IV` | intravenous | tiêm/truyền tĩnh mạch |
| `IM` | intramuscular | tiêm bắp |
| `SC` | subcutaneous | tiêm dưới da |
| `SL` | sublingual | ngậm dưới lưỡi |
| `QD` / `daily` | once daily | mỗi ngày một lần |
| `BID` | *bis in die* | ngày hai lần |
| `TID` | *ter in die* | ngày ba lần |
| `QID` | *quater in die* | ngày bốn lần |
| `QAM` | every morning | mỗi sáng |
| `QHS` | every bedtime | mỗi tối/trước khi ngủ |
| `Q6H`, `Q8H`, `QnH` | every 6/8/n hours | mỗi 6/8/n giờ |
| `PRN` | *pro re nata* | dùng khi cần |
| `BID:PRN` | BID kèm PRN | tối đa/định hướng hai lần mỗi ngày khi cần; cách hiểu cuối cùng phụ thuộc y lệnh |
| `XL`, `XR`, `ER`, `SR` | extended/sustained release | dạng giải phóng kéo dài/duy trì |
| `mg`, `g`, `mcg` | milligram, gram, microgram | đơn vị khối lượng |
| `mL` | millilitre | đơn vị thể tích |
| `mg/mL`, `mcg/mL` | khối lượng trên thể tích | nồng độ |
| `IU` | International Unit | đơn vị quốc tế, đo hoạt tính sinh học |
| `%` | percent | nồng độ hoặc tỷ lệ phần trăm |

### 3.3. Hồ sơ và thuật ngữ xét nghiệm phổ biến trong dữ liệu

| Thuật ngữ | Tên đầy đủ / cách hiểu |
|---|---|
| **EHR** | *Electronic Health Record*: hồ sơ sức khỏe điện tử |
| **Clinical note** | Ghi chú lâm sàng dạng văn bản của nhân viên y tế |
| **Semi-structured text** | Văn bản bán cấu trúc: có tiêu đề/danh sách nhưng không có schema máy đọc chặt chẽ |
| **Section** | Vùng chức năng trong hồ sơ, như tiền sử, thuốc, xét nghiệm, chẩn đoán |
| **WBC** | *White Blood Cell count*: số lượng bạch cầu |
| **NEUT%** | Tỷ lệ phần trăm bạch cầu trung tính |
| **LYMPH% / LYPH%** | Tỷ lệ phần trăm bạch cầu lympho; `LYPH%` là biến thể xuất hiện trong đề |
| **CRP** | *C-reactive protein*: protein phản ứng C, một chỉ dấu viêm |
| **INR** | *International Normalized Ratio*: tỷ số chuẩn hóa quốc tế của xét nghiệm đông máu |
| **SpO2** | Độ bão hòa oxy ngoại vi đo bằng mạch nảy |
| **EKG/ECG** | Điện tâm đồ |
| **CT** | *Computed Tomography*: chụp cắt lớp vi tính |
| **MRI** | *Magnetic Resonance Imaging*: chụp cộng hưởng từ |

Lưu ý: hồ sơ có nhiều viết tắt lâm sàng phụ thuộc chuyên khoa và ngữ cảnh. Hệ thống không nên tự mở rộng một viết tắt mơ hồ thành chẩn đoán nếu KB/section không cung cấp đủ bằng chứng.

### 3.4. NLP và trích xuất thực thể

| Thuật ngữ | Giải thích | Vai trò/trạng thái |
|---|---|---|
| **NLP** | *Natural Language Processing / xử lý ngôn ngữ tự nhiên* | Lĩnh vực nền tảng của dự án |
| **NER** | *Named Entity Recognition*: tìm span và gán loại thực thể | Có trong `full` mode; baseline hiện dùng rule/dictionary |
| **Rule-based extraction** | Trích xuất bằng luật xác định | Regex, cue và logic section trong baseline |
| **Regex** | *Regular expression*: mẫu ký tự để nhận diện cấu trúc | Nhận diện hàm lượng, kết quả xét nghiệm, cue và tên thuốc |
| **Dictionary-based extraction** | So khớp văn bản với từ điển/alias | Đang dùng trong baseline |
| **Token** | Đơn vị xử lý văn bản; có thể là từ, dấu câu hoặc mảnh từ tùy tokenizer | Trong baseline chủ yếu dùng token dạng từ; LLM dùng token mô hình |
| **Tokenizer** | Thành phần tách chuỗi thành token | `pyvi`, `tokenizers`, `sentencepiece` thuộc stack thử nghiệm/full |
| **n-gram** | Chuỗi liên tiếp gồm n token | Baseline quét các cụm token để tìm alias KB |
| **Cue** | Tín hiệu từ vựng làm căn cứ cho luật | Cue chẩn đoán, phủ định, gia đình, tiền sử |
| **Boundary** | Ranh giới đầu/cuối của entity | Dùng để tránh bắt một từ nằm bên trong từ khác |
| **Span** | Đoạn liên tục trong văn bản, được biểu diễn bằng start/end | Nền tảng của mọi entity |
| **Offset** | Chỉ số vị trí ký tự trong văn bản | `position` dùng offset bắt đầu từ 0 |
| **End-exclusive** | Quy ước `[start, end)`: ký tự tại `end` không thuộc span | Hợp đồng hiện tại của dự án |
| **End-inclusive** | Quy ước `[start, end]`: ký tự tại `end` thuộc span | Chỉ dùng để hiểu artifact cũ; không trộn với output hiện tại |
| **Span repair** | Sửa offset LLM về vị trí exact match gần nhất trong chuỗi gốc | Đang dùng ở hybrid |
| **Overlap** | Hai span có phần giao nhau | Merge/refinement phải chọn entity phù hợp |
| **Containment** | Một span nằm hoàn toàn trong span khác | Same-type containment thường bị lọc để tránh entity con trùng lặp |
| **IoU** | *Intersection over Union*: độ giao/chập của hai span | Ngưỡng merge overlap trong config |
| **Confidence** | Điểm tin cậy nội bộ của extractor/candidate | Dùng xếp hạng, không phải xác suất đã hiệu chỉnh |
| **Refinement** | Bước sửa loại, lọc span chung chung hoặc không hợp section | Chạy sau merge |

Với hai khoảng ký tự `A` và `B`, `IoU = |A giao B| / |A hợp B|`. IoU bằng 1 khi hai span trùng hoàn toàn và bằng 0 khi không giao nhau.

#### Chuẩn hóa văn bản

| Thuật ngữ | Ý nghĩa |
|---|---|
| **Case folding** | Đưa chữ hoa/thường về một dạng để so khớp |
| **Diacritic folding** | Bỏ dấu tiếng Việt khi tạo khóa so khớp; output vẫn giữ nguyên văn |
| **Unicode NFC/NFD** | Hai cách biểu diễn ký tự Unicode có dấu; chuẩn hóa giúp tránh chuỗi nhìn giống nhau nhưng byte khác nhau |
| **OCR error** | Lỗi do nhận dạng ký tự quang học, ví dụ nhầm ký tự hoặc mất dấu |
| **Fuzzy matching** | So khớp gần đúng, chấp nhận khác chính tả/thứ tự token ở mức có kiểm soát |
| **Edit distance** | Số phép chèn, xóa, thay thế tối thiểu để biến chuỗi này thành chuỗi kia; là nền tảng của nhiều phép so khớp gần đúng |

### 3.5. Truy hồi và xếp hạng candidate

| Thuật ngữ | Giải thích | Vai trò/trạng thái |
|---|---|---|
| **Exact alias match** | Mention sau chuẩn hóa trùng hoàn toàn alias KB | Ưu tiên cao nhất trong baseline |
| **Lexical retrieval** | Truy hồi dựa trên từ/ký tự xuất hiện trong query và tài liệu | Đang dùng |
| **Inverted index** | Chỉ mục ánh xạ token sang các dòng chứa token đó | Cơ chế nền của FTS5 |
| **SQLite** | Cơ sở dữ liệu nhúng dạng một file | Lưu lexical index |
| **FTS5** | Mô-đun *Full-Text Search 5* của SQLite | Tìm alias theo văn bản toàn phần |
| **BM25** | Hàm xếp hạng xác suất dựa trên độ hiếm từ và độ dài tài liệu | Xếp hạng hit từ FTS5 |
| **Top-k** | Chỉ giữ k kết quả có hạng cao nhất | Ví dụ `icd_top_k: 1`, retrieval lấy 25 hit trước khi lọc |
| **Threshold** | Ngưỡng tối thiểu để chấp nhận kết quả | Kiểm soát precision/recall |
| **Reranking** | Xếp hạng lại danh sách candidate bằng tín hiệu bổ sung | Ontology reasoner đang rerank điểm nội bộ |
| **Dense retrieval** | Truy hồi bằng vector embedding thay vì chỉ từ khóa | Có trong `full` mode, chưa dùng ở baseline |
| **Embedding** | Vector số biểu diễn ý nghĩa của văn bản/concept | Cơ sở cho dense retrieval |
| **Cosine similarity** | Độ tương đồng góc giữa hai vector | Thường dùng với embedding; thuộc kiến trúc định hướng |
| **FAISS** | Thư viện tìm kiếm vector gần nhất hiệu quả | Dependency của `full` mode |
| **Cross-encoder** | Mô hình đọc đồng thời mention và candidate để chấm độ phù hợp | Định hướng rerank trong `full` mode |

Luồng normalization baseline có thể đọc như sau:

```text
mention
  -> exact/curated alias
  -> fuzzy matching
  -> FTS5 + BM25 lấy danh sách rộng
  -> kiểm tra cấu trúc thuốc hoặc metadata ICD
  -> ontology-aware reranking
  -> top-k
  -> xác thực code tồn tại trong KB
```

### 3.6. Ontology reasoning và relation graph

| Thuật ngữ | Giải thích trong code |
|---|---|
| **Reasoner** | Thành phần áp dụng luật trên metadata/quan hệ để điều chỉnh điểm candidate; đây không phải bộ suy luận logic mô tả đầy đủ kiểu OWL |
| **Relation graph** | Đồ thị nội bộ nối entity với assertion, code hoặc kết quả xét nghiệm |
| **Node / nút** | Entity, assertion hoặc code trong đồ thị |
| **Edge / cạnh** | Quan hệ có hướng giữa hai node |
| `HAS_ASSERTION` | Entity có assertion cụ thể |
| `MAPPED_TO` | Entity được ánh xạ tới code ICD/RxNorm |
| `HAS_RESULT` | Tên xét nghiệm đi với kết quả gần nó trong cùng câu |
| **Evidence** | Dữ liệu giải thích nguồn hoặc tín hiệu tạo entity/candidate/quan hệ |
| **Ontology score** | Điểm bổ sung dựa trên metadata như ingredient, strength, dose form, parent code; không được ghi trực tiếp vào output thi |

Điểm cần hiểu đúng: ontology hiện chủ yếu **điều chỉnh thứ tự candidate**. Nếu thứ tự thay đổi nhưng tập mã xuất ra không đổi, Jaccard của đề bài cũng không đổi. Đây là lý do ablation hiện có thể cho delta điểm bằng 0 dù reasoner đã chỉnh score nội bộ.

### 3.7. Baseline, hybrid, LLM và mô hình

| Thuật ngữ | Giải thích | Trong dự án |
|---|---|---|
| **Baseline** | Hệ thống mốc đơn giản/ổn định để so sánh thí nghiệm | Rule + dictionary + fuzzy + BM25 + ontology, chạy CPU |
| **Deterministic / xác định** | Cùng input, config và tài nguyên sẽ cho cùng output | Mục tiêu chính của baseline |
| **Hybrid** | Kết hợp baseline xác định với LLM cục bộ | LLM bổ sung extraction; KB vẫn quyết định normalization |
| **Fallback** | Đường xử lý bổ sung khi đường chính chưa đủ | LLM là fallback/bổ sung recall trong thiết kế |
| **LLM** | *Large Language Model / mô hình ngôn ngữ lớn* | Qwen cục bộ trích xuất entity trong hybrid |
| **Agent / multi-agent** | Hệ thống trong đó một hoặc nhiều tác tử lập kế hoạch/gọi công cụ/phối hợp | Đề bài cho phép nhưng implementation hiện không phải multi-agent |
| **Self-hosted** | Mô hình chạy trên hạ tầng của đội, không gọi API mô hình bên ngoài | Ràng buộc của đề bài |
| **Qwen2.5-7B-Instruct** | Mô hình chỉ dẫn khoảng 7 tỷ tham số | Model hybrid được cấu hình |
| **7B / 9B** | B = billion; số tham số mô hình xấp xỉ 7/9 tỷ | Model dùng 7B, đề bài giới hạn tối đa 9B |
| **llama.cpp** | Runtime C/C++ tối ưu để chạy mô hình họ Transformer cục bộ | Cung cấp HTTP server tại `127.0.0.1:8080` |
| **GGUF** | Định dạng file model dùng phổ biến với llama.cpp | Lưu model cục bộ |
| **Q4_K_M** | Kiểu lượng tử hóa 4-bit của llama.cpp, cân bằng kích thước/tốc độ/chất lượng | Biến thể model được dùng |
| **Quantization** | Giảm độ chính xác số của trọng số để giảm RAM/VRAM và tăng tốc, đổi lại có thể giảm chất lượng | Q4_K_M là một cấu hình lượng tử hóa |
| **Constrained JSON schema** | Ép phản hồi LLM theo schema JSON giới hạn | Giảm output sai cấu trúc |
| **Prompt** | Chỉ dẫn và ngữ cảnh gửi cho LLM | Nêu năm entity type, policy theo section và cấm tự sinh code |
| **Temperature** | Tham số điều khiển mức ngẫu nhiên khi sinh | Đặt `0` để tăng tính ổn định |
| **Chunk** | Mảnh văn bản nhỏ được gửi riêng cho LLM | Giúp xử lý hồ sơ dài |
| **Chunk overlap** | Phần ký tự lặp giữa hai chunk kề nhau | Giảm nguy cơ cắt đôi entity ở biên |
| **Context window** | Lượng token tối đa mô hình có thể xem trong một lần | Chunking giúp nằm trong giới hạn này |
| **Retry** | Thử lại request lỗi | Hybrid cấu hình số lần thử lại hữu hạn |
| **Cache** | Lưu phản hồi theo khóa SHA-256 để tái sử dụng | Giảm latency và tăng khả năng tái lập |
| **Cache hit/miss** | Có/không tìm được kết quả đã lưu cho request | Chỉ số hiệu quả cache |

Các chế độ cache trong code:

| Chế độ | Hành vi |
|---|---|
| `off` | Không đọc/ghi cache |
| `read_write` | Đọc nếu có, gọi model và ghi nếu thiếu |
| `replay` | Chỉ dùng cache; cache miss là lỗi |
| `refresh` | Gọi lại model và ghi đè/tạo cache mới |

### 3.8. Hạ tầng tính toán và runtime

| Thuật ngữ | Giải thích |
|---|---|
| **CPU** | Bộ xử lý trung tâm; baseline được thiết kế chạy CPU |
| **GPU** | Bộ xử lý song song, thường tăng tốc mô hình học sâu |
| **CUDA** | Nền tảng tính toán GPU của NVIDIA; hybrid cục bộ có thể dùng CUDA |
| **RAM** | Bộ nhớ hệ thống của CPU |
| **VRAM** | Bộ nhớ trên GPU, chứa trọng số model và trạng thái suy luận |
| **Latency** | Thời gian từ khi nhận input đến khi có output |
| **Throughput** | Số hồ sơ/chunk xử lý được trong một đơn vị thời gian |
| **Worker** | Tiến trình/luồng xử lý công việc song song |
| **Batch** | Một nhóm record xử lý trong cùng lượt/chạy |
| **HTTP** | Giao thức dùng để pipeline gọi llama.cpp server cục bộ |
| **API** | Giao diện lập trình giữa các thành phần; đề bài cấm API mô hình bên ngoài, không cấm API cục bộ |
| **CLI** | *Command-Line Interface*: giao diện lệnh như `scripts/infer.py` |
| **I/O** | *Input/Output*: đọc file đầu vào và ghi file đầu ra |
| **UTF-8** | Mã hóa ký tự dùng cho văn bản tiếng Việt |

#### Iron Triangle của dự án

| Trục | Câu hỏi | Quyết định hiện tại |
|---|---|---|
| **Scalability** | Khi số hồ sơ/KB tăng, hệ thống có xử lý được không? | Nạp KB một lần, dùng index, xử lý batch |
| **Reliability** | Output có đúng schema, tái lập và không chứa mã bịa không? | Deterministic baseline, validation fail-closed, checksum |
| **Latency** | Mỗi hồ sơ mất bao lâu? | Rule/exact/FTS5 là đường chính; LLM tùy chọn và có cache |

**Cost-to-serve** là chi phí tính toán để xử lý một đơn vị công việc. Baseline CPU thường có cost-to-serve và user friction thấp hơn hybrid GPU; hybrid chỉ có giá trị khi phần recall tăng đủ bù latency, VRAM và độ phức tạp vận hành.

### 3.9. Dữ liệu và định dạng file

| Thuật ngữ | Giải thích |
|---|---|
| **Schema** | Hợp đồng về trường, kiểu dữ liệu và giá trị hợp lệ |
| **JSON** | Định dạng dữ liệu có cấu trúc dùng cho mỗi file dự đoán |
| **JSONL** | *JSON Lines*: mỗi dòng là một object JSON; dùng cho KB và hard-dev |
| **YAML** | Định dạng cấu hình dễ đọc; dùng cho config và manifest |
| **CSV** | Dữ liệu bảng phân cách bằng dấu phẩy |
| **Parquet** | Định dạng cột nén, phù hợp dữ liệu bảng lớn |
| **ZIP** | Gói nén submission với cấu trúc `output/<record_id>.json` |
| **Manifest** | Hồ sơ mô tả một lần chạy: config, phiên bản, tài nguyên, checksum, thống kê |
| **Artifact** | Sản phẩm tạo ra bởi pipeline/thí nghiệm, như output, model, index, report hoặc ZIP |
| **Index** | Cấu trúc dữ liệu tăng tốc truy vấn; ở đây là SQLite FTS5 |
| **Release payload** | Bộ file KB/index được đóng phiên bản và cung cấp cùng nhau |
| **SHA-256** | Hàm băm tạo fingerprint 256-bit để kiểm tra file có thay đổi hay không |
| **Checksum** | Giá trị băm dùng kiểm tra tính toàn vẹn |
| **Byte-reproducible** | Chạy lại tạo artifact giống từng byte, không chỉ giống nội dung logic |
| **Provenance** | Thông tin nguồn gốc: code/config/resource nào tạo ra output |
| **Seed** | Số khởi tạo bộ sinh ngẫu nhiên để tăng tính tái lập |

### 3.10. Cấu hình và chất lượng phần mềm

| Thuật ngữ | Giải thích |
|---|---|
| **Config inheritance** | Config con kế thừa mặc định rồi ghi đè phần cần đổi; `hybrid` kế thừa `baseline` |
| **Runtime mode** | Chế độ chạy: `baseline`, `hybrid`, hoặc `full` |
| **Fail-fast** | Dừng sớm ngay khi phát hiện lỗi thay vì tiếp tục tạo output có nguy cơ sai |
| **Fail-closed** | Khi không xác minh được thì từ chối/loại kết quả, ưu tiên an toàn hơn đoán |
| **Validation** | Kiểm tra schema, span-text, assertion, candidate và tập file |
| **Validator** | Thành phần thực hiện validation trước khi ghi/đóng gói |
| **Unit test** | Test một hàm hoặc mô-đun nhỏ |
| **Integration test** | Test sự phối hợp giữa nhiều mô-đun |
| **End-to-end (E2E) test** | Test toàn luồng từ input đến output |
| **Regression test** | Test bảo đảm lỗi cũ không quay lại và hành vi ổn định |
| **Static check** | Kiểm tra code mà không chạy nghiệp vụ, như lint/type check |
| **Pytest** | Framework test Python của dự án |
| **Coverage** | Tỷ lệ code được test thực thi; khác với candidate coverage |

### 3.11. Ground truth và quy trình đánh giá

| Thuật ngữ | Giải thích |
|---|---|
| **Ground truth / gold** | Nhãn đúng dùng làm chuẩn so sánh |
| **Prediction** | Kết quả hệ thống dự đoán |
| **Annotation** | Quá trình con người gán nhãn dữ liệu |
| **Domain review** | Chuyên gia miền y khoa kiểm tra nhãn |
| **Adjudication** | Người/phương thức thứ ba giải quyết bất đồng giữa các annotator |
| **Diagnostic set** | Tập được phép xem lỗi để phát triển và sửa hệ thống |
| **Holdout set** | Tập giữ riêng, không dùng điều chỉnh luật; dùng ước lượng khả năng tổng quát |
| **Private test** | Tập kiểm tra không công khai của ban tổ chức |
| **Synthetic data** | Dữ liệu tổng hợp, không phải hồ sơ người thật |
| **Hard-dev** | Tập phát triển chứa ca khó để phân tích lỗi; hiện chưa thay thế gold được domain-review |
| **Leaderboard** | Bảng xếp hạng điểm trên test của cuộc thi |
| **Overfitting** | Tối ưu quá sát dev/test đã biết, làm giảm chất lượng trên dữ liệu mới |
| **Data leakage** | Thông tin từ test/holdout lọt vào quá trình phát triển hoặc huấn luyện |

### 3.12. WER, Jaccard và điểm chính thức

#### WER

**WER (Word Error Rate)** đo số thao tác sửa từ cần để biến chuỗi dự đoán thành chuỗi chuẩn:

```text
WER = (S + D + I) / N
```

Trong đó:

- `S` (*substitutions*): số từ bị thay;
- `D` (*deletions*): số từ bị thiếu;
- `I` (*insertions*): số từ bị thừa;
- `N`: số từ trong ground truth.

Dự án tính `text_score = max(0, 1 - WER)`. WER càng thấp càng tốt; `text_score` càng cao càng tốt. Scorer nội bộ gắn type vào token khi tính WER, vì vậy đúng chữ nhưng sai type vẫn bị phạt.

#### Jaccard

**Jaccard similarity** đo độ giống nhau của hai tập:

```text
J(A, B) = |A giao B| / |A hợp B|
```

- Hai tập giống nhau: `J = 1`.
- Không có phần tử chung: `J = 0`.
- Hai tập đều rỗng: scorer quy ước `J = 1`.

Dự án dùng Jaccard riêng cho tập `assertions` và `candidates`; candidate score được lấy trung bình có trọng số theo số nhãn gold.

#### Điểm tổng

```text
final_score
  = 0.3 * text_score
  + 0.3 * assertions_score
  + 0.4 * candidates_score
```

Candidate có trọng số lớn nhất, nhưng entity sai hoặc thiếu cũng kéo giảm các thành phần liên quan; không thể chỉ tối ưu ánh xạ mã mà bỏ qua extraction.

### 3.13. Precision, recall, F1 và phân tích lỗi

| Ký hiệu | Tên | Ý nghĩa |
|---|---|---|
| **TP** | True Positive | Entity dự đoán đúng |
| **FP** | False Positive | Entity thừa/sai mà hệ thống tạo ra |
| **FN** | False Negative | Entity đúng bị hệ thống bỏ sót |
| **Precision** | `TP / (TP + FP)` | Trong các dự đoán, bao nhiêu là đúng |
| **Recall** | `TP / (TP + FN)` | Trong các entity đúng, hệ thống tìm được bao nhiêu |
| **F1** | `2PR / (P + R)` | Trung bình điều hòa giữa precision và recall |
| **Candidate coverage** | Tỷ lệ entity cần mã có ít nhất một candidate | Không khẳng định candidate đó đúng |
| **False-positive collapse** | Số FP tăng mạnh làm precision và điểm giảm | Rủi ro khi hybrid trích xuất quá nhiều |
| **Error ledger** | Bảng lỗi có record, stage, taxonomy, nguồn và ước lượng score loss | Dùng ưu tiên sửa nhóm lỗi gây thiệt hại lớn |
| **Taxonomy lỗi** | Phân loại lỗi như `false_positive`, `false_negative`, `wrong_type`, `candidate_mismatch` | Hỗ trợ phân tích có hệ thống |

Precision và recall thường đánh đổi nhau: hạ threshold có thể tìm thêm entity (recall tăng) nhưng cũng tạo thêm FP (precision giảm). Dự án hiện ưu tiên reliability và precision có kiểm soát, vì output sai mã hoặc sai schema khó khắc phục hơn một FN có thể truy vết.

### 3.14. Thí nghiệm, ablation và release gate

| Thuật ngữ | Giải thích |
|---|---|
| **Benchmark** | Đo các cấu hình trên cùng dữ liệu và metric |
| **A/B comparison** | So hai biến thể A và B trên điều kiện tương đương |
| **Ablation study** | Tắt/bật một thành phần để đo đóng góp riêng, như ontology, BM25 hoặc fuzzy |
| **Delta** | Chênh lệch metric giữa hai cấu hình |
| **pp** | *Percentage points / điểm phần trăm*; 96% xuống 84% là giảm 12 pp, không phải giảm 12% tương đối |
| **Release gate** | Điều kiện bắt buộc trước khi chấp nhận artifact, như metric tối thiểu, validator pass và checksum hợp lệ |
| **Probe** | Lần thử có phạm vi/rủi ro hạn chế nhằm thu thập tín hiệu trước quyết định lớn |
| **Reproducer** | Input/test tối thiểu tái hiện một lỗi |
| **Stale candidate** | Candidate cũ không còn phù hợp sau khi extraction/span/type thay đổi |
| **Remap** | Chạy lại bước ánh xạ mã cho entity đã có |
| **Audit** | Kiểm tra thống kê và bất thường như span lỗi, containment, phân bố type |

## 4. Bản đồ các thành phần trong repository

| Thành phần | Trách nhiệm | Thuật ngữ nên nắm |
|---|---|---|
| `extraction/sections.py` | Phân vùng hồ sơ | section, role, context |
| `extraction/baseline.py` | Trích xuất rule/dictionary | regex, alias, n-gram, span |
| `extraction/llm.py` | Trích xuất bằng LLM cục bộ | chunk, overlap, JSON schema, cache, span repair |
| `extraction/merge.py`, `refine.py` | Hợp nhất và lọc | confidence, IoU, overlap, containment |
| `assertion/rules.py` | Suy luận ngữ cảnh | cue, scope, negation, family, historical |
| `normalization/kb.py` | Nạp KB | concept, canonical name, alias, RxCUI, TTY |
| `normalization/lexical.py` | Truy vấn chỉ mục | SQLite, FTS5, BM25 |
| `normalization/mappers.py` | Ánh xạ mã | exact, fuzzy, top-k, candidate verification |
| `normalization/medications.py` | Phân tích mention thuốc | ingredient, strength, formulation, SIG |
| `ontology/graph.py` | Dựng quan hệ nội bộ | node, edge, `HAS_RESULT`, `MAPPED_TO` |
| `ontology/reasoner.py` | Rerank có ontology | metadata, ontology score |
| `validation/` | Kiểm tra và ghi output | schema, end-exclusive, fail-closed |
| `evaluation/scorer.py` | Chấm và phân tích lỗi | WER, Jaccard, TP/FP/FN, precision/recall/F1 |
| `provenance.py` | Tái lập artifact | manifest, SHA-256, deterministic ZIP |

## 5. Strategic Recommendations: thứ tự đọc để hiểu dự án

1. Đọc phần 2 để hiểu output entity, span, type, assertion và candidate.
2. Nắm ICD-10, RxNorm, RxCUI và TTY trước khi đọc normalization.
3. Theo luồng baseline: section -> extraction -> merge/refine -> assertion -> mapping -> ontology -> validation.
4. Đọc WER, Jaccard, precision, recall và F1 trước khi diễn giải một báo cáo điểm.
5. Chỉ sau khi hiểu baseline mới so hybrid; câu hỏi đúng là “recall tăng bao nhiêu so với FP, latency và VRAM tăng bao nhiêu”.
6. Phân biệt rõ `full` mode là kiến trúc định hướng: NER, dense retrieval, FAISS và cross-encoder có cấu hình/dependency nhưng chưa phải baseline production.

## 6. Tra cứu nhanh các từ dễ nhầm

| Dễ nhầm | Phân biệt |
|---|---|
| Concept và mention | Concept là ý niệm chuẩn; mention là một lần nó xuất hiện trong text |
| Entity và candidate | Entity là span đã trích xuất; candidate là mã chuẩn có thể ánh xạ cho entity |
| Symptom và diagnosis | Symptom là biểu hiện; diagnosis là kết luận bệnh |
| Assertion và confidence | Assertion là ngữ cảnh lâm sàng; confidence là điểm tin cậy nội bộ |
| ICD-10 và RxNorm | ICD-10 mã hóa chẩn đoán; RxNorm chuẩn hóa thuốc |
| RxNorm và RxCUI | RxNorm là hệ thống; RxCUI là ID của một concept trong hệ thống đó |
| FTS5 và BM25 | FTS5 là máy/chỉ mục tìm kiếm; BM25 là hàm xếp hạng kết quả |
| Fuzzy và dense retrieval | Fuzzy so chuỗi gần đúng; dense retrieval so vector ngữ nghĩa |
| Reranking và retrieval | Retrieval lấy danh sách ứng viên; reranking sắp lại danh sách đó |
| WER và F1 | WER đo lỗi chuỗi từ; F1 cân bằng precision/recall entity |
| Jaccard và IoU | Đều là giao/hợp; Jaccard ở đây áp dụng cho tập nhãn, IoU áp dụng cho khoảng span |
| Validation và evaluation | Validation kiểm tra output hợp lệ; evaluation đo output đúng đến đâu so với gold |
| Holdout và private test | Holdout do đội giữ riêng; private test do ban tổ chức giữ kín |
| Deterministic và accurate | Tái lập không đồng nghĩa chính xác; một hệ thống có thể luôn cho cùng một kết quả sai |
| Ontology score và final score | Ontology score xếp hạng candidate nội bộ; final score là điểm cuộc thi |

## 7. Nguồn trong repository

- Yêu cầu và công thức chấm: [`đề bài.txt`](đề%20bài.txt)
- Tổng quan vận hành: [`README.md`](README.md)
- Kiến trúc và quyết định thiết kế: [`SOLUTION.md`](SOLUTION.md)
- Trạng thái triển khai: [`WORKLOG.md`](WORKLOG.md)
- Phân tích metric và ablation: [`DEBUGGING.md`](DEBUGGING.md)
- Cấu hình đang chạy: [`configs/default.yaml`](configs/default.yaml), [`configs/baseline.yaml`](configs/baseline.yaml), [`configs/hybrid.yaml`](configs/hybrid.yaml), [`configs/full.yaml`](configs/full.yaml)

