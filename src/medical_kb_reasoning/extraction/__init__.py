"""Entity extraction exports."""

from medical_kb_reasoning.extraction.baseline import BaselineExtractor
from medical_kb_reasoning.extraction.merge import merge_candidates

__all__ = ["BaselineExtractor", "merge_candidates"]

