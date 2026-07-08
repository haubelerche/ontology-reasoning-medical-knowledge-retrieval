"""Ontology-aware reasoning exports."""

from medical_kb_reasoning.ontology.graph import build_relation_graph
from medical_kb_reasoning.ontology.reasoner import OntologyReasoner

__all__ = ["OntologyReasoner", "build_relation_graph"]

