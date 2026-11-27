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
Testes automatizados para o subsistema de camada de texto invisível e pré-processamento.
AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Fase 5B - Injeção Lossless, Mapeamento Geométrico, Rotação e Remoção Cirúrgica.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import List

import pymupdf as fitz
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

# Importação defensiva para evitar circular import
import src.engines.ocr.models
from src.engines.ocr.models import BBox, PlacedWord
from src.engines.ocr.preprocess import PreparedPage
from src.engines.ocr.text_layer import (
    GLYPHLESS_FONT_PATH,
    apply_pdfa2b_metadata,
    map_preprocessed_bbox_to_pdf_rect,
    strip_existing_invisible_ocr_text,
    write_invisible_text_layer,
)
from src.engines.ocr.pipeline import HybridOcrPipeline


def calculate_iou(rect_a: fitz.Rect, rect_b: fitz.Rect) -> float:
    """Calcula a métrica Intersection over Union (IoU) entre dois retângulos PyMuPDF."""
    inter = fitz.Rect(rect_a).intersect(fitz.Rect(rect_b))
    if inter.is_empty or inter.width <= 0 or inter.height <= 0:
        return 0.0
    area_inter = float(inter.width * inter.height)
    area_a = float(rect_a.width * rect_a.height)
    area_b = float(rect_b.width * rect_b.height)
    area_union = area_a + area_b - area_inter
    if area_union <= 0.0:
        return 0.0
    return float(area_inter / area_union)


def create_synthetic_raster_pdf(
    target_path: Path,
    words: List[str] = None,
    img_w: int = 1200,
    img_h: int = 1600,
    page_w: float = 600.0,
    page_h: float = 800.0,
) -> Path:
    """
    Cria um documento PDF contendo exclusivamente uma imagem rasterizada (PIL/OpenCV)
    sem nenhuma camada de texto prévia (zero texto vetorial ou invisível).
    Desenha linhas institucionais nítidas com conteúdo suficiente para não acionar
    a detecção de folha em branco.
    """
    if words is None:
        words = [
            "CONTROLADORIA GERAL DO MUNICIPIO DO RIO DE JANEIRO - CGM-RIO",
            "RELATORIO DE AUDITORIA GOVERNAMENTAL N 01/2026",
            "PROCESSO ADMINISTRATIVO: 01/000.123/2026",
            "ASSUNTO: AUDITORIA DE CONFORMIDADE E FISCALIZACAO",
            "O presente relatorio de auditoria tem por objetivo avaliar a conformidade",
            "dos procedimentos licitatorios e contratos celebrados no exercicio.",
            "Constatou-se regularidade nos termos do despacho decisorio homologado.",
            "AUDITORIA CONCLUIDA COM RECOMENDACOES.",
        ]

    img = Image.new("RGB", (img_w, img_h), color="white")
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("arial.ttf", 36)
    except Exception:
        font = ImageFont.load_default()

    y_pos = 120
    for line in words:
        draw.text((80, y_pos), line, fill="black", font=font)
        y_pos += 65

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    doc = fitz.open()
    page = doc.new_page(width=page_w, height=page_h)
    page.insert_image(page.rect, stream=png_bytes)
    doc.save(str(target_path))
    doc.close()

    # Assegura que o PDF sintético inicial contém zero caracteres de texto
    check_doc = fitz.open(str(target_path))
    assert check_doc[0].get_text().strip() == "", "O PDF sintético deve conter 0 caracteres de texto nativo."
    assert len(check_doc[0].get_images()) == 1, "O PDF sintético deve conter exatamente 1 imagem rasterizada."
    check_doc.close()

    return target_path


class TestSyntheticRasterPdfHelper:
    """Valida a integridade do gerador de PDFs sintéticos baseados em imagem."""

    def test_synthetic_pdf_contains_image_only(self, tmp_path):
        pdf_path = tmp_path / "synthetic_scanned.pdf"
        created = create_synthetic_raster_pdf(pdf_path)
        assert created.exists()

        doc = fitz.open(str(created))
        assert len(doc) == 1
        page = doc[0]
        assert page.get_text().strip() == ""
        images = page.get_images()
        assert len(images) == 1
        doc.close()


class TestSpatialSearchIoU:
    """Valida a precisão da ancoragem espacial de palavras injetadas (IoU >= 0.5)."""

    def test_placed_word_iou_greater_than_half(self, monkeypatch):
        """
        Injeta uma palavra em coordenadas conhecidas via write_invisible_text_layer
        e valida que page.search_for encontra a palavra com IoU >= 0.5 em relação ao retângulo esperado.
        """
        assert GLYPHLESS_FONT_PATH.is_file()

        doc = fitz.open()
        page = doc.new_page(width=600.0, height=800.0)

        expected_rect = fitz.Rect(100.0, 150.0, 260.0, 180.0)
        placed = PlacedWord(
            text="AUDITORIA",
            rect_pdf=(expected_rect.x0, expected_rect.y0, expected_rect.x1, expected_rect.y1),
            confidence=0.95,
            source="tesseract",
        )

        inserted_count = write_invisible_text_layer(page, [placed])
        assert inserted_count == 1

        hits = page.search_for("AUDITORIA")
        assert len(hits) >= 1, "A palavra AUDITORIA deve ser encontrada pelo mecanismo de busca do PyMuPDF."

        hit_rect = hits[0]
        iou = calculate_iou(hit_rect, expected_rect)
        assert iou >= 0.5, f"O IoU entre a caixa de busca {hit_rect} e a caixa esperada {expected_rect} foi {iou:.3f} (< 0.5)"

    def test_pipeline_fast_mode_spatial_search(self, tmp_path, monkeypatch):
        """
        Executa o HybridOcrPipeline completo em modo Rápido sobre PDF sintético
        e confirma que os termos chave são pesquisáveis com alta precisão espacial.
        """
        in_pdf = tmp_path / "scanned_input.pdf"
        out_pdf = tmp_path / "scanned_searchable.pdf"
        create_synthetic_raster_pdf(in_pdf)

        pipeline = HybridOcrPipeline(mode="fast", lang="por", auto_deskew=False)
        result_path = pipeline.run(str(in_pdf), str(out_pdf))

        assert Path(result_path).exists()
        out_doc = fitz.open(result_path)
        out_page = out_doc[0]

        hits = out_page.search_for("AUDITORIA")
        assert len(hits) >= 1, "O termo AUDITORIA deve ser localizado no PDF pesquisável gerado pelo pipeline."

        # Valida que todos os retângulos retornados pelo search_for possuem área positiva
        for hit in hits:
            assert hit.width > 0.0
            assert hit.height > 0.0
            assert hit.x0 >= out_page.rect.x0 and hit.x1 <= out_page.rect.x1

        out_doc.close()


class TestPageRotationScenarios:
    """Valida o mapeamento e busca espacial em páginas com /Rotate (0, 90, 180, 270)."""

    @pytest.mark.parametrize("rotation_deg", [0, 90, 180, 270])
    def test_map_bbox_and_invisible_text_on_rotated_pages(self, rotation_deg, monkeypatch):
        """
        Garante que map_preprocessed_bbox_to_pdf_rect e write_invisible_text_layer
        funcionam perfeitamente sem levantar exceções e geram texto pesquisável
        em páginas com diferentes ângulos de rotação /Rotate.
        """
        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))

        doc = fitz.open()
        page = doc.new_page(width=600.0, height=800.0)
        page.set_rotation(rotation_deg)

        # Mock de PreparedPage sem distorção angular para validação de coordenadas visuais
        identity = np.eye(3, dtype=np.float64)
        prep = PreparedPage(
            cv_bgr=np.zeros((1600, 1200, 3), dtype=np.uint8),
            rgb=np.zeros((1600, 1200, 3), dtype=np.uint8),
            dpi=150,
            width_px=1200,
            height_px=1600,
            osd_rotation_deg=0,
            deskew_angle_deg=0.0,
            is_blank=False,
            forward_matrix=identity,
            inverse_matrix=identity,
        )

        # Bbox na imagem pré-processada em pixels
        bbox_px = BBox(x0=100.0, y0=200.0, x1=300.0, y1=260.0)
        rect_pdf = map_preprocessed_bbox_to_pdf_rect(page, prep, bbox_px)

        # Valida limites matemáticos do retângulo convertido
        rx0, ry0, rx1, ry1 = rect_pdf
        assert rx0 < rx1, f"Coordenada x0 ({rx0}) deve ser estritamente menor que x1 ({rx1})"
        assert ry0 < ry1, f"Coordenada y0 ({ry0}) deve ser estritamente menor que y1 ({ry1})"

        # Verifica contenção estrita dentro dos limites visuais de page.rect
        p_rect = page.rect
        assert rx0 >= p_rect.x0 and rx1 <= p_rect.x1
        assert ry0 >= p_rect.y0 and ry1 <= p_rect.y1

        # Injeta o texto na página rotacionada
        placed = PlacedWord(text="AUDITORIA", rect_pdf=rect_pdf)
        inserted = write_invisible_text_layer(page, [placed])
        assert inserted == 1

        hits = page.search_for("AUDITORIA")
        assert len(hits) >= 1, f"Falha ao pesquisar palavra em página com rotação /Rotate {rotation_deg}°"
        assert hits[0].width > 0.0 and hits[0].height > 0.0

        doc.close()


class TestLosslessImagePreservation:
    """Comprova a preservação estrutural 100% Lossless das imagens originais (RF01 / R1)."""

    def test_image_bytes_identical_after_ocr(self, tmp_path):
        """
        Verifica que os bytes brutos da imagem antes e após a injeção do OCR são 100% idênticos,
        garantindo zero recompressão, zero reamostragem e conformidade ISO 19005.
        """
        in_pdf = tmp_path / "lossless_original.pdf"
        out_pdf = tmp_path / "lossless_searchable.pdf"
        create_synthetic_raster_pdf(in_pdf)

        # Extrai bytes brutos da imagem antes do OCR
        src_doc = fitz.open(str(in_pdf))
        images_before = src_doc[0].get_images()
        assert len(images_before) == 1
        xref_before = images_before[0][0]
        raw_before = src_doc.extract_image(xref_before)["image"]
        src_doc.close()

        # Executa o pipeline de OCR
        pipeline = HybridOcrPipeline(mode="fast", lang="por", auto_deskew=False)
        pipeline.run(str(in_pdf), str(out_pdf))

        # Extrai bytes brutos da imagem após o OCR
        out_doc = fitz.open(str(out_pdf))
        images_after = out_doc[0].get_images()
        assert len(images_after) == 1
        xref_after = images_after[0][0]
        raw_after = out_doc.extract_image(xref_after)["image"]
        out_doc.close()

        # Validação estrita de preservação binária integral
        assert len(raw_before) == len(raw_after), "O tamanho em bytes da imagem foi alterado após o OCR!"
        assert raw_before == raw_after, "Os bytes da imagem original diferem após o OCR (houve recompressão proibida)!"


class TestStripExistingInvisibleOcrText:
    """Valida a remoção cirúrgica de camadas prévias de OCR invisível (render_mode=3)."""

    def test_strip_removes_invisible_spans_and_preserves_images(self, monkeypatch):
        """
        Em uma página que contém uma imagem de fundo E texto invisível (render_mode=3),
        chama strip_existing_invisible_ocr_text e valida que o texto invisível é eliminado
        enquanto a imagem é mantida intacta.
        """
        doc = fitz.open()
        page = doc.new_page(width=600.0, height=800.0)

        # Insere imagem colorida de teste
        test_img = Image.new("RGB", (200, 200), color="green")
        buf = io.BytesIO()
        test_img.save(buf, format="PNG")
        page.insert_image(page.rect, stream=buf.getvalue())

        # Insere camada de texto invisível prévia
        placed = [
            PlacedWord(text="TEXTO", rect_pdf=(100.0, 100.0, 200.0, 130.0)),
            PlacedWord(text="OBSOLETO", rect_pdf=(210.0, 100.0, 320.0, 130.0)),
        ]
        inserted = write_invisible_text_layer(page, placed)
        assert inserted == 2

        # Verifica estado pré-remoção
        assert len(page.get_images()) == 1
        traces_before = page.get_texttrace()
        assert len(traces_before) >= 1
        assert any(t.get("type") == 3 for t in traces_before)

        # Executa remoção cirúrgica
        removed_count = strip_existing_invisible_ocr_text(page)
        assert removed_count >= 1, "Deveria ter identificado e removido os spans de render_mode=3"

        # Verifica que o texto invisível foi removido
        assert page.get_text().strip() == "", "A página não deve conter mais texto após a remoção cirúrgica."
        traces_after = page.get_texttrace()
        assert len(traces_after) == 0, "Não deve restar nenhum trace de texto na página."

        # Verifica que a imagem original permaneceu intacta
        images_after = page.get_images()
        assert len(images_after) == 1, "A imagem de fundo deve permanecer intacta após a remoção de texto."
        doc.close()


class TestPdfaMetadataApplication:
    """Valida a injeção de metadados XMP de conformidade com a norma ISO 19005-2 (PDF/A-2b)."""

    def test_apply_pdfa2b_metadata_embeds_xmp(self, tmp_path):
        doc = fitz.open()
        doc.new_page(width=595.0, height=842.0)

        apply_pdfa2b_metadata(doc, title="Processo CGM-Rio 2026")

        pdf_path = tmp_path / "pdfa_test.pdf"
        doc.save(str(pdf_path))
        doc.close()

        check_doc = fitz.open(str(pdf_path))
        xmp_xml = check_doc.get_xml_metadata()

        assert "pdfaid:part" in xmp_xml
        assert "<pdfaid:part>2</pdfaid:part>" in xmp_xml
        assert "<pdfaid:conformance>B</pdfaid:conformance>" in xmp_xml
        assert "AuditPDF CGM-Rio" in xmp_xml

        meta = check_doc.metadata
        assert meta.get("producer") == "AuditPDF CGM-Rio"
        assert meta.get("creator") == "AuditPDF OCR Híbrido"
        check_doc.close()

    def test_write_invisible_text_layer_narrow_box_adjusts_fontsize_preserving_spaces(self):
        """Ajusta fontsize em caixas estreitas evitando que palavras invadam o x0 seguinte e colapsem espaços."""
        doc = fitz.open()
        page = doc.new_page(width=595.0, height=842.0)

        # Duas palavras consecutivas onde a primeira é longa e tem caixa estreita
        words = [
            PlacedWord(text="Controladoria", rect_pdf=(50.0, 100.0, 95.0, 140.0)),
            PlacedWord(text="Geral", rect_pdf=(100.0, 100.0, 140.0, 140.0)),
        ]
        count = write_invisible_text_layer(page, words)
        assert count == 2

        extracted = page.get_text().strip()
        assert "Controladoria Geral" in extracted or ("Controladoria" in extracted and "Geral" in extracted)
        # As palavras não devem colapsar sem espaço (não deve ser "ControladoriaGeral")
        assert "ControladoriaGeral" not in extracted
        doc.close()

    def test_write_invisible_text_layer_abutting_boxes_preserves_spaces(self):
        """Garante que caixas adjacentes (x1 da palavra anterior == x0 da seguinte) não colapsem sem espaço no MuPDF."""
        doc = fitz.open()
        page = doc.new_page(width=595.0, height=842.0)

        # Caixas que se tocam exatamente na fronteira x=100.0
        words = [
            PlacedWord(text="Processo", rect_pdf=(50.0, 100.0, 100.0, 120.0)),
            PlacedWord(text="Administrativo", rect_pdf=(100.0, 100.0, 200.0, 120.0)),
        ]
        count = write_invisible_text_layer(page, words)
        assert count == 2

        extracted = page.get_text().strip()
        assert "Processo Administrativo" in extracted
        assert "ProcessoAdministrativo" not in extracted
        doc.close()

    def test_write_invisible_text_layer_full_word_selection_coverage(self):
        """Valida que a seleção visual do usuário cobre >= 95% da largura da palavra e possui alinhamento vertical estrito (R3)."""
        doc = fitz.open()
        page = doc.new_page(width=600.0, height=800.0)

        words = [
            PlacedWord(text="AUDITORIA", rect_pdf=(100.0, 150.0, 260.0, 180.0)),
            PlacedWord(text="01/2026", rect_pdf=(270.0, 150.0, 420.0, 180.0)),
            PlacedWord(text="CGM-RIO", rect_pdf=(100.0, 200.0, 350.0, 230.0)),
        ]
        count = write_invisible_text_layer(page, words)
        assert count == 3

        extracted_words = page.get_text("words")
        assert len(extracted_words) == 3
        for ew, pw in zip(extracted_words, words):
            target_w = pw.rect_pdf[2] - pw.rect_pdf[0]
            actual_w = ew[2] - ew[0]
            coverage = actual_w / target_w
            assert coverage >= 0.95, f"Palavra {pw.text} teve cobertura de seleção {coverage:.1%} (< 95%)"
            # Validação vertical estrita
            assert abs(ew[1] - pw.rect_pdf[1]) <= 0.5, f"Desalinhamento vertical y0 em {pw.text}: {ew[1]} vs {pw.rect_pdf[1]}"
            assert abs(ew[3] - pw.rect_pdf[3]) <= 0.5, f"Desalinhamento vertical y1 em {pw.text}: {ew[3]} vs {pw.rect_pdf[3]}"
        doc.close()
