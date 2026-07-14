from __future__ import annotations

from medical_kb_reasoning.schemas import Entity
from scripts.adjudicate_ai_review_packet import _chunk_ranges, _sanitize_entities
from scripts.build_consensus_ai_probe import _remove_unsupported_family_assertion


def test_chunk_ranges_cover_source_without_gaps_or_overlap() -> None:
    text = ("triệu chứng và xét nghiệm\n" * 100).strip()

    ranges = _chunk_ranges(text, max_chars=600)

    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(text)
    assert all(left[1] == right[0] for left, right in zip(ranges, ranges[1:]))
    assert all(0 < end - start <= 600 for start, end in ranges)


def test_sanitizer_repairs_offsets_and_drops_overlap() -> None:
    text = "đau ngực và creatinine 3.2"
    raw = [
        {
            "text": "đau ngực",
            "position": [99, 107],
            "type": "TRIỆU_CHỨNG",
        },
        {
            "text": "creatinine",
            "position": [13, 23],
            "type": "TÊN_XÉT_NGHIỆM",
        },
        {
            "text": "creatinine 3.2",
            "position": [13, 27],
            "type": "KẾT_QUẢ_XÉT_NGHIỆM",
        },
    ]

    entities, errors = _sanitize_entities(text, raw)

    assert entities[0]["position"] == [0, 8]
    assert entities[1]["text"] == "creatinine"
    assert any(error["reason"] == "overlap_dropped" for error in errors)


def test_family_guard_rejects_ambiguous_con_but_keeps_explicit_relative() -> None:
    false_context = "Mức độ: cơn đau vẫn tiếp diễn mặc dù đã dùng tylenol"
    false_entity = Entity(
        text="tylenol",
        start=false_context.index("tylenol"),
        end=len(false_context),
        type="THUỐC",
        assertions=["isFamily", "isHistorical"],
    )
    _remove_unsupported_family_assertion(false_entity, false_context)

    true_context = "Mẹ bị tăng huyết áp"
    true_entity = Entity(
        text="tăng huyết áp",
        start=true_context.index("tăng"),
        end=len(true_context),
        type="CHẨN_ĐOÁN",
        assertions=["isFamily"],
    )
    _remove_unsupported_family_assertion(true_entity, true_context)

    assert false_entity.assertions == ["isHistorical"]
    assert true_entity.assertions == ["isFamily"]
