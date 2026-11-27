"""
Submódulos especialistas de Visão/Linguagem (VLM) do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.engines.vlm.parsers import (
    get_document_language_spec,
    parse_vlm_regions_json,
    strip_thinking_content,
    strip_forbidden_crop_tags,
    strip_forbidden_doc_tags,
    strip_markdown_fences,
    _should_enforce_thinking_closure,
    _extract_choice_text,
)
from src.engines.vlm.gguf_header import read_gguf_layer_count

__all__ = [
    "get_document_language_spec",
    "parse_vlm_regions_json",
    "strip_thinking_content",
    "strip_forbidden_crop_tags",
    "strip_forbidden_doc_tags",
    "strip_markdown_fences",
    "_should_enforce_thinking_closure",
    "_extract_choice_text",
    "read_gguf_layer_count",
]
