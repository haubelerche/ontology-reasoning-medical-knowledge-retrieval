"""Local llama.cpp extraction with constrained JSON and exact span repair."""

from __future__ import annotations

import json
import hashlib
import re
from pathlib import Path
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_TYPES,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
    ENTITY_TYPES,
)
from medical_kb_reasoning.schemas import EntityCandidate, Record
from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionParser,
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_CURRENT_SYMPTOM,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_FAMILY_HISTORY,
    ROLE_IMAGING,
    ROLE_LABORATORY,
    ROLE_NARRATIVE,
    ROLE_PRIOR_MEDICATION,
    ROLE_PROCEDURE,
)

RequestFunction = Callable[[dict[str, Any]], dict[str, Any]]

_SYSTEM_PROMPT = """Bạn là hệ thống trích xuất khái niệm y khoa từ hồ sơ tiếng Việt.
Chỉ xuất các khái niệm được viết rõ trong đoạn văn, không suy diễn và không xuất thông tin bệnh nhân.
Nhãn hợp lệ: TRIỆU_CHỨNG, TÊN_XÉT_NGHIỆM, KẾT_QUẢ_XÉT_NGHIỆM, CHẨN_ĐOÁN, THUỐC.
THUỐC phải giữ toàn bộ tên, hàm lượng, dạng bào chế, đường dùng và tần suất nếu chúng liền nhau.
TÊN_XÉT_NGHIỆM và KẾT_QUẢ_XÉT_NGHIỆM phải là hai entity riêng.
Không xuất từ nằm bên trong từ khác. Ưu tiên cụm y khoa đầy đủ, không xuất lại span con cùng loại.
start là chỉ số ký tự đầu tiên và end là chỉ số ngay sau ký tự cuối cùng trong CHUNK.
text phải bằng chính xác CHUNK[start:end].
Assertions chỉ gồm isNegated, isFamily, isHistorical và chỉ áp dụng cho triệu chứng, chẩn đoán, thuốc.
Với CHẨN_ĐOÁN và THUỐC, normalization_query là thuật ngữ y khoa chuẩn bằng tiếng Anh để tra KB;
không tự sinh mã ICD hoặc RxNorm. Với loại khác normalization_query là chuỗi rỗng.
Ví dụ: 'Không ho; WBC: 14,2; đã dùng amoxicillin 500 mg po bid.' có các entity ho,
WBC, 14,2, amoxicillin 500 mg po bid với assertion tương ứng.
"""

_ROLE_POLICIES = {
    ROLE_CHRONIC_DIAGNOSIS: (
        "Đây là danh sách bệnh mạn. Chỉ xuất tên bệnh đầy đủ dưới dạng CHẨN_ĐOÁN; "
        "không biến từ nằm trong tên bệnh thành triệu chứng riêng."
    ),
    ROLE_PRIOR_MEDICATION: (
        "Đây là thuốc trước nhập viện. Xuất THUỐC với dose/route/frequency liền nhau; "
        "triệu chứng chỉ được xuất khi là indication rõ ràng sau 'điều trị'."
    ),
    ROLE_CURRENT_SYMPTOM: (
        "Đây là triệu chứng hiện tại. Chỉ xuất TRIỆU_CHỨNG, giữ modifier lâm sàng như "
        "vị trí, mức độ, gắng sức và đặc điểm đờm; tách danh sách phủ định thành từng entity."
    ),
    ROLE_LABORATORY: (
        "Đây là kết quả xét nghiệm. Chỉ xuất TÊN_XÉT_NGHIỆM và giá trị/đơn vị hoặc "
        "kết quả định tính tương ứng dưới dạng KẾT_QUẢ_XÉT_NGHIỆM."
    ),
    ROLE_IMAGING: (
        "Đây là chẩn đoán hình ảnh. Xuất tên kỹ thuật, phát hiện hình ảnh và chẩn đoán "
        "rõ ràng; không xuất cả câu dẫn."
    ),
    ROLE_PROCEDURE: (
        "Đây là danh sách thủ thuật. Không xuất thủ thuật; chỉ xuất THUỐC nếu thuốc thực "
        "sự được sử dụng."
    ),
    ROLE_DIAGNOSTIC_FINDING: (
        "Đây là phát hiện chẩn đoán. Chỉ xuất tên bệnh hoặc chẩn đoán đầy đủ dưới dạng "
        "CHẨN_ĐOÁN."
    ),
    ROLE_FAMILY_HISTORY: "Đây là tiền sử gia đình; chỉ xuất khái niệm liên quan người nhà.",
    ROLE_NARRATIVE: "Đây là tường thuật lâm sàng; chỉ xuất khái niệm được viết rõ.",
}

_ROLE_ALLOWED_TYPES = {
    ROLE_CHRONIC_DIAGNOSIS: {ENTITY_DIAGNOSIS},
    ROLE_PRIOR_MEDICATION: {ENTITY_DRUG, ENTITY_SYMPTOM},
    ROLE_CURRENT_SYMPTOM: {ENTITY_SYMPTOM},
    ROLE_LABORATORY: {ENTITY_LAB_NAME, ENTITY_LAB_RESULT},
    ROLE_IMAGING: {ENTITY_LAB_NAME, ENTITY_LAB_RESULT, ENTITY_DIAGNOSIS},
    ROLE_PROCEDURE: {ENTITY_DRUG},
    ROLE_DIAGNOSTIC_FINDING: {ENTITY_DIAGNOSIS},
    ROLE_FAMILY_HISTORY: {ENTITY_DIAGNOSIS, ENTITY_DRUG, ENTITY_SYMPTOM},
    ROLE_NARRATIVE: set(ENTITY_TYPES),
}

_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "start": {"type": "integer", "minimum": 0},
                    "end": {"type": "integer", "minimum": 1},
                    "type": {"type": "string", "enum": sorted(ENTITY_TYPES)},
                    "assertions": {
                        "type": "array",
                        "items": {"type": "string", "enum": sorted(ASSERTION_TYPES)},
                        "uniqueItems": True,
                    },
                    "normalization_query": {"type": "string"},
                },
                "required": ["text", "start", "end", "type", "assertions", "normalization_query"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["entities"],
    "additionalProperties": False,
}


class LlamaCppExtractor:
    def __init__(self, config: dict[str, Any], request_fn: RequestFunction | None = None):
        llm = config.get("llm", {})
        self.base_url = str(llm.get("base_url", "http://127.0.0.1:8080")).rstrip("/")
        self.model = str(llm.get("model", "qwen2.5-7b-instruct"))
        self.timeout = float(llm.get("timeout_seconds", 240))
        self.chunk_chars = max(500, int(llm.get("chunk_chars", 3000)))
        self.overlap_chars = max(0, int(llm.get("overlap_chars", 240)))
        self.max_tokens = max(256, int(llm.get("max_tokens", 2048)))
        self.required = bool(llm.get("required", False))
        self.fail_on_chunk_error = bool(llm.get("fail_on_chunk_error", False))
        self.retries = max(0, int(llm.get("retries", 1)))
        self.cache_mode = str(llm.get("cache_mode", "off")).lower()
        if self.cache_mode not in {"off", "read_write", "replay", "refresh"}:
            raise ValueError(f"Unsupported llm.cache_mode: {self.cache_mode}")
        self.cache_dir = Path(str(llm.get("cache_dir", "outputs/llm_cache")))
        self.skip_roles = {str(value) for value in llm.get("skip_roles", [])}
        self.request_fn = request_fn or self._request
        self.stats = {
            "chunks": 0,
            "raw_entities": 0,
            "repaired_spans": 0,
            "discarded_spans": 0,
            "chunk_errors": 0,
            "retries": 0,
            "adaptive_splits": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "cache_writes": 0,
            "skipped_sections": 0,
        }

    def extract(self, record: Record) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        section_map = ClinicalSectionParser().parse(record.text)
        pending: list[tuple[int, str, str]] = []
        for section in section_map.spans:
            if section.role in self.skip_roles:
                self.stats["skipped_sections"] += 1
                continue
            section_text = record.text[section.start : section.end]
            pending.extend(
                (section.start + local_start, chunk, section.role)
                for local_start, chunk in _iter_chunks(
                    section_text,
                    self.chunk_chars,
                    self.overlap_chars,
                )
            )
        record_hash = hashlib.sha256(record.text.encode("utf-8")).hexdigest()
        while pending:
            chunk_start, chunk, role = pending.pop(0)
            self.stats["chunks"] += 1
            items: list[dict[str, Any]] | None = None
            last_error: Exception | None = None
            for attempt in range(self.retries + 1):
                try:
                    payload = self._payload(chunk, role=role, attempt=attempt)
                    response = self._request_with_cache(
                        payload,
                        record_hash=record_hash,
                        chunk_start=chunk_start,
                        role=role,
                    )
                    items = _response_entities(response)
                    break
                except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
                    last_error = exc
                    if attempt < self.retries:
                        self.stats["retries"] += 1
            if items is None:
                split_chunks = _split_failed_chunk(
                    chunk,
                    chunk_start,
                    overlap_chars=min(80, self.overlap_chars),
                )
                if split_chunks:
                    self.stats["adaptive_splits"] += 1
                    pending[0:0] = [
                        (split_start, split_text, role)
                        for split_start, split_text in split_chunks
                    ]
                    continue
                self.stats["chunk_errors"] += 1
                if self.fail_on_chunk_error:
                    raise RuntimeError(
                        f"Local LLM extraction failed for {record.record_id}: {last_error}"
                    ) from last_error
                continue
            self.stats["raw_entities"] += len(items)
            for item in items:
                candidate, repaired = _item_to_candidate(
                    item,
                    chunk,
                    chunk_start,
                    section_role=role,
                )
                if candidate is None:
                    self.stats["discarded_spans"] += 1
                    continue
                self.stats["repaired_spans"] += int(repaired)
                candidates.append(candidate)
        return candidates

    def healthcheck(self) -> None:
        request = urllib.request.Request(f"{self.base_url}/health", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 10)) as response:
                if response.status >= 400:
                    raise RuntimeError(f"llama.cpp health endpoint returned HTTP {response.status}")
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Local llama.cpp server is unavailable at {self.base_url}") from exc

    def _payload(self, chunk: str, *, role: str = ROLE_NARRATIVE, attempt: int = 0) -> dict[str, Any]:
        schema = json.loads(json.dumps(_RESPONSE_SCHEMA))
        schema["properties"]["entities"]["items"]["properties"]["type"]["enum"] = sorted(
            _ROLE_ALLOWED_TYPES.get(role, set(ENTITY_TYPES))
        )
        return {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"{_SYSTEM_PROMPT}\nSECTION_ROLE={role}\n"
                        f"ROLE_POLICY={_ROLE_POLICIES.get(role, _ROLE_POLICIES[ROLE_NARRATIVE])}"
                    ),
                },
                {"role": "user", "content": f"CHUNK:\n{chunk}"},
            ],
            "temperature": 0,
            "seed": 42 + attempt,
            "max_tokens": self.max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "medical_entities",
                    "strict": True,
                    "schema": schema,
                },
            },
        }

    def _request_with_cache(
        self,
        payload: dict[str, Any],
        *,
        record_hash: str,
        chunk_start: int,
        role: str,
    ) -> dict[str, Any]:
        cache_key = hashlib.sha256(
            json.dumps(
                {
                    "record_hash": record_hash,
                    "chunk_start": chunk_start,
                    "role": role,
                    "payload": payload,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        cache_path = self.cache_dir / cache_key[:2] / f"{cache_key}.json"
        if self.cache_mode in {"read_write", "replay"} and cache_path.is_file():
            self.stats["cache_hits"] += 1
            return json.loads(cache_path.read_text(encoding="utf-8"))
        self.stats["cache_misses"] += int(self.cache_mode != "off")
        if self.cache_mode == "replay":
            raise FileNotFoundError(f"LLM cache miss in replay mode: {cache_key}")
        response = self.request_fn(payload)
        if self.cache_mode in {"read_write", "refresh"}:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_suffix(f".{threading.get_ident()}.tmp")
            temporary.write_text(
                json.dumps(response, ensure_ascii=False, sort_keys=True),
                encoding="utf-8",
            )
            temporary.replace(cache_path)
            self.stats["cache_writes"] += 1
        return response

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"llama.cpp returned HTTP {exc.code}: {detail}") from exc


def _response_entities(response: dict[str, Any]) -> list[dict[str, Any]]:
    content = response["choices"][0]["message"]["content"]
    if isinstance(content, dict):
        parsed = content
    else:
        value = str(content).strip()
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
        parsed = json.loads(value)
    entities = parsed.get("entities", [])
    if not isinstance(entities, list):
        raise ValueError("LLM response.entities must be a list")
    return [item for item in entities if isinstance(item, dict)]


def _item_to_candidate(
    item: dict[str, Any],
    chunk: str,
    chunk_start: int,
    *,
    section_role: str = ROLE_NARRATIVE,
) -> tuple[EntityCandidate | None, bool]:
    text = str(item.get("text", ""))
    entity_type = str(item.get("type", ""))
    if (
        not text
        or entity_type not in ENTITY_TYPES
        or len(text) > 180
        or not _plausible_llm_span(text, entity_type)
    ):
        return None, False
    claimed_start = _coerce_int(item.get("start"), 0)
    claimed_end = _coerce_int(item.get("end"), claimed_start + len(text))
    repaired = False
    if not (0 <= claimed_start < claimed_end <= len(chunk)) or chunk[claimed_start:claimed_end] != text:
        span = _nearest_exact_span(chunk, text, claimed_start)
        if span is None:
            return None, False
        claimed_start, claimed_end = span
        repaired = True
        text = chunk[claimed_start:claimed_end]
    assertions = [
        value
        for value in item.get("assertions", [])
        if value in ASSERTION_TYPES and entity_type in ASSERTION_ALLOWED_TYPES
    ]
    absolute_start, absolute_end = chunk_start + claimed_start, chunk_start + claimed_end
    if entity_type == ENTITY_SYMPTOM:
        partial_token = (
            claimed_start > 0 and chunk[claimed_start - 1].isalnum() and chunk[claimed_start].isalnum()
        ) or (
            claimed_end < len(chunk)
            and chunk[claimed_end - 1].isalnum()
            and chunk[claimed_end].isalnum()
        )
        if partial_token and len(text.split()) == 1:
            return None, repaired
    return (
        EntityCandidate(
            text=text,
            start=absolute_start,
            end=absolute_end,
            type=entity_type,
            confidence=0.84,
            source="llm_extractor",
            evidence={
                "assertions": sorted(set(assertions)),
                "span_repaired": repaired,
                "normalization_query": str(item.get("normalization_query", "")).strip(),
                "section_role": section_role,
            },
        ),
        repaired,
    )


def _nearest_exact_span(chunk: str, text: str, claimed_start: int) -> tuple[int, int] | None:
    starts = [match.start() for match in re.finditer(re.escape(text), chunk)]
    if not starts:
        starts = [match.start() for match in re.finditer(re.escape(text), chunk, flags=re.IGNORECASE)]
    if not starts:
        return None
    start = min(starts, key=lambda value: abs(value - claimed_start))
    return start, start + len(text)


def _iter_chunks(text: str, chunk_chars: int, overlap_chars: int):
    if not text:
        return
    start = 0
    while start < len(text):
        target_end = min(len(text), start + chunk_chars)
        end = target_end
        if target_end < len(text):
            boundary = max(text.rfind("\n", start + chunk_chars // 2, target_end), text.rfind(". ", start + chunk_chars // 2, target_end))
            if boundary > start:
                end = boundary + 1
        yield start, text[start:end]
        if end >= len(text):
            break
        next_start = max(start + 1, end - overlap_chars)
        while next_start < end and next_start > 0 and text[next_start - 1].isalnum() and text[next_start].isalnum():
            next_start += 1
        start = next_start


def _split_failed_chunk(
    chunk: str,
    chunk_start: int,
    *,
    overlap_chars: int,
) -> list[tuple[int, str]]:
    if len(chunk) < 800:
        return []
    midpoint = len(chunk) // 2
    candidates = [
        value
        for value in (
            chunk.rfind("\n", 0, midpoint),
            chunk.find("\n", midpoint),
            chunk.rfind(". ", 0, midpoint),
            chunk.find(". ", midpoint),
        )
        if value >= 0
    ]
    boundary = min(candidates, key=lambda value: abs(value - midpoint)) if candidates else midpoint
    boundary = max(1, min(len(chunk) - 1, boundary + 1))
    right_start = max(1, boundary - overlap_chars)
    while (
        right_start < boundary
        and chunk[right_start - 1].isalnum()
        and chunk[right_start].isalnum()
    ):
        right_start += 1
    return [
        (chunk_start, chunk[:boundary]),
        (chunk_start + right_start, chunk[right_start:]),
    ]


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _plausible_llm_span(text: str, entity_type: str) -> bool:
    normalized = text.lower().strip()
    if entity_type == ENTITY_SYMPTOM:
        forbidden = (
            "bệnh nhân",
            "người bệnh",
            "không ghi nhận",
            "chưa ghi nhận",
            "phủ nhận",
            " hay ",
            " nhưng ",
            ";",
        )
        if any(value in normalized for value in forbidden):
            return False
        if len(normalized.split()) > 10:
            return False
        if re.fullmatch(r"\d[\d\s,./%a-z]*", normalized, flags=re.IGNORECASE):
            return False
    if entity_type == ENTITY_DIAGNOSIS and any(
        normalized.startswith(value)
        for value in ("chẩn đoán ", "kết luận ", "hình ảnh ", "bệnh nhân ")
    ):
        return False
    return True
