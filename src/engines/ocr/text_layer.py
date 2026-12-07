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
Módulo de injeção de camada de texto OCR invisível em documentos PDF (Fase 2c).
Responsável por:
1. Mapeamento matemático de caixas delimitadoras (bounding boxes) da imagem
   pré-processada (binarizada, rotacionada via OSD e deskewed) de volta para o
   sistema de coordenadas de pontos tipográficos da página original do PDF.
2. Remoção cirúrgica e lossless de camadas prévias de texto invisível (render_mode=3)
   sem alterar ou recomprimir imagens e vetores gráficos originais.
3. Injeção de camada de texto invisível (render_mode=3) utilizando a fonte vetorial
   GlyphLessFont (resources/fonts/GlyphLessFont.ttf) com deformação horizontal
   (horizontal scaling / morph) e inclinação compensada.
4. Aplicação de metadados XMP de conformidade com a norma PDF/A-2b (ISO 19005-2).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""

from __future__ import annotations

import logging
import math
import re
import threading
from datetime import UTC
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pymupdf as fitz

from src.config.constants import FONTS_DIR
from src.engines.ocr.models import BBox, OcrBlock, PlacedWord

if TYPE_CHECKING:
    from src.engines.ocr.preprocess import PreparedPage

logger = logging.getLogger("AuditPDF.OCR.TextLayer")

# Resolução padrão do caminho da fonte GlyphLessFont (compatível com PyInstaller e qualquer CWD)
GLYPHLESS_FONT_PATH = FONTS_DIR / "GlyphLessFont.ttf"


def map_preprocessed_bbox_to_pdf_rect(
    page: fitz.Page,
    prep: PreparedPage,
    bbox: BBox,
) -> tuple[float, float, float, float]:
    """
    Converte coordenadas de uma bounding box (bbox) da imagem pré-processada
    para coordenadas de pontos tipográficos (points) no sistema de coordenadas
    visual da página original do PyMuPDF (fitz.Page).

    Lógica matemática e transformações de coordenadas:
    --------------------------------------------------
    1. Pré-processamento e Pixels Brutos:
       Durante o pré-processamento, a imagem bruta renderizada a partir do PDF
       (via `page.get_pixmap(dpi=prep.dpi)`) pode sofrer detecção de orientação
       (OSD - 90°, 180°, 270°) e alinhamento de inclinação (deskew).
       A chamada `prep.map_bbox_to_raw_pixels(bbox)` desfaz essas rotações e
       translações da etapa de pré-processamento, retornando as coordenadas
       `(rx0, ry0, rx1, ry1)` correspondentes aos pixels da imagem raster bruta.
       Se a página tiver sido escaneada de cabeça para baixo sem tag /Rotate no PDF,
       o OSD detecta e rotaciona 180°; aqui, `map_bbox_to_raw_pixels` mapeia o texto
       de volta para onde ele fisicamente se encontra na imagem original não-girada.

    2. Escala de Pixels para Pontos PDF (DPI scaling):
       No padrão PDF (ISO 32000), 1 polegada equivale exatamente a 72 pontos (points).
       Assim, se a imagem bruta foi renderizada com resolução `prep.dpi`:
           scale = 72.0 / float(prep.dpi)
       Multiplicando os pixels brutos por `scale`, obtemos o comprimento equivalente
       em pontos tipográficos.

    3. Sistema de Coordenadas do PyMuPDF e Rotação (/Rotate):
       No PyMuPDF (fitz), `page.rect` representa o retângulo delimitador da página
       já no espaço visual (com dimensões compatíveis com o pixmap gerado por
       `page.get_pixmap()`). Quando inserimos texto com `page.insert_text()`,
       as coordenadas recebidas operam diretamente sobre o espaço de visualização
       delimitado por `page.rect`. Somamos `page.rect.x0` e `page.rect.y0` para
       garantir suporte a páginas com origens deslocadas (ex: CropBox diferente de zero).

    4. Clamping e Validação Topológica:
       Garante que `x0 < x1` e `y0 < y1`, restringindo as coordenadas aos limites
       estritos de `page.rect` para prevenir retângulos degenerados ou fora da folha.

    :param page: Objeto `fitz.Page` da página original do PDF.
    :param prep: Objeto `PreparedPage` contendo parâmetros de DPI, deskew e mapeamento.
    :param bbox: Bounding box da palavra em pixels na imagem pré-processada.
    :return: Tupla (x0, y0, x1, y1) em pontos PDF visuais.
    """
    # 1. Desfaz as transformações de OSD e deskew para obter pixels na imagem bruta
    deskew_deg = float(getattr(prep, "deskew_angle_deg", 0.0) or 0.0)
    osd_deg = int(getattr(prep, "osd_rotation_deg", 0) or 0)
    if (
        abs(deskew_deg) >= 0.5
        and osd_deg == 0
        and hasattr(prep, "inverse_matrix")
        and hasattr(bbox, "x0")
    ):
        # Projeta apenas o eixo central horizontal para evitar inflar a altura pela inclinação da caixa
        import numpy as np
        mid_y = (float(bbox.y0) + float(bbox.y1)) / 2.0
        half_h = max(0.5, (float(bbox.y1) - float(bbox.y0)) / 2.0)
        p_left = prep.inverse_matrix @ np.array([float(bbox.x0), mid_y, 1.0], dtype=np.float64)
        p_right = prep.inverse_matrix @ np.array([float(bbox.x1), mid_y, 1.0], dtype=np.float64)
        w_l = p_left[2] if abs(p_left[2]) > 1e-9 else 1.0
        w_r = p_right[2] if abs(p_right[2]) > 1e-9 else 1.0
        lx, ly = float(p_left[0] / w_l), float(p_left[1] / w_l)
        rx, ry = float(p_right[0] / w_r), float(p_right[1] / w_r)
        horiz_len = max(1.0, math.hypot(rx - lx, ry - ly))
        rx_min = lx if rx >= lx else (lx - horiz_len)
        rx_max = rx_min + horiz_len
        ry_min, ry_max = ly - half_h, ly + half_h
    elif hasattr(prep, "map_bbox_to_raw_pixels"):
        rx0, ry0, rx1, ry1 = prep.map_bbox_to_raw_pixels(bbox)
        rx_min, rx_max = min(float(rx0), float(rx1)), max(float(rx0), float(rx1))
        ry_min, ry_max = min(float(ry0), float(ry1)), max(float(ry0), float(ry1))
    elif isinstance(bbox, (tuple, list)) and len(bbox) == 4:
        rx0, ry0, rx1, ry1 = bbox[0], bbox[1], bbox[2], bbox[3]
        rx_min, rx_max = min(float(rx0), float(rx1)), max(float(rx0), float(rx1))
        ry_min, ry_max = min(float(ry0), float(ry1)), max(float(ry0), float(ry1))
    elif hasattr(bbox, "x0") and hasattr(bbox, "y0") and hasattr(bbox, "x1") and hasattr(bbox, "y1"):
        rx0, ry0, rx1, ry1 = bbox.x0, bbox.y0, bbox.x1, bbox.y1
        rx_min, rx_max = min(float(rx0), float(rx1)), max(float(rx0), float(rx1))
        ry_min, ry_max = min(float(ry0), float(ry1)), max(float(ry0), float(ry1))
    else:
        rx_min, ry_min, rx_max, ry_max = 0.0, 0.0, 0.0, 0.0

    # 2. Fator de conversão: pixels brutos -> pontos PDF (72 pt / polegada)
    dpi_val = float(getattr(prep, "dpi", 300) or 300)
    if dpi_val <= 0:
        dpi_val = 300.0
    scale = 72.0 / dpi_val

    # 3. Mapeamento para o sistema de coordenadas visual da página
    # page.rect no PyMuPDF reflete as dimensões visuais atuais da página
    rect = page.rect
    pdf_x0 = rx_min * scale + float(rect.x0)
    pdf_y0 = ry_min * scale + float(rect.y0)
    pdf_x1 = rx_max * scale + float(rect.x0)
    pdf_y1 = ry_max * scale + float(rect.y0)

    # 4. Clamping dentro dos limites físicos de page.rect
    p_x0, p_y0, p_x1, p_y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
    pdf_x0 = max(p_x0, min(pdf_x0, p_x1))
    pdf_x1 = max(p_x0, min(pdf_x1, p_x1))
    pdf_y0 = max(p_y0, min(pdf_y0, p_y1))
    pdf_y1 = max(p_y0, min(pdf_y1, p_y1))

    # 5. Assegura dimensão mínima positiva não-nula (x0 < x1 e y0 < y1)
    if pdf_x1 <= pdf_x0:
        if pdf_x0 + 1.0 <= p_x1:
            pdf_x1 = pdf_x0 + 1.0
        elif pdf_x1 - 1.0 >= p_x0:
            pdf_x0 = pdf_x1 - 1.0
        else:
            pdf_x0 = p_x0
            pdf_x1 = p_x1

    if pdf_y1 <= pdf_y0:
        if pdf_y0 + 1.0 <= p_y1:
            pdf_y1 = pdf_y0 + 1.0
        elif pdf_y1 - 1.0 >= p_y0:
            pdf_y0 = pdf_y1 - 1.0
        else:
            pdf_y0 = p_y0
            pdf_y1 = p_y1

    return (float(pdf_x0), float(pdf_y0), float(pdf_x1), float(pdf_y1))


def build_placed_words(
    page: fitz.Page,
    prep: PreparedPage,
    blocks: list[OcrBlock],
) -> list[PlacedWord]:
    """
    Percorre hierarquicamente a estrutura de blocos, linhas e palavras geradas
    pelo motor de OCR (Tesseract / VLM), converte a bounding box de cada palavra
    para coordenadas de pontos PDF e instancia objetos `PlacedWord`.

    :param page: Objeto `fitz.Page` da página do documento.
    :param prep: Objeto `PreparedPage` da página pré-processada.
    :param blocks: Lista de blocos `OcrBlock` contendo linhas e palavras reconhecidas.
    :return: Lista de objetos `PlacedWord` com coordenadas PDF prontas para escrita.
    """
    placed_words: list[PlacedWord] = []
    deskew_angle = float(getattr(prep, "deskew_angle_deg", 0.0) or 0.0)
    osd_rotation = int(getattr(prep, "osd_rotation_deg", 0) or 0)

    for block in blocks:
        lines = getattr(block, "lines", []) or []
        for line in lines:
            words = getattr(line, "words", []) or []
            for word in words:
                raw_text = getattr(word, "text", "")
                if not raw_text:
                    continue
                clean_text = raw_text.strip()
                if not clean_text:
                    continue

                bbox = getattr(word, "bbox", None)
                if bbox is None:
                    continue

                # Calcula as coordenadas PDF da palavra
                rect_pdf = map_preprocessed_bbox_to_pdf_rect(page, prep, bbox)
                raw_conf = getattr(word, "confidence", None)
                confidence = float(raw_conf) if raw_conf is not None else 100.0
                source = str(getattr(word, "source", "tesseract") or "tesseract")

                placed_words.append(
                    PlacedWord(
                        text=clean_text,
                        rect_pdf=rect_pdf,
                        skew_angle_deg=deskew_angle,
                        osd_rotation_deg=osd_rotation,
                        confidence=confidence,
                        source=source,
                    )
                )

    return placed_words


def strip_existing_invisible_ocr_text(page: fitz.Page) -> int:
    """
    Remove de forma cirúrgica e estritamente lossless quaisquer spans de texto
    invisível (render_mode=3) preexistentes na página, preservando 100% das
    imagens originais, desenhos vetoriais e textos visíveis regulares.

    Contexto de Uso:
    ----------------
    Quando o usuário solicita `force_ocr=True` em um PDF que já sofreu OCR
    anterior (muitas vezes com baixa precisão ou caracteres corrompidos), a camada
    invisível anterior precisa ser eliminada para evitar textos duplicados ou
    fantasmas no leitor de PDF.

    Regra de Preservação Estrutural (Lossless):
    -------------------------------------------
    - `page.get_texttrace()` inspeciona diretamente os operadores gráficos de texto.
      No PyMuPDF, a propriedade `'type'` reflete o Text Rendering Mode do PDF:
      0 = Fill (texto visível padrão),
      1 = Stroke,
      2 = Fill then stroke,
      3 = Neither fill nor stroke (invisível / searchable OCR layer).
    - Para cada span com `type == 3`, adicionamos uma marca de anotação de redação
      (`page.add_redact_annot`).
    - Chamamos `page.apply_redactions()` com `images=fitz.PDF_REDACT_IMAGE_NONE` (0)
      e `graphics=fitz.PDF_REDACT_LINE_ART_NONE` (0), instruindo o MuPDF a remover
      apenas o texto indicado sem rasterizar nem deletar gráficos ou imagens de fundo.

    :param page: Objeto `fitz.Page` a ser saneado.
    :return: Número de spans invisíveis removidos.
    """
    try:
        traces = page.get_texttrace()
    except Exception as exc:
        logger.warning("Falha ao obter texttrace da página no PyMuPDF: %s", exc)
        return 0

    if not traces:
        return 0

    visible_rects = [
        fitz.Rect(span["bbox"])
        for span in traces
        if span.get("type") != 3 and span.get("bbox")
    ]

    invisible_spans_count = 0
    for span in traces:
        # Verifica se o modo de renderização do span é 3 (Neither fill nor stroke)
        if span.get("type") == 3 and "bbox" in span:
            bbox_raw = span["bbox"]
            if bbox_raw:
                rect = fitz.Rect(bbox_raw)
                # Garante área não-nula para a anotação de redação
                if rect.width <= 0:
                    rect.x1 = rect.x0 + 1.0
                if rect.height <= 0:
                    rect.y1 = rect.y0 + 1.0

                # Protege textos nativos visíveis que interceptem a caixa da camada OCR prévia
                if any(rect.intersects(vr) for vr in visible_rects):
                    continue

                page.add_redact_annot(rect)
                invisible_spans_count += 1

    if invisible_spans_count > 0:
        # Aplica a redação protegendo integralmente imagens e traçados vetoriais
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=fitz.PDF_REDACT_LINE_ART_NONE,
        )

    return invisible_spans_count


_FONT_RESOLUTION_CACHE: dict = {}
_FONT_CACHE_LOCK = threading.Lock()


def _resolve_cached_ocr_font(font_path: Optional[Path]) -> tuple:
    """
    Resolve e armazena em cache por processo a fonte da camada de texto invisível,
    evitando reabertura e inspeção de GlyphLessFont.ttf em disco a cada página.
    """
    font_file = Path(font_path or GLYPHLESS_FONT_PATH)
    cache_key = str(font_file)
    with _FONT_CACHE_LOCK:
        cached = _FONT_RESOLUTION_CACHE.get(cache_key)
        if cached is not None:
            return cached

    used_fontname = "helv"
    font_obj: fitz.Font = fitz.Font("helv")
    embed_path: Optional[str] = None

    if font_file.is_file():
        try:
            candidate_font = fitz.Font(fontfile=str(font_file))
            if candidate_font.has_glyph(ord("A")) > 0:
                font_obj = candidate_font
                used_fontname = "GlyphLessFont"
                embed_path = str(font_file)
            else:
                unicode_ttf = FONTS_DIR / "Barlow_Semi_Condensed" / "BarlowSemiCondensed-Regular.ttf"
                if unicode_ttf.is_file():
                    font_obj = fitz.Font(fontfile=str(unicode_ttf))
                    used_fontname = "AuditOCRFont"
                    embed_path = str(unicode_ttf)
                else:
                    logger.debug(
                        "Fonte %s não possui glifos mapeados em CMAP Unicode (has_glyph('A') == 0). "
                        "Utilizando fonte padrão 'helv' para garantir compatibilidade /ToUnicode.",
                        font_file,
                    )
        except Exception as exc:
            logger.warning(
                "Falha ao carregar fonte GlyphLessFont (%s): %s. Usando fallback 'helv'.",
                font_file,
                exc,
            )
    else:
        logger.warning(
            "Fonte GlyphLessFont não encontrada em %s. Usando fallback 'helv'.",
            font_file,
        )

    result = (used_fontname, font_obj, embed_path)
    with _FONT_CACHE_LOCK:
        _FONT_RESOLUTION_CACHE[cache_key] = result
    return result


def write_invisible_text_layer(
    page: fitz.Page,
    placed_words: list[PlacedWord],
    font_path: Optional[Path] = None,
) -> int:
    """
    Injeta a camada de texto invisível (`render_mode=3`) diretamente sobre a página
    original do PDF sem recodificar nem recomprimir as imagens da página (100% lossless).

    Mecânica tipográfica e geometria PDF:
    -------------------------------------
    1. Fonte GlyphLessFont:
       A fonte `GlyphLessFont.ttf` é uma fonte TrueType projetada especificamente
       para camadas de OCR pesquisáveis. Seus glifos não possuem desenho visual
       (contornos vazios), e quando combinada com `render_mode=3`, garante total
       invisibilidade sem interferir na renderização de imagens de alta resolução.
       Caso o arquivo não seja encontrado, utiliza a fonte padrão "helv" (Helvetica).

    2. Posicionamento e Linha de Base (Baseline):
       No sistema de coordenadas PDF, `page.insert_text(origin, ...)` posiciona o
       texto a partir da linha de base (baseline). O topo da caixa é `y0` e o fundo é `y1`.
       A linha de base fica ligeiramente acima do fundo para acomodar as pernas
       descendentes de caracteres como 'p', 'q', 'y', 'g' e 'j'.
       Utilizamos `origin = fitz.Point(x0, y1 - box_h * 0.15)`.

    3. Escala Horizontal (Horizontal Scaling / Morph):
       A largura de uma palavra na imagem escaneada (`box_w = x1 - x0`) geralmente
       não coincide com o comprimento natural do texto tipográfico medido em pontos.
       Calculamos a largura natural com `font_obj.text_length(text, fontsize=fontsize)`
       e determinamos o fator de escala horizontal `sx = box_w / natural_w`.
       Ajustamos a matriz `morph = (origin, mat)` com `mat = fitz.Matrix(sx, 1.0)`,
       esticando ou comprimindo o texto para coincidir milimetricamente com a
       palavra visual na imagem escaneada.

    4. Compensação de Inclinação (Skew):
       Se a página possuía inclinação original (`prep.deskew_angle_deg`), aplicamos
       uma rotação inversa `-skew_angle_deg` na matriz de transformação `mat`,
       permitindo que a seleção de texto e a ferramenta de busca do leitor PDF
       acompanhem com precisão a inclinação visual das linhas do documento.

    :param page: Objeto `fitz.Page` onde o texto invisível será injetado.
    :param placed_words: Lista de `PlacedWord` contendo textos e retângulos em pontos PDF.
    :param font_path: Caminho opcional para a fonte GlyphLessFont.ttf.
    :return: Quantidade de palavras inseridas com sucesso.
    """
    if not placed_words:
        return 0

    used_fontname, font_obj, embed_path = _resolve_cached_ocr_font(font_path)
    if embed_path is not None:
        page.insert_font(fontname=used_fontname, fontfile=embed_path)

    asc = float(getattr(font_obj, "ascender", 1.075) or 1.075)
    desc = float(getattr(font_obj, "descender", -0.299) or -0.299)
    total_h_ratio = max(0.1, asc - desc)

    inserted_count = 0
    n_words = len(placed_words)

    for i in range(n_words):
        word = placed_words[i]
        text = getattr(word, "text", "")
        if not text:
            continue
        clean_text = text.strip()
        if not clean_text:
            continue

        rect_pdf = getattr(word, "rect_pdf", None)
        if not rect_pdf or len(rect_pdf) != 4:
            continue

        x0, y0, x1, y1 = rect_pdf
        box_w = max(1.0, float(x1 - x0))
        box_h = max(1.0, float(y1 - y0))

        # Cálculo tipográfico exato da altura e linha de base (ascender/descender)
        fontsize = max(1.0, box_h / total_h_ratio)

        # Detecção adaptativa de palavra adjacente na mesma linha (preservação de espaço no MuPDF)
        has_abutting_next = False
        needed_margin = 0.5
        min_word_gap = max(2.5, fontsize * 0.28)
        for j in range(i + 1, n_words):
            next_cand = placed_words[j]
            if not getattr(next_cand, "text", "").strip():
                continue
            next_rect = getattr(next_cand, "rect_pdf", None)
            if not next_rect or len(next_rect) != 4:
                continue
            nx0, ny0, nx1, ny1 = next_rect
            v_overlap = max(0.0, min(y1, ny1) - max(y0, ny0))
            if v_overlap > 0.5 * min(box_h, max(1.0, ny1 - ny0)):
                gap = nx0 - x1
                if -1.0 <= gap < min_word_gap:
                    has_abutting_next = True
                    needed_margin = max(1.5, min_word_gap - max(0.0, gap))
                if nx0 >= x0:
                    break
            elif ny0 > y1 + box_h * 0.5:
                break

        osd_rot = int(getattr(word, "osd_rotation_deg", 0) or 0) % 360
        skew_angle = float(getattr(word, "skew_angle_deg", 0.0) or 0.0)
        eff_rot = float(osd_rot) - skew_angle

        if osd_rot == 0 and has_abutting_next:
            right_margin = min(box_w * 0.20, needed_margin)
        elif osd_rot == 0:
            right_margin = min(0.5, max(0.0, box_w * 0.01))
        else:
            right_margin = min(0.5, max(0.0, (box_h if osd_rot in (90, 270) else box_w) * 0.01))

        if osd_rot == 90:
            # Em OSD 90° CW, leitura esquerda->direita da página retificada corresponde a (0, -1) no PDF original
            target_w = max(0.5, box_h - right_margin)
            font_sz = max(1.0, box_w / total_h_ratio)
            origin = fitz.Point(x0 + asc * font_sz, y1)
        elif osd_rot == 270:
            # Em OSD 270° CW, leitura esquerda->direita da página retificada corresponde a (0, +1) no PDF original
            target_w = max(0.5, box_h - right_margin)
            font_sz = max(1.0, box_w / total_h_ratio)
            origin = fitz.Point(x1 - asc * font_sz, y0)
        elif osd_rot == 180:
            target_w = max(0.5, box_w - right_margin)
            font_sz = fontsize
            origin = fitz.Point(x1, y1 - asc * font_sz)
        else:
            target_w = max(0.5, box_w - right_margin)
            font_sz = fontsize
            origin_y = y0 + asc * font_sz
            origin = fitz.Point(x0, origin_y)

        # Medição da largura natural e cálculo do fator de escala horizontal para preenchimento total
        try:
            natural_w = float(font_obj.text_length(clean_text, fontsize=font_sz))
        except Exception:
            natural_w = 0.0

        if natural_w > 0.01:
            sx = target_w / natural_w
        else:
            sx = 1.0
        # Limita a uma faixa segura para evitar deformações desmedidas
        sx = max(0.05, min(sx, 20.0))

        # Matriz de transformação geométrica (escala horizontal + rotação OSD/deskew)
        mat = fitz.Matrix(sx, 1.0)
        if abs(eff_rot) >= 0.5:
            mat = mat * fitz.Matrix(eff_rot)

        try:
            # Injeta o texto com render_mode=3 (nem preenchimento nem traço = invisível)
            page.insert_text(
                origin,
                clean_text,
                fontname=used_fontname,
                fontsize=font_sz,
                render_mode=3,
                morph=(origin, mat),
            )
            inserted_count += 1
        except Exception as exc:
            logger.debug("Falha ao inserir palavra invisível '%s': %s", clean_text, exc)

    return inserted_count


def apply_pdfa2b_metadata(doc: fitz.Document, title: Optional[str] = "Documento AuditPDF") -> None:
    """
    Aplica metadados XMP de melhor esforço para conformidade com a norma PDF/A-2b
    (ISO 19005-2, parte 2, nível de conformidade B) diretamente na estrutura do documento.

    PDF/A-2b requer identificação explícita do schema `pdfaid`:
    - `pdfaid:part` = 2
    - `pdfaid:conformance` = B
    Juntamente com os metadados Dublin Core e atributos de produção institucional da CGM-Rio.

    :param doc: Objeto `fitz.Document` a receber os metadados.
    :param title: Título do documento para inclusão no pacote Dublin Core.
    """
    clean_title = re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]",
        "",
        "" if title is None else str(title),
    )
    safe_title = (
        clean_title.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )

    from datetime import datetime
    now_utc = datetime.now(UTC)
    xmp_date = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    pdf_date = now_utc.strftime("D:%Y%m%d%H%M%SZ")

    xmp_packet = f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
    <rdf:Description rdf:about=""
        xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"
        xmlns:dc="http://purl.org/dc/elements/1.1/"
        xmlns:pdf="http://ns.adobe.com/pdf/1.3/"
        xmlns:xmp="http://ns.adobe.com/xap/1.0/">
      <pdfaid:part>2</pdfaid:part>
      <pdfaid:conformance>B</pdfaid:conformance>
      <dc:title>
        <rdf:Alt>
          <rdf:li xml:lang="x-default">{safe_title}</rdf:li>
        </rdf:Alt>
      </dc:title>
      <pdf:Producer>AuditPDF CGM-Rio</pdf:Producer>
      <xmp:CreatorTool>AuditPDF OCR Híbrido</xmp:CreatorTool>
      <xmp:CreateDate>{xmp_date}</xmp:CreateDate>
      <xmp:ModifyDate>{xmp_date}</xmp:ModifyDate>
    </rdf:Description>
  </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""

    try:
        doc.set_xml_metadata(xmp_packet)
    except Exception as exc:
        logger.warning("Falha ao definir metadados XML XMP PDF/A-2b: %s", exc)

    try:
        doc.set_metadata({
            "title": clean_title,
            "producer": "AuditPDF CGM-Rio",
            "creator": "AuditPDF OCR Híbrido",
            "creationDate": pdf_date,
            "modDate": pdf_date,
        })
    except Exception as exc:
        logger.warning("Falha ao definir metadados de catálogo do PDF: %s", exc)
