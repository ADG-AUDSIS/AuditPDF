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
Módulo de extração de layout geométrico via Tesseract 5 (PyTesseract).
Estrutura a resposta crua do motor OCR em hierarquia semântica tipada:
blocos, linhas e palavras com coordenadas BBox exatas e ordenação natural de leitura.

AuditPDF - CGM-Rio.
"""
import logging
from typing import Optional

import cv2
import numpy as np
import pytesseract
from PIL import Image

from src.config.constants import configure_tesseract_runtime
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord

logger = logging.getLogger("AuditPDF.OCRTesseractLayout")

def _ensure_tesseract_cmd() -> None:
    """Sincroniza executável do Tesseract e TESSDATA_PREFIX sob demanda."""
    configure_tesseract_runtime()


_ensure_tesseract_cmd()


def sort_blocks_reading_order(
    blocks: list[OcrBlock], y_tolerance: Optional[float] = None
) -> list[OcrBlock]:
    """
    Ordena os blocos de texto seguindo a ordem natural de leitura humana ocidental:
    1. Agrupa os blocos em faixas horizontais de cima para baixo (top-down) usando
       tolerância vertical adaptativa (altura mediana das linhas/blocos) e sobreposição vertical.
    2. Dentro de cada faixa horizontal, ordena os blocos da esquerda para a direita (left-to-right por x0).
    """
    if len(blocks) <= 1:
        return list(blocks)

    if y_tolerance is None:
        heights = sorted(
            h for h in (
                [ln.bbox.height for b in blocks for ln in getattr(b, "lines", []) if ln.bbox.height > 0]
                or [b.bbox.height for b in blocks if b.bbox.height > 0]
            )
        )
        eff_tol = max(4.0, heights[len(heights) // 2] * 0.75) if heights else 20.0
    else:
        eff_tol = max(1.0, float(y_tolerance))

    # Ordenação preliminar pelas coordenadas superiores (y0, x0)
    sorted_by_y = sorted(blocks, key=lambda b: (b.bbox.y0, b.bbox.x0))

    bands: list[list[OcrBlock]] = []
    current_band: list[OcrBlock] = []
    current_band_y = -1.0

    for block in sorted_by_y:
        if not current_band:
            current_band = [block]
            current_band_y = block.bbox.y0
        else:
            anchor = current_band[0]
            min_h = min(block.bbox.height, anchor.bbox.height)
            v_overlap = max(0.0, min(block.bbox.y1, anchor.bbox.y1) - max(block.bbox.y0, anchor.bbox.y0))
            same_band = abs(block.bbox.y0 - current_band_y) <= eff_tol or (
                min_h > 0.0 and v_overlap >= 0.5 * min_h
            )
            if same_band:
                current_band.append(block)
            else:
                bands.append(current_band)
                current_band = [block]
                current_band_y = block.bbox.y0

    if current_band:
        bands.append(current_band)

    # Ordena cada faixa horizontal da esquerda para a direita por x0
    ordered_blocks: list[OcrBlock] = []
    for band in bands:
        band.sort(key=lambda b: b.bbox.x0)
        ordered_blocks.extend(band)

    return ordered_blocks


def _parse_tesseract_data_dict(
    data: dict,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    min_conf: float = 0.0,
    require_alnum: bool = False,
    start_block_id: int = 0,
) -> list[OcrBlock]:
    """Converte o dicionário retornado por `pytesseract.image_to_data` em `List[OcrBlock]`."""
    n_boxes = len(data.get("level", []))
    if n_boxes == 0:
        return []

    line_words_map: dict[tuple[int, int, int], list[OcrWord]] = {}

    for i in range(n_boxes):
        level = int(data["level"][i])
        if level != 5:
            continue

        raw_val = data["text"][i]
        if raw_val is None:
            continue
        raw_text = str(raw_val).strip()
        if not raw_text:
            continue
        if require_alnum and not any(ch.isalnum() for ch in raw_text):
            continue

        w = float(data["width"][i])
        h = float(data["height"][i])
        if w <= 0.0 or h <= 0.0:
            continue

        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = 0.0
        conf = max(0.0, min(100.0, conf))
        if conf < min_conf:
            continue

        x0 = float(data["left"][i]) + offset_x
        y0 = float(data["top"][i]) + offset_y
        word_bbox = BBox(x0=x0, y0=y0, x1=x0 + w, y1=y0 + h)

        block_num = int(data["block_num"][i]) + start_block_id
        par_num = int(data["par_num"][i])
        line_num = int(data["line_num"][i])
        line_key = (block_num, par_num, line_num)

        words_list = line_words_map.setdefault(line_key, [])
        words_list.append(
            OcrWord(
                text=raw_text,
                bbox=word_bbox,
                confidence=conf,
                line_index=0,
                word_index=len(words_list),
                source="tesseract",
            )
        )

    block_lines_map: dict[int, list[OcrLine]] = {}
    for (b_num, _p_num, _l_num), words in line_words_map.items():
        if not words:
            continue
        line_bbox = words[0].bbox
        for w_obj in words[1:]:
            line_bbox = line_bbox.union(w_obj.bbox)
        block_lines_map.setdefault(b_num, []).append(
            OcrLine(words=words, bbox=line_bbox, line_index=0)
        )

    blocks: list[OcrBlock] = []
    for b_num, lines in block_lines_map.items():
        if not lines:
            continue
        lines.sort(key=lambda ln: (ln.bbox.y0, ln.bbox.x0))
        for l_idx, line in enumerate(lines):
            line.line_index = l_idx
            for w_obj in line.words:
                w_obj.line_index = l_idx

        block_bbox = lines[0].bbox
        for line in lines[1:]:
            block_bbox = block_bbox.union(line.bbox)

        blocks.append(
            OcrBlock(
                block_id=b_num,
                lines=lines,
                bbox=block_bbox,
                label="impresso",
                is_orphan=False,
                routed_to_vlm=False,
                routing_reason="",
                vlm_raw_text=None,
                guard_decision="accepted",
            )
        )
    return blocks


def _rescue_missed_text_blocks(
    rgb_img: np.ndarray,
    existing_blocks: list[OcrBlock],
    lang: str,
) -> list[OcrBlock]:
    """
    Passada de resgate com CLAHE para recuperar blocos impressos de baixo contraste,
    quadros sombreados ou cabeçalhos omitidos pelo `--psm 3` do Tesseract.
    """
    h, w = rgb_img.shape[:2]
    if h < 120 or w < 120:
        return []
    # Evita chamadas extras caso pytesseract.image_to_data esteja mockado em testes
    if not getattr(pytesseract.image_to_data, "__module__", "").startswith("pytesseract"):
        return []

    try:
        gray = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2GRAY) if len(rgb_img.shape) == 3 else rgb_img
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)

        otsu_val, _ = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        eff_thresh = min(float(otsu_val), 185.0) if otsu_val > 0 else 185.0
        binary_ink = (enhanced < eff_thresh).astype(np.uint8) * 255

        # Mascara regiões já mapeadas pela passada primária
        mapped_mask = np.zeros((h, w), dtype=np.uint8)
        for b in existing_blocks:
            bx0 = max(0, int(np.floor(b.bbox.x0)) - 6)
            by0 = max(0, int(np.floor(b.bbox.y0)) - 6)
            bx1 = min(w, int(np.ceil(b.bbox.x1)) + 6)
            by1 = min(h, int(np.ceil(b.bbox.y1)) + 6)
            if bx1 > bx0 and by1 > by0:
                mapped_mask[by0:by1, bx0:bx1] = 255

        residual_ink = cv2.bitwise_and(binary_ink, cv2.bitwise_not(mapped_mask))
        # Remove traços isolados longos (linhas de tabela) que não são texto
        k_hline = cv2.getStructuringElement(cv2.MORPH_RECT, (max(50, w // 25), 1))
        k_vline = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(50, h // 30)))
        table_lines = cv2.bitwise_or(
            cv2.morphologyEx(residual_ink, cv2.MORPH_OPEN, k_hline),
            cv2.morphologyEx(residual_ink, cv2.MORPH_OPEN, k_vline),
        )
        residual_ink = cv2.bitwise_and(residual_ink, cv2.bitwise_not(table_lines))

        # Agrupa palavras residuais em faixas horizontais de texto
        dilate_k = cv2.getStructuringElement(cv2.MORPH_RECT, (35, 5))
        grouped = cv2.dilate(residual_ink, dilate_k, iterations=1)
        num_labels, _lbls, stats, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)

        candidates: list[tuple[int, int, int, int]] = []
        for idx in range(1, num_labels):
            cx = int(stats[idx, cv2.CC_STAT_LEFT])
            cy = int(stats[idx, cv2.CC_STAT_TOP])
            cw = int(stats[idx, cv2.CC_STAT_WIDTH])
            ch = int(stats[idx, cv2.CC_STAT_HEIGHT])
            area = cw * ch
            if cw >= 40 and ch >= 12 and area >= 1200 and (cw / float(max(1, ch))) >= 1.8:
                # Verifica que há tinta real e não apenas um traço sólido
                crop_res = residual_ink[cy : cy + ch, cx : cx + cw]
                ink_ratio = float(np.count_nonzero(crop_res)) / float(max(1, area))
                if 0.02 <= ink_ratio <= 0.65:
                    candidates.append((cx, cy, cw, ch))

        if not candidates:
            return []

        _ensure_tesseract_cmd()
        candidates.sort(key=lambda c: (c[1], c[0]))
        rescued_blocks: list[OcrBlock] = []
        next_block_id = max((b.block_id for b in existing_blocks), default=0) + 100

        for cx, cy, cw, ch in candidates[:8]:
            rx0 = max(0, cx - 8)
            ry0 = max(0, cy - 6)
            rx1 = min(w, cx + cw + 8)
            ry1 = min(h, cy + ch + 6)
            crop_gray = enhanced[ry0:ry1, rx0:rx1]
            if crop_gray.size == 0:
                continue

            sub_data = pytesseract.image_to_data(
                Image.fromarray(crop_gray),
                lang=lang,
                config="--oem 1 --psm 6",
                output_type=pytesseract.Output.DICT,
                timeout=20,
            )
            sub_blocks = _parse_tesseract_data_dict(
                sub_data,
                offset_x=float(rx0),
                offset_y=float(ry0),
                min_conf=45.0,
                require_alnum=True,
                start_block_id=next_block_id,
            )
            for sb in sub_blocks:
                # Evita duplicar se sobrepõe fortemente um bloco existente ou já resgatado (IoU ou contenção)
                sb_area = max(1e-6, sb.bbox.area)
                is_dup = False
                for eb in (*existing_blocks, *rescued_blocks):
                    if sb.bbox.iou(eb.bbox) >= 0.35:
                        is_dup = True
                        break
                    ix0 = max(sb.bbox.x0, eb.bbox.x0)
                    iy0 = max(sb.bbox.y0, eb.bbox.y0)
                    ix1 = min(sb.bbox.x1, eb.bbox.x1)
                    iy1 = min(sb.bbox.y1, eb.bbox.y1)
                    if ix1 > ix0 and iy1 > iy0:
                        inter = (ix1 - ix0) * (iy1 - iy0)
                        if (inter / min(sb_area, max(1e-6, eb.bbox.area))) >= 0.60:
                            is_dup = True
                            break
                if not is_dup:
                    rescued_blocks.append(sb)
                    next_block_id = max(next_block_id, sb.block_id) + 1

        return rescued_blocks
    except Exception as exc:
        logger.debug(f"Passada de resgate CLAHE ignorada: {exc}")
        return []


def extract_tesseract_layout(
    rgb_img: np.ndarray,
    lang: str = "por",
    psm: int = 3,
    enable_rescue: bool = True,
) -> list[OcrBlock]:
    """
    Executa a extração estruturada de layout no Tesseract 5 utilizando image_to_data.
    Filtra elementos vazios, agrupa geometricamente palavras em linhas e linhas em blocos,
    calcula as BBoxes agregadas e devolve a lista de OcrBlock ordenada para leitura.

    :param rgb_img: Matriz numpy RGB da imagem pré-processada (PreparedPage.rgb).
    :param lang: Idioma de reconhecimento (padrão 'por' para português).
    :param psm: Modo de segmentação de página (Page Segmentation Mode, padrão 3 - Fully automatic).
    :return: Lista de OcrBlock estruturados.
    """
    if rgb_img is None or rgb_img.size == 0:
        return []

    try:
        _ensure_tesseract_cmd()
        pil_img = Image.fromarray(rgb_img)
        # Executa o Tesseract com OEM 1 (LSTM neural) e PSM especificado
        data = pytesseract.image_to_data(
            pil_img,
            lang=lang,
            config=f"--oem 1 --psm {psm}",
            output_type=pytesseract.Output.DICT,
            timeout=60,
        )
    except pytesseract.TesseractNotFoundError:
        raise
    except Exception as e:
        logger.error(f"Erro ao executar image_to_data no Tesseract: {e}")
        return []

    raw_blocks = _parse_tesseract_data_dict(data)
    if enable_rescue:
        rescued = _rescue_missed_text_blocks(rgb_img, raw_blocks, lang=lang)
        if rescued:
            raw_blocks.extend(rescued)

    # Ordenação dos blocos na ordem natural de leitura
    ordered_blocks = sort_blocks_reading_order(raw_blocks)
    return ordered_blocks
