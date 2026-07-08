# Glossary: thuật ngữ cần nắm trong dự án

## Mục lục

<!-- TOC:start -->
- [1. Thuật ngữ tổng quan bài toán](#1-thuật-ngữ-tổng-quan-bài-toán)
- [2. Thuật ngữ về chuẩn y tế và knowledge base](#2-thuật-ngữ-về-chuẩn-y-tế-và-knowledge-base)
- [3. Thuật ngữ về output/schema](#3-thuật-ngữ-về-outputschema)
- [4. Thuật ngữ về NLP và xử lý văn bản](#4-thuật-ngữ-về-nlp-và-xử-lý-văn-bản)
- [5. Thuật ngữ về mô hình học máy](#5-thuật-ngữ-về-mô-hình-học-máy)
- [6. Thuật ngữ về retrieval và normalization](#6-thuật-ngữ-về-retrieval-và-normalization)
- [7. Thuật ngữ về LLM/agent](#7-thuật-ngữ-về-llmagent)
- [8. Thuật ngữ về đánh giá](#8-thuật-ngữ-về-đánh-giá)
- [9. Thuật ngữ về kỹ thuật hệ thống](#9-thuật-ngữ-về-kỹ-thuật-hệ-thống)
- [10. Thuật ngữ về quản trị dữ liệu và bảo mật](#10-thuật-ngữ-về-quản-trị-dữ-liệu-và-bảo-mật)
- [11. Bổ sung thuật ngữ v2: Output & Ontological Reasoning](#11-bổ-sung-thuật-ngữ-v2-output-ontological-reasoning)
  - [11.1. Output writer](#111-output-writer)
  - [11.2. `end-exclusive`](#112-end-exclusive)
  - [11.3. `end-inclusive`](#113-end-inclusive)
  - [11.4. Ontological reasoning engine](#114-ontological-reasoning-engine)
  - [11.5. Ontology-aware reranking](#115-ontology-aware-reranking)
  - [11.6. `parent_code`](#116-parentcode)
  - [11.7. `chapter`](#117-chapter)
  - [11.8. `tty`](#118-tty)
  - [11.9. `ingredient`](#119-ingredient)
  - [11.10. `strength`](#1110-strength)
  - [11.11. `dose_form`](#1111-doseform)
  - [11.12. Candidate policy](#1112-candidate-policy)
  - [11.13. Hard dev set](#1113-hard-dev-set)
  - [11.14. Patient leakage](#1114-patient-leakage)
  - [11.15. Relation leakage](#1115-relation-leakage)
<!-- TOC:end -->

> Phạm vi: giải thích các thuật ngữ về bài toán, NLP, ML, chuẩn hóa mã, ontology, dữ liệu, đánh giá, vận hành. Tài liệu không liệt kê tên thuốc hoặc tên bệnh cụ thể.

## 1. Thuật ngữ tổng quan bài toán

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| Clinical text | Văn bản lâm sàng do bác sĩ, nhân viên y tế hoặc hệ thống y tế ghi nhận. | Thường ngắn gọn, nhiều viết tắt, nhiều lỗi format. |
| Free-form text | Văn bản tự do, không có cấu trúc bảng cố định. | Không thể parse hoàn toàn bằng cột/trường như dữ liệu structured. |
| EHR | Electronic Health Record, hồ sơ sức khỏe điện tử. | Nguồn có thể gồm ghi chú, chẩn đoán, thuốc, xét nghiệm, xuất viện. |
| Clinical note | Ghi chú lâm sàng, thường mô tả triệu chứng, diễn biến, thăm khám, chỉ định. | Có thể chứa nhiều entity trong cùng một câu. |
| Discharge summary | Tóm tắt/giấy ra viện, thường có chẩn đoán, điều trị, thuốc, kết quả. | Thường dài hơn ghi chú khám ban đầu. |
| Medical concept | Khái niệm y tế xuất hiện trong văn bản. | Có thể là triệu chứng, xét nghiệm, kết quả, chẩn đoán, thuốc. |
| Concept extraction | Quá trình phát hiện khái niệm y tế trong text. | Cần trả về text span và vị trí. |
| Concept normalization | Chuẩn hóa khái niệm về mã hoặc định danh chuẩn. | Với đề này: chẩn đoán về ICD, thuốc về RxNorm. |
| Entity | Một đơn vị thông tin được trích xuất từ text. | Ví dụ chung: một triệu chứng, một tên xét nghiệm, một kết quả. |
| Entity type | Nhãn phân loại của entity. | Enum chính: `TRIỆU_CHỨNG`, `TÊN_XÉT_NGHIỆM`, `KẾT_QUẢ_XÉT_NGHIỆM`, `CHẨN_ĐOÁN`, `THUỐC`. |
| Mention | Cụm từ thực tế trong văn bản biểu diễn một concept. | Một concept chuẩn có thể có nhiều mention khác nhau. |
| Candidate mapping | Danh sách mã chuẩn có khả năng tương ứng với mention. | Chỉ áp dụng cho `CHẨN_ĐOÁN` và `THUỐC`. |
| Ontological reasoning | Suy luận dựa trên ontology/graph quan hệ giữa mention, entity, mã chuẩn, assertion và thuộc tính KB. | Trong dự án này là module nội bộ tác động đến mapping, pruning, conflict resolution và explainability. |
| Relation extraction | Trích xuất quan hệ giữa các entity. | Baseline không output relation nếu schema không có field này; relation graph dùng nội bộ. |
| Assertion | Trạng thái/ngữ cảnh gắn với entity. | `isNegated`, `isFamily`, `isHistorical`. |
| Scope | Phạm vi tác động của một cue ngữ cảnh. | Ví dụ cue phủ định chỉ phủ định entity nằm trong phạm vi phù hợp. |
| Cue / trigger | Từ/cụm từ kích hoạt một assertion. | Ví dụ chung: từ phủ định, cụm từ chỉ tiền sử, cụm từ chỉ người nhà. |
| Modifier | Tín hiệu ngữ cảnh làm thay đổi nghĩa entity. | Negation, temporality, experiencer là các modifier quan trọng. |
| Experiencer | Chủ thể trải nghiệm tình trạng y tế. | Bệnh nhân hoặc người nhà. |
| Temporality | Thời tính của entity. | Hiện tại, quá khứ, tiền sử, dự kiến, theo dõi. |
| Negation | Hiện tượng phủ định một entity. | Không phải entity nào sau từ phủ định cũng bị phủ định. |
| Family history | Thông tin bệnh/tình trạng thuộc người nhà. | Không nên tính là tình trạng hiện tại của bệnh nhân. |
| Historical information | Thông tin tiền sử hoặc quá khứ. | Có thể áp dụng cho chẩn đoán, triệu chứng, thuốc. |

## 2. Thuật ngữ về chuẩn y tế và knowledge base

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| ICD | International Classification of Diseases, hệ thống phân loại bệnh/chẩn đoán. | Đề dùng ICD-10 hoặc bản ICD do BTC cung cấp. |
| ICD-10 code | Mã chẩn đoán theo ICD-10. | Không tự tạo mã ngoài danh mục. |
| RxNorm | Chuẩn định danh/chuẩn hóa thuốc. | Dùng để map entity loại `THUỐC`. |
| RxCUI | Concept Unique Identifier trong RxNorm. | Candidate cho thuốc thường là RxCUI. |
| Knowledge base | Cơ sở tri thức chuẩn dùng để tra cứu mã và thông tin concept. | Gồm ICD, RxNorm, alias, synonym, metadata. |
| Vocabulary | Tập thuật ngữ chuẩn hoặc danh mục tên. | Có thể gồm tên chính thức, tên tiếng Việt, tên tiếng Anh, viết tắt. |
| Ontology | Cấu trúc khái niệm và quan hệ giữa khái niệm. | Có thể biểu diễn parent-child, synonym, equivalent, related. |
| Ontology-aware reranking | Reranking có dùng quan hệ/thuộc tính ontology thay vì chỉ so chuỗi. | Ví dụ dùng `parent_code`, `chapter`, `tty`, `ingredient`, `strength`, `dose_form`. |
| Concept granularity | Mức chi tiết của concept/code. | Mã quá chung hoặc quá đặc hiệu đều có thể sai. |
| Parent-child relation | Quan hệ mã cha/mã con trong KB. | Dùng để chọn mức đặc hiệu ICD hợp lý. |
| TTY | Term Type trong RxNorm. | Giúp phân biệt ingredient, clinical drug, branded drug hoặc dạng concept khác. |
| Semantic consistency | Tính nhất quán ngữ nghĩa giữa mention, context và candidate code. | Dùng để phát hiện candidate lệch chapter/ingredient/strength. |
| Internal relation graph | Graph quan hệ nội bộ giữa entity, assertion, result và code. | Không ghi vào JSON final nếu schema không yêu cầu. |
| Synonym | Từ/cụm từ đồng nghĩa với một concept chuẩn. | Rất quan trọng để tăng recall mapping. |
| Alias | Biến thể tên gọi của concept. | Bao gồm không dấu, viết tắt, lỗi dấu câu, viết hoa/thường. |
| Canonical name | Tên chuẩn/chính thức của concept trong KB. | Dùng để hiển thị, rerank, debug. |
| Parent code | Mã cấp cha trong hệ phân cấp. | Có thể dùng khi không đủ thông tin để chọn mã con. |
| Specificity | Mức độ đặc hiệu của mã. | Mã đặc hiệu hơn thường tốt hơn nếu text có đủ chi tiết. |
| Code existence check | Kiểm tra mã dự đoán có tồn tại trong KB không. | Bắt buộc ở validator. |
| Candidate pruning | Loại bớt candidate không đủ liên quan. | Tránh output top-k quá rộng nếu bị phạt candidate thừa. |
| Top-k candidates | K candidate có điểm cao nhất. | ICD thường top 2-5, RxNorm thường top 1-3. |

## 3. Thuật ngữ về output/schema

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| JSON | Định dạng dữ liệu đầu ra theo list dictionary. | Phải hợp lệ, parse được bằng parser chuẩn. |
| Schema | Cấu trúc field và kiểu dữ liệu bắt buộc của output. | Không thêm field ngoài schema nếu đề không cho phép. |
| `text` | Cụm từ entity trích từ input. | Phải khớp substring gốc. |
| `position` | Vị trí ký tự của entity trong input. | Baseline final JSON dùng `[start, end]` với `end` inclusive; internal Python dùng end-exclusive. |
| `type` | Loại entity. | Phải thuộc enum cho phép. |
| `assertions` | Danh sách assertion áp dụng cho entity. | Tối đa gồm `isNegated`, `isFamily`, `isHistorical`. |
| `candidates` | Danh sách mã chuẩn dự đoán. | Chỉ dùng cho chẩn đoán và thuốc. |
| Offset | Vị trí ký tự trong chuỗi gốc. | Không tính trên text đã normalize. |
| Start index | Vị trí bắt đầu span. | Thường bắt đầu từ 0. |
| End index | Vị trí kết thúc span. | Cần xác nhận quy ước inclusive/exclusive. |
| End-exclusive | Quy ước `[start, end)`; `end` là vị trí sau ký tự cuối. | Dễ dùng với Python slicing. |
| End-inclusive | Quy ước `[start, end]`; `end` là vị trí ký tự cuối. | Đề có thể dùng cách này nếu nói `0` đến `n-1`. |
| Round-trip check | Kiểm tra `input[start:end] == text`. | Điều chỉnh theo inclusive/exclusive. |
| Deduplication | Loại entity trùng lặp. | Dựa trên `type`, `position`, `text`. |
| Sorting | Sắp xếp output. | Nên sort theo `start`, sau đó `end`, sau đó `type`. |

## 4. Thuật ngữ về NLP và xử lý văn bản

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| NLP | Natural Language Processing, xử lý ngôn ngữ tự nhiên. | Nhánh AI xử lý text. |
| NER | Named Entity Recognition, nhận diện thực thể. | Trong dự án này là nhận diện entity y tế. |
| Clinical NER | NER chuyên cho văn bản y khoa/lâm sàng. | Cần xử lý viết tắt, đơn vị, chẩn đoán, xét nghiệm. |
| Token | Đơn vị nhỏ của text sau tokenization. | Có thể là từ, subword hoặc ký tự. |
| Tokenization | Chia text thành token. | Với tiếng Việt cần chú ý từ ghép và dấu cách. |
| Subword | Token con của từ. | Transformer thường dùng subword tokenization. |
| Span | Đoạn text liên tục từ start đến end. | Entity thường là một span. |
| Span boundary | Ranh giới bắt đầu/kết thúc của span. | Sai boundary làm sai offset. |
| Sentence segmentation | Tách văn bản thành câu/đoạn. | Dùng để giới hạn scope và context. |
| Normalization | Chuẩn hóa text để so khớp dễ hơn. | Không làm mất mapping về offset gốc. |
| Unicode normalization | Chuẩn hóa mã Unicode. | Giảm lỗi do dấu tiếng Việt hoặc ký tự đặc biệt. |
| Lowercasing | Chuyển text về chữ thường. | Dùng cho matching, không dùng để output. |
| Diacritics removal | Bỏ dấu tiếng Việt trong bản phụ. | Giúp fuzzy matching, nhưng không thay text gốc. |
| Regex | Regular expression, biểu thức chính quy. | Rất hữu ích cho xét nghiệm, đơn vị, thuốc có strength. |
| Rule-based extraction | Trích xuất dựa trên rule thủ công. | Precision cao nhưng recall phụ thuộc rule. |
| Dictionary matching | Match entity dựa trên từ điển/KB. | Dùng cho thuốc, ICD alias, lab name. |
| Phrase matching | Match theo cụm từ. | Hữu ích với alias dài. |
| Longest match | Ưu tiên match dài nhất khi overlap. | Tránh tách entity quá nhỏ. |
| Fuzzy matching | So khớp gần đúng. | Dùng khi có lỗi chính tả, dấu câu, mất dấu. |
| Edit distance | Khoảng cách chỉnh sửa giữa hai chuỗi. | Càng nhỏ càng giống nhau. |
| Levenshtein distance | Một dạng edit distance phổ biến. | RapidFuzz có nhiều scorer liên quan. |
| Stopword | Từ chức năng ít mang nghĩa phân biệt. | Cần xử lý cẩn thận, vì trong y khoa một số từ ngắn vẫn quan trọng. |
| Abbreviation | Viết tắt. | Có thể gây đa nghĩa; cần context. |
| Acronym | Từ viết tắt từ chữ cái đầu. | Thường gặp ở xét nghiệm và chẩn đoán. |
| Typo | Lỗi chính tả. | Cần alias/fuzzy để robust. |
| Punctuation variant | Biến thể dấu câu. | Ví dụ dấu gạch ngang, dấu hai chấm, ngoặc. |
| Unit normalization | Chuẩn hóa đơn vị. | Quan trọng cho thuốc và xét nghiệm. |
| Numeric normalization | Chuẩn hóa số. | Cần xử lý dấu phẩy thập phân/dấu chấm thập phân. |
| Character map | Bảng ánh xạ từ text normalized về text gốc. | Cực kỳ quan trọng để tính offset đúng. |

## 5. Thuật ngữ về mô hình học máy

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| Model | Mô hình học máy dùng để dự đoán entity, assertion hoặc mapping. | Không nên là thành phần duy nhất. |
| Backbone | Mô hình nền được fine-tune cho task cụ thể. | Ví dụ encoder tiếng Việt hoặc đa ngữ. |
| Transformer | Kiến trúc deep learning dựa trên attention. | Phù hợp NLP hiện đại. |
| Encoder | Thành phần mã hóa text thành vector biểu diễn. | Dùng cho NER, classification, embedding. |
| Fine-tuning | Huấn luyện tiếp mô hình pretrained trên dữ liệu task. | Cần dữ liệu gán nhãn hoặc synthetic. |
| Pretrained model | Mô hình đã được huấn luyện trước. | Giúp giảm nhu cầu dữ liệu lớn. |
| Token classification | Dự đoán nhãn cho từng token. | Cách NER BIO phổ biến. |
| BIO tagging | Scheme nhãn `B-`, `I-`, `O`. | `B` bắt đầu entity, `I` bên trong entity, `O` ngoài entity. |
| Span-based NER | Dự đoán trực tiếp các span entity. | Phù hợp entity dài và cần boundary rõ. |
| Classifier | Mô hình phân loại. | Dùng cho assertion/context hoặc type resolution. |
| Multi-label classification | Một mẫu có thể có nhiều nhãn cùng lúc. | Entity có thể vừa historical vừa family trong một số ngữ cảnh. |
| Confidence score | Điểm tự tin của mô hình. | Dùng để chọn fallback hoặc review. |
| Threshold | Ngưỡng quyết định. | Cần tune trên dev set/synthetic set. |
| Ensemble | Kết hợp nhiều mô hình/rule. | Tăng robust nếu merge tốt. |
| Model calibration | Điều chỉnh score để phản ánh độ tin cậy. | Hữu ích cho low-confidence routing. |
| Overfitting | Model học quá sát train data, kém tổng quát. | Dữ liệu test có thể khác phong cách. |
| Generalization | Khả năng xử lý dữ liệu mới. | Tăng bằng synthetic đa dạng và rule robust. |
| Label noise | Nhãn sai hoặc không nhất quán. | Cần guideline và validator dữ liệu. |
| Weak supervision | Tạo nhãn bằng rule/dictionary thay vì gán tay hoàn toàn. | Phù hợp tạo synthetic/bootstrapping. |
| Data augmentation | Tăng dữ liệu bằng biến đổi hoặc paraphrase. | Cần giữ offset/label chính xác. |
| Synthetic data | Dữ liệu giả lập có nhãn tự động. | Nên dùng marker để tính offset đúng. |
| Gold label | Nhãn chuẩn do người review. | Dùng để đánh giá thật. |
| Dev set | Tập phát triển để tune rule/model. | Nếu không có, tạo internal validation set. |
| Test set | Tập cần nộp kết quả. | Không có nhãn trong cuộc thi. |

## 6. Thuật ngữ về retrieval và normalization

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| Retrieval | Tìm candidate liên quan từ KB. | Bước 1 trong mapping mã. |
| Sparse retrieval | Tìm kiếm dựa trên token/từ khóa. | BM25 là ví dụ phổ biến. |
| Dense retrieval | Tìm kiếm dựa trên embedding vector. | Tốt cho đồng nghĩa và diễn đạt khác nhau. |
| BM25 | Thuật toán ranking lexical search. | Mạnh với exact/keyword match. |
| Embedding | Vector biểu diễn text. | Dùng để đo độ giống ngữ nghĩa. |
| Vector index | Cấu trúc lưu embedding để tìm kiếm nhanh. | FAISS là lựa chọn phổ biến. |
| Similarity search | Tìm vector gần nhất. | Dùng cosine/dot product/L2 tùy model. |
| Reranking | Xếp hạng lại candidate sau retrieval. | Dùng CrossEncoder hoặc LLM verifier. |
| CrossEncoder | Mô hình chấm điểm trực tiếp cặp query-candidate. | Chính xác hơn bi-encoder nhưng chậm hơn. |
| Bi-encoder | Mã hóa query và candidate riêng biệt. | Nhanh, phù hợp retrieve top-k. |
| Hybrid retrieval | Kết hợp sparse, dense, fuzzy, rule. | Khuyến nghị cho ICD/RxNorm. |
| Candidate union | Gộp candidate từ nhiều retriever. | Sau đó deduplicate và rerank. |
| Exact match | So khớp chính xác chuỗi. | Precision cao nhưng recall thấp. |
| Alias expansion | Tạo thêm biến thể tên cho concept. | Rất quan trọng để tăng recall. |
| Hard negative | Candidate gần giống nhưng sai. | Dùng để train reranker tốt hơn. |
| Top-1 accuracy | Tỷ lệ candidate đúng ở vị trí đầu. | Quan trọng nếu evaluator ưu tiên candidate đầu. |
| Recall@k | Tỷ lệ mã đúng nằm trong top-k. | Quan trọng trước bước reranking. |
| MRR | Mean Reciprocal Rank. | Đánh giá thứ hạng candidate đúng. |

## 7. Thuật ngữ về LLM/agent

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| LLM | Large Language Model, mô hình ngôn ngữ lớn. | Dùng làm verifier/fallback, không nên làm generator chính. |
| Prompt | Hướng dẫn đầu vào cho LLM. | Phải ràng buộc chặt để tránh hallucination. |
| Prompt template | Mẫu prompt có biến. | Giúp output ổn định. |
| Structured output | Ép LLM trả JSON/schema định trước. | Vẫn cần validator sau đó. |
| Hallucination | LLM tạo thông tin không có cơ sở. | Rủi ro lớn với mã ICD/RxNorm. |
| Verifier | Thành phần kiểm tra/lựa chọn thay vì tự sinh. | Vai trò phù hợp nhất của LLM trong dự án này. |
| Agent | Hệ thống LLM có thể gọi công cụ và tự lập kế hoạch. | Không nên dùng làm lõi vì khó kiểm soát offset/schema. |
| Tool calling | LLM gọi hàm/công cụ ngoài. | Có thể dùng cho lookup KB, nhưng nên deterministic. |
| Guardrail | Ràng buộc an toàn/format/logic. | Ví dụ: chỉ chọn mã trong candidate list. |
| Fallback | Cơ chế dự phòng khi pipeline chính không chắc. | LLM fallback chỉ nên chạy trên case low confidence. |

## 8. Thuật ngữ về đánh giá

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| Precision | Tỷ lệ dự đoán đúng trên tổng dự đoán. | Cao khi ít false positive. |
| Recall | Tỷ lệ entity đúng được phát hiện. | Cao khi ít false negative. |
| F1 | Trung bình điều hòa giữa precision và recall. | Metric cân bằng phổ biến. |
| False positive | Dự đoán entity/candidate không đúng. | Ví dụ nhận nhầm text không phải entity. |
| False negative | Bỏ sót entity đúng. | Thường do dictionary thiếu alias hoặc NER kém recall. |
| Boundary error | Sai ranh giới span. | Có thể đúng concept nhưng sai offset. |
| Type error | Đúng span nhưng sai type. | Ví dụ nhầm triệu chứng và chẩn đoán. |
| Normalization error | Đúng span/type nhưng sai mã. | Cần debug retriever/reranker. |
| Assertion error | Đúng entity nhưng sai ngữ cảnh. | Cần debug scope/cue/classifier. |
| Exact match | Chỉ tính đúng khi span khớp hoàn toàn. | Khắt khe hơn overlap match. |
| Partial match | Tính đúng nếu span overlap đủ. | Không nên phụ thuộc nếu evaluator exact. |
| Macro average | Trung bình metric theo từng lớp. | Nhấn mạnh lớp ít dữ liệu. |
| Micro average | Tính metric trên toàn bộ instance. | Lớp nhiều dữ liệu chi phối hơn. |
| Error taxonomy | Phân loại lỗi theo nhóm nguyên nhân. | Bắt buộc để cải thiện leaderboard. |

## 9. Thuật ngữ về kỹ thuật hệ thống

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| Pipeline | Chuỗi bước xử lý từ input đến output. | Nên deterministic và có log. |
| Module | Thành phần riêng biệt trong pipeline. | Ví dụ extractor, mapper, validator. |
| Interface | Hợp đồng input/output của module. | Giúp team code song song. |
| Batch inference | Chạy dự đoán trên nhiều file. | Đề yêu cầu xử lý thư mục input. |
| Idempotency | Chạy lại cùng input/config cho kết quả giống nhau. | Quan trọng cho reproducibility. |
| Config | File cấu hình tham số. | Dùng YAML/JSON để không hardcode. |
| Logging | Ghi log quá trình xử lý. | Nên có log JSONL cho từng record. |
| Trace | Dấu vết giải thích một quyết định. | Dùng nội bộ, không đưa vào output nộp. |
| Validator | Thành phần kiểm tra output. | Bắt buộc trước khi ghi file. |
| Unit test | Test nhỏ cho từng hàm/module. | Đặc biệt cho offset, regex, scope. |
| Integration test | Test toàn pipeline. | Dùng sample input/output. |
| Regression test | Test chống lỗi cũ tái xuất hiện. | Mỗi bug nên trở thành test. |
| Docker | Đóng gói môi trường chạy. | Giảm lỗi khác môi trường. |
| Reproducibility | Khả năng tái lập kết quả. | Cần seed, version, config, artifact tracking. |
| CI | Continuous Integration. | Tự chạy test/validator khi commit. |
| MLOps | Quy trình vận hành ML. | Bao gồm version data/model/config/eval. |
| Artifact | File sinh ra từ quá trình build/train/infer. | Ví dụ model checkpoint, KB index, output JSON. |
| Checkpoint | Trạng thái model đã lưu. | Cần ghi rõ data/config dùng để train. |
| Versioning | Quản lý phiên bản. | Áp dụng cho code, data, KB, model, output. |
| Reproducible seed | Seed cố định cho random. | Giúp training/inference ổn định hơn. |
| Latency | Thời gian xử lý. | Với 100 records thường không quá khắt khe, nhưng vẫn cần kiểm soát LLM. |
| Throughput | Số records xử lý mỗi đơn vị thời gian. | Quan trọng nếu chạy nhiều experiment. |
| Memory footprint | Bộ nhớ dùng khi chạy. | Cần cân nhắc với model lớn/vector index. |

## 10. Thuật ngữ về quản trị dữ liệu và bảo mật

| Thuật ngữ | Giải thích | Ghi chú triển khai |
|---|---|---|
| PHI | Protected Health Information, thông tin sức khỏe/cá nhân nhạy cảm. | Đề nói dữ liệu synthetic nhưng vẫn nên xử lý cẩn thận. |
| PII | Personally Identifiable Information, thông tin định danh cá nhân. | Tên, số điện thoại, địa chỉ nếu có. |
| De-identification | Khử định danh. | Không cần output nếu schema không yêu cầu. |
| Data leakage | Rò rỉ thông tin test/nhãn vào train hoặc prompt không kiểm soát. | Cần tránh khi tạo synthetic/tune. |
| Audit log | Log phục vụ kiểm tra sau này. | Nên ghi input id, model version, config, error. |
| Data provenance | Nguồn gốc dữ liệu. | Cần biết alias/rule đến từ đâu. |
| Access control | Kiểm soát ai truy cập dữ liệu/model/log. | Dù thi nhỏ, vẫn nên tổ chức thư mục an toàn. |

## 11. Bổ sung thuật ngữ v2: Output & Ontological Reasoning

### 11.1. Output writer

Module cuối cùng chuyển entity object nội bộ sang JSON nộp bài. Writer chịu trách nhiệm convert offset, sort entity, bỏ field debug, giới hạn top-k candidate và gọi validator final.

### 11.2. `end-exclusive`

Convention span trong code Python, trong đó `end` là vị trí ngay sau ký tự cuối của span. Kiểm tra bằng `raw_text[start:end] == text`. Dự án dùng convention này trong nội bộ.

### 11.3. `end-inclusive`

Convention span trong output JSON mặc định của dự án, trong đó `end` là vị trí ký tự cuối của span. Kiểm tra bằng `raw_text[start:end+1] == text`.

### 11.4. Ontological reasoning engine

Module sử dụng cấu trúc knowledge base và relation graph nội bộ để tạo feature, constraint hoặc boost/penalty cho mapping, assertion và conflict resolution. Module này không nhất thiết tạo thêm field trong output.

### 11.5. Ontology-aware reranking

Cách rerank candidate ICD/RxNorm không chỉ dựa vào độ giống chuỗi hoặc embedding, mà còn xét thuộc tính có cấu trúc như `parent_code`, `chapter`, `tty`, `ingredient`, `strength`, `dose_form` và edge graph nội bộ.

### 11.6. `parent_code`

Mã cha trong hệ phân cấp ICD. Dùng để nhận biết các candidate thuộc cùng nhánh bệnh và để xử lý mã quá chung/quá đặc hiệu.

### 11.7. `chapter`

Chương lớn trong ICD. Dùng để penalty các candidate thuộc nhóm bệnh lệch ngữ cảnh.

### 11.8. `tty`

Term type trong RxNorm, biểu thị loại concept như ingredient, clinical drug, branded drug. Dùng để ưu tiên loại RxNorm concept phù hợp với mention.

### 11.9. `ingredient`

Hoạt chất của thuốc trong KB. Khi mention chứa hoạt chất rõ, `ingredient` là feature quan trọng nhất để lọc/rerank RxNorm candidate.

### 11.10. `strength`

Hàm lượng hoặc nồng độ thuốc. Nếu mention có strength, candidate RxNorm sai strength phải bị penalty mạnh.

### 11.11. `dose_form`

Dạng dùng/dạng bào chế của thuốc. Dùng để phân biệt các candidate có cùng ingredient và strength nhưng khác dạng.

### 11.12. Candidate policy

Quy tắc xác định số lượng, thứ tự và điều kiện hợp lệ của candidate mapping. Policy mặc định: ICD top-3, có thể thử tối đa top-5 trên hard dev set; RxNorm top-1 nếu exact structured match và tối đa top-3 nếu mơ hồ; sort theo `final_score` giảm dần và tie-break theo `code` tăng dần.

### 11.13. Hard dev set

Bộ câu nhỏ 30-50 case được tạo thủ công hoặc từ template để tune rule/threshold/top-k. Hard dev set phải bao phủ offset, negation, family, historical, lab-result, drug strength và ICD/RxNorm specificity.

### 11.14. Patient leakage

Lỗi output nhầm thông tin bệnh nhân như tên, tuổi, giới, địa chỉ, số điện thoại thành entity trong JSON khi schema không có patient-info type.

### 11.15. Relation leakage

Lỗi ghi relation graph hoặc field `relations` vào JSON nộp khi schema chính thức không yêu cầu.
