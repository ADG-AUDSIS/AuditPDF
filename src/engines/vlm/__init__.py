# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""
Submódulos especialistas de Visão/Linguagem (VLM) do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.engines.vlm.gguf_header import read_gguf_layer_count
from src.engines.vlm.parsers import (
    _extract_choice_text,
    _should_enforce_thinking_closure,
    get_document_language_spec,
    parse_vlm_regions_json,
    strip_forbidden_crop_tags,
    strip_forbidden_doc_tags,
    strip_markdown_fences,
    strip_thinking_content,
)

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
