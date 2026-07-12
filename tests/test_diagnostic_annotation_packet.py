from __future__ import annotations

from dataclasses import dataclass

from scripts.build_diagnostic_annotation_packet import select_records


@dataclass(frozen=True)
class FakeRecord:
    record_id: str
    text: str


def test_selection_is_deterministic_unique_and_length_stratified() -> None:
    records = [FakeRecord(str(index), "x" * index) for index in range(1, 41)]

    first = select_records(records, 12, 42)
    second = select_records(records, 12, 42)

    assert first == second
    assert len(first) == len({row.record_id for row in first}) == 12
    lengths = [len(row.text) for row in first]
    assert min(lengths) <= 10
    assert max(lengths) >= 30
