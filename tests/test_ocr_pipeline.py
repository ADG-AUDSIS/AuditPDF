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
Testes automatizados para o Pipeline de OCR Híbrido e Roteador Inteligente de Regiões.
AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Fase 5B - FakeVLM determinístico, Roteamento Seletivo, Fallback de Hardware e Exportação Markdown.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw, ImageFont

# Importação defensiva para evitar circular import
from src.engines.local_ai_engine import VLMSession, VLMUnavailableError
from src.engines.ocr.models import (
    BBox,
    OcrBlock,
    OcrLine,
    OcrMode,
    OcrWord,
    VlmProtocol,
    VlmRegion,
)
from src.engines.ocr.pipeline import HybridOcrPipeline
from src.engines.ocr.preprocess import detect_unmapped_ink_regions
from src.engines.ocr.region_router import (
    merge_vlm_regions_with_tesseract_blocks,
    select_blocks_for_vlm,
    should_route_block_to_vlm,
)


class DeterministicFakeVLM(VlmProtocol):
    """
    Mock determinístico e auditável do modelo VLM local compatível com VlmProtocol.
    Permite registrar telemetria de chamadas, simular anotações manuscritas/carimbos
    e testar substituição e correção de texto óptico.
    """

    def __init__(
        self,
        mock_regions: Optional[list[VlmRegion]] = None,
        mock_transcription: str = "Assinado pelo Auditor Chefe",
    ):
        self.mock_regions = mock_regions or []
        self.mock_transcription = mock_transcription
        self.locate_calls: int = 0
        self.transcribe_calls: int = 0
        self.transcribed_crops_shapes: list[tuple[int, ...]] = []
        self.received_hints: list[str] = []

    def locate_regions(self, image_rgb: Any) -> list[VlmRegion]:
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
        draw.text((80, 80), "CONTROLADORIA GERAL DO MUNICIPIO - CGM-RIO", fill="black", font=font)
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
            raise VLMUnavailableError("RAM insuficiente para carregar modelo VLM")

        monkeypatch.setattr(VLMSession, "__enter__", mock_failing_enter)

        in_pdf = tmp_path / "fallback_input.pdf"
        out_pdf = tmp_path / "fallback_output.pdf"
        create_two_page_synthetic_pdf(in_pdf)

        pipeline = HybridOcrPipeline(mode="hybrid", vlm=None, auto_deskew=False)
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        # Validações estritas de estado de contingência sem mutar self.mode configurado
        assert pipeline.fallback_triggered is True, "O sinalizador fallback_triggered deve estar ativo."
        assert pipeline.mode == OcrMode.HYBRID, "O modo configurado do pipeline deve permanecer preservado."
        assert pipeline._active_run_mode is None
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


class TestOcrHandwritingInkAndRouting:
    """Valida detecção morfológica de tinta, roteamento inteligente e fusão de manuscritos."""

    def test_detect_unmapped_ink_regions_captures_handwriting_ignoring_tables(self):
        """detect_unmapped_ink_regions detecta componente de tinta manuscrita ignorando linhas de tabela."""
        img_bgr = np.full((1000, 1000, 3), 255, dtype=np.uint8)

        # 1. Linhas longas de tabela horizontal e vertical (devem ser descartadas)
        img_bgr[200:203, 50:950] = 0   # Linha horizontal longa
        img_bgr[50:950, 200:203] = 0   # Linha vertical longa

        # 2. Bloco confiável Tesseract na parte superior (deve ser mascarado)
        w1 = OcrWord(text="Oficial", bbox=BBox(300.0, 50.0, 500.0, 90.0), confidence=95.0)
        w2 = OcrWord(text="CGM", bbox=BBox(510.0, 50.0, 600.0, 90.0), confidence=95.0)
        line_tess = OcrLine(words=[w1, w2], bbox=BBox(300.0, 50.0, 600.0, 90.0))
        block_tess = OcrBlock(block_id=1, lines=[line_tess], bbox=BBox(300.0, 50.0, 600.0, 90.0))

        # 3. Anotação manuscrita com traços textuais na parte inferior (y: 600..750, x: 250..950)
        # Traços de caracteres (>1500 pixels de tinta)
        cv2.putText(img_bgr, "Despacho manuscrito deferido pelo auditor fiscal", (250, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
        cv2.putText(img_bgr, "Processo aprovado em 27/10/2026", (250, 720), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)

        regions = detect_unmapped_ink_regions(img_bgr, [block_tess])
        assert len(regions) >= 1
        assert any(r.label == "manuscrito" for r in regions)
        # A região deve cobrir a mancha manuscrita
        reg = next(r for r in regions if r.label == "manuscrito")
        assert reg.bbox.y0 >= 550.0
        assert reg.bbox.y1 <= 800.0

    def test_merge_vlm_regions_absorbs_low_confidence_fragments(self):
        """Região manuscrita maior contendo fragmentos de baixa confiança do Tesseract absorve e unifica."""
        # Dois fragmentos de baixa confiança do Tesseract sobre o manuscrito
        frag1 = OcrBlock(
            block_id=1,
            lines=[OcrLine(words=[OcrWord(text="~-", bbox=BBox(100.0, 100.0, 180.0, 140.0), confidence=30.0)], bbox=BBox(100.0, 100.0, 180.0, 140.0))],
            bbox=BBox(100.0, 100.0, 180.0, 140.0),
        )
        frag2 = OcrBlock(
            block_id=2,
            lines=[OcrLine(words=[OcrWord(text="--", bbox=BBox(190.0, 100.0, 260.0, 140.0), confidence=40.0)], bbox=BBox(190.0, 100.0, 260.0, 140.0))],
            bbox=BBox(190.0, 100.0, 260.0, 140.0),
        )
        # Macro-região manuscrita do VLM abrangendo ambos
        reg_vlm = VlmRegion(bbox=BBox(90.0, 90.0, 300.0, 160.0), label="manuscrito")

        merged = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[frag1, frag2],
            vlm_regions=[reg_vlm],
            page_bgr=None,
            mode="hybrid",
        )

        # Os dois fragmentos devem ter sido substituídos por 1 bloco unificado
        assert len(merged) == 1
        b_uni = merged[0]
        assert b_uni.is_orphan is True
        assert b_uni.label == "manuscrito"
        assert b_uni.routed_to_vlm is True

    def test_merge_vlm_regions_expands_bbox_and_discards_noise_on_low_conf(self):
        """Ao sobrepor bloco de baixa confiança, expande BBox por union, define is_orphan=True e esvazia lines."""
        frag = OcrBlock(
            block_id=1,
            lines=[OcrLine(words=[OcrWord(text="ruido", bbox=BBox(100.0, 100.0, 200.0, 150.0), confidence=45.0)], bbox=BBox(100.0, 100.0, 200.0, 150.0))],
            bbox=BBox(100.0, 100.0, 200.0, 150.0),
        )
        reg_vlm = VlmRegion(bbox=BBox(80.0, 90.0, 250.0, 180.0), label="assinatura")

        merged = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[frag],
            vlm_regions=[reg_vlm],
            page_bgr=None,
            mode="hybrid",
        )

        assert len(merged) == 1
        b = merged[0]
        assert b.is_orphan is True
        assert b.label == "assinatura"
        assert b.lines == []  # Ruído descartado
        # BBox expandida
        assert b.bbox.x0 <= 80.0
        assert b.bbox.x1 >= 250.0

    def test_merge_vlm_regions_ignores_impresso_for_orphan(self):
        """Região com label='impresso' sem sobreposição a bloco existente não gera bloco órfão."""
        reg_imp = VlmRegion(bbox=BBox(500.0, 500.0, 600.0, 600.0), label="impresso")
        merged = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[],
            vlm_regions=[reg_imp],
            page_bgr=None,
            mode="hybrid",
        )
        assert len(merged) == 0

    def test_select_blocks_for_vlm_ignores_high_conf_with_marginal_noise(self):
        """Bloco impresso com >=10 palavras com conf>=85% e apenas 1 ruído marginal não é roteado ao VLM."""
        words = [
            OcrWord(text=f"Palavra{i}", bbox=BBox(float(i * 40), 10.0, float((i + 1) * 40), 30.0), confidence=92.0)
            for i in range(12)
        ]
        # Adiciona 1 token isolado de ruído com baixa confiança
        words.append(OcrWord(text=".", bbox=BBox(500.0, 10.0, 505.0, 30.0), confidence=40.0))

        line = OcrLine(words=words, bbox=BBox(0.0, 10.0, 505.0, 30.0))
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(0.0, 10.0, 505.0, 30.0), label="impresso")

        selected = select_blocks_for_vlm([block], mode="hybrid")
        assert len(selected) == 0  # Não selecionado para VLM por ter alta qualidade geral

    def test_merge_vlm_regions_does_not_absorb_existing_orphan_block(self):
        """Um bloco que já é órfão (is_orphan=True) não deve ser tratado como fragmento descartável do Tesseract."""
        orphan = OcrBlock(
            block_id=1,
            lines=[],
            bbox=BBox(100.0, 100.0, 200.0, 150.0),
            label="manuscrito",
            is_orphan=True,
        )
        reg_vlm = VlmRegion(bbox=BBox(90.0, 90.0, 210.0, 160.0), label="manuscrito")
        merged = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[orphan],
            vlm_regions=[reg_vlm],
            page_bgr=None,
            mode="hybrid",
        )
        assert len(merged) == 1
        assert merged[0].is_orphan is True
        assert merged[0].block_id == 1  # Bloco preservado e expandido via union

    def test_hybrid_pipeline_forwards_document_lang_to_vlm(self, tmp_path, monkeypatch):
        """HybridOcrPipeline encaminha `lang` selecionado ao VlmProtocol.transcribe_crop."""
        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))

        captured_langs = []

        class LangAwareVLM:
            def locate_regions(self, image_rgb):
                return [VlmRegion(bbox=BBox(80.0, 400.0, 500.0, 480.0), label="manuscrito")]

            def transcribe_crop(self, crop_rgb, tesseract_hint="", label="impresso", rules_prompt="", thinking_mode=False, lang="por"):
                captured_langs.append(lang)
                return "Signed by Chief Auditor"

        in_pdf = tmp_path / "lang_in.pdf"
        out_pdf = tmp_path / "lang_out.pdf"
        create_two_page_synthetic_pdf(in_pdf)

        pipeline = HybridOcrPipeline(
            mode="hybrid",
            lang="eng",
            vlm=LangAwareVLM(),
            detect_handwriting=True,
            auto_deskew=False,
        )
        pipeline.run(str(in_pdf), str(out_pdf))
        assert captured_langs
        assert all(lang == "eng" for lang in captured_langs)

    def test_transparent_ocr_on_images_preserves_original_and_outputs_searchable_pdf(self, tmp_path, monkeypatch):
        """
        Valida conversão transparente para PDF no motor de OCR para imagens avulsas (.png, .webp e .jpg com EXIF):
        gera *_pesquisavel.pdf com camada de texto pesquisável sem sobrescrever nem alterar a imagem original.
        """
        from src.engines.ocr_engine import OCREngine
        from src.utils.hasher import compute_file_sha256

        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))

        def fake_tesseract(rgb_img, lang="por"):
            h, w = rgb_img.shape[:2]
            word = OcrWord(text="AuditoriaTransparente", bbox=BBox(20.0, 20.0, min(260.0, float(w - 10)), 60.0), confidence=98.0)
            line = OcrLine(words=[word], bbox=word.bbox)
            return [OcrBlock(block_id=0, lines=[line], bbox=word.bbox)]

        monkeypatch.setattr("src.engines.ocr.pipeline.extract_tesseract_layout", fake_tesseract)

        # 1. PNG padrão (com densidade visual realista para não ser classificada como folha em branco)
        try:
            font = ImageFont.truetype("arial.ttf", 32)
        except Exception:
            font = ImageFont.load_default()

        png_in = tmp_path / "nota_fiscal.png"
        img = Image.new("RGB", (600, 400), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle([(20, 20), (580, 380)], outline="black", width=6)
        draw.text((40, 60), "CGM-Rio Nota Fiscal", fill="black", font=font)
        draw.line([(40, 140), (520, 140)], fill="black", width=6)
        img.save(png_in, format="PNG")
        png_hash_before = compute_file_sha256(str(png_in))
        png_out = tmp_path / "nota_fiscal_pesquisavel.pdf"

        OCREngine.generate_searchable_pdf(
            input_path=str(png_in),
            output_path=str(png_out),
            mode="fast",
            auto_deskew=False,
            enable_osd=False,
        )

        assert png_in.is_file()
        assert compute_file_sha256(str(png_in)) == png_hash_before
        assert png_out.is_file()
        with fitz.open(str(png_out)) as pdf_doc:
            assert pdf_doc.is_pdf
            assert len(pdf_doc) == 1
            assert "AuditoriaTransparente" in pdf_doc[0].get_text()

        # 2. WEBP (não suportado nativamente por fitz.open direto)
        webp_in = tmp_path / "despacho.webp"
        img.save(webp_in, format="WEBP")
        webp_hash_before = compute_file_sha256(str(webp_in))
        webp_out = tmp_path / "despacho_pesquisavel.pdf"

        OCREngine.generate_searchable_pdf(
            input_path=str(webp_in),
            output_path=str(webp_out),
            mode="fast",
            auto_deskew=False,
            enable_osd=False,
        )

        assert compute_file_sha256(str(webp_in)) == webp_hash_before
        assert webp_out.is_file()
        with fitz.open(str(webp_out)) as pdf_doc:
            assert pdf_doc.is_pdf
            assert len(pdf_doc) == 1
            assert "AuditoriaTransparente" in pdf_doc[0].get_text()

        # 3. JPEG com tag de rotação EXIF (Orientation=6 -> 90 graus)
        jpg_in = tmp_path / "foto_exif.jpg"
        exif = Image.Exif()
        exif[274] = 6  # Rotate 90 CW
        wide_img = Image.new("RGB", (600, 300), "white")
        wdraw = ImageDraw.Draw(wide_img)
        wdraw.rectangle([(20, 20), (580, 280)], outline="black", width=6)
        wdraw.text((40, 60), "EXIF CGM", fill="black", font=font)
        wide_img.save(jpg_in, format="JPEG", exif=exif)
        jpg_out = tmp_path / "foto_exif_pesquisavel.pdf"

        OCREngine.generate_searchable_pdf(
            input_path=str(jpg_in),
            output_path=str(jpg_out),
            mode="fast",
            auto_deskew=False,
            enable_osd=False,
        )
        with fitz.open(str(jpg_out)) as pdf_doc:
            assert pdf_doc.is_pdf
            rect = pdf_doc[0].rect
            # Após transposição EXIF de 600x300 (90 deg), largura < altura
            assert rect.height > rect.width


def test_local_ai_provider_locate_regions_and_transcribe_page_rgb_bytes(monkeypatch):
    """
    Valida que LocalAIProvider:
    1. Passa image_bytes diretamente (sem decodificação BGR via cv2.imdecode).
    2. Retorna r.label nos campos 'type' e 'label' em locate_regions (sem AttributeError r.type).
    3. Aceita lang em transcribe_page e repassa para VLMSession.transcribe_crop.
    """
    from src.engines.providers.local_provider import LocalAIProvider

    captured = {}

    class DummyVLMSession:
        def __init__(self, model_path=None, acceleration="auto"):
            captured["init"] = (model_path, acceleration)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            return False

        def locate_regions(self, image_rgb):
            captured["locate_input"] = image_rgb
            return [VlmRegion(bbox=BBox(10.0, 20.0, 110.0, 60.0), label="manuscrito")]

        def create_chat_completion(self, messages, max_tokens=2048, temperature=0.0, thinking_mode=False):
            captured["transcribe_kwargs"] = {
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "thinking_mode": thinking_mode,
            }
            return {"choices": [{"message": {"content": "Despacho transcrito"}, "finish_reason": "stop"}]}

    monkeypatch.setattr("src.engines.local_ai_engine.VLMSession", DummyVLMSession)

    provider = LocalAIProvider(
        model_path="models/Qwen3.5-4B-UD-Q4_K_XL.gguf",
        acceleration="cpu",
        thinking_mode=False,
    )
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color="white").save(buf, format="PNG")
    sample_bytes = buf.getvalue()

    regions = provider.locate_regions(sample_bytes)
    assert captured["locate_input"] is sample_bytes
    assert regions == [
        {
            "bbox": (10.0, 20.0, 110.0, 60.0),
            "type": "manuscrito",
            "label": "manuscrito",
        }
    ]

    txt = provider.transcribe_page(
        sample_bytes,
        rules_prompt="Preservar valores",
        thinking_mode=True,
        lang="eng",
    )
    assert txt == "Despacho transcrito"
    assert captured["transcribe_kwargs"]["thinking_mode"] is True
    sys_msg = captured["transcribe_kwargs"]["messages"][0]["content"]
    assert "Preservar valores" in sys_msg
    assert "English" in sys_msg


def test_detect_skew_angle_handles_n_by_4_hough_shape(monkeypatch, caplog):
    """Garante que detect_deskew_angle trata corretamente arrays (N, 4) do cv2.HoughLinesP."""
    import logging

    from src.engines.ocr.preprocess import detect_deskew_angle

    monkeypatch.setattr(cv2, "HoughLinesP", lambda *a, **kw: np.array([[10, 10, 110, 15], [10, 30, 110, 35]], dtype=np.int32))
    img = np.full((120, 120, 3), 255, dtype=np.uint8)
    with caplog.at_level(logging.WARNING, logger="AuditPDF.OCRPreprocess"):
        angle = detect_deskew_angle(img)

    assert abs(angle) > 0.5
    assert not any("Falha na detecção de inclinação" in r.message for r in caplog.records)


def test_hybrid_pipeline_cancel_mid_page_does_not_mark_page_completed(tmp_path, monkeypatch):
    """Cancelamento durante inferência VLM de uma folha não deve gravá-la como concluída no checkpoint."""
    in_pdf = tmp_path / "scan.pdf"
    out_pdf = tmp_path / "scan_out.pdf"
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    # Desenha bloco denso para garantir que a folha não seja tratada como em branco
    page.draw_rect(fitz.Rect(40, 40, 360, 200), color=(0, 0, 0), fill=(0, 0, 0))
    pix = page.get_pixmap(dpi=150)
    doc.close()

    img_doc = fitz.open()
    img_page = img_doc.new_page(width=400, height=400)
    img_page.insert_image(img_page.rect, pixmap=pix)
    img_doc.save(str(in_pdf))
    img_doc.close()

    class DummyWorker:
        def __init__(self):
            self.is_cancelled = False
            self.progress_events = []

        def check_pause(self):
            pass

        def emit_progress(self, current, total, msg):
            self.progress_events.append((current, total, msg))

        def emit_finished(self, ok, msg):
            self.finished_args = (ok, msg)

    worker = DummyWorker()

    class CancellingVLM:
        def locate_regions(self, image_rgb):
            worker.is_cancelled = True
            return []

        def transcribe_crop(self, *args, **kwargs):
            return ""

    monkeypatch.setattr("src.engines.ocr.pipeline.extract_tesseract_layout", lambda *a, **kw: [])
    saved_checkpoints = []
    monkeypatch.setattr(
        "src.core.checkpoint_manager.CheckpointManager.save_job_state",
        lambda **kw: saved_checkpoints.append(kw),
    )

    pipeline = HybridOcrPipeline(mode=OcrMode.HYBRID, vlm=CancellingVLM(), detect_handwriting=True)
    res = pipeline.run(str(in_pdf), str(out_pdf), worker=worker)

    assert res == ""
    assert not out_pdf.exists()
    assert worker.finished_args == (False, "")
    assert saved_checkpoints == []


class TestOcrHandwritingMaintenanceFixes:
    """Testes de regressão para priorização de extração VLM em manuscritos e modo página inteira."""

    def test_handwriting_region_absorbs_medium_conf_tesseract_fragments_preserving_solid_header(self):
        """Fragmentos ruidosos do Tesseract (65-80% conf) sob manuscrito são absorvidos, preservando cabeçalho sólido."""
        # Cabeçalho impresso sólido: 6 palavras >= 3 chars com 92% de confiança
        header_words = [
            OcrWord(
                text=tok,
                bbox=BBox(float(40 + idx * 90), 20.0, float(120 + idx * 90), 45.0),
                confidence=92.0,
                line_index=0,
                word_index=idx,
            )
            for idx, tok in enumerate(["PREFEITURA", "MUNICIPAL", "CONTROLADORIA", "GERAL", "AUDITORIA", "FISCAL"])
        ]
        header_block = OcrBlock(
            block_id=1,
            lines=[OcrLine(words=header_words, bbox=BBox(40.0, 20.0, 580.0, 45.0))],
            bbox=BBox(40.0, 20.0, 580.0, 45.0),
            label="impresso",
        )

        # Fragmentos espúrios do Tesseract sobre manuscrito (confiança 72% e 74% — antes sobreviviam ao teto < 65%)
        frag1 = OcrBlock(
            block_id=2,
            lines=[
                OcrLine(
                    words=[OcrWord(text="paio", bbox=BBox(60.0, 120.0, 130.0, 145.0), confidence=74.0)],
                    bbox=BBox(60.0, 120.0, 130.0, 145.0),
                )
            ],
            bbox=BBox(60.0, 120.0, 130.0, 145.0),
            label="impresso",
        )
        frag2_words = [
            OcrWord(text=t, bbox=BBox(float(60 + i * 50), 160.0, float(105 + i * 50), 185.0), confidence=72.0)
            for i, t in enumerate(["maior", "risco", "envolve", "o", "s"])
        ]
        frag2 = OcrBlock(
            block_id=3,
            lines=[OcrLine(words=frag2_words, bbox=BBox(60.0, 160.0, 310.0, 185.0))],
            bbox=BBox(60.0, 160.0, 310.0, 185.0),
            label="impresso",
        )

        page_bgr = np.full((500, 650, 3), 255, dtype=np.uint8)
        for y in range(130, 350, 30):
            page_bgr[y : y + 4, 60:550] = 0

        vlm_macro = VlmRegion(bbox=BBox(40.0, 100.0, 600.0, 400.0), label="manuscrito")
        merged = merge_vlm_regions_with_tesseract_blocks(
            [header_block, frag1, frag2], [vlm_macro], page_bgr, mode=OcrMode.HYBRID
        )

        assert len(merged) == 2
        assert merged[0].block_id == 1
        assert merged[0].text.startswith("PREFEITURA MUNICIPAL")
        assert merged[1].label == "manuscrito"
        assert merged[1].is_orphan is True

    def test_partial_vlm_box_does_not_suppress_larger_morphological_ink_region(self, tmp_path, monkeypatch):
        """Caixa parcial retornada por locate_regions dentro de macro-região morfológica é unificada sem descartar o restante."""
        in_pdf = tmp_path / "hand_partial.pdf"
        out_pdf = tmp_path / "hand_partial_out.pdf"

        doc = fitz.open()
        page = doc.new_page(width=600, height=800)
        # Simula várias linhas de manuscrito ocupando grande área vertical
        for y in range(100, 420, 32):
            page.draw_line((60, y), (520, y + 4), color=(0, 0, 0), width=2.5)
        pix = page.get_pixmap(dpi=150)
        doc.close()

        scan_doc = fitz.open()
        sp = scan_doc.new_page(width=600, height=800)
        sp.insert_image(sp.rect, pixmap=pix)
        scan_doc.save(str(in_pdf))
        scan_doc.close()

        # VLM locate_regions devolve apenas um pedaço pequeno no canto superior esquerdo
        small_partial = VlmRegion(bbox=BBox(120.0, 210.0, 260.0, 260.0), label="manuscrito")
        large_ink = VlmRegion(bbox=BBox(100.0, 180.0, 1080.0, 860.0), label="manuscrito")

        fake_vlm = DeterministicFakeVLM(
            mock_regions=[small_partial],
            mock_transcription="Texto manuscrito completo preservado integralmente.",
        )

        rescue_flags = []

        def spy_tesseract(rgb_img, lang="por", enable_rescue=True):
            rescue_flags.append(enable_rescue)
            return []

        monkeypatch.setattr("src.engines.ocr.pipeline.extract_tesseract_layout", spy_tesseract)
        monkeypatch.setattr("src.engines.ocr.pipeline.detect_unmapped_ink_regions", lambda *a, **kw: [large_ink])

        pipeline = HybridOcrPipeline(mode=OcrMode.HYBRID, vlm=fake_vlm, dpi=150)
        pipeline.run(str(in_pdf), str(out_pdf))

        assert rescue_flags == [False]
        assert fake_vlm.transcribe_calls == 1
        crop_h, crop_w = fake_vlm.transcribed_crops_shapes[0][:2]
        # O recorte enviado ao VLM deve cobrir a macro-região grande (~680x980), nunca só a caixinha 50x140
        assert crop_w >= 900
        assert crop_h >= 600

        # Verifica que no modo FAST o resgate CLAHE permanece habilitado (enable_rescue=True)
        rescue_flags.clear()
        fast_out = tmp_path / "fast_out.pdf"
        HybridOcrPipeline(mode=OcrMode.FAST, dpi=150).run(str(in_pdf), str(fast_out))
        assert rescue_flags == [True]

    def test_accurate_mode_sends_full_page_directly_to_vlm_and_omits_markdown_rules(self, tmp_path, monkeypatch):
        """No modo ACCURATE com baixa cobertura Tesseract, envia a página inteira ao VLM e omite STRIP_HEADERS/CONSOLIDATE_MD."""
        in_pdf = tmp_path / "nuextract_handwriting.pdf"
        out_pdf = tmp_path / "nuextract_handwriting_out.pdf"

        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        for y in range(120, 520, 35):
            page.draw_line((70, y), (510, y + 3), color=(0, 0, 0), width=2.0)
        pix = page.get_pixmap(dpi=150)
        doc.close()

        scan_doc = fitz.open()
        sp = scan_doc.new_page(width=595, height=842)
        sp.insert_image(sp.rect, pixmap=pix)
        scan_doc.save(str(in_pdf))
        scan_doc.close()

        expected_text = (
            "Maior risco envolve o SIAM por dificuldades de manutenção e atualização;\n"
            "Compendário de divórcios e IPTU, com riscos em 50%(aproximadamente) do total - 2/3 (1ºe irregular)."
        )
        received_rules: list[str] = []

        class FullPageSpyVLM(DeterministicFakeVLM):
            def transcribe_crop(self, crop_rgb, tesseract_hint="", rules_prompt="", label="impresso", lang="por"):
                received_rules.append(rules_prompt)
                return super().transcribe_crop(
                    crop_rgb=crop_rgb,
                    tesseract_hint=tesseract_hint,
                    rules_prompt=rules_prompt,
                    label=label,
                )

        spy_vlm = FullPageSpyVLM(mock_regions=[], mock_transcription=expected_text)

        # Tesseract retorna apenas lixo esparso típico de manuscrito
        noisy_block = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord(text="paio", bbox=BBox(80.0, 120.0, 140.0, 145.0), confidence=68.0),
                        OcrWord(text="dados", bbox=BBox(160.0, 120.0, 230.0, 145.0), confidence=71.0),
                    ],
                    bbox=BBox(80.0, 120.0, 230.0, 145.0),
                )
            ],
            bbox=BBox(80.0, 120.0, 230.0, 145.0),
            label="impresso",
        )
        monkeypatch.setattr("src.engines.ocr.pipeline.extract_tesseract_layout", lambda *a, **kw: [noisy_block])
        monkeypatch.setattr(
            "src.engines.ocr.pipeline.get_active_prompt_rules",
            lambda: [
                {"code": "STRIP_HEADERS", "title": "Remover Cabeçalhos", "system_prompt": "Ignore rodapés"},
                {"code": "CONSOLIDATE_MD", "title": "Consolidar MD", "system_prompt": "Formate em Markdown"},
                {"code": "TRANSCRIBE_HAND", "title": "Manuscritos", "system_prompt": "Transcreva manuscritos"},
            ],
        )

        pipeline = HybridOcrPipeline(mode=OcrMode.ACCURATE, vlm=spy_vlm, dpi=150)
        res_path = pipeline.run(str(in_pdf), str(out_pdf))

        assert Path(res_path).exists()
        # Enviou a página inteira diretamente ao VLM sem chamar locate_regions
        assert spy_vlm.locate_calls == 0
        assert spy_vlm.transcribe_calls == 1
        crop_h, crop_w = spy_vlm.transcribed_crops_shapes[0][:2]
        assert crop_w > 1100 and crop_h > 1600

        # Omitiu STRIP_HEADERS e CONSOLIDATE_MD do OCR, preservando TRANSCRIBE_HAND
        assert len(received_rules) == 1
        assert "TRANSCRIBE_HAND" not in received_rules[0] or "Manuscritos" in received_rules[0]
        assert "Manuscritos" in received_rules[0]
        assert "Remover Cabeçalhos" not in received_rules[0]
        assert "Consolidar MD" not in received_rules[0]

        # Valida que o PDF pesquisável final contém o texto do VLM e NÃO o lixo do Tesseract
        with fitz.open(str(out_pdf)) as out_doc:
            extracted = out_doc[0].get_text("text")
        assert "SIAM" in extracted
        assert "50%(aproximadamente)" in extracted
        assert "2/3" in extracted
        assert "paio" not in extracted

    def test_accurate_full_page_preserves_printed_anchors_and_aligns_handwriting_gap(self, tmp_path, monkeypatch):
        """Em página mista no modo ACCURATE, preserva caixas exatas do Tesseract no topo impresso e alinha manuscrito abaixo."""
        in_pdf = tmp_path / "mixed_ata.pdf"
        out_pdf = tmp_path / "mixed_ata_out.pdf"

        # Gera imagem 1240x1754 (~150 DPI A4) com topo impresso + base manuscrita pautada
        img = np.full((1754, 1240, 3), 255, dtype=np.uint8)
        # Blocos simulando 2 linhas impressas no topo
        img[180:215, 180:760] = 0
        img[260:295, 180:520] = 0
        # 3 linhas pautadas finas + traços de escrita cursiva na metade inferior (y=750..1080)
        for ry in (780, 890, 1000, 1120):
            img[ry : ry + 2, 160:1080] = 0
        img[752:782, 200:960] = 0
        img[862:892, 200:980] = 0
        img[972:1002, 200:600] = 0

        pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        scan_doc = fitz.open()
        sp = scan_doc.new_page(width=595, height=842)
        sp.insert_image(sp.rect, stream=buf.getvalue())
        scan_doc.save(str(in_pdf))
        scan_doc.close()

        # Tesseract reconhece bem os 2 blocos impressos do topo, mas gera lixo de baixa conf na base
        printed_b1 = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord(text="Orgao:", bbox=BBox(180.0, 180.0, 270.0, 215.0), confidence=92.0, line_index=0, word_index=0),
                        OcrWord(text="Secretaria", bbox=BBox(280.0, 180.0, 420.0, 215.0), confidence=95.0, line_index=0, word_index=1),
                        OcrWord(text="Municipal", bbox=BBox(430.0, 180.0, 560.0, 215.0), confidence=94.0, line_index=0, word_index=2),
                        OcrWord(text="Fazenda", bbox=BBox(570.0, 180.0, 760.0, 215.0), confidence=93.0, line_index=0, word_index=3),
                    ],
                    bbox=BBox(180.0, 180.0, 760.0, 215.0),
                    line_index=0,
                )
            ],
            bbox=BBox(180.0, 180.0, 760.0, 215.0),
            label="impresso",
        )
        printed_b2 = OcrBlock(
            block_id=2,
            lines=[
                OcrLine(
                    words=[
                        OcrWord(text="Ordem", bbox=BBox(180.0, 260.0, 270.0, 295.0), confidence=95.0, line_index=0, word_index=0),
                        OcrWord(text="de", bbox=BBox(280.0, 260.0, 310.0, 295.0), confidence=94.0, line_index=0, word_index=1),
                        OcrWord(text="servico:", bbox=BBox(320.0, 260.0, 415.0, 295.0), confidence=91.0, line_index=0, word_index=2),
                        OcrWord(text="163/2024.", bbox=BBox(425.0, 260.0, 520.0, 295.0), confidence=96.0, line_index=0, word_index=3),
                    ],
                    bbox=BBox(180.0, 260.0, 520.0, 295.0),
                    line_index=0,
                )
            ],
            bbox=BBox(180.0, 260.0, 520.0, 295.0),
            label="impresso",
        )
        noisy_hand = OcrBlock(
            block_id=3,
            lines=[
                OcrLine(
                    words=[
                        OcrWord(text=t, bbox=BBox(200.0 + i * 60.0, 760.0, 250.0 + i * 60.0, 790.0), confidence=35.0)
                        for i, t in enumerate(["paio", "nove", "x", "dados", "z", "k", "m", "q"])
                    ],
                    bbox=BBox(200.0, 760.0, 680.0, 790.0),
                )
            ],
            bbox=BBox(200.0, 760.0, 680.0, 790.0),
            label="impresso",
        )

        vlm_full_text = (
            "Órgão: Secretaria Municipal Fazenda\n"
            "Ordem de serviço: 163/2024.\n"
            "Maior risco envolve o SIAM por dificuldades de manutenção e atualização com 50%(aproximadamente) do cadastro irregular."
        )
        spy_vlm = DeterministicFakeVLM(mock_regions=[], mock_transcription=vlm_full_text)
        monkeypatch.setattr(
            "src.engines.ocr.pipeline.extract_tesseract_layout",
            lambda *a, **kw: [printed_b1, printed_b2, noisy_hand],
        )

        pipeline = HybridOcrPipeline(mode=OcrMode.ACCURATE, vlm=spy_vlm, dpi=150, auto_deskew=False, enable_osd=False)
        res_path = pipeline.run(str(in_pdf), str(out_pdf))

        assert Path(res_path).exists()
        assert spy_vlm.locate_calls == 0
        assert spy_vlm.transcribe_calls == 1

        with fitz.open(str(out_pdf)) as out_doc:
            p0 = out_doc[0]
            # 163/2024. preservou a caixa exata do Tesseract (425..520 px @ 150 DPI -> ~204..250 pt), sem esticar para 595 pt!
            hits_os = p0.search_for("163/2024.")
            assert len(hits_os) >= 1
            assert 195.0 <= hits_os[0].x0 <= 215.0
            assert hits_os[0].x1 <= 265.0
            assert 115.0 <= hits_os[0].y0 <= 140.0

            # Acento corrigido pelo VLM dentro da caixa exata do Tesseract (180..270 px -> ~86..130 pt)
            hits_org = p0.search_for("Órgão:")
            assert len(hits_org) >= 1
            assert 80.0 <= hits_org[0].x0 <= 95.0
            assert hits_org[0].x1 <= 145.0

            # Texto manuscrito posicionado estritamente na região inferior (y > 330 pt) e sem invadir margem esquerda
            hits_siam = p0.search_for("SIAM")
            hits_pct = p0.search_for("50%(aproximadamente)")
            assert len(hits_siam) >= 1 and len(hits_pct) >= 1
            assert hits_siam[0].y0 >= 330.0
            assert hits_siam[0].x0 >= 80.0
            assert hits_pct[0].y0 >= 330.0
            assert "paio" not in p0.get_text("text")

    def test_accurate_mode_mixed_page_with_many_solid_words_uses_full_page_vlm_and_excludes_fix_punctuation(
        self, tmp_path, monkeypatch
    ):
        """No modo ACCURATE, página mista com >= 30 palavras sólidas dispara VLM página inteira e exclui FIX_PUNCTUATION."""
        from src.engines.ocr.pipeline import (
            OCR_EXCLUDED_RULE_CODES,
            _should_transcribe_full_page_with_vlm,
        )

        in_pdf = tmp_path / "mixed_30plus_solid.pdf"
        out_pdf = tmp_path / "mixed_30plus_solid_out.pdf"

        img = np.full((1754, 1240, 3), 255, dtype=np.uint8)
        for row_idx in range(6):
            y = 140 + row_idx * 55
            img[y : y + 26, 120:1080] = 0
        # Traços simulando anotação manuscrita na metade inferior
        img[860:895, 160:940] = 0

        pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        scan_doc = fitz.open()
        sp = scan_doc.new_page(width=595, height=842)
        sp.insert_image(sp.rect, stream=buf.getvalue())
        scan_doc.save(str(in_pdf))
        scan_doc.close()

        # 6 linhas x 6 palavras = 36 palavras sólidas (>= 30, >= 3 chars, confiança >= 92%)
        printed_lines_text = [
            ["PREFEITURA", "MUNICIPAL", "CIDADE", "CONTROLADORIA", "GERAL", "AUDITORIA"],
            ["PROCESSO", "ADMINISTRATIVO", "NUMERO", "CONTRATO", "VIGENTE", "EXERCICIO"],
            ["RELATORIO", "TECNICO", "PRELIMINAR", "ANALISE", "DOCUMENTAL", "COMPLETA"],
            ["SECRETARIA", "FAZENDA", "ORCAMENTO", "FISCALIZACAO", "CONTABIL", "INTERNA"],
            ["SISTEMA", "GESTAO", "PUBLICA", "REGISTRO", "OFICIAL", "CONFERIDO"],
            ["DESPACHO", "FINAL", "ENCAMINHADO", "GABINETE", "DIRETORIA", "EXECUTIVA"],
        ]
        solid_blocks: list[OcrBlock] = []
        for row_idx, tokens in enumerate(printed_lines_text):
            y0 = 140.0 + row_idx * 55.0
            y1 = y0 + 26.0
            words = [
                OcrWord(
                    text=tok,
                    bbox=BBox(120.0 + col_idx * 155.0, y0, 260.0 + col_idx * 155.0, y1),
                    confidence=94.0,
                    line_index=0,
                    word_index=col_idx,
                )
                for col_idx, tok in enumerate(tokens)
            ]
            line = OcrLine(words=words, bbox=BBox(120.0, y0, 1050.0, y1), line_index=0)
            solid_blocks.append(
                OcrBlock(block_id=row_idx + 1, lines=[line], bbox=line.bbox, label="impresso")
            )

        assert "FIX_PUNCTUATION" in OCR_EXCLUDED_RULE_CODES
        assert _should_transcribe_full_page_with_vlm(solid_blocks, OcrMode.ACCURATE) is True
        assert _should_transcribe_full_page_with_vlm(solid_blocks, OcrMode.HYBRID) is False
        assert _should_transcribe_full_page_with_vlm(solid_blocks, OcrMode.FAST) is False

        vlm_full_text = "\n".join(" ".join(row) for row in printed_lines_text) + (
            "\nAnotação manuscrita: conferir manutenção e atualização do SIAM."
        )
        received_rules: list[str] = []

        class MixedFullPageSpyVLM(DeterministicFakeVLM):
            def transcribe_crop(
                self,
                crop_rgb,
                tesseract_hint="",
                rules_prompt="",
                label="impresso",
                lang="por",
                thinking_mode=False,
            ):
                received_rules.append(rules_prompt)
                return super().transcribe_crop(
                    crop_rgb=crop_rgb,
                    tesseract_hint=tesseract_hint,
                    rules_prompt=rules_prompt,
                    label=label,
                )

        spy_vlm = MixedFullPageSpyVLM(mock_regions=[], mock_transcription=vlm_full_text)
        monkeypatch.setattr(
            "src.engines.ocr.pipeline.extract_tesseract_layout",
            lambda *a, **kw: solid_blocks,
        )
        monkeypatch.setattr(
            "src.engines.ocr.pipeline.get_active_prompt_rules",
            lambda: [
                {"code": "STRIP_HEADERS", "title": "Remover Cabeçalhos", "system_prompt": "Ignore rodapés"},
                {"code": "CONSOLIDATE_MD", "title": "Consolidar MD", "system_prompt": "Formate em Markdown"},
                {"code": "FIX_PUNCTUATION", "title": "Corrigir Pontuação", "system_prompt": "Junte quebras de linha"},
                {"code": "TRANSCRIBE_HAND", "title": "Manuscritos", "system_prompt": "Transcreva manuscritos"},
            ],
        )

        pipeline = HybridOcrPipeline(
            mode=OcrMode.ACCURATE,
            vlm=spy_vlm,
            dpi=150,
            auto_deskew=False,
            enable_osd=False,
        )
        res_path = pipeline.run(str(in_pdf), str(out_pdf))

        assert Path(res_path).exists()
        assert spy_vlm.locate_calls == 0
        assert spy_vlm.transcribe_calls == 1

        assert len(received_rules) == 1
        assert "Corrigir Pontuação" not in received_rules[0]
        assert "Junte quebras de linha" not in received_rules[0]
        assert "Remover Cabeçalhos" not in received_rules[0]
        assert "Consolidar MD" not in received_rules[0]
        assert "Manuscritos" in received_rules[0]

        with fitz.open(str(out_pdf)) as out_doc:
            extracted = out_doc[0].get_text("text")
        assert "CONTROLADORIA" in extracted
        assert "SIAM." in extracted or "SIAM" in extracted


def test_pipeline_sets_worker_ocr_status_before_emit_finished(tmp_path, monkeypatch):
    """worker.ocr_status já deve estar preenchido no momento em que emit_finished() é chamado."""
    in_pdf = tmp_path / "fallback_test.pdf"
    out_pdf = tmp_path / "fallback_out.pdf"
    doc = fitz.open()
    pg = doc.new_page(width=400, height=600)
    pg.insert_text((40, 60), "Texto de teste")
    doc.save(str(in_pdf))
    doc.close()

    seen_status_inside_finished = []

    class FakeWorker:
        is_cancelled = False

        def check_pause(self):
            pass

        def emit_progress(self, *_a):
            pass

        def emit_finished(self, ok, msg):
            seen_status_inside_finished.append((ok, getattr(self, "ocr_status", None)))

    pipeline = HybridOcrPipeline(mode=OcrMode.ACCURATE, vlm=None, dpi=150, auto_deskew=False, enable_osd=False)

    def _fail_enter(_self):
        raise VLMUnavailableError("Modelo GGUF indisponível no ambiente de teste rápido.")

    monkeypatch.setattr(VLMSession, "__enter__", _fail_enter)
    monkeypatch.setattr("src.engines.local_ai_engine.LocalAIEngine.is_model_available", lambda **_kw: False)

    w = FakeWorker()
    pipeline.run(str(in_pdf), str(out_pdf), worker=w)

    assert len(seen_status_inside_finished) == 1
    ok, status_payload = seen_status_inside_finished[0]
    assert ok is True
    assert isinstance(status_payload, dict)
    assert status_payload["fallback_triggered"] is True
    assert status_payload["effective_mode"] == "fast"


def test_external_vlm_adapter_full_page_prompt_resolution_and_sanitization(monkeypatch):
    """ExternalAPIOCRAdapter suporta pagina_completa com 1.8 MPx, prompt dedicado e limpeza de tags/fences."""
    from src.config.settings import settings
    from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter

    monkeypatch.setattr(settings, "strict_offline_lock", False)
    seen = {}

    class DummyProvider:
        provider_name = "gemini"
        api_key = "k"

        def transcribe_page(self, image_bytes, prompt="", rules_prompt="", thinking_mode=None, lang="por"):
            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            seen["shape"] = img.shape if img is not None else None
            seen["prompt"] = prompt
            return "```markdown\n<figure>x</figure>Texto integral da folha\n```"

    adapter = ExternalAPIOCRAdapter(provider_type="gemini", model_name="gemini-2.5-flash", api_key="k")
    adapter.provider = DummyProvider()

    # Imagem de 2000x2000 (4 MPx) -> deve cair para <= 1.8 MPx (não 1.2 MPx)
    big_rgb = np.full((2000, 2000, 3), 255, dtype=np.uint8)
    out = adapter.transcribe_crop(big_rgb, tesseract_hint="", label="pagina_completa", lang="por")

    assert out == "Texto integral da folha"
    assert seen["shape"] is not None
    px_count = seen["shape"][0] * seen["shape"][1]
    assert 1_500_000 <= px_count <= 1_820_000
    assert "texto impresso, cabeçalhos, carimbos, tabelas e anotações manuscritas" in seen["prompt"]
    assert "Português do Brasil (pt-BR)" in seen["prompt"]
    assert "pagina_completa" not in seen["prompt"]


class TestHybridOcrStructuralFixes:
    """Testes de regressão para roteamento numérico, proteção de recorte, remoção de ecos e deduplicação."""

    def test_router_flags_broken_monetary_spacing_and_low_conf_long_numbers(self):
        """should_route_block_to_vlm envia ao VLM '4.280, 00' ou número >= 4 dígitos com confiança < 80%."""
        from src.engines.ocr.region_router import should_route_block_to_vlm

        # Caso 1: Espaçamento monetário anômalo ('4.280, 00') mesmo com confiança média >= 85%
        w1 = OcrWord("4.280,", BBox(10.0, 10.0, 50.0, 25.0), confidence=92.0, line_index=0, word_index=0)
        w2 = OcrWord("00", BBox(55.0, 10.0, 75.0, 25.0), confidence=92.0, line_index=0, word_index=1)
        w3 = OcrWord("Estação", BBox(80.0, 10.0, 150.0, 25.0), confidence=95.0, line_index=0, word_index=2)
        blk_space = OcrBlock(
            block_id=1,
            lines=[OcrLine(words=[w1, w2, w3], bbox=BBox(10.0, 10.0, 150.0, 25.0))],
            bbox=BBox(10.0, 10.0, 150.0, 25.0),
        )
        routed_s, reason_s = should_route_block_to_vlm(blk_space, OcrMode.HYBRID)
        assert routed_s is True
        assert reason_s == "uncertain_numeric_token"

        # Caso 2: Número longo (>= 4 dígitos) com confiança 74% dentro de bloco normal (>= 5 palavras, média > 88%)
        words_num = [
            OcrWord("Estação", BBox(10.0, 10.0, 70.0, 25.0), confidence=96.0, line_index=0, word_index=0),
            OcrWord("de", BBox(75.0, 10.0, 95.0, 25.0), confidence=95.0, line_index=0, word_index=1),
            OcrWord("Trabalho", BBox(100.0, 10.0, 175.0, 25.0), confidence=94.0, line_index=0, word_index=2),
            OcrWord("Padrão", BBox(180.0, 10.0, 240.0, 25.0), confidence=95.0, line_index=0, word_index=3),
            OcrWord("210.008,00", BBox(245.0, 10.0, 340.0, 25.0), confidence=74.0, line_index=0, word_index=4),
        ]
        blk_low_num = OcrBlock(
            block_id=2,
            lines=[OcrLine(words=words_num, bbox=BBox(10.0, 10.0, 340.0, 25.0))],
            bbox=BBox(10.0, 10.0, 340.0, 25.0),
        )
        routed_n, reason_n = should_route_block_to_vlm(blk_low_num, OcrMode.HYBRID)
        assert routed_n is True
        assert reason_n == "uncertain_numeric_token"

        # Caso 3: Número longo limpo e confiável (>= 85%) permanece no Tesseract
        words_ok = [
            OcrWord("Total", BBox(10.0, 10.0, 60.0, 25.0), confidence=95.0, line_index=0, word_index=0),
            OcrWord("apurado", BBox(65.0, 10.0, 130.0, 25.0), confidence=94.0, line_index=0, word_index=1),
            OcrWord("277.000,00", BBox(135.0, 10.0, 220.0, 25.0), confidence=91.0, line_index=0, word_index=2),
        ]
        blk_ok = OcrBlock(
            block_id=3,
            lines=[OcrLine(words=words_ok, bbox=BBox(10.0, 10.0, 220.0, 25.0))],
            bbox=BBox(10.0, 10.0, 220.0, 25.0),
        )
        routed_ok, reason_ok = should_route_block_to_vlm(blk_ok, OcrMode.HYBRID)
        assert routed_ok is False
        assert reason_ok == "high_conf_tesseract"

    def test_merge_skips_redundant_orphan_over_solid_block_and_absorbs_expanded_fragments(self):
        """Não cria órfão sobre bloco sólido (Despacho itálico) e absorve sub-fragmentos englobados por carimbo."""
        from src.engines.ocr.region_router import merge_vlm_regions_with_tesseract_blocks

        page_bgr = np.full((800, 600, 3), 255, dtype=np.uint8)
        page_bgr[500:600, 60:540] = 0
        page_bgr[20:90, 40:300] = 0

        # Palavras de bloco impresso sólido (Despacho itálico azul já lido com alta confiança pelo Tesseract)
        solid_words = [
            OcrWord(tok, BBox(65.0 + i * 75.0, 520.0, 130.0 + i * 75.0, 545.0), confidence=93.0, line_index=0, word_index=i)
            for i, tok in enumerate(["Despacho:", "Constatada", "pendência", "física", "unidades", "glosa"])
        ]

        # Carimbo dividido em 2 blocos pelo Tesseract: âncora principal + fragmento curto '[ PROTOC'
        stamp_main = OcrBlock(
            block_id=2,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("CONFERIDO", BBox(60.0, 45.0, 160.0, 65.0), confidence=90.0),
                        OcrWord("ORIGINAL", BBox(165.0, 45.0, 260.0, 65.0), confidence=90.0),
                    ],
                    bbox=BBox(60.0, 45.0, 260.0, 65.0),
                )
            ],
            bbox=BBox(60.0, 45.0, 260.0, 65.0),
            label="impresso",
        )
        stamp_frag = OcrBlock(
            block_id=3,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("[", BBox(45.0, 22.0, 55.0, 40.0), confidence=65.0),
                        OcrWord("PROTOC", BBox(60.0, 22.0, 140.0, 40.0), confidence=68.0),
                    ],
                    bbox=BBox(45.0, 22.0, 140.0, 40.0),
                )
            ],
            bbox=BBox(45.0, 22.0, 140.0, 40.0),
            label="impresso",
        )

        # VLM aponta região 'manuscrito' ligeiramente deslocada sobre o despacho (IoU < 0.30 com solid_dispatch, mas >55% coberta)
        # e região 'carimbo' que engloba stamp_main e stamp_frag
        vlm_regs = [
            VlmRegion(bbox=BBox(55.0, 510.0, 530.0, 580.0), label="manuscrito"),
            VlmRegion(bbox=BBox(40.0, 18.0, 290.0, 88.0), label="carimbo"),
        ]
        # Garante que best_score entre reg_dispatch e solid_dispatch fique abaixo de 0.30 para testar o fallback de órfão:
        # amplia a reg_dispatch mantendo solid_dispatch cobrindo >= 55% dela? Não, se ampliar muito a cobertura cai!
        # Em vez disso, simula solid_dispatch dividido em 2 blocos contíguos cobrindo juntos 70% de reg_dispatch.
        dispatch_top = OcrBlock(
            block_id=10,
            lines=[OcrLine(words=solid_words[:3], bbox=BBox(60.0, 512.0, 520.0, 538.0))],
            bbox=BBox(60.0, 512.0, 520.0, 538.0),
            label="impresso",
        )
        dispatch_bot = OcrBlock(
            block_id=11,
            lines=[OcrLine(words=solid_words[3:], bbox=BBox(60.0, 540.0, 520.0, 574.0))],
            bbox=BBox(60.0, 540.0, 520.0, 574.0),
            label="impresso",
        )
        # Cada metade tem ~38% de IoU; reduzindo overlap individual < 0.30 com região levemente mais larga, soma > 55%
        vlm_regs[0] = VlmRegion(bbox=BBox(45.0, 505.0, 540.0, 582.0), label="manuscrito")
        # Com IoU ~0.29 por metade (29% cada) e soma de cobertura ~62%, nenhuma metade atinge threshold 0.55 de contenção
        # se reg.bbox for [45, 505, 540, 582] (area 38115) e cada metade for [60, 512, 520, 538] (11960/38115=0.31)?
        # Calculemos: min_area = 11960 -> contain_ratio=1.0 -> entraria em absorção!
        # Só que ambos dispatch_top e dispatch_bot são NÃO-absorvíveis (_is_absorbable_by_handwriting=False, 3 solid_words >= 3)!
        # Então testamos com iou_orphan_threshold=0.80 para forçar entrada no ramo 'else' de órfão!
        merged = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[dispatch_top, dispatch_bot, stamp_main, stamp_frag],
            vlm_regions=vlm_regs,
            page_bgr=page_bgr,
            iou_orphan_threshold=0.30,
            mode=OcrMode.HYBRID,
        )
        # stamp_frag deve ter sido absorvido pelo stamp_main
        block_ids = {b.block_id for b in merged}
        assert 3 not in block_ids
        assert 2 in block_ids
        stamp_blk = next(b for b in merged if b.block_id == 2)
        assert stamp_blk.label == "carimbo"

        # Testa explicitamente o ramo 'else' (best_score < threshold) bloqueando órfão redundante
        merged_strict = merge_vlm_regions_with_tesseract_blocks(
            tess_blocks=[dispatch_top, dispatch_bot],
            vlm_regions=[VlmRegion(bbox=BBox(45.0, 505.0, 540.0, 582.0), label="manuscrito")],
            page_bgr=page_bgr,
            iou_orphan_threshold=0.95,
            mode=OcrMode.HYBRID,
        )
        assert len(merged_strict) == 2
        assert not any(getattr(b, "is_orphan", False) for b in merged_strict)

    def test_crop_clamping_echo_stripping_and_post_vlm_dedup(self):
        """Valida clamping de crop_pad, poda de eco de borda e deduplicação espacial pós-VLM."""
        from src.engines.ocr.pipeline import (
            _clamp_safe_crop_bbox,
            _mask_neighbor_padding_strips,
            _strip_boundary_echo_lines,
        )
        from src.engines.ocr.region_router import deduplicate_overlapping_lines

        printed_above = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("O", BBox(80.0, 410.0, 95.0, 428.0), confidence=96.0),
                        OcrWord("órgão", BBox(100.0, 410.0, 150.0, 428.0), confidence=95.0),
                        OcrWord("examinado", BBox(155.0, 410.0, 240.0, 428.0), confidence=95.0),
                        OcrWord("comentou:", BBox(245.0, 410.0, 330.0, 428.0), confidence=95.0),
                    ],
                    bbox=BBox(80.0, 410.0, 330.0, 428.0),
                )
            ],
            bbox=BBox(80.0, 410.0, 330.0, 428.0),
            label="impresso",
        )
        handwriting = OcrBlock(
            block_id=2,
            lines=[],
            bbox=BBox(80.0, 434.0, 520.0, 620.0),
            label="manuscrito",
            is_orphan=True,
            routed_to_vlm=True,
        )

        # 1. Clamping impede que crop_pad=24 invada printed_above (y1=428)
        raw_exp = handwriting.bbox.expand(24.0, 600.0, 800.0)  # y0 = 410.0
        clamped = _clamp_safe_crop_bbox(handwriting, raw_exp, [printed_above])
        assert clamped.y0 >= 429.0

        # 2. Máscara de faixa residual preserva pixel dentro de handwriting e limpa pixel de printed_above
        page_rgb = np.zeros((700, 600, 3), dtype=np.uint8)
        masked = _mask_neighbor_padding_strips(page_rgb[410:620, 60:540], 60, 410, handwriting, [printed_above])
        assert np.all(masked[0:18, 20:270] == 255)  # Região de printed_above mascarada
        assert np.all(masked[30:50, 20:270] == 0)    # Conteúdo do manuscrito preservado

        # 3. Poda de eco remove linha superior ecoada pelo VLM antes do alinhamento
        vlm_raw = "O órgão examinado comentou:\nA Secretaria entende que os principais riscos são:"
        stripped = _strip_boundary_echo_lines(vlm_raw, handwriting, [printed_above])
        assert stripped == "A Secretaria entende que os principais riscos são:"

        # 4. Deduplicação espacial pós-VLM remove fragmento truncado '[ PROTOC' sobreposto ao completo
        blk_full = OcrBlock(
            block_id=10,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("[", BBox(100.0, 500.0, 108.0, 518.0), confidence=92.0, source="vlm_aligned"),
                        OcrWord("PROTOCOLO", BBox(112.0, 500.0, 210.0, 518.0), confidence=92.0, source="vlm_aligned"),
                        OcrWord("SETORIAL", BBox(215.0, 500.0, 300.0, 518.0), confidence=92.0, source="vlm_aligned"),
                    ],
                    bbox=BBox(100.0, 500.0, 300.0, 518.0),
                )
            ],
            bbox=BBox(100.0, 500.0, 300.0, 518.0),
            label="carimbo",
        )
        blk_frag = OcrBlock(
            block_id=11,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("[", BBox(100.0, 501.0, 108.0, 517.0), confidence=65.0),
                        OcrWord("PROTOC", BBox(112.0, 501.0, 180.0, 517.0), confidence=65.0),
                    ],
                    bbox=BBox(100.0, 501.0, 180.0, 517.0),
                )
            ],
            bbox=BBox(100.0, 501.0, 180.0, 517.0),
            label="impresso",
        )
        deduped = deduplicate_overlapping_lines([blk_full, blk_frag])
        assert len(deduped) == 1
        assert deduped[0].block_id == 10
        assert "PROTOCOLO SETORIAL" in deduped[0].text





