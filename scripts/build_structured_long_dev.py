from __future__ import annotations

import json
from pathlib import Path


DX = [
    ("tăng huyết áp", "I10"),
    ("đái tháo đường type 2", "E11.9"),
    ("hen phế quản", "J45.9"),
    ("viêm phổi", "J18.9"),
    ("suy tim", "I50.9"),
]
DRUG = [
    ("Amlodipine 5 MG Oral Tablet", "197361"),
    ("Amoxicillin 500 MG Oral Capsule", "308191"),
    ("Metformin hydrochloride 500 MG Oral Tablet", "861007"),
    ("Ibuprofen 200 MG Oral Tablet", "310965"),
    ("Omeprazole 20 MG Delayed Release Oral Capsule", "198051"),
]
SYMPTOM = [
    "khó thở khi gắng sức nhẹ",
    "ho đờm xanh",
    "đau bụng vùng thượng vị",
    "đau ngực khi đi bộ",
    "mệt mỏi kéo dài",
]
NEGATED_SYMPTOM = ["sốt", "buồn nôn", "nôn", "chóng mặt", "đánh trống ngực"]
LAB = [
    ("kali", "6.3"),
    ("WBC", "14.2 G/L"),
    ("hemoglobin", "7.8 g/L"),
    ("CRP", "12.5 mg/L"),
    ("cúm", "âm tính"),
]


def build_records() -> list[dict]:
    records: list[dict] = []
    for index in range(50):
        variant = index % 5
        family = index // 10
        dx1, code1 = DX[variant]
        dx2, code2 = DX[(variant + 1) % 5]
        drug, rxcode = DRUG[variant]
        symptom = SYMPTOM[variant]
        negated = NEGATED_SYMPTOM[variant]
        lab_name, lab_value = LAB[variant]
        if family == 0:
            text = (
                "1. Tiền sử bệnh\nCác bệnh lý mạn tính\n"
                f"- {dx1}\n- {dx2}\n"
                "Thuốc trước khi nhập viện\n"
                f"- {drug}\n"
                "2. Bệnh sử hiện tại\nTriệu chứng hiện tại\n"
                f"- {symptom}\n- Không có {negated}\n"
                "3. Đánh giá tại bệnh viện\nKết quả xét nghiệm\n"
                f"- {lab_name} {lab_value}\n"
                "Các thủ thuật đã thực hiện\n- nội soi chẩn đoán\n"
                "Các phát hiện chẩn đoán khác\n"
                f"- {dx2}\n"
            )
            specs = [
                (dx1, "CHẨN_ĐOÁN", ["isHistorical"], [code1], 0),
                (dx2, "CHẨN_ĐOÁN", ["isHistorical"], [code2], 0),
                (drug, "THUỐC", ["isHistorical"], [rxcode], 0),
                (symptom, "TRIỆU_CHỨNG", [], [], 0),
                (negated, "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                (lab_name, "TÊN_XÉT_NGHIỆM", [], [], 0),
                (lab_value, "KẾT_QUẢ_XÉT_NGHIỆM", [], [], 0),
                (dx2, "CHẨN_ĐOÁN", [], [code2], 1),
            ]
        elif family == 1:
            text = (
                "1. Tiền sử bệnh\nTiền sử gia đình\n"
                f"Mẹ bệnh nhân từng mắc {dx1}.\n"
                "2. Tiền sử bệnh hiện tại\n"
                f"Vợ bệnh nhân có {symptom} tương tự.\n"
                "Đặc điểm triệu chứng\n"
                f"- Phủ nhận {negated}, đau ngực và chóng mặt.\n"
                "3. Đánh giá tại bệnh viện\nCác thủ thuật đã thực hiện\n"
                "- chọc dò dịch não tủy\n"
            )
            specs = [
                (dx1, "CHẨN_ĐOÁN", ["isFamily", "isHistorical"], [code1], 0),
                (symptom, "TRIỆU_CHỨNG", ["isFamily"], [], 0),
                (negated, "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                ("đau ngực", "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                ("chóng mặt", "TRIỆU_CHỨNG", ["isNegated"], [], 0),
            ]
        elif family == 2:
            text = (
                "1. Tiền sử bệnh nội khoa\nCác bệnh lý mãn tính\n"
                f"- {dx1}\n"
                "Thuốc trước khi nhập viện lần này\n"
                f"- {drug}\n"
                "2. Lịch sử bệnh hiện tại\nCác sự kiện trước khi nhập viện\n"
                f"Bệnh nhân đang dùng {drug} và xuất hiện {symptom}.\n"
                "Triệu chứng hiện tại\n"
                f"- {symptom}\n"
                "3. Khám tại bệnh viện\nKết quả laboratory\n"
                f"- {lab_name}: {lab_value}\n"
            )
            specs = [
                (dx1, "CHẨN_ĐOÁN", ["isHistorical"], [code1], 0),
                (drug, "THUỐC", ["isHistorical"], [rxcode], 0),
                (drug, "THUỐC", [], [rxcode], 1),
                (symptom, "TRIỆU_CHỨNG", [], [], 0),
                (symptom, "TRIỆU_CHỨNG", [], [], 1),
                (lab_name, "TÊN_XÉT_NGHIỆM", [], [], 0),
                (lab_value, "KẾT_QUẢ_XÉT_NGHIỆM", [], [], 0),
            ]
        elif family == 3:
            text = (
                "1. Tiền sử bệnh lý\nCác bệnh mạn tính\n"
                f"- {dx1}\n"
                "2. Bệnh sử hiện tại\nLý do nhập viện: mệt mỏi không rõ nguyên nhân.\n"
                "Các triệu chứng hiện tại\n"
                f"- {symptom}\n- Không có {negated}\n"
                "3. khám tại bệnh viện\nKết quả xét nghiệm máu\n"
                f"- {lab_name} là {lab_value}\n"
                "Kết quả chẩn đoán hình ảnh\n"
                "- chụp x-quang ngực: không thấy tổn thương cấp\n"
                "Thủ thuật thực hiện\n- sinh thiết\n"
            )
            specs = [
                (dx1, "CHẨN_ĐOÁN", ["isHistorical"], [code1], 0),
                ("mệt mỏi", "TRIỆU_CHỨNG", [], [], 0),
                (symptom, "TRIỆU_CHỨNG", [], [], 0),
                (negated, "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                (lab_name, "TÊN_XÉT_NGHIỆM", [], [], 0),
                (lab_value, "KẾT_QUẢ_XÉT_NGHIỆM", [], [], 0),
                ("chụp x-quang ngực", "TÊN_XÉT_NGHIỆM", [], [], 0),
            ]
        else:
            text = (
                "1. Tiền sử bệnh\nCác bệnh lý nội khoa mạn tính\n"
                f"- {dx1}\n"
                "Thuốc trước nhập viện\n"
                f"- {drug}\n"
                "2. Bệnh sử\nTriệu chứng khi nhập viện\n"
                f"- {symptom}\n"
                f"- Không ghi nhận {negated}, đau ngực hay chóng mặt\n"
                "3. Đánh giá tại bệnh viện\nCận lâm sàng\n"
                f"- {lab_name} {lab_value}\n"
                "Các kết quả chẩn đoán khác\n"
                f"- {dx2}\n"
            )
            specs = [
                (dx1, "CHẨN_ĐOÁN", ["isHistorical"], [code1], 0),
                (drug, "THUỐC", ["isHistorical"], [rxcode], 0),
                (symptom, "TRIỆU_CHỨNG", [], [], 0),
                (negated, "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                ("đau ngực", "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                ("chóng mặt", "TRIỆU_CHỨNG", ["isNegated"], [], 0),
                (lab_name, "TÊN_XÉT_NGHIỆM", [], [], 0),
                (lab_value, "KẾT_QUẢ_XÉT_NGHIỆM", [], [], 0),
                (dx2, "CHẨN_ĐOÁN", [], [code2], 0),
            ]
        records.append(_make_record(f"structured_{index + 1:03d}", text, specs))
    return records


def _make_record(record_id: str, text: str, specs: list[tuple]) -> dict:
    entities = []
    for mention, entity_type, assertions, candidates, occurrence in specs:
        starts = []
        offset = 0
        while True:
            found = text.find(mention, offset)
            if found < 0:
                break
            starts.append(found)
            offset = found + len(mention)
        if occurrence >= len(starts):
            raise ValueError(f"Missing occurrence {occurrence} of {mention!r} in {record_id}")
        start = starts[occurrence]
        entities.append(
            {
                "text": mention,
                "start": start,
                "end": start + len(mention),
                "type": entity_type,
                "assertions": assertions,
                "candidates": candidates,
            }
        )
    entities.sort(key=lambda item: (item["start"], item["end"], item["type"]))
    return {"record_id": record_id, "text": text, "entities": entities, "split": "structured_long"}


def main() -> int:
    records = build_records()
    root = Path("data/dev")
    fixture = root / "structured_long_dev_fixture" / "input"
    fixture.mkdir(parents=True, exist_ok=True)
    gold_path = root / "structured_long_dev.jsonl"
    gold_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records),
        encoding="utf-8",
    )
    for row in records:
        (fixture / f"{row['record_id']}.txt").write_text(row["text"], encoding="utf-8")
    print(f"records={len(records)} gold={gold_path} input={fixture}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
