# Changelog

## v2 - Ontological reasoning & output-critical decisions

### Added

- `02_DECISIONS_AND_ASSUMPTIONS.md` để khóa quyết định P0/P1 trước khi implement.
- `technical/13_ONTOLOGICAL_REASONING_DESIGN.md` cho ontology-aware reasoning như một module hạng nhất.
- `FILES_INDEX.md` để team tra cứu nhanh từng tài liệu.
- Hard dev set policy trong product/data/validation docs.
- Ontology edge tables cho ICD/RxNorm trong `technical/03_DATA_AND_KB_DESIGN.md`.

### Changed

- Khóa final JSON `position` mặc định là `end-inclusive`.
- Giữ internal span convention là `end-exclusive`.
- Khóa policy không output patient info nếu enum chính thức vẫn chỉ có 5 type.
- Khóa policy không output `relations` nếu schema chính thức không có field này.
- Khóa candidate policy: ICD top-3 mặc định, top-5 chỉ thử trên hard dev set; RxNorm top-1 đến top-3 tùy độ mơ hồ.
- Bổ sung ontology-aware reranking vào system architecture và normalization design.
- Bổ sung relation graph nội bộ cho `HAS_RESULT`, `HAS_ASSERTION`, `MAPPED_TO` và reasoning trace.

### Fixed

- Loại bỏ các mục “open questions” output-critical rải rác trong tài liệu.
- Làm rõ writer/validator conversion: internal `[start, end)` -> final `[start, end - 1]`.
- Làm rõ assertion policy cho `tiền sử gia đình`: gán cả `isFamily` và `isHistorical` nếu entity thuộc người nhà/họ hàng.
- Làm rõ kết quả xét nghiệm định tính không nhận assertion nếu type là `KẾT_QUẢ_XÉT_NGHIỆM`.
