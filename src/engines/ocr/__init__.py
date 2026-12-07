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
Módulo de OCR Híbrido com fusão Tesseract 5 + VLM Local Qwen (Fase 2).
Combina velocidade e ancoragem geométrica do Tesseract com leitura visual
avançada em manuscritos, carimbos e blocos degradados via modelo multimodal local.

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.engines.ocr.models import (
    BBox,
    OcrBlock,
    OcrLine,
    OcrMode,
    OcrWord,
    PageResult,
    PlacedWord,
    VlmProtocol,
    VlmRegion,
)

__all__ = [
    "OcrMode",
    "BBox",
    "OcrWord",
    "OcrLine",
    "OcrBlock",
    "VlmRegion",
    "PlacedWord",
    "PageResult",
    "VlmProtocol",
    "HybridOcrPipeline",
]


def __getattr__(name: str):
    if name == "HybridOcrPipeline":
        from src.engines.ocr.pipeline import HybridOcrPipeline

        return HybridOcrPipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
