"""
Testes automatizados para o Pipeline de OCR Híbrido e Roteador Inteligente de Regiões.
AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Fase 5B - FakeVLM determinístico, Roteamento Seletivo, Fallback de Hardware e Exportação Markdown.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, List, Optional

import cv2
import fitz
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

# Importação defensiva para evitar circular import
import src.engines.ocr.models
from src.engines.ocr.models import (
    BBox,
    OcrBlock,
    OcrLine,
    OcrMode,
    OcrWord,
    VlmProtocol,
    VlmRegion,
)
from src.engines.ocr.preprocess import PreparedPage
from src.engines.ocr.region_router import (
    merge_vlm_regions_with_tesseract_blocks,
    should_route_block_to_vlm,
)
from src.engines.ocr.pipeline import HybridOcrPipeline
from src.engines.local_ai_engine import VLMSession, VLMUnavailableError


class DeterministicFakeVLM(VlmProtocol):
    """
    Mock determinístico e auditável do modelo VLM local compatível com VlmProtocol.
    Permite registrar telemetria de chamadas, simular anotações manuscritas/carimbos
    e testar substituição e correção de texto óptico.
    """

    def __init__(
        self,
        mock_regions: Optional[List[VlmRegion]] = None,
        mock_transcription: str = "Assinado pelo Auditor Chefe",
    ):
        self.mock_regions = mock_regions or []
        self.mock_transcription = mock_transcription
        self.locate_calls: int = 0
        self.transcribe_calls: int = 0
        self.transcribed_crops_shapes: List[Tuple[int, ...]] = []
        self.received_hints: List[str] = []

    def locate_regions(self, image_rgb: Any) -> List[VlmRegion]:
        self.locate_calls += 1
        return list(self.mock_regions)

    def transcribe_crop(
        self,
        crop_rgb: Any,
        tesseract_hint: str = "",
        label: str = "impresso",
        rules_prompt: str = "",
    ) -> str:
        self.transcribe_calls += 1
        if hasattr(crop_rgb, "shape"):
            self.transcribed_crops_shapes.append(crop_rgb.shape)
        self.received_hints.append(tesseract_hint)
        return self.mock_transcription


def create_two_page_synthetic_pdf(target_path: Path) -> Path:
    """
    Gera um PDF sintético de 2 páginas contendo imagem rasterizada pura (sem texto prévio).
    Página 1: cabeçalho oficial + traços simulando assinatura manuscrita (y: 400..480).
    Página 2: despacho de encerramento + carimbo.
    """
    doc = fitz.open()

    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except Exception:
        font = ImageFont.load_default()

    for p in range(2):
        img = Image.new("RGB", (1200, 1600), color="white")
        draw = ImageDraw.Draw(img)

        # Cabeçalho institucional comum
        draw.text((80, 80), f"CONTROLADORIA GERAL DO MUNICIPIO - CGM-RIO", fill="black", font=font)
        draw.text((80, 140), f"DOCUMENTO FISCAL ELETRONICO - FOLHA 0{p + 1}", fill="black", font=font)
        draw.text((80, 200), "PROCESSO ADMINISTRATIVO: 01/000.456/2026", fill="black", font=font)
        draw.text((80, 260), "RELATORIO DE AUDITORIA CONFORME DIRETRIZES", fill="black", font=font)

        # Na folha 1: desenha traços com tinta escura densa para simular assinatura manuscrita
        if p == 0:
            # Assinatura manual entre y=400 e y=480
            draw.line([(100, 430), (220, 470), (360, 420), (490, 460)], fill="black", width=5)
            draw.line([(150, 460), (300, 410), (420, 475)], fill="black", width=4)
        else:
            # Na folha 2: despacho e data
            draw.text((80, 420), "DESPACHO DE HOMOLOGACAO FINAL", fill="black", font=font)
            draw.text((80, 480), "Rio de Janeiro, 27 de Outubro de 2026", fill="black", font=font)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_image(page.rect, stream=buf.getvalue())

    doc.save(str(target_path))
    doc.close()
    return target_path


class TestRegionRouterSelectiveRouting:
    """Valida as regras determinísticas de decisão de envio de blocos ao VLM (should_route_block_to_vlm)."""

    def test_fast_mode_never_routes_to_vlm(self):
        """Em modo FAST, nenhum bloco deve ser enviado ao VLM, mesmo com baixa confiança ou manuscrito."""
        w_low = OcrWord(text="manuscrito", bbox=BBox(10, 10, 50, 30), confidence=30.0)
        line = OcrLine(words=[w_low], bbox=BBox(10, 10, 50, 30))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10, 10, 50, 30), label="manuscrito")

        route, reason = should_route_block_to_vlm(block, mode=OcrMode.FAST)
        assert route is False
        assert reason == "fast_mode"

    def test_accurate_mode_always_routes_to_vlm(self):
        """Em modo ACCURATE, todos os blocos são submetidos ao VLM, mesmo com 100% de confiança."""
        w_high = OcrWord(text="Prefeitura", bbox=BBox(10, 10, 80, 30), confidence=100.0)
        line = OcrLine(words=[w_high], bbox=BBox(10, 10, 80, 30))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10, 10, 80, 30), label="impresso")

        route, reason = should_route_block_to_vlm(block, mode=OcrMode.ACCURATE)
        assert route is True
        assert reason == "accurate_mode"

    def test_hybrid_mode_high_confidence_printed_kept_in_tesseract(self):
        """No modo HYBRID, bloco impresso com confiança média de 92% não vai ao VLM."""
        w1 = OcrWord(text="RELATORIO", bbox=BBox(10, 10, 60, 30), confidence=92.0)
        w2 = OcrWord(text="AUDITORIA", bbox=BBox(65, 10, 120, 30), confidence=92.0)
        line = OcrLine(words=[w1, w2], bbox=BBox(10, 10, 120, 30))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10, 10, 120, 30), label="impresso")

        route, reason = should_route_block_to_vlm(block, mode=OcrMode.HYBRID)
        assert route is False
        assert reason == "high_conf_tesseract"

    def test_hybrid_mode_low_confidence_routed_to_vlm(self):
        """No modo HYBRID, bloco impresso com confiança média de 65% é encaminhado ao VLM."""
        w1 = OcrWord(text="TEXTO", bbox=BBox(10, 10, 60, 30), confidence=65.0)
        line = OcrLine(words=[w1], bbox=BBox(10, 10, 60, 30))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10, 10, 60, 30), label="impresso")

        route, reason = should_route_block_to_vlm(block, mode=OcrMode.HYBRID)
        assert route is True
        assert "low_mean_conf" in reason

    @pytest.mark.parametrize("special_label", ["manuscrito", "carimbo", "assinatura"])
    def test_hybrid_mode_special_labels_routed_to_vlm(self, special_label):
        """Blocos rotulados como manuscrito, carimbo ou assinatura sempre vão ao VLM."""
        w = OcrWord(text="Rubrica", bbox=BBox(10, 10, 60, 30), confidence=95.0)
        line = OcrLine(words=[w], bbox=BBox(10, 10, 60, 30))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10, 10, 60, 30), label=special_label)

        route, reason = should_route_block_to_vlm(block, mode=OcrMode.HYBRID)
        assert route is True
        assert reason == f"vlm_label_{special_label}"

    def test_hybrid_mode_orphan_block_routed_to_vlm(self):
        """Bloco órfão (sem palavras no Tesseract) é encaminhado ao VLM."""
        block = OcrBlock(block_id=99, lines=[], bbox=BBox(10, 10, 100, 50), is_orphan=True, label="manuscrito")
        route, reason = should_route_block_to_vlm(block, mode=OcrMode.HYBRID)
        assert route is True
        assert "orphan" in reason


class TestHybridPipelineExecutionWithFakeVLM:
    """Valida a execução de ponta a ponta do HybridOcrPipeline com FakeVLM."""

    def test_hybrid_pipeline_transcribes_orphan_handwriting_and_exports_markdown(self, tmp_path, monkeypatch):
        """
        Executa HybridOcrPipeline(mode='hybrid') com FakeVLM em PDF de 2 páginas.
        Verifica:
        1. Região órfã de assinatura/manuscrito é localizada e transcrita.
        2. O PDF gerado é pesquisável e contém 'Assinado'.
        3. O arquivo consolidado .md é criado ao lado do PDF com o texto transcrito.
        """
        # Garante fallback legível para PyMuPDF get_text()
        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))

        in_pdf = tmp_path / "proc_2p_input.pdf"
        out_pdf = tmp_path / "proc_2p_output.pdf"
        create_two_page_synthetic_pdf(in_pdf)

        # Região de assinatura desenhada em y=400..480
        orphan_region = VlmRegion(bbox=BBox(80.0, 400.0, 500.0, 480.0), label="manuscrito")
        fake_vlm = DeterministicFakeVLM(
            mock_regions=[orphan_region],
            mock_transcription="Assinado pelo Auditor Chefe",
        )

        pipeline = HybridOcrPipeline(
            mode="hybrid",
            vlm=fake_vlm,
            detect_handwriting=True,
            export_markdown=True,
            auto_deskew=False,
        )
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        # 1. Valida existência e contagem de páginas do PDF de saída
        assert Path(result_path).exists()
        out_doc = fitz.open(result_path)
        assert len(out_doc) == 2

        # 2. Valida que a folha 1 foi enriquecida com a transcrição da assinatura
        p0_text = out_doc[0].get_text()
        assert "Assinado" in p0_text, f"O texto da folha 1 deve conter a transcrição 'Assinado'. Obtido: {repr(p0_text)}"
        assert fake_vlm.locate_calls >= 1
        assert fake_vlm.transcribe_calls >= 1
        out_doc.close()

        # 3. Valida criação e conteúdo do arquivo Markdown (.md)
        md_path = out_pdf.with_suffix(".md")
        assert md_path.exists(), f"O arquivo consolidado de transcrição Markdown ({md_path}) deve existir."
        md_content = md_path.read_text(encoding="utf-8")
        assert "# Folha 1" in md_content
        assert "# Folha 2" in md_content
        assert "Assinado pelo Auditor Chefe" in md_content


class TestHardwareFallbackToFastMode:
    """Valida o mecanismo de contingência e fallback automático quando o modelo VLM está indisponível."""

    def test_vlm_unavailable_fallback_to_fast_mode(self, tmp_path, monkeypatch):
        """
        Quando VLMSession.__enter__ lança VLMUnavailableError ('RAM insuficiente'),
        o pipeline captura defensivamente o erro, ativa fallback_triggered=True,
        rebaixa o modo para OcrMode.FAST e conclui o OCR normalmente via Tesseract.
        """
        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))

        def mock_failing_enter(self):
            raise VLMUnavailableError("RAM insuficiente para carregar modelo 4B")

        monkeypatch.setattr(VLMSession, "__enter__", mock_failing_enter)

        in_pdf = tmp_path / "fallback_input.pdf"
        out_pdf = tmp_path / "fallback_output.pdf"
        create_two_page_synthetic_pdf(in_pdf)

        pipeline = HybridOcrPipeline(mode="hybrid", vlm=None, auto_deskew=False)
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        # Validações estritas de estado de contingência
        assert pipeline.fallback_triggered is True, "O sinalizador fallback_triggered deve estar ativo."
        assert pipeline.mode == OcrMode.FAST, "O modo do pipeline deve ter sido rebaixado para FAST."
        assert "RAM insuficiente" in pipeline.fallback_reason

        # Valida que o PDF de saída foi gerado com sucesso pelo Tesseract
        assert Path(result_path).exists()
        out_doc = fitz.open(result_path)
        assert len(out_doc) == 2
        # Texto gerado pelo Tesseract puro
        tess_text = out_doc[0].get_text()
        assert "CONTROLADORIA" in tess_text or "AUDITORIA" in tess_text
        out_doc.close()


class TestPipelineBlankAndExistingTextGuards:
    """Valida as guardas operacionais de descarte de folhas vazias e salto de texto nativo."""

    def test_remove_blank_pages(self, tmp_path):
        """Com remove_blank=True, páginas em branco são removidas do PDF final."""
        in_pdf = tmp_path / "blank_test_in.pdf"
        out_pdf = tmp_path / "blank_test_out.pdf"

        doc = fitz.open()
        # Página 1 com imagem e texto
        img = Image.new("RGB", (1200, 1600), color="white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 36)
        except Exception:
            font = ImageFont.load_default()
        for y in range(100, 600, 60):
            draw.text((100, y), "RELATORIO INSTITUCIONAL CGM-RIO COM CONTEUDO", fill="black", font=font)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        p1 = doc.new_page(width=600, height=800)
        p1.insert_image(p1.rect, stream=buf.getvalue())

        # Página 2 em branco (pura imagem branca)
        img_blank = Image.new("RGB", (1200, 1600), color="white")
        buf_blank = io.BytesIO()
        img_blank.save(buf_blank, format="PNG")
        p2 = doc.new_page(width=600, height=800)
        p2.insert_image(p2.rect, stream=buf_blank.getvalue())

        doc.save(str(in_pdf))
        doc.close()

        pipeline = HybridOcrPipeline(mode="fast", remove_blank=True, auto_deskew=False)
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        out_doc = fitz.open(result_path)
        assert len(out_doc) == 1, f"A página em branco deveria ter sido removida. Total obtido: {len(out_doc)}"
        out_doc.close()

    def test_skip_page_with_substantial_native_text(self, tmp_path):
        """Página com texto vetorial nativo substancial é ignorada quando force_ocr=False."""
        in_pdf = tmp_path / "native_text_in.pdf"
        out_pdf = tmp_path / "native_text_out.pdf"

        doc = fitz.open()
        page = doc.new_page(width=600, height=800)
        page.insert_text(
            fitz.Point(100, 100),
            "Este e um texto nativo vetorial substancial com mais de cinquenta caracteres para validacao.",
        )
        doc.save(str(in_pdf))
        doc.close()

        pipeline = HybridOcrPipeline(mode="fast", force_ocr=False, auto_deskew=False)
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        out_doc = fitz.open(result_path)
        assert len(out_doc) == 1
        assert "substancial" in out_doc[0].get_text()
        out_doc.close()
