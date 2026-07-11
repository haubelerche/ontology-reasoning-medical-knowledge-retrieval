from scripts.build_structured_long_dev import build_records


def test_structured_long_dev_has_50_valid_records() -> None:
    records = build_records()

    assert len(records) == 50
    assert all(len(row["text"]) >= 180 for row in records)
    assert all(len(row["entities"]) >= 5 for row in records)
    for row in records:
        for entity in row["entities"]:
            assert row["text"][entity["start"] : entity["end"]] == entity["text"]


def test_structured_long_dev_covers_required_behaviors() -> None:
    records = build_records()
    text = "\n".join(row["text"] for row in records)
    assertions = {
        value
        for row in records
        for entity in row["entities"]
        for value in entity["assertions"]
    }

    assert "Các bệnh lý mạn tính" in text
    assert "Thuốc trước khi nhập viện" in text
    assert "Kết quả xét nghiệm" in text
    assert "Kết quả chẩn đoán hình ảnh" in text
    assert "Các thủ thuật đã thực hiện" in text
    assert assertions == {"isNegated", "isFamily", "isHistorical"}
