from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionParser,
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_CURRENT_SYMPTOM,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_LABORATORY,
    ROLE_NARRATIVE,
    ROLE_PRIOR_MEDICATION,
)


def test_section_parser_handles_competition_heading_variants() -> None:
    text = (
        "1. Tiền sử bệnh nội khoa\n"
        "Các bệnh lý mãn tính\n- Tăng huyết áp\n"
        "Thuốc trước khi nhập viện\n- aspirin 81 mg po daily\n"
        "2.  Bệnh sử hiện tại\n"
        "Triệu chứng hiện tại\n- khó thở khi gắng sức nhẹ\n"
        "3. Đánh giá tại bệnh viện\n"
        "Kết quả laboratory\n- kali 6.3\n"
    )
    sections = ClinicalSectionParser().parse(text)

    assert sections.role_at(text.index("Tăng huyết áp")) == ROLE_CHRONIC_DIAGNOSIS
    assert sections.role_at(text.index("aspirin")) == ROLE_PRIOR_MEDICATION
    assert sections.role_at(text.index("khó thở")) == ROLE_CURRENT_SYMPTOM
    assert sections.role_at(text.index("kali")) == ROLE_LABORATORY
    assert sections.role_at(text.index("Bệnh sử hiện tại")) == ROLE_NARRATIVE


def test_inline_heading_applies_role_to_inline_content() -> None:
    text = "Triệu chứng hiện tại: đau bụng và buồn nôn"
    sections = ClinicalSectionParser().parse(text)

    assert sections.role_at(text.index("đau bụng")) == ROLE_CURRENT_SYMPTOM


def test_multiple_inline_headings_reset_specialized_scope() -> None:
    text = "Kết quả xét nghiệm: CRP 20 mg/L. Chẩn đoán: viêm phổi. Thuốc: amoxicillin."
    sections = ClinicalSectionParser().parse(text)

    assert sections.role_at(text.index("CRP")) == ROLE_LABORATORY
    assert sections.role_at(text.index("viêm phổi")) == ROLE_DIAGNOSTIC_FINDING
    assert sections.role_at(text.index("amoxicillin")) == ROLE_NARRATIVE
