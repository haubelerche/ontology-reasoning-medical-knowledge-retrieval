# Kế hoạch cải tiến sau mốc 38.3696

## 1. Context

Artifact đã nộp ngày 13/07/2026 được đối chiếu byte-level và trùng 100/100 tệp với `outputs/v5_dev20_triple_consensus_final`. Mốc chính thức mới phải được xem là baseline bất biến cho mọi ablation tiếp theo; không tiếp tục dùng các baseline 34.x–38.0360 để ra quyết định release.

| Chỉ số chính thức | Giá trị | Điểm thành phần | Khoảng cách theo hướng tốt hơn |
|---|---:|---:|---:|
| WER | 57.9258 | 12.6223 | Giảm |
| J_assertion | 45.8803 | 13.7641 | Tăng |
| J_candidates | 29.9580 | 11.9832 | Tăng |
| Tổng | 38.3696 | 38.3696 | Còn 1.6304 điểm tới 40 |

So với baseline 38.0360, cùng một thay đổi 28 entity đồng thuận ba nguồn tạo ra delta đồng hướng ở cả ba thành phần:

| Thành phần | Baseline 38.0360 | Hiện tại | Delta metric | Delta điểm tổng |
|---|---:|---:|---:|---:|
| WER | 58.2049 | 57.9258 | -0.2791 | +0.0837 |
| J_assertion | 45.5701 | 45.8803 | +0.3102 | +0.0931 |
| J_candidates | 29.5662 | 29.9580 | +0.3918 | +0.1567 |
| Tổng | 38.0360 | 38.3696 | — | +0.3335 |

## 2. Problem Statement

Điểm yếu chi phối là entity alignment, không phải candidate retrieval độc lập. Trên 30 hồ sơ AI-adjudicated, artifact hiện tại có precision 71.70%, recall 53.11% và F1 61.02%; trong khi `matched_candidate_jaccard` đạt 99.58%. Candidate Jaccard toàn cục thấp vì entity thiếu, dư, sai type hoặc sai boundary không thể được ghép với gold và bị phạt lại ở cả assertion lẫn candidate.

| Tín hiệu chẩn đoán | Giá trị | Diễn giải kỹ thuật |
|---|---:|---|
| False negative | 407 | Recall là bottleneck lớn nhất; 202 FN thuộc TRIỆU_CHỨNG |
| False positive | 182 | Không thể tăng recall bằng cách hạ threshold đồng loạt |
| Wrong type | 23 | 15/23 là gold TRIỆU_CHỨNG nhưng dự đoán CHẨN_ĐOÁN |
| Assertion mismatch trên entity đã match | 9 | Assertion engine là ưu tiên sau extraction |
| Candidate mismatch trên entity đã match | 1 | Mapper nhìn chung đúng khi entity đã align |
| Matched candidate Jaccard | 99.58% | Không có cơ sở để đầu tư retrieval/ontology diện rộng trước extraction |

Gold nội bộ chỉ có provenance `ai_expert_adjudicated`, chưa được chuyên gia độc lập duyệt. Delta local của thay đổi 28 entity là +2.0758 điểm nhưng delta leaderboard chỉ +0.3335 điểm, tương ứng hệ số transfer khoảng 0.161. Vì vậy local score chỉ được dùng để xếp hạng giả thuyết; không được dùng như ước lượng không chệch của điểm chính thức.

## 3. Technical Deep-Dive

### 3.1. Phân rã nguyên nhân gốc

1. Baseline rules/dictionaries vẫn là nguồn của phần lớn output và có độ phủ thấp đối với triệu chứng dài, tên xét nghiệm, kết quả định tính và thuốc viết theo biến thể.
2. PhoBERT/Qwen có recall cao hơn nhưng weak labels sinh nhiều span không phải entity; việc hạ threshold trực tiếp sẽ làm insertion tăng và Jaccard giảm.
3. Type confusion CHẨN_ĐOÁN/TRIỆU_CHỨNG làm một mention bị tính đồng thời một false negative và một false positive, sau đó tiếp tục làm mất assertion/candidate tokens.
4. Candidate layer đang bảo toàn một số mã cũ sai ngữ nghĩa. Ví dụ `viêm tủy xương mãn tính` từng mang `K85.9` (viêm tụy cấp) thay vì `M86.6`.
5. Assertion negation còn over-scope ở một số câu, nhưng số lỗi trên entity match nhỏ hơn nhiều so với extraction loss; sửa assertion trước extraction có ROI thấp.

### 3.2. Khắc phục đã triển khai

Chính sách `contradiction_repair` chỉ thay candidate ICD không rỗng khi family của mã mâu thuẫn với ngữ nghĩa tường minh của mention. Chính sách này cố ý không điền candidate rỗng, vì việc tăng coverage không có gold có thể làm Jaccard giảm.

| Record | Mention | Trước | Sau | Cơ sở |
|---:|---|---|---|---|
| 88 | Đái tháo đường típ 1 | E11.9 | E10.9 | Type 1 và type 2 là hai family loại trừ nhau |
| 96 | viêm tủy xương mãn tính | K85.9 | M86.6 | Osteomyelitis thuộc M86; K85 là pancreatitis |
| 100 | tăng calci máu | E83 | E83.5 | Mã con calcium metabolism phù hợp hơn mã cha |

Probe candidate-only giữ bất biến 2.084 entity, toàn bộ span/type/assertion và chỉ thay ba candidate. Artifact kết hợp giữ thêm bảy entity đạt đồng thuận exact giữa hai lượt Qwen và PhoBERT trên split holdout.

| Artifact | Phạm vi thay đổi | Mục đích |
|---|---|---|
| `res/v6_contradiction_repair_38_3696.zip` | 3 candidate, 0 thay đổi extraction/assertion | Đo causal delta của normalization |
| `res/v6_all30_contradiction_repair.zip` | 3 candidate + 7 entity consensus | Candidate có upside cao hơn sau khi xác nhận probe |

### 3.3. Iron Triangle

| Trục | Hiện trạng | Quyết định kiến trúc |
|---|---|---|
| Scalability | Rule baseline rẻ nhưng không bao phủ biến thể; three-model consensus tốn tài nguyên | Dùng model proposal một lần, verifier nhỏ theo entity và selective escalation cho vùng bất định |
| Reliability | Weak gold có transfer 0.161; broad repair có thể điền mã sai | Fail-closed, hash-lock model, preserve empty, ablation một biến và ledger từng quyết định |
| Latency | Candidate mapping không phải bottleneck chất lượng; ontology mở rộng tăng chi phí nhưng chưa có delta | Không đầu tư graph/dense retrieval trước khi extraction đạt gate; cache section/proposal và batch verifier |

## 4. Strategic Recommendations

### 4.1. P0 — kiểm soát submission và causal attribution

1. Nộp candidate-only probe trước nếu quota cho phép; WER và J_assertion phải bất biến trong sai số hiển thị, chỉ J_candidates được phép thay đổi.
2. Nếu J_candidates tăng hoặc không giảm có ý nghĩa, promote artifact kết hợp 7 consensus entity; nếu giảm, rollback toàn bộ ba mapping và kiểm tra từng record bằng probe đơn.
3. Ghi mọi kết quả vào baseline manifest mới; không gộp extraction, assertion và candidate trong cùng một thí nghiệm chưa được kiểm chứng.

### 4.2. P0 — thay lõi extraction bằng proposal–verification

1. Xây gold tối thiểu 50–100 record do chuyên gia duyệt độc lập, stratify theo độ dài, section và năm type; khóa 20% làm holdout không dùng cho threshold hoặc prompt.
2. Huấn luyện span/type model theo token classification nhưng xuất n-best boundary proposals thay vì phát trực tiếp.
3. Huấn luyện verifier trên hard negatives: heading, thời gian, liều đơn lẻ, thủ thuật, anatomy, mệnh đề dài và cặp diagnosis/symptom dễ nhầm.
4. Tối ưu threshold theo expected official score, không theo token F1 đơn thuần; calibration phải theo từng type và section.
5. Áp dụng constrained interval scheduling để chọn tập span toàn cục không chồng lấn và nhất quán type.

### 4.3. P1 — boundary/type và assertion

1. Tạo error ledger riêng cho exact text, boundary-only, type-only và occurrence mismatch; WER hiện không đủ để phân biệt bốn nguyên nhân.
2. Ưu tiên TRIỆU_CHỨNG, KẾT_QUẢ_XÉT_NGHIỆM và THUỐC vì đây là ba nhóm FN lớn nhất trên corpus chẩn đoán.
3. Chỉ sau khi entity F1 holdout ổn định, sửa negation bằng dependency/phrase scope giới hạn theo entity và dấu câu; không gắn negation từ cue ở mệnh đề trước.
4. Đo assertion Jaccard trên matched entities song song với official Jaccard để tách lỗi context khỏi lỗi extraction.

### 4.4. P1 — candidate optimization theo Jaccard

1. Giữ exact/curated alias là đường chính; chỉ dùng BM25/fuzzy khi semantic family guard thành công.
2. Tách ba policy: preserve, contradiction-only repair và coverage expansion; không dùng một policy vừa sửa sai vừa điền thiếu trong leaderboard probe.
3. Tối ưu dynamic top-k bằng calibration: top-1 khi margin cao, top-2 khi hai mã cùng family và gần điểm, abstain khi không có full-match hoặc semantic support.
4. Chỉ đầu tư cross-encoder/ontology sau khi `matched_candidate_jaccard` giảm dưới gate; hiện tại 99.58% cho thấy upside thấp hơn extraction.

### 4.5. P2 — vận hành và cost-to-serve

| Hạng mục | Gate chất lượng | Gate vận hành |
|---|---|---|
| Entity verifier | Official-formula holdout tăng, không giảm precision quá 1 điểm % | p95 latency và peak RAM được ghi trong manifest |
| Selective LLM | Recall gain ròng trên low-confidence subset | Tỷ lệ escalation, cache hit và timeout có budget |
| Candidate reranker | Matched-candidate Jaccard tăng có ý nghĩa | Không tăng p95 quá budget đã khóa |
| Release | 100/100 JSON, 0 schema/span violation | Config/data/model/output checksum đầy đủ |

## 5. Definition of Done cho vòng cải tiến kế tiếp

- Baseline 38.3696 được khóa bằng tree hash và archive hash.
- Mỗi probe chỉ thay đúng một stage và có compare report xác nhận invariant.
- Candidate-only probe có 0 thay đổi WER/assertion theo kết quả chính thức.
- Holdout có review độc lập, không dùng leaderboard làm dev set liên tục.
- Báo cáo bắt buộc có delta theo type, record tốt lên/xấu đi, bootstrap interval, p50/p95 latency, peak memory và estimated cost-to-serve.
- Chỉ promote khi official-formula score tăng và không có component regression vượt gate đã định trước.
