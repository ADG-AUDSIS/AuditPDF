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
from src.engines.ocr.pipeline import HybridOcrPipeline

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
