"""Knowledge-base loading and candidate mapping."""

from medical_kb_reasoning.normalization.kb import KnowledgeBase, load_knowledge_base
from medical_kb_reasoning.normalization.lexical import IndexHit, LexicalIndexSearcher
from medical_kb_reasoning.normalization.mappers import BaselineMapper

__all__ = [
    "BaselineMapper",
    "IndexHit",
    "KnowledgeBase",
    "LexicalIndexSearcher",
    "load_knowledge_base",
]
