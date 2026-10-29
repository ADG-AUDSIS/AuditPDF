"""
Módulo de extração de layout geométrico via Tesseract 5 (PyTesseract).
Estrutura a resposta crua do motor OCR em hierarquia semântica tipada:
blocos, linhas e palavras com coordenadas BBox exatas e ordenação natural de leitura.

AuditPDF - CGM-Rio.
"""
import os
import shutil
import logging
from typing import List, Dict, Tuple
import numpy as np
import pytesseract
from PIL import Image

from src.config.constants import resolve_tesseract_cmd
from src.engines.ocr.models import BBox, OcrWord, OcrLine, OcrBlock

logger = logging.getLogger("AuditPDF.OCRTesseractLayout")

# Configuração automática do executável do Tesseract
_tess_cmd = resolve_tesseract_cmd()
if _tess_cmd:
    pytesseract.pytesseract.tesseract_cmd = _tess_cmd



def sort_blocks_reading_order(blocks: List[OcrBlock], y_tolerance: float = 20.0) -> List[OcrBlock]:
    """
    Ordena os blocos de texto seguindo a ordem natural de leitura humana ocidental:
    1. Agrupa os blocos em faixas horizontais de cima para baixo (top-down) usando
       uma tolerância vertical (y_tolerance).
    2. Dentro de cada faixa horizontal, ordena os blocos da esquerda para a direita (left-to-right por x0).
    """
    if len(blocks) <= 1:
        return list(blocks)

    # Ordenação preliminar pelas coordenadas superiores (y0, x0)
    sorted_by_y = sorted(blocks, key=lambda b: (b.bbox.y0, b.bbox.x0))

    bands: List[List[OcrBlock]] = []
    current_band: List[OcrBlock] = []
    current_band_y = -1.0

    for block in sorted_by_y:
        if not current_band:
            current_band = [block]
            current_band_y = block.bbox.y0
        else:
            # Se o topo do bloco estiver dentro da faixa de tolerância vertical
            if abs(block.bbox.y0 - current_band_y) <= y_tolerance:
                current_band.append(block)
            else:
                bands.append(current_band)
                current_band = [block]
                current_band_y = block.bbox.y0

    if current_band:
        bands.append(current_band)

    # Ordena cada faixa horizontal da esquerda para a direita por x0
    ordered_blocks: List[OcrBlock] = []
    for band in bands:
        band.sort(key=lambda b: b.bbox.x0)
        ordered_blocks.extend(band)

    return ordered_blocks


def extract_tesseract_layout(
    rgb_img: np.ndarray,
    lang: str = "por",
    psm: int = 3
) -> List[OcrBlock]:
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
        pil_img = Image.fromarray(rgb_img)
        # Executa o Tesseract com OEM 1 (LSTM neural) e PSM especificado
        data = pytesseract.image_to_data(
            pil_img,
            lang=lang,
            config=f"--oem 1 --psm {psm}",
            output_type=pytesseract.Output.DICT
        )
    except Exception as e:
        logger.error(f"Erro ao executar image_to_data no Tesseract: {e}")
        return []

    n_boxes = len(data.get("level", []))
    if n_boxes == 0:
        return []

    # Dicionário de agrupamento: (block_num, par_num, line_num) -> List[OcrWord]
    line_words_map: Dict[Tuple[int, int, int], List[OcrWord]] = {}

    for i in range(n_boxes):
        level = int(data["level"][i])
        # Considera somente nível 5 (palavra individual reconhecida)
        if level != 5:
            continue

        raw_text = str(data["text"][i]).strip()
        if not raw_text:
            continue

        w = float(data["width"][i])
        h = float(data["height"][i])
        if w <= 0.0 or h <= 0.0:
            continue

        # Confiança numérica (converte valores negativos/ausentes para 0.0)
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = 0.0
        if conf < 0.0:
            conf = 0.0
        elif conf > 100.0:
            conf = 100.0

        x0 = float(data["left"][i])
        y0 = float(data["top"][i])
        x1 = x0 + w
        y1 = y0 + h
        word_bbox = BBox(x0=x0, y0=y0, x1=x1, y1=y1)

        block_num = int(data["block_num"][i])
        par_num = int(data["par_num"][i])
        line_num = int(data["line_num"][i])
        line_key = (block_num, par_num, line_num)

        if line_key not in line_words_map:
            line_words_map[line_key] = []

        word_idx = len(line_words_map[line_key])
        word = OcrWord(
            text=raw_text,
            bbox=word_bbox,
            confidence=conf,
            line_index=0,  # será atribuído após agregação no bloco
            word_index=word_idx,
            source="tesseract"
        )
        line_words_map[line_key].append(word)

    # Agrupamento de linhas: block_num -> List[OcrLine]
    block_lines_map: Dict[int, List[OcrLine]] = {}

    for (b_num, p_num, l_num), words in line_words_map.items():
        if not words:
            continue

        # BBox da linha calculada pela união de todas as caixas de suas palavras
        line_bbox = words[0].bbox
        for w_obj in words[1:]:
            line_bbox = line_bbox.union(w_obj.bbox)

        ocr_line = OcrLine(
            words=words,
            bbox=line_bbox,
            line_index=0  # atualizado abaixo na sequência do bloco
        )

        if b_num not in block_lines_map:
            block_lines_map[b_num] = []
        block_lines_map[b_num].append(ocr_line)

    # Montagem e consolidação dos blocos semânticos
    raw_blocks: List[OcrBlock] = []

    for b_num, lines in block_lines_map.items():
        if not lines:
            continue

        # Ordena linhas do bloco de cima para baixo
        lines.sort(key=lambda l: (l.bbox.y0, l.bbox.x0))

        # Atualiza os índices de linha e palavra
        for l_idx, line in enumerate(lines):
            line.line_index = l_idx
            for w_obj in line.words:
                w_obj.line_index = l_idx

        # BBox do bloco calculada pela união das BBoxes de todas as suas linhas
        block_bbox = lines[0].bbox
        for line in lines[1:]:
            block_bbox = block_bbox.union(line.bbox)

        block = OcrBlock(
            block_id=b_num,
            lines=lines,
            bbox=block_bbox,
            label="impresso",
            is_orphan=False,
            routed_to_vlm=False,
            routing_reason="",
            vlm_raw_text=None,
            guard_decision="accepted"
        )
        raw_blocks.append(block)

    # Ordenação dos blocos na ordem natural de leitura
    ordered_blocks = sort_blocks_reading_order(raw_blocks)
    return ordered_blocks
