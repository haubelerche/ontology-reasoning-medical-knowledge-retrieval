# Submission checkpoints

Thư mục này lưu các ZIP đã nộp hoặc dùng làm probe leaderboard. Root `output.zip`
luôn là bản đang được đề xuất nộp tiếp theo; lịch sử có tên rõ ràng được giữ tại đây.

| Thứ tự | File | Điểm | Trạng thái | Ghi chú |
|---:|---|---:|---|---|
| 1 | `01_score_33_old_v24_e32381d.zip` | ~33 | Đã chấm | Artifact v24 cũ, hash `e32381d...f838d`. |
| 2 | `02_score_23_09190_baseline_probe_4c540c.zip` | 23.09190 | Không nộp lại | Baseline bảo thủ làm mất quá nhiều recall. |
| 3 | `03_score_34_32420_remap_recompute_d4c1bd.zip` | 34.32420 | Baseline tốt nhất | WER `64.3122`, J_assertion `40.6015`, J_candidates `28.5935`. |
| 5 | `05_pending_boundary_cleanup_26d15b.zip` | Chờ chấm | Nộp tiếp theo | Chỉ sửa 23 boundary; không thêm/xóa entity, không đổi type/assertion/candidate. |
| skip | `zz_not_submit_candidate_precision_v15_b2de5f.zip` | n/a | Không nộp | Thay 198 candidate với nhiều thay đổi không đủ bằng chứng. |

Root `output.zip` hiện là bản sao byte-level của checkpoint 05, SHA-256:
`26D15B476E66C7E4B843671308DB84B029EE9A8D1C0EA2E5E8587CE7B83ACCC3`.

Sau khi checkpoint 05 có điểm, cập nhật bảng này trước khi tạo probe 06. Probe mới
phải kế thừa checkpoint có điểm cao nhất, không mặc định kế thừa probe gần nhất.
