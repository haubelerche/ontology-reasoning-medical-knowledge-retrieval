# Chính sách gán nhãn entity y khoa

## Context

Tài liệu này khóa boundary/type policy cho diagnostic gold và span verifier. Mọi annotator
phải gán toàn bộ entity trong hồ sơ, kể cả entity pipeline hiện tại không đề xuất.

## Problem Statement

Mỗi entity dùng span `[start, end)` và phải thỏa `text == source[start:end]`. Không gán heading,
câu dẫn, thời gian/tần suất/vị trí đứng riêng, thủ thuật không thuộc năm nhãn, cấu trúc giải phẫu
đứng riêng hoặc hoàn cảnh xã hội.

## Technical Deep-Dive

| Type | Bao gồm | Loại khỏi span |
|---|---|---|
| `TRIỆU_CHỨNG` | Biểu hiện và modifier nội tại như vị trí/đặc điểm đờm | `Thời gian:`, `Tần suất:`, `Mức độ:`, câu dẫn |
| `CHẨN_ĐOÁN` | Tên bệnh hoặc kết luận bệnh học | Bằng chứng, điều trị, thủ thuật, toàn câu giải thích |
| `TÊN_XÉT_NGHIỆM` | Tên phép đo, xét nghiệm hoặc kỹ thuật hình ảnh | Giá trị/kết luận đi kèm |
| `KẾT_QUẢ_XÉT_NGHIỆM` | Giá trị cộng đơn vị hoặc kết luận định tính | Tên phép đo |
| `THUỐC` | Tên, hàm lượng, dạng, đường dùng và tần suất liền kề | Động từ cấp thuốc và indication |

Assertion chỉ áp dụng cho triệu chứng, chẩn đoán và thuốc. `isFamily` cần experiencer là người
thân; `isHistorical` biểu diễn tiền sử của bệnh nhân; cue phủ định bị chặn bởi dấu câu hoặc đối lập.

Candidate chỉ gán cho chẩn đoán và thuốc. Cho phép nhiều mã khi gold thực sự chấp nhận nhiều
concept; không thêm mã chỉ để tăng coverage.

## Strategic Recommendations

Hai annotator làm việc độc lập. Bất đồng về span, type, assertion hoặc candidate phải được
adjudicate trước khi record có `review_status=adjudicated`. Calibration và locked holdout không
được dùng để bổ sung rule theo record cụ thể.

### Hợp đồng record sau adjudication

Mỗi record hoàn tất phải giữ nguyên `source_record_id`, `source_record_ids`, `split` và
`source_sha256`; đặt `annotation_provenance=human_adjudicated`, điền định danh reviewer thực tế
và chỉ chuyển `review_status` sang `adjudicated` sau khi đã giải quyết toàn bộ bất đồng. Không
sao chép prediction vào packet review. Tập development và locked holdout phải có source overlap
bằng 0; normalized-mention overlap không vượt 20%.

AI adjudication phải giữ `annotation_provenance=ai_expert_adjudicated` và không được đổi tên thành
human/domain gold. Corpus loại này chỉ được finalize hoặc train khi CLI nhận explicit
`--allow_ai_adjudicated`; mọi manifest phải ghi `risk_tier=ai_adjudicated_weak_gold` và
`release_gate_eligible=false`. Nếu tái chia split sau annotation, phải lưu seed, thuật toán,
audit trước/sau và cờ `post_annotation_split_selection=true`; tuyệt đối không xóa entity để đạt
leakage threshold.
