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
Motor de alinhamento espacial entre transcrições do VLM e geometria de palavras do Tesseract.
Suporta casamento difflib, redistribuição proporcional em substituições N:M e estruturação
de blocos órfãos via projeção horizontal de tinta (Otsu).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from src.engines.ocr.guards import evaluate_vlm_block_transcription
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord
from src.engines.ocr.preprocess import compute_page_ink_bbox
from src.engines.ocr.tesseract_layout import sort_blocks_reading_order
from src.utils.formatters import unwrap_markdown_fences

logger = logging.getLogger("AuditPDF.OCR.Aligner")


def _create_bbox(x0: float, y0: float, x1: float, y1: float) -> BBox:
    """Instancia uma BBox garantindo conversão explícita para float."""
    return BBox(x0=float(x0), y0=float(y0), x1=float(x1), y1=float(y1))


def _create_ocr_word(
    text: str, bbox: BBox, confidence: float, line_index: int, source: str
) -> OcrWord:
    """Instancia um OcrWord tipado."""
    return OcrWord(
        text=text,
        bbox=bbox,
        confidence=confidence,
        line_index=line_index,
        source=source,
    )


def _create_ocr_line(words: List[OcrWord], bbox: BBox, line_index: int) -> OcrLine:
    """Instancia uma OcrLine tipada."""
    return OcrLine(words=words, bbox=bbox, line_index=line_index)


def normalize_token_for_match(token: str) -> str:
    """
    Normaliza um token individual para casamento determinístico difflib:
    - Aplica normalização NFKC/NFKD removendo marcas diacríticas (Mn) e convertendo para minúsculas.
    - Remove pontuação e marcadores Markdown periféricos (strip).
    - Preserva o token intacto caso seja composto exclusivamente por pontuações (miolo).
    """
    if not token:
        return ""
    norm = unicodedata.normalize("NFKC", token).lower()
    norm = "".join(
        ch for ch in unicodedata.normalize("NFKD", norm) if unicodedata.category(ch) != "Mn"
    )
    chars_to_strip = '.,;:!?()[]{}"\'«»-*_#~`'
    stripped = norm.strip(chars_to_strip)
    return stripped if stripped else norm


def _token_visual_weight(token: str) -> float:
    """
    Estima a largura visual relativa de um token considerando proporções tipográficas
    reais (caracteres estreitos vs. largos vs. maiúsculas), evitando distorções
    em interpolações proporcionais de palavras.
    """
    if not token:
        return 1.0
    narrow = set("ilI1.,:;!'|jtf()[]{}/\\`´")
    wide = set("WMmw@%ÆŒ")
    weight = 0.0
    for ch in token:
        if ch in narrow:
            weight += 0.52
        elif ch in wide:
            weight += 1.35
        elif ch.isupper():
            weight += 1.12
        else:
            weight += 1.0
    return max(0.8, weight)


def tokenize_vlm_text(text: str) -> List[str]:
    """
    Higieniza e tokeniza a transcrição textual fornecida pelo VLM:
    - Remove delimitadores de cercas Markdown preservando o conteúdo útil.
    - Descarta eventuais snippets inline cercados por ``` em meio à prosa.
    - Divide por whitespaces em tokens não vazios.
    """
    if not text:
        return []
    cleaned = unwrap_markdown_fences(text, strip_inline_code_blocks=True)
    return [tok for tok in cleaned.split() if tok]


def interpolate_words_in_bbox(
    tokens: List[str],
    target_bbox: BBox,
    confidence: float = 90.0,
    line_index: int = 0,
    source: str = "vlm_interpolated",
) -> List[OcrWord]:
    """
    Dada uma lista de tokens e uma caixa delimitadora (target_bbox), distribui
    horizontalmente as caixas de cada token proporcionalmente à quantidade de
    caracteres (max(1, len(tok))), inserindo um pequeno espaçamento virtual
    equivalente a 1 caractere de espaço entre palavras para evitar colisão visual.

    Garante matematicamente que todas as caixas de palavras fiquem estritamente
    contidas dentro do intervalo [target_bbox.x0, target_bbox.x1].
    """
    if not tokens:
        return []

    x0 = float(target_bbox.x0)
    x1 = float(target_bbox.x1)
    y0 = float(target_bbox.y0)
    y1 = float(target_bbox.y1)

    total_width = max(1.0, x1 - x0)
    n_tokens = len(tokens)

    # Caso trivial: apenas 1 palavra preenche a extensão da caixa alvo
    if n_tokens == 1:
        box = _create_bbox(x0, y0, x1, y1)
        word = _create_ocr_word(
            text=tokens[0],
            bbox=box,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        return [word]

    # Distribuição proporcional ponderada pela largura tipográfica estimada de cada token
    char_weights = [_token_visual_weight(tok) for tok in tokens]
    # Espaço virtual proporcional (~0.65 de um caractere médio) entre palavras adjacentes
    space_weight = 0.65
    virtual_spaces = float(n_tokens - 1) * space_weight
    total_weight = sum(char_weights) + virtual_spaces

    unit_width = total_width / max(1e-6, total_weight)
    gap_width = space_weight * unit_width

    words: List[OcrWord] = []
    current_x = x0

    for i, tok in enumerate(tokens):
        w_len = char_weights[i] * unit_width
        word_x0 = current_x
        word_x1 = current_x + w_len

        # O último token é ancorado exatamente no limite direito para absorver erros de arredondamento
        if i == n_tokens - 1:
            word_x1 = x1

        # Clamping estrito para garantir que as palavras permaneçam dentro de target_bbox
        clamped_x0 = max(x0, min(word_x0, x1 - 0.5))
        clamped_x1 = max(clamped_x0 + 0.5, min(word_x1, x1))

        box = _create_bbox(
            round(clamped_x0, 2),
            round(y0, 2),
            round(clamped_x1, 2),
            round(y1, 2),
        )
        word = _create_ocr_word(
            text=tok,
            bbox=box,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        words.append(word)

        # Incrementa o cursor horizontal para o próximo token
        current_x = word_x1 + gap_width

    return words


def _strip_thin_ruled_lines(thresh_raw: np.ndarray, crop_h: int, crop_w: int) -> np.ndarray:
    """
    Remove traços horizontais longos e finos (pautas de caderno, sublinhados e linhas de grade)
    e bordas verticais finas, preservando integralmente hastes de letras que cruzam as pautas
    e blocos espessos de texto ou cabeçalhos.
    """
    if crop_w < 60 or crop_h < 40:
        return thresh_raw
    raw_count = int(np.count_nonzero(thresh_raw))
    if raw_count < 30:
        return thresh_raw

    cleaned = thresh_raw

    # 1. Remoção de linhas pautadas horizontais finas (altura <= thick_h) com kernels estritamente ímpares
    h_len = max(25, crop_w // 6) | 1
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    h_candidates = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, h_kernel)
    if np.any(h_candidates):
        thick_h = max(3, min(9, crop_h // 80)) | 1
        v_thick_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick_h))
        tall_strokes = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, v_thick_kernel)
        if np.any(tall_strokes):
            tall_strokes = cv2.dilate(
                tall_strokes,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1)),
                iterations=1,
            )
        thin_h_lines = cv2.bitwise_and(h_candidates, cv2.bitwise_not(tall_strokes))
        cleaned = cv2.bitwise_and(cleaned, cv2.bitwise_not(thin_h_lines))

    # 2. Remoção de linhas verticais longas e finas (bordas/margens de tabela) com kernels ímpares
    v_len = max(35, crop_h // 5) | 1
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
    v_candidates = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, v_kernel)
    if np.any(v_candidates):
        thick_w = max(3, min(9, crop_w // 80)) | 1
        h_thick_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (thick_w, 1))
        wide_strokes = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, h_thick_kernel)
        if np.any(wide_strokes):
            wide_strokes = cv2.dilate(
                wide_strokes,
                cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3)),
                iterations=1,
            )
        thin_v_lines = cv2.bitwise_and(v_candidates, cv2.bitwise_not(wide_strokes))
        cleaned = cv2.bitwise_and(cleaned, cv2.bitwise_not(thin_v_lines))

    # Fallback seguro se a filtragem remover quase toda a tinta do recorte
    if int(np.count_nonzero(cleaned)) < max(15, int(raw_count * 0.12)):
        return thresh_raw
    return cleaned


def _binarize_crop_for_bands(crop_bgr: np.ndarray) -> np.ndarray:
    """
    Binariza um recorte de imagem para projeção de tinta com robustez a iluminação irregular:
    - Normaliza sombras de scanner quando detecta gradiente forte de fundo.
    - Aplica limiar de Otsu com teto adaptativo ao brilho do papel.
    - Remove pautas finas horizontais e bordas verticais preservando hastes de letras.
    """
    crop_h, crop_w = crop_bgr.shape[:2]
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if len(crop_bgr.shape) == 3 else crop_bgr.copy()

    # Normalização leve de fundo somente quando há sombra/gradiente real de scanner
    if crop_h >= 60 and crop_w >= 60:
        scale = 4
        small_w = max(16, crop_w // scale)
        small_h = max(16, crop_h // scale)
        small = cv2.resize(gray, (small_w, small_h), interpolation=cv2.INTER_AREA)
        k_size = max(11, min(31, min(small_h, small_w) // 4)) | 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))
        bg_small = cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel)
        p10, p95 = np.percentile(bg_small, [10, 95])
        if (float(p95) - float(p10)) >= 28.0 and float(p95) >= 150.0:
            bg = cv2.resize(bg_small, (crop_w, crop_h), interpolation=cv2.INTER_LINEAR)
            gray = cv2.divide(gray, np.maximum(bg, 1), scale=255)

    bg_med = float(np.median(gray))
    otsu_val, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    max_cap = 205.0 if bg_med >= 220.0 else 185.0
    eff_thresh = min(float(otsu_val), max_cap) if otsu_val > 0 else 185.0
    thresh_raw = (gray < eff_thresh).astype(np.uint8) * 255
    return _strip_thin_ruled_lines(thresh_raw, crop_h, crop_w)


def _find_valley_split_y(
    ink_profile: np.ndarray,
    sy: int,
    ey: int,
    max_valley_ratio: float = 0.40,
) -> Optional[int]:
    """
    Localiza um vale real de mínima tinta no interior de uma faixa [sy, ey) para
    subdividir linhas tocantes sem cortar letras ao meio.
    """
    h = ey - sy
    if h < 12 or ink_profile is None or ey > len(ink_profile):
        return None
    sub = ink_profile[sy:ey].astype(np.float64)
    if sub.size < 12:
        return None
    # Suavização leve de 3 linhas para evitar mínimos espúrios de 1 px
    kernel = np.array([0.25, 0.5, 0.25], dtype=np.float64)
    smooth = np.convolve(sub, kernel, mode="same")
    lo = max(3, int(round(h * 0.25)))
    hi = min(h - 3, int(round(h * 0.75)))
    if hi <= lo:
        return None
    rel_min = int(np.argmin(smooth[lo:hi])) + lo
    valley_val = float(smooth[rel_min])
    peak_top = float(np.max(smooth[:rel_min])) if rel_min > 0 else 0.0
    peak_bot = float(np.max(smooth[rel_min + 1 :])) if rel_min + 1 < h else 0.0
    min_peak = min(peak_top, peak_bot)
    if min_peak <= 0.0:
        return None
    if valley_val <= min_peak * max_valley_ratio:
        return sy + rel_min
    return None


def _measure_band_horizontal_segments(
    band_slice: np.ndarray,
    crop_w: int,
    split_gap_ratio: float = 0.14,
) -> List[Tuple[int, int]]:
    """
    Mede os segmentos horizontais reais de tinta dentro de uma faixa vertical [sy:ey],
    descartando ruídos minúsculos nas margens extremas e identificando colunas separadas.
    Retorna lista ordenada de tuplas (cx0, cx1) em pixels do crop.
    """
    if band_slice is None or band_slice.size == 0 or crop_w <= 0:
        return [(0, max(1, crop_w))]

    col_ink = np.sum(band_slice > 0, axis=0)
    active_cols = np.where(col_ink > 0)[0]
    if active_cols.size == 0:
        return [(0, crop_w)]

    bh = max(1, int(band_slice.shape[0]))
    min_col_gap = max(18, int(round(max(crop_w * split_gap_ratio, bh * 2.5))))
    noise_gap = max(10, int(round(crop_w * 0.05)))

    clusters: List[Tuple[int, int, int]] = []  # (start_x, end_x_excl, ink_pixels)
    c_start = int(active_cols[0])
    c_prev = c_start
    c_ink = int(col_ink[c_start])

    for col in active_cols[1:]:
        col_i = int(col)
        if col_i - c_prev > noise_gap:
            clusters.append((c_start, c_prev + 1, c_ink))
            c_start = col_i
            c_ink = int(col_ink[col_i])
        else:
            c_ink += int(col_ink[col_i])
        c_prev = col_i
    clusters.append((c_start, c_prev + 1, c_ink))

    total_ink = sum(c[2] for c in clusters)
    min_cluster_ink = max(4, int(round(min(20.0, total_ink * 0.015))))
    min_v_span = max(3, bh // 4)
    valid: List[Tuple[int, int, int]] = []
    for cs, ce, c_px in clusters:
        if c_px >= min_cluster_ink:
            valid.append((cs, ce, c_px))
        elif (ce - cs) >= 6:
            v_span = int(np.count_nonzero(np.any(band_slice[:, cs:ce] > 0, axis=1)))
            if v_span >= min_v_span:
                valid.append((cs, ce, c_px))
    if not valid:
        valid = clusters

    segments: List[Tuple[int, int]] = []
    seg_s, seg_e = valid[0][0], valid[0][1]
    for cs, ce, _ in valid[1:]:
        if cs - seg_e >= min_col_gap:
            segments.append((seg_s, seg_e))
            seg_s, seg_e = cs, ce
        else:
            seg_e = max(seg_e, ce)
    segments.append((seg_s, seg_e))
    return segments


def _extract_visual_bands_with_mask(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
) -> Tuple[List[Tuple[int, int, List[Tuple[int, int]]]], int, int, Optional[np.ndarray]]:
    """
    Detecta faixas verticais reais de tinta em crop_bgr após normalização de fundo e
    remoção de pautas finas, fundindo diacríticos próximos, separando linhas tocantes
    por vale de projeção e medindo os segmentos horizontais de cada faixa.
    Retorna (lista de (sy, ey, horizontal_segments), crop_h, crop_w, thresh_mask).
    """
    if crop_bgr is None or not isinstance(crop_bgr, np.ndarray) or crop_bgr.size == 0:
        return ([], 0, 0, None)

    crop_h, crop_w = crop_bgr.shape[:2]
    if crop_h < 5 or crop_w < 5:
        return ([], crop_h, crop_w, None)

    thresh = _binarize_crop_for_bands(crop_bgr)

    ink_profile = np.sum(thresh > 0, axis=1)
    min_ink_pixels = max(1.0, min(12.0, 0.008 * crop_w))
    has_ink = ink_profile >= min_ink_pixels

    raw_bands: List[Tuple[int, int]] = []
    in_band = False
    start_y = 0
    for y in range(crop_h):
        if has_ink[y] and not in_band:
            in_band = True
            start_y = y
        elif not has_ink[y] and in_band:
            in_band = False
            if (y - start_y) >= 3:
                raw_bands.append((start_y, y))
    if in_band and (crop_h - start_y) >= 3:
        raw_bands.append((start_y, crop_h))

    if not raw_bands:
        return ([], crop_h, crop_w, thresh)

    # Fusão de faixas excessivamente próximas (gap < 4 pixels)
    merged_bands: List[Tuple[int, int]] = []
    for band in raw_bands:
        if not merged_bands:
            merged_bands.append(band)
        else:
            prev_s, prev_e = merged_bands[-1]
            if band[0] - prev_e < 4:
                merged_bands[-1] = (prev_s, band[1])
            else:
                merged_bands.append(band)

    # Fusão adaptativa de diacríticos/acentos isolados acima ou abaixo da linha principal
    if len(merged_bands) >= 2:
        band_hs = [ey - sy for sy, ey in merged_bands]
        med_h = float(np.median(band_hs))
        if med_h >= 14.0:
            diacritic_max_h = max(6.0, med_h * 0.35)
            diacritic_max_gap = max(5.0, med_h * 0.42)
            changed = True
            while changed and len(merged_bands) >= 2:
                changed = False
                for idx, (sy, ey) in enumerate(merged_bands):
                    bh = ey - sy
                    if bh >= diacritic_max_h:
                        continue
                    gap_above = (sy - merged_bands[idx - 1][1]) if idx > 0 else float("inf")
                    gap_below = (merged_bands[idx + 1][0] - ey) if idx + 1 < len(merged_bands) else float("inf")
                    # Prefere fundir com a faixa imediatamente abaixo (acentos sobre letras)
                    if gap_below <= diacritic_max_gap and gap_below <= gap_above + 2.0:
                        merged_bands[idx + 1] = (sy, merged_bands[idx + 1][1])
                        merged_bands.pop(idx)
                        changed = True
                        break
                    elif gap_above <= diacritic_max_gap:
                        merged_bands[idx - 1] = (merged_bands[idx - 1][0], ey)
                        merged_bands.pop(idx)
                        changed = True
                        break

    # Separa faixas anomalamente altas quando há vale nítido de projeção
    if len(merged_bands) >= 2:
        band_hs = [ey - sy for sy, ey in merged_bands]
        if len(merged_bands) >= 3:
            ref_h = float(np.median(band_hs))
            tall_mult = 1.85
            min_tall_px = 24.0
            valley_ratio = 0.22
            min_ref_h = 12.0
        else:
            ref_h = float(min(band_hs))
            tall_mult = 1.95
            min_tall_px = 28.0
            valley_ratio = 0.20
            min_ref_h = 14.0
        if ref_h >= min_ref_h:
            split_bands: List[Tuple[int, int]] = []
            for sy, ey in merged_bands:
                if (ey - sy) >= max(min_tall_px, ref_h * tall_mult):
                    valley_y = _find_valley_split_y(ink_profile, sy, ey, max_valley_ratio=valley_ratio)
                    if valley_y is not None and (valley_y - sy) >= 5 and (ey - valley_y) >= 5:
                        split_bands.append((sy, valley_y))
                        split_bands.append((valley_y, ey))
                        continue
                split_bands.append((sy, ey))
            merged_bands = split_bands

    # Descarta eventuais faixas espúrias minúsculas (poeira/borda residual) mantendo linhas curtas reais
    if len(merged_bands) >= 3:
        band_inks = [int(np.count_nonzero(thresh[sy:ey, :])) for sy, ey in merged_bands]
        band_hs = [ey - sy for sy, ey in merged_bands]
        med_ink = float(np.median(band_inks))
        med_h = float(np.median(band_hs))
        filtered: List[Tuple[int, int]] = []
        for (sy, ey), b_ink, b_h in zip(merged_bands, band_inks, band_hs):
            if b_ink < max(8, int(round(med_ink * 0.03))) and b_h < max(5, int(round(med_h * 0.25))):
                continue
            filtered.append((sy, ey))
        if filtered:
            merged_bands = filtered

    visual_entries: List[Tuple[int, int, List[Tuple[int, int]]]] = []
    for sy, ey in merged_bands:
        segs = _measure_band_horizontal_segments(thresh[sy:ey, :], crop_w)
        visual_entries.append((sy, ey, segs))

    return (visual_entries, crop_h, crop_w, thresh)


def _extract_visual_bands_from_crop(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
) -> Tuple[List[Tuple[int, int, List[Tuple[int, int]]]], int, int]:
    """
    Detecta faixas verticais reais de tinta em crop_bgr após remoção de pautas finas
    e mede os segmentos horizontais de tinta de cada faixa.
    Retorna (lista de (sy, ey, horizontal_segments), crop_h, crop_w).
    """
    visual_entries, crop_h, crop_w, _ = _extract_visual_bands_with_mask(crop_bgr, bbox)
    return (visual_entries, crop_h, crop_w)


def _crop_rect_to_bbox(
    cx0: int,
    cy0: int,
    cx1: int,
    cy1: int,
    crop_w: int,
    crop_h: int,
    parent_bbox: BBox,
    h_pad_px: int = 2,
) -> BBox:
    """Converte um retângulo em pixels relativos ao crop para coordenadas absolutas dentro de parent_bbox."""
    px0, py0, px1, py1 = float(parent_bbox.x0), float(parent_bbox.y0), float(parent_bbox.x1), float(parent_bbox.y1)
    total_w = max(1.0, px1 - px0)
    total_h = max(1.0, py1 - py0)

    sx0 = max(0, cx0 - h_pad_px)
    sx1 = min(crop_w, cx1 + h_pad_px)
    if sx1 <= sx0:
        sx0, sx1 = 0, crop_w

    bx0 = px0 + (sx0 / float(max(1, crop_w))) * total_w
    bx1 = px0 + (sx1 / float(max(1, crop_w))) * total_w
    by0 = py0 + (cy0 / float(max(1, crop_h))) * total_h
    by1 = py0 + (cy1 / float(max(1, crop_h))) * total_h
    return _create_bbox(round(bx0, 2), round(by0, 2), round(bx1, 2), round(by1, 2))


def _place_words_in_visual_band(
    tokens: List[str],
    sy: int,
    ey: int,
    segments: List[Tuple[int, int]],
    thresh_mask: Optional[np.ndarray],
    crop_w: int,
    crop_h: int,
    parent_bbox: BBox,
    line_index: int,
    confidence: float = 88.0,
    source: str = "vlm_orphan",
) -> Tuple[List[OcrWord], BBox]:
    """
    Posiciona palavras dentro de uma faixa visual real utilizando os segmentos
    horizontais de tinta e, quando detectáveis, os agrupamentos reais de palavras
    separados por espaço em branco (snapping 2D à tinta).
    """
    if not tokens:
        fallback_box = _crop_rect_to_bbox(
            segments[0][0] if segments else 0,
            sy,
            segments[-1][1] if segments else crop_w,
            ey,
            crop_w,
            crop_h,
            parent_bbox,
        )
        return ([], fallback_box)

    if not segments:
        segments = [(0, max(1, crop_w))]

    # 1. Faixa com múltiplos segmentos horizontais (colunas / tabelas / chave-valor):
    # distribui tokens pelos segmentos reais de tinta sem flutuar sobre o espaço vazio entre colunas
    if len(segments) >= 2 and len(tokens) >= 2:
        seg_bboxes = [
            _crop_rect_to_bbox(seg_s, sy, seg_e, ey, crop_w, crop_h, parent_bbox)
            for seg_s, seg_e in segments
        ]
        distributed = _distribute_tokens_across_bands(tokens, seg_bboxes)
        all_words: List[OcrWord] = []
        seg_lookup = {id(sb): seg for sb, seg in zip(seg_bboxes, segments)}
        for sub_toks, sb in distributed:
            seg_pair = seg_lookup.get(id(sb))
            if seg_pair is not None:
                sub_words, _ = _place_words_in_visual_band(
                    tokens=sub_toks,
                    sy=sy,
                    ey=ey,
                    segments=[seg_pair],
                    thresh_mask=thresh_mask,
                    crop_w=crop_w,
                    crop_h=crop_h,
                    parent_bbox=parent_bbox,
                    line_index=line_index,
                    confidence=confidence,
                    source=source,
                )
                all_words.extend(sub_words)
            else:
                all_words.extend(
                    interpolate_words_in_bbox(
                        tokens=sub_toks,
                        target_bbox=sb,
                        confidence=confidence,
                        line_index=line_index,
                        source=source,
                    )
                )
        if all_words:
            lx0 = min(w.bbox.x0 for w in all_words)
            ly0 = min(w.bbox.y0 for w in all_words)
            lx1 = max(w.bbox.x1 for w in all_words)
            ly1 = max(w.bbox.y1 for w in all_words)
            return (all_words, _create_bbox(lx0, ly0, lx1, ly1))

    # Se há múltiplos segmentos mas apenas 1 palavra, seleciona o segmento dominante de tinta
    # para impedir que uma marca/ruído isolado na margem estique a caixa por toda a página
    if len(segments) >= 2 and len(tokens) == 1:
        if thresh_mask is not None and ey > sy:
            best_seg = max(
                segments,
                key=lambda sg: (int(np.count_nonzero(thresh_mask[sy:ey, sg[0] : sg[1]])), sg[1] - sg[0]),
            )
        else:
            best_seg = max(segments, key=lambda sg: sg[1] - sg[0])
        seg_s, seg_e = best_seg
    else:
        seg_s, seg_e = segments[0][0], segments[-1][1]
    seg_bbox = _crop_rect_to_bbox(seg_s, sy, seg_e, ey, crop_w, crop_h, parent_bbox)

    if len(tokens) == 1 or thresh_mask is None or seg_e <= seg_s + 4 or ey <= sy:
        words = interpolate_words_in_bbox(
            tokens=tokens,
            target_bbox=seg_bbox,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        return (words, seg_bbox)

    # 2. Segmento único com múltiplas palavras: tenta encaixar nos agrupamentos reais de tinta
    band_slice = thresh_mask[sy:ey, seg_s:seg_e]
    col_ink = np.sum(band_slice > 0, axis=0)
    active_cols = np.where(col_ink > 0)[0]
    if active_cols.size == 0:
        words = interpolate_words_in_bbox(
            tokens=tokens,
            target_bbox=seg_bbox,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        return (words, seg_bbox)

    bh = max(1, ey - sy)
    # Limiar de espaço entre palavras proporcional à altura da linha
    word_gap_px = max(3, int(round(bh * 0.22)))

    raw_clusters: List[Tuple[int, int, int]] = []  # (cs, ce, ink_px)
    c_start = int(active_cols[0])
    c_prev = c_start
    c_ink = int(col_ink[c_start])
    for col in active_cols[1:]:
        col_i = int(col)
        if col_i - c_prev > word_gap_px:
            raw_clusters.append((seg_s + c_start, seg_s + c_prev + 1, c_ink))
            c_start = col_i
            c_ink = int(col_ink[col_i])
        else:
            c_ink += int(col_ink[col_i])
        c_prev = col_i
    raw_clusters.append((seg_s + c_start, seg_s + c_prev + 1, c_ink))

    total_seg_ink = sum(c[2] for c in raw_clusters)
    if total_seg_ink >= 30 and len(raw_clusters) > 1:
        filtered_clusters = [(cs, ce) for cs, ce, px in raw_clusters if not (px <= 2 and (ce - cs) <= 2)]
        clusters: List[Tuple[int, int]] = filtered_clusters if filtered_clusters else [(cs, ce) for cs, ce, _ in raw_clusters]
    else:
        clusters = [(cs, ce) for cs, ce, _ in raw_clusters]

    n_tokens = len(tokens)

    # Quando há letras quebradas ou kerning amplo (len(clusters) > n_tokens), funde iterativamente
    # os pares adjacentes separados pelo menor vão horizontal até igualar n_tokens
    while len(clusters) > n_tokens and len(clusters) >= 2:
        best_i = min(
            range(len(clusters) - 1),
            key=lambda idx: clusters[idx + 1][0] - clusters[idx][1],
        )
        clusters[best_i : best_i + 2] = [(clusters[best_i][0], clusters[best_i + 1][1])]

    n_clusters = len(clusters)

    if n_clusters == n_tokens:
        # Verifica plausibilidade proporcional entre larguras dos clusters e pesos tipográficos
        c_widths = [max(1.0, float(ce - cs)) for cs, ce in clusters]
        t_weights = [_token_visual_weight(tok) for tok in tokens]
        sum_cw = sum(c_widths)
        sum_tw = sum(t_weights)
        plausible = True
        for cw, tw in zip(c_widths, t_weights):
            c_share = cw / sum_cw
            t_share = tw / sum_tw
            ratio = max(c_share, 1e-4) / max(t_share, 1e-4)
            if cw < 2.0 or ratio > 4.5 or ratio < (1.0 / 4.5):
                plausible = False
                break
        if plausible:
            snapped_words: List[OcrWord] = []
            for tok, (cs, ce) in zip(tokens, clusters):
                wb = _crop_rect_to_bbox(cs, sy, ce, ey, crop_w, crop_h, parent_bbox, h_pad_px=1)
                snapped_words.append(
                    _create_ocr_word(
                        text=tok,
                        bbox=wb,
                        confidence=confidence,
                        line_index=line_index,
                        source=source,
                    )
                )
            lx0 = min(w.bbox.x0 for w in snapped_words)
            ly0 = min(w.bbox.y0 for w in snapped_words)
            lx1 = max(w.bbox.x1 for w in snapped_words)
            ly1 = max(w.bbox.y1 for w in snapped_words)
            return (snapped_words, _create_bbox(lx0, ly0, lx1, ly1))

    elif 1 < n_clusters < n_tokens:
        # Há menos clusters que palavras (ex.: escrita cursiva com palavras ligadas):
        # respeita os espaços reais detectados e interpola proporcionalmente dentro de cada grupo
        cluster_bboxes = [
            _crop_rect_to_bbox(cs, sy, ce, ey, crop_w, crop_h, parent_bbox, h_pad_px=1)
            for cs, ce in clusters
        ]
        distributed = _distribute_tokens_across_bands(tokens, cluster_bboxes)
        grouped_words: List[OcrWord] = []
        for sub_toks, cb in distributed:
            grouped_words.extend(
                interpolate_words_in_bbox(
                    tokens=sub_toks,
                    target_bbox=cb,
                    confidence=confidence,
                    line_index=line_index,
                    source=source,
                )
            )
        if grouped_words:
            lx0 = min(w.bbox.x0 for w in grouped_words)
            ly0 = min(w.bbox.y0 for w in grouped_words)
            lx1 = max(w.bbox.x1 for w in grouped_words)
            ly1 = max(w.bbox.y1 for w in grouped_words)
            return (grouped_words, _create_bbox(lx0, ly0, lx1, ly1))

    words = interpolate_words_in_bbox(
        tokens=tokens,
        target_bbox=seg_bbox,
        confidence=confidence,
        line_index=line_index,
        source=source,
    )
    return (words, seg_bbox)


def _reconcile_visual_bands_to_count(
    visual_entries: List[Tuple[int, int, List[Tuple[int, int]]]],
    n_lines: int,
    ink_profile: Optional[np.ndarray] = None,
    thresh_mask: Optional[np.ndarray] = None,
    crop_w: int = 0,
) -> List[Tuple[int, int, int, int, List[Tuple[int, int]]]]:
    """
    Reconcilia a lista de faixas visuais detectadas com a quantidade alvo n_lines:
    - Expande faixas multicoluna quando há déficit de faixas.
    - Funde pares verticalmente mais próximos quando há excesso de faixas.
    - Subdivide a faixa mais alta no vale de mínima tinta (fallback no ponto médio),
      recalculando os limites horizontais reais de cada subfaixa quando thresh_mask está disponível.
    """
    reconciled: List[Tuple[int, int, int, int, List[Tuple[int, int]]]] = [
        (sy, ey, segs[0][0], segs[-1][1], segs)
        for sy, ey, segs in visual_entries
    ]

    if len(reconciled) < n_lines:
        expanded: List[Tuple[int, int, int, int, List[Tuple[int, int]]]] = []
        remaining_deficit = n_lines - len(reconciled)
        for sy, ey, cx0, cx1, segs in reconciled:
            if remaining_deficit > 0 and len(segs) >= 2:
                for seg_s, seg_e in segs:
                    expanded.append((sy, ey, seg_s, seg_e, [(seg_s, seg_e)]))
                remaining_deficit -= (len(segs) - 1)
            else:
                expanded.append((sy, ey, cx0, cx1, segs))
        reconciled = expanded

    while len(reconciled) > n_lines and len(reconciled) >= 2:
        best_idx = 0
        best_gap = float("inf")
        for idx in range(len(reconciled) - 1):
            gap = reconciled[idx + 1][0] - reconciled[idx][1]
            if gap < best_gap:
                best_gap = gap
                best_idx = idx
        a = reconciled[best_idx]
        b = reconciled[best_idx + 1]
        nsy, ney = min(a[0], b[0]), max(a[1], b[1])
        if thresh_mask is not None and crop_w > 0 and ney > nsy:
            m_segs = _measure_band_horizontal_segments(thresh_mask[nsy:ney, :], crop_w)
            ncx0, ncx1 = m_segs[0][0], m_segs[-1][1]
        else:
            ncx0, ncx1 = min(a[2], b[2]), max(a[3], b[3])
            m_segs = [(ncx0, ncx1)]
        merged_item = (nsy, ney, ncx0, ncx1, m_segs)
        reconciled[best_idx : best_idx + 2] = [merged_item]

    while len(reconciled) < n_lines:
        tallest_idx = max(
            range(len(reconciled)),
            key=lambda idx: reconciled[idx][1] - reconciled[idx][0],
        )
        sy, ey, cx0, cx1, segs = reconciled[tallest_idx]
        if (ey - sy) < 4:
            break
        valley_y = _find_valley_split_y(ink_profile, sy, ey, max_valley_ratio=0.55) if ink_profile is not None else None
        mid = valley_y if (valley_y is not None and sy < valley_y < ey) else ((sy + ey) // 2)
        if thresh_mask is not None and crop_w > 0:
            top_segs = _measure_band_horizontal_segments(thresh_mask[sy:mid, :], crop_w)
            bot_segs = _measure_band_horizontal_segments(thresh_mask[mid:ey, :], crop_w)
            top_item = (sy, mid, top_segs[0][0], top_segs[-1][1], top_segs)
            bot_item = (mid, ey, bot_segs[0][0], bot_segs[-1][1], bot_segs)
        else:
            top_item = (sy, mid, cx0, cx1, segs)
            bot_item = (mid, ey, cx0, cx1, segs)
        reconciled[tallest_idx : tallest_idx + 1] = [top_item, bot_item]

    return reconciled


def detect_horizontal_text_bands(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
    num_expected_lines: int,
) -> List[BBox]:
    """
    Detecta as faixas horizontais de texto em uma região do documento:
    - Remove pautas horizontais finas e bordas antes do perfil de projeção.
    - Mede a extensão horizontal real [band_x0, band_x1] de cada faixa de tinta para que
      linhas curtas não sejam esticadas até as margens extremas da página/bloco.
    - Reconcilia a quantidade de faixas com num_expected_lines (dividindo colunas horizontais
      quando existirem antes de subdividir faixas altas no vale de mínima tinta) e só recorre
      à divisão uniforme se crop_bgr for None ou não houver tinta detectável.
    """
    n_lines = max(1, num_expected_lines)
    x0, y0, x1, y1 = float(bbox.x0), float(bbox.y0), float(bbox.x1), float(bbox.y1)
    total_h = max(1.0, y1 - y0)

    def _uniform_bands() -> List[BBox]:
        """Divisão geométrica uniforme de fallback."""
        bands: List[BBox] = []
        slot_h = total_h / n_lines
        pad = slot_h * 0.10  # 10% de padding vertical
        for k in range(n_lines):
            by0 = y0 + k * slot_h + pad
            by1 = y0 + (k + 1) * slot_h - pad
            if by1 <= by0:
                by0 = y0 + k * slot_h
                by1 = y0 + (k + 1) * slot_h
            bands.append(_create_bbox(x0, round(by0, 2), x1, round(by1, 2)))
        return bands

    try:
        visual_entries, crop_h, crop_w, thresh = _extract_visual_bands_with_mask(crop_bgr, bbox)
        if visual_entries and crop_h > 0 and crop_w > 0:
            ink_profile = np.sum(thresh > 0, axis=1) if thresh is not None else None
            reconciled = _reconcile_visual_bands_to_count(
                visual_entries, n_lines, ink_profile=ink_profile, thresh_mask=thresh, crop_w=crop_w
            )
            if len(reconciled) == n_lines:
                return [
                    _crop_rect_to_bbox(cx0, sy, cx1, ey, crop_w, crop_h, bbox)
                    for sy, ey, cx0, cx1, _ in reconciled
                ]

    except Exception as e:
        logger.debug(f"Falha na detecção morfológica de faixas de texto: {e}")

    # Fallback determinístico uniforme
    return _uniform_bands()


def _distribute_tokens_across_bands(
    tokens: List[str],
    sub_bands: List[BBox],
) -> List[Tuple[List[str], BBox]]:
    """
    Reparte os tokens de uma linha lógica longa em k faixas visuais físicas proporcionais
    à largura real de tinta de cada faixa, preservando a ordem natural das palavras.
    """
    if not tokens or not sub_bands:
        return []
    k = len(sub_bands)
    if k == 1 or len(tokens) <= 1:
        return [(tokens, sub_bands[0])]

    widths = [max(1.0, float(b.width)) for b in sub_bands]
    total_w = sum(widths)
    tok_weights = [_token_visual_weight(t) + 0.65 for t in tokens]
    total_chars = sum(tok_weights)

    assigned: List[Tuple[List[str], BBox]] = []
    tok_idx = 0
    cum_target = 0.0
    cum_chars = 0.0

    for b_i, band in enumerate(sub_bands):
        remaining_bands = k - b_i
        remaining_toks = len(tokens) - tok_idx
        if remaining_toks <= 0:
            break
        if b_i == k - 1 or remaining_toks <= remaining_bands:
            take = remaining_toks if b_i == k - 1 else 1
            assigned.append((tokens[tok_idx : tok_idx + take], band))
            tok_idx += take
            continue

        cum_target += (widths[b_i] / total_w) * total_chars
        chunk: List[str] = []
        # Garante ao menos 1 token para esta faixa e reserva ao menos 1 para cada faixa restante
        while tok_idx < len(tokens) - (remaining_bands - 1):
            w_tok = tok_weights[tok_idx]
            if not chunk or (cum_chars + w_tok * 0.55) <= cum_target:
                chunk.append(tokens[tok_idx])
                cum_chars += w_tok
                tok_idx += 1
            else:
                break
        if chunk:
            assigned.append((chunk, band))

    return assigned


def _align_orphan_block(
    bbox: BBox,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
) -> List[OcrLine]:
    """
    Estrutura linhas e palavras para blocos órfãos (ex.: manuscritos, carimbos)
    ou blocos de baixa confiança:
    - Detecta faixas visuais reais em crop_bgr (com normalização de fundo, remoção de pautas,
      fusão de diacríticos e segmentos horizontais de tinta por linha).
    - Quando o VLM retorna parágrafos longos em menos linhas lógicas que as faixas físicas
      detectadas, distribui proporcionalmente os tokens pelas faixas reais sem fundir linhas.
    - Posiciona palavras com snapping 2D aos agrupamentos reais de tinta (ou interpolação
      tipográfica proporcional) limitando a altura individual a no máximo 90.0 px.
    """
    vlm_text = unwrap_markdown_fences(vlm_text or "", strip_inline_code_blocks=False)
    if not vlm_text:
        return []

    raw_lines = [
        cleaned_ln
        for ln in vlm_text.splitlines()
        if ln.strip() and not _is_markdown_separator_line(ln)
        for cleaned_ln in (_clean_markdown_line_for_ocr(ln),)
        if cleaned_ln
    ]
    if not raw_lines:
        return []

    visual_entries, crop_h, crop_w, thresh_mask = _extract_visual_bands_with_mask(crop_bgr, bbox)
    ink_profile = np.sum(thresh_mask > 0, axis=1) if thresh_mask is not None else None

    # Cada item visual: (tokens, sy, ey, segments) ou fallback (tokens, None, None, None, line_bbox)
    visual_assignments: List[Tuple[List[str], Optional[int], Optional[int], Optional[List[Tuple[int, int]]], Optional[BBox]]] = []

    if visual_entries and crop_h > 0 and crop_w > 0 and len(visual_entries) > len(raw_lines):
        visual_rects: List[Tuple[int, int, int, int, List[Tuple[int, int]]]] = [
            (sy, ey, segs[0][0], segs[-1][1], segs)
            for sy, ey, segs in visual_entries
        ]
        n_raw = len(raw_lines)
        toks_per_line = [ln.split() for ln in raw_lines]
        char_lens = [float(max(1, len(ln))) for ln in raw_lines]
        alloc = [1] * n_raw
        med_line_chars = float(np.median(char_lens)) if n_raw >= 2 else 0.0

        # Expande apenas linhas lógicas longas que de fato comportam quebra em múltiplas faixas físicas
        while sum(alloc) < len(visual_rects):
            best_i = -1
            best_density = 0.0
            for idx in range(n_raw):
                n_toks = len(toks_per_line[idx])
                if n_toks < alloc[idx] + 1:
                    continue
                density = char_lens[idx] / float(alloc[idx])
                min_needed = max(22.0, med_line_chars * 1.45) if (n_raw >= 2 and med_line_chars >= 18.0) else 22.0
                if density >= min_needed and n_toks >= (alloc[idx] + 1) * 2 and density > best_density:
                    best_density = density
                    best_i = idx
            if best_i < 0:
                break
            alloc[best_i] += 1

        # Se ainda sobrarem faixas visuais além do total alocado, funde apenas as de menor gap
        target_total = sum(alloc)
        while len(visual_rects) > target_total and len(visual_rects) >= 2:
            best_idx = 0
            best_gap = float("inf")
            for idx in range(len(visual_rects) - 1):
                gap = visual_rects[idx + 1][0] - visual_rects[idx][1]
                if gap < best_gap:
                    best_gap = gap
                    best_idx = idx
            a = visual_rects[best_idx]
            b = visual_rects[best_idx + 1]
            visual_rects[best_idx : best_idx + 2] = [
                (
                    min(a[0], b[0]),
                    max(a[1], b[1]),
                    min(a[2], b[2]),
                    max(a[3], b[3]),
                    [(min(a[2], b[2]), max(a[3], b[3]))],
                )
            ]

        visual_bboxes = [
            _crop_rect_to_bbox(cx0, sy, cx1, ey, crop_w, crop_h, bbox)
            for sy, ey, cx0, cx1, _ in visual_rects
        ]

        vb_cursor = 0
        for idx, tokens in enumerate(toks_per_line):
            k_bands = alloc[idx]
            sub_rects = visual_rects[vb_cursor : vb_cursor + k_bands]
            sub_bboxes = visual_bboxes[vb_cursor : vb_cursor + k_bands]
            vb_cursor += k_bands
            if not sub_bboxes and visual_bboxes:
                sub_bboxes = [visual_bboxes[-1]]
                sub_rects = [visual_rects[-1]]
            dist = _distribute_tokens_across_bands(tokens, sub_bboxes)
            rect_lookup = {id(sb): sr for sb, sr in zip(sub_bboxes, sub_rects)}
            for chunk_toks, sb in dist:
                sr = rect_lookup.get(id(sb))
                if sr is not None:
                    visual_assignments.append((chunk_toks, sr[0], sr[1], sr[4], sb))
                else:
                    visual_assignments.append((chunk_toks, None, None, None, sb))
    elif visual_entries and crop_h > 0 and crop_w > 0:
        # len(visual_entries) <= len(raw_lines): reconcilia usando colunas e vales de tinta
        reconciled = _reconcile_visual_bands_to_count(
            visual_entries, len(raw_lines), ink_profile=ink_profile, thresh_mask=thresh_mask, crop_w=crop_w
        )
        for idx, line_str in enumerate(raw_lines):
            rec = reconciled[idx] if idx < len(reconciled) else reconciled[-1]
            sy, ey, cx0, cx1, segs = rec
            lb = _crop_rect_to_bbox(cx0, sy, cx1, ey, crop_w, crop_h, bbox)
            visual_assignments.append((line_str.split(), sy, ey, segs, lb))
    else:
        # Sem imagem (crop_bgr=None) ou sem tinta detectável: fallback geométrico uniforme
        if bbox.height > 60.0:
            words_per_line = max(5, min(22, int(np.ceil(bbox.width / 100.0))))
            partitioned: List[str] = []
            for line_str in raw_lines:
                line_tokens = line_str.split()
                if len(line_tokens) > int(words_per_line * 1.5):
                    for i in range(0, len(line_tokens), words_per_line):
                        chunk = " ".join(line_tokens[i : i + words_per_line])
                        if chunk:
                            partitioned.append(chunk)
                else:
                    partitioned.append(line_str)
            raw_lines = partitioned

        bands = detect_horizontal_text_bands(None, bbox, len(raw_lines))
        for idx, line_str in enumerate(raw_lines):
            line_bbox = bands[idx] if idx < len(bands) else bands[-1]
            visual_assignments.append((line_str.split(), None, None, None, line_bbox))

    ocr_lines: List[OcrLine] = []
    for idx, (words_tokens, sy, ey, segs, fallback_bbox) in enumerate(visual_assignments):
        line_bbox = fallback_bbox if fallback_bbox is not None else bbox
        if words_tokens:
            if sy is not None and ey is not None and segs is not None and crop_w > 0 and crop_h > 0:
                words, line_bbox = _place_words_in_visual_band(
                    tokens=words_tokens,
                    sy=sy,
                    ey=ey,
                    segments=segs,
                    thresh_mask=thresh_mask,
                    crop_w=crop_w,
                    crop_h=crop_h,
                    parent_bbox=bbox,
                    line_index=idx,
                    confidence=88.0,
                    source="vlm_orphan",
                )
            else:
                words = interpolate_words_in_bbox(
                    tokens=words_tokens,
                    target_bbox=line_bbox,
                    confidence=88.0,
                    line_index=idx,
                    source="vlm_orphan",
                )
            # Limita a altura das palavras individuais (word_h <= 90.0 px) centralizadas na faixa da linha
            for w_i, w in enumerate(words):
                if hasattr(w, "word_index"):
                    w.word_index = w_i
                w_h = w.bbox.height
                if w_h > 90.0:
                    mid_y = (w.bbox.y0 + w.bbox.y1) / 2.0
                    w.bbox = _create_bbox(
                        w.bbox.x0,
                        round(mid_y - 45.0, 2),
                        w.bbox.x1,
                        round(mid_y + 45.0, 2),
                    )
        else:
            words = []

        # Ajusta também a altura da caixa da linha se superior a 90.0 px
        line_h = line_bbox.height
        if line_h > 90.0:
            mid_y = (line_bbox.y0 + line_bbox.y1) / 2.0
            line_bbox = _create_bbox(
                line_bbox.x0,
                round(mid_y - 45.0, 2),
                line_bbox.x1,
                round(mid_y + 45.0, 2),
            )

        line = _create_ocr_line(words=words, bbox=line_bbox, line_index=idx)
        ocr_lines.append(line)

    return ocr_lines


def layout_orphan_block_lines(
    bbox: BBox,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
) -> List[OcrLine]:
    """
    Estrutura linhas e palavras para blocos órfãos (compatibilidade retroativa).
    Delega para _align_orphan_block.
    """
    return _align_orphan_block(bbox=bbox, vlm_text=vlm_text, crop_bgr=crop_bgr)


def align_vlm_to_tesseract_block(block: OcrBlock, vlm_text: str) -> List[OcrLine]:
    """
    Casa a transcrição textual de alta qualidade do VLM com a geometria de palavras do Tesseract:
    - Se o bloco for órfão (sem palavras no Tesseract), delega para layout_orphan_block_lines.
    - Executa casamento difflib.SequenceMatcher entre tokens normalizados.
    - Trata tags de alinhamento:
        * 'equal': preserva bbox do Tesseract e usa texto/acentuação do VLM.
        * 'replace' 1:1: preserva bbox e line_index de cada palavra original.
        * 'replace' N:M: calcula união de caixas e interpola proporcionalmente por caractere.
        * 'insert': calcula caixa âncora adjacente e interpola novos tokens.
        * 'delete': descarta artefatos e ruídos espúrios do Tesseract.
    - Reagrupa o resultado final por line_index em instâncias de OcrLine com BBox recalculada.
    """
    tess_words: List[OcrWord] = list(getattr(block, "words", []))

    # Caso órfão: bloco sem palavras extraídas previamente pelo Tesseract
    if not tess_words:
        return layout_orphan_block_lines(block.bbox, vlm_text)

    vlm_tokens = tokenize_vlm_text(vlm_text)
    if not vlm_tokens:
        # Se o VLM retornou texto vazio, preserva as linhas originais do bloco Tesseract
        return list(getattr(block, "lines", []))

    # Normalização de tokens para alinhamento estrutural robusto
    norm_tess = [normalize_token_for_match(w.text) for w in tess_words]
    norm_vlm = [normalize_token_for_match(t) for t in vlm_tokens]

    matcher = difflib.SequenceMatcher(None, norm_tess, norm_vlm, autojunk=False)
    opcodes = matcher.get_opcodes()

    result_words: List[OcrWord] = []

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            # Casamento 1:1 exato: mantém caixa do Tesseract e atualiza com grafia e acentuação do VLM
            for k in range(i2 - i1):
                tw = tess_words[i1 + k]
                vlm_tok = vlm_tokens[j1 + k]
                conf = max(float(getattr(tw, "confidence", 90.0)), 92.0)
                word = _create_ocr_word(
                    text=vlm_tok,
                    bbox=tw.bbox,
                    confidence=conf,
                    line_index=getattr(tw, "line_index", 0),
                    source="vlm_aligned",
                )
                result_words.append(word)

        elif tag == "replace":
            sub_tess = tess_words[i1:i2]
            sub_vlm = vlm_tokens[j1:j2]

            if (i2 - i1) == (j2 - j1):
                # Verifica se em substituição N:N (N >= 2) na mesma linha houve inversão severa de comprimentos
                use_union_interp = False
                if (i2 - i1) >= 2:
                    line_ids = {getattr(tw, "line_index", 0) for tw in sub_tess}
                    if len(line_ids) == 1:
                        t_w = [_token_visual_weight(tw.text) for tw in sub_tess]
                        v_w = [_token_visual_weight(vt) for vt in sub_vlm]
                        sum_tw = max(1e-6, sum(t_w))
                        sum_vw = max(1e-6, sum(v_w))
                        max_div = max(
                            max(tw_i / sum_tw, 1e-4) / max(vw_i / sum_vw, 1e-4)
                            if (tw_i / sum_tw) >= (vw_i / sum_vw)
                            else max(vw_i / sum_vw, 1e-4) / max(tw_i / sum_tw, 1e-4)
                            for tw_i, vw_i in zip(t_w, v_w)
                        )
                        if max_div > 2.8:
                            use_union_interp = True

                if use_union_interp:
                    l_idx = getattr(sub_tess[0], "line_index", 0)
                    union_bbox = _create_bbox(
                        min(w.bbox.x0 for w in sub_tess),
                        min(w.bbox.y0 for w in sub_tess),
                        max(w.bbox.x1 for w in sub_tess),
                        max(w.bbox.y1 for w in sub_tess),
                    )
                    result_words.extend(
                        interpolate_words_in_bbox(
                            tokens=sub_vlm,
                            target_bbox=union_bbox,
                            confidence=90.0,
                            line_index=l_idx,
                            source="vlm_aligned",
                        )
                    )
                else:
                    # Substituição 1:1 (ou N:N proporcional): cada palavra do VLM recebe exatamente a caixa e linha do Tesseract
                    for k in range(i2 - i1):
                        tw = sub_tess[k]
                        vlm_tok = sub_vlm[k]
                        conf = max(float(getattr(tw, "confidence", 85.0)), 90.0)
                        word = _create_ocr_word(
                            text=vlm_tok,
                            bbox=tw.bbox,
                            confidence=conf,
                            line_index=getattr(tw, "line_index", 0),
                            source="vlm_aligned",
                        )
                        result_words.append(word)
            else:
                # Substituição N:M (diferente quantidade de tokens)
                lines_map: Dict[int, List[OcrWord]] = {}
                for tw in sub_tess:
                    l_idx = getattr(tw, "line_index", 0)
                    lines_map.setdefault(l_idx, []).append(tw)

                if len(lines_map) == 1:
                    # Todas as palavras substituídas pertencem à mesma linha física
                    l_idx = next(iter(lines_map.keys()))
                    union_x0 = min(w.bbox.x0 for w in sub_tess)
                    union_y0 = min(w.bbox.y0 for w in sub_tess)
                    union_x1 = max(w.bbox.x1 for w in sub_tess)
                    union_y1 = max(w.bbox.y1 for w in sub_tess)
                    union_bbox = _create_bbox(union_x0, union_y0, union_x1, union_y1)

                    interp = interpolate_words_in_bbox(
                        tokens=sub_vlm,
                        target_bbox=union_bbox,
                        confidence=90.0,
                        line_index=l_idx,
                        source="vlm_aligned",
                    )
                    result_words.extend(interp)
                else:
                    # Múltiplas linhas do bloco abrangidas pela substituição N:M
                    line_items = list(lines_map.items())
                    line_bboxes = []
                    for _, words_in_l in line_items:
                        lx0 = min(w.bbox.x0 for w in words_in_l)
                        ly0 = min(w.bbox.y0 for w in words_in_l)
                        lx1 = max(w.bbox.x1 for w in words_in_l)
                        ly1 = max(w.bbox.y1 for w in words_in_l)
                        line_bboxes.append(_create_bbox(lx0, ly0, lx1, ly1))

                    total_m = len(sub_vlm)
                    n_lines_count = len(line_items)
                    widths = [max(1.0, b.x1 - b.x0) for b in line_bboxes]
                    sum_w = max(1.0, sum(widths))
                    char_counts = [
                        max(1.0, float(sum(_token_visual_weight(w.text) for w in words_in_l)))
                        for _, words_in_l in line_items
                    ]
                    sum_chars = max(1.0, sum(char_counts))
                    weights = [
                        0.70 * (char_counts[idx] / sum_chars) + 0.30 * (widths[idx] / sum_w)
                        for idx in range(n_lines_count)
                    ]

                    # Reparte tokens por peso tipográfico acumulado proporcional à densidade de cada linha
                    tok_weights = [_token_visual_weight(t) + 0.65 for t in sub_vlm]
                    total_vlm_w = sum(tok_weights)
                    vlm_idx = 0
                    cum_target = 0.0
                    cum_w = 0.0
                    for l_i, (l_idx, _) in enumerate(line_items):
                        remaining_lines = n_lines_count - l_i
                        remaining_toks = total_m - vlm_idx
                        if remaining_toks <= 0:
                            break
                        if l_i == n_lines_count - 1 or remaining_toks <= remaining_lines:
                            take = remaining_toks if l_i == n_lines_count - 1 else 1
                            toks_for_l = sub_vlm[vlm_idx : vlm_idx + take]
                            vlm_idx += take
                        else:
                            cum_target += weights[l_i] * total_vlm_w
                            toks_for_l = []
                            while vlm_idx < total_m - (remaining_lines - 1):
                                wt = tok_weights[vlm_idx]
                                if not toks_for_l or (cum_w + wt * 0.55) <= cum_target:
                                    toks_for_l.append(sub_vlm[vlm_idx])
                                    cum_w += wt
                                    vlm_idx += 1
                                else:
                                    break
                        if toks_for_l:
                            interp = interpolate_words_in_bbox(
                                tokens=toks_for_l,
                                target_bbox=line_bboxes[l_i],
                                confidence=90.0,
                                line_index=l_idx,
                                source="vlm_aligned",
                            )
                            result_words.extend(interp)

        elif tag == "insert":
            # Inserção de tokens gerados pelo VLM inexistentes no Tesseract
            insert_vlm = vlm_tokens[j1:j2]
            if not insert_vlm:
                continue

            prev_word = tess_words[i1 - 1] if i1 > 0 else None
            next_word = tess_words[i1] if i1 < len(tess_words) else None

            # Determinação da caixa âncora vizinha
            if (
                prev_word is not None
                and next_word is not None
                and getattr(prev_word, "line_index", 0)
                == getattr(next_word, "line_index", 0)
            ):
                target_l_idx = getattr(prev_word, "line_index", 0)
                ax0 = float(prev_word.bbox.x1)
                ax1 = float(next_word.bbox.x0)
                ay0 = min(float(prev_word.bbox.y0), float(next_word.bbox.y0))
                ay1 = max(float(prev_word.bbox.y1), float(next_word.bbox.y1))
                if ax1 <= ax0 + 2.0:
                    prev_w = max(1.0, float(prev_word.bbox.x1) - float(prev_word.bbox.x0))
                    next_w = max(1.0, float(next_word.bbox.x1) - float(next_word.bbox.x0))
                    mid_x = (ax0 + ax1) / 2.0
                    min_left = max(float(block.bbox.x0), float(prev_word.bbox.x0) + 0.75 * prev_w)
                    max_right = min(float(block.bbox.x1), float(next_word.bbox.x1) - 0.75 * next_w)
                    ax0 = max(min_left, mid_x - 10.0)
                    ax1 = min(max_right, mid_x + 10.0)
                    if ax1 <= ax0 + 2.0:
                        ax0 = max(float(block.bbox.x0), mid_x - 1.5)
                        ax1 = min(float(block.bbox.x1), ax0 + 3.0)
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            elif prev_word is not None:
                target_l_idx = getattr(prev_word, "line_index", 0)
                ay0 = float(prev_word.bbox.y0)
                ay1 = float(prev_word.bbox.y1)
                actual_pw = max(1.0, float(prev_word.bbox.x1) - float(prev_word.bbox.x0))
                pw = max(10.0, actual_pw)
                ax0 = float(prev_word.bbox.x1)
                ax1 = min(float(block.bbox.x1), ax0 + pw * len(insert_vlm))
                if ax1 <= ax0 + 2.0:
                    ax0 = max(max(0.0, float(block.bbox.x0)), float(prev_word.bbox.x0) + 0.65 * actual_pw)
                    ax1 = max(ax0 + 2.0, min(float(block.bbox.x1), ax0 + pw * len(insert_vlm)))
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            elif next_word is not None:
                target_l_idx = getattr(next_word, "line_index", 0)
                ay0 = float(next_word.bbox.y0)
                ay1 = float(next_word.bbox.y1)
                actual_nw = max(1.0, float(next_word.bbox.x1) - float(next_word.bbox.x0))
                nw = max(10.0, actual_nw)
                ax1 = float(next_word.bbox.x0)
                ax0 = max(max(0.0, float(block.bbox.x0)), ax1 - nw * len(insert_vlm))
                if ax0 >= ax1 - 2.0:
                    ax1 = min(float(block.bbox.x1), float(next_word.bbox.x1) - 0.65 * actual_nw)
                    ax0 = max(max(0.0, float(block.bbox.x0)), min(ax1 - 2.0, ax1 - nw * len(insert_vlm)))
                    ax1 = max(ax0 + 2.0, ax1)
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            else:
                target_l_idx = 0
                anchor_bbox = block.bbox

            interp = interpolate_words_in_bbox(
                tokens=insert_vlm,
                target_bbox=anchor_bbox,
                confidence=88.0,
                line_index=target_l_idx,
                source="vlm_interpolated",
            )
            result_words.extend(interp)

        elif tag == "delete":
            # Descarta palavras do Tesseract consideradas ruído espúrio
            continue

    if not result_words:
        return []

    # Reagrupamento das palavras geradas por line_index
    grouped_lines: Dict[int, List[OcrWord]] = {}
    for w in result_words:
        l_idx = getattr(w, "line_index", 0)
        grouped_lines.setdefault(l_idx, []).append(w)

    reconstructed_lines: List[OcrLine] = []
    for l_idx in sorted(grouped_lines.keys()):
        words_in_line = grouped_lines[l_idx]
        # Ordena as palavras da linha da esquerda para a direita (x0 ascendente)
        words_in_line.sort(key=lambda w: w.bbox.x0)

        # Normaliza outliers extremos de altura (ex.: caixa de 3px de pontuação ou artefato de 90px)
        # mantendo intactas palavras com altura consistente na linha
        if len(words_in_line) >= 3:
            hs = sorted(w.bbox.height for w in words_in_line if w.bbox.height > 0.0)
            if hs:
                med_h = float(hs[len(hs) // 2])
                if med_h >= 6.0:
                    normal_words = [
                        w for w in words_in_line
                        if (0.35 * med_h) <= w.bbox.height <= (2.2 * med_h)
                    ]
                    if normal_words:
                        med_y0 = float(np.median([w.bbox.y0 for w in normal_words]))
                        med_y1 = float(np.median([w.bbox.y1 for w in normal_words]))
                        for w in words_in_line:
                            wh = w.bbox.height
                            if wh < (0.35 * med_h) or wh > (2.2 * med_h):
                                w.bbox = _create_bbox(w.bbox.x0, round(med_y0, 2), w.bbox.x1, round(med_y1, 2))

        for w_i, w in enumerate(words_in_line):
            if hasattr(w, "word_index"):
                w.word_index = w_i
            if hasattr(w, "line_index"):
                w.line_index = l_idx
        lx0 = min(w.bbox.x0 for w in words_in_line)
        ly0 = min(w.bbox.y0 for w in words_in_line)
        lx1 = max(w.bbox.x1 for w in words_in_line)
        ly1 = max(w.bbox.y1 for w in words_in_line)
        line_box = _create_bbox(lx0, ly0, lx1, ly1)
        line = _create_ocr_line(words=words_in_line, bbox=line_box, line_index=l_idx)
        reconstructed_lines.append(line)

    return reconstructed_lines


def validate_and_align(
    block: OcrBlock,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
    trust_vlm: bool = False,
) -> Tuple[bool, List[OcrLine], str]:
    """
    Valida e alinha a transcrição visual com a geometria do bloco:
    - Se o bloco for órfão ou manuscrito/assinatura: valida contra vazio/ilegível/recusas,
      trunca laços degenerados e posiciona via _align_orphan_block, evitando que rascunhos
      espúrios do Tesseract descartem ou comprimam o texto do VLM.
    - Caso contrário, avalia pelas guardas anti-alucinação (com trust_vlm em modo ACCURATE)
      e alinha via align_vlm_to_tesseract_block (ou _align_orphan_block quando trust_vlm=True
      e a leitura prévia do Tesseract era severamente incompleta/divergente).
    Retorna tupla: (accepted: bool, lines: List[OcrLine], decision: str).
    """
    label = getattr(block, "label", "impresso")
    is_orphan_cond = (
        getattr(block, "is_orphan", False)
        or not getattr(block, "words", [])
    )
    is_handwritten = label in ("manuscrito", "assinatura", "handwriting", "signature")

    if is_orphan_cond or is_handwritten:
        guard = evaluate_vlm_block_transcription(block, vlm_text, trust_vlm=True)
        if not guard.accepted:
            return (False, list(getattr(block, "lines", [])), guard.reason)
        lines = _align_orphan_block(bbox=block.bbox, vlm_text=guard.final_text, crop_bgr=crop_bgr)
        return (True, lines, guard.reason)

    # Blocos padrão avaliados contra as guardas completas (respeitando trust_vlm no modo ACCURATE)
    guard = evaluate_vlm_block_transcription(block, vlm_text, trust_vlm=trust_vlm)
    if guard.accepted:
        if trust_vlm and (
            guard.similarity < 0.35
            or guard.length_ratio > 2.2
            or guard.length_ratio < 0.45
        ):
            lines = _align_orphan_block(bbox=block.bbox, vlm_text=guard.final_text, crop_bgr=crop_bgr)
        else:
            lines = align_vlm_to_tesseract_block(block, guard.final_text)
        return (True, lines, guard.reason)
    else:
        return (False, list(getattr(block, "lines", [])), guard.reason)


def _is_solid_printed_anchor(block: OcrBlock) -> bool:
    """Identifica blocos impressos confiáveis do Tesseract aptos a atuar como âncoras espaciais."""
    if getattr(block, "is_orphan", False) or getattr(block, "label", "impresso") != "impresso":
        return False
    words = list(getattr(block, "words", []))
    if len(words) < 3:
        return False
    mean_conf = float(getattr(block, "mean_confidence", 0.0))
    if mean_conf < 80.0:
        return False
    low_ratio = (
        float(block.low_confidence_word_ratio(65.0))
        if hasattr(block, "low_confidence_word_ratio")
        else 0.0
    )
    if low_ratio > 0.20:
        return False
    solid_words = sum(
        1
        for w in words
        if float(getattr(w, "confidence", 0.0)) >= 80.0
        and len(re.sub(r"\W+", "", str(getattr(w, "text", "")))) >= 3
    )
    return solid_words >= 3


def _is_solid_printed_line(line: OcrLine) -> bool:
    """
    Identifica linhas impressas confiáveis do Tesseract (inclusive títulos/rótulos curtos
    de 1-2 palavras) aptas a atuar como âncoras espaciais em páginas mistas ou densas.
    """
    words = list(getattr(line, "words", []))
    if not words:
        return False
    if len(words) == 1:
        w = words[0]
        alnum_len = len(re.sub(r"\W+", "", str(getattr(w, "text", ""))))
        return float(getattr(w, "confidence", 0.0)) >= 88.0 and alnum_len >= 4
    mean_conf = float(getattr(line, "mean_confidence", 0.0))
    if mean_conf < 75.0:
        return False
    low_count = sum(1 for w in words if float(getattr(w, "confidence", 0.0)) < 60.0)
    if (low_count / float(len(words))) > 0.25:
        return False
    solid_words = sum(
        1
        for w in words
        if float(getattr(w, "confidence", 0.0)) >= 75.0
        and len(re.sub(r"\W+", "", str(getattr(w, "text", "")))) >= 3
    )
    return solid_words >= 1


def _is_markdown_separator_line(line: str) -> bool:
    """Detecta linhas puramente decorativas de Markdown (ex.: '---', '***', '|---|---|')."""
    stripped = line.strip()
    if len(stripped) < 3:
        return False
    return bool(re.fullmatch(r"[\|\-\:\*\_\=\s]{3,}", stripped)) and not any(ch.isalnum() for ch in stripped)


def _clean_markdown_line_for_ocr(line: str) -> str:
    """
    Remove marcadores estruturais de Markdown comuns em saídas de VLMs
    (cabeçalhos '## ', negrito pareado '**...**'/'__...__', bordas de tabela '| ... |',
    quebras HTML '<br>') preservando intactos símbolos, sublinhados de formulário ('____')
    e pontuações reais do documento.
    """
    s = line.strip()
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"\*\*(?!\*)([^\s*](?:.*?[^\s*])?)\*\*(?!\*)", r"\1", s)
    s = re.sub(r"__(?!_)([^\s_](?:.*?[^\s_])?)__(?!_)", r"\1", s)
    if s.startswith("|") and s.endswith("|") and len(s) > 2:
        cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
        s = " ".join(cells)
    return s.strip()


def _line_to_anchor_block(line: OcrLine, block_id: int) -> OcrBlock:
    """Promove uma OcrLine impressa sólida a um OcrBlock de linha única sem mutar a linha original."""
    cloned_words = [
        _create_ocr_word(
            text=w.text,
            bbox=w.bbox,
            confidence=w.confidence,
            line_index=0,
            source=getattr(w, "source", "tesseract"),
        )
        for w in line.words
    ]
    cloned_line = _create_ocr_line(words=cloned_words, bbox=line.bbox, line_index=0)
    return OcrBlock(
        block_id=block_id,
        lines=[cloned_line],
        bbox=line.bbox,
        label="impresso",
        is_orphan=False,
    )


def _find_best_vlm_span(
    anchor: OcrBlock,
    vlm_norms: List[str],
    claimed: List[bool],
    h_img: int,
    min_sim: float = 0.72,
    allow_fuzzy_head: bool = True,
    ink_y0: float = 0.0,
    ink_y1: Optional[float] = None,
) -> Optional[Tuple[float, int, int]]:
    """
    Localiza a melhor fatia contígua não reivindicada [bs, be) em vlm_norms para uma
    âncora impressa do Tesseract, utilizando múltiplas sementes de início, fallback fuzzy
    e desempate espacial pela posição vertical relativa na região útil de tinta da página.
    """
    n_vlm = len(vlm_norms)
    a_norms = [normalize_token_for_match(w.text) for w in anchor.words]
    a_norms = [t for t in a_norms if t]
    m = len(a_norms)
    if m == 0 or n_vlm == 0:
        return None

    y_top = float(ink_y0)
    y_bot = float(ink_y1) if ink_y1 is not None else float(h_img)
    ink_span = max(1.0, y_bot - y_top)
    rel_y = max(0.0, min(1.0, (float(anchor.bbox.y0) - y_top) / ink_span))
    expected_pos = rel_y * float(n_vlm)

    # Caso especial: âncora de 1 palavra (título/rótulo curto de alta confiança)
    if m == 1:
        tok = a_norms[0]
        if len(re.sub(r"\W+", "", tok)) < 4:
            return None
        best_single: Optional[Tuple[float, int, int]] = None
        max_dist = max(8.0, 0.35 * float(n_vlm))
        for s in range(n_vlm):
            if claimed[s] or vlm_norms[s] != tok:
                continue
            dist = abs(float(s) - expected_pos)
            if dist > max_dist:
                continue
            score = 1.0 - 0.10 * (dist / max(1.0, float(n_vlm)))
            if best_single is None or score > best_single[0]:
                best_single = (score, s, s + 1)
        return best_single

    min_match_len = max(2, int(round(m * 0.65))) if m >= 3 else 2
    max_win_len = max(m + 4, int(round(m * 1.45))) if m >= 3 else 4
    seed_count = min(3, m) if m >= 3 else 1

    cand_set = set()
    for k in range(seed_count):
        seed_tok = a_norms[k]
        for pos in range(n_vlm):
            if claimed[pos]:
                continue
            if vlm_norms[pos] == seed_tok:
                s = max(0, pos - k)
                if not claimed[s]:
                    cand_set.add(s)

    # Fallback fuzzy no primeiro token se erros pontuais de OCR impediram semente exata
    if not cand_set and allow_fuzzy_head and m >= 3 and len(a_norms[0]) >= 4:
        head0 = a_norms[0]
        for pos in range(n_vlm):
            if claimed[pos] or len(vlm_norms[pos]) < 3:
                continue
            if difflib.SequenceMatcher(None, head0, vlm_norms[pos]).ratio() >= 0.78:
                cand_set.add(pos)

    if not cand_set:
        return None

    cand_starts = sorted(cand_set, key=lambda s_idx: abs(float(s_idx) - expected_pos))
    best_match: Optional[Tuple[float, float, int, int]] = None  # (score, sim, bs, be)

    for s in cand_starts:
        win_limit = min(n_vlm, s + max_win_len)
        win_end = s
        while win_end < win_limit and not claimed[win_end]:
            win_end += 1
        sub_v = vlm_norms[s:win_end]
        if len(sub_v) < min_match_len:
            continue

        sm = difflib.SequenceMatcher(None, a_norms, sub_v, autojunk=False)
        last_j = 0
        for tag, _i1, _i2, _j1, j2 in sm.get_opcodes():
            if tag == "equal" and j2 > last_j:
                last_j = j2
        if last_j < min_match_len:
            continue

        end_j = min(len(sub_v), max(last_j, m if last_j >= m - 2 else last_j))
        tight_ratio = difflib.SequenceMatcher(None, a_norms, sub_v[:end_j], autojunk=False).ratio()
        exact_ratio = difflib.SequenceMatcher(None, a_norms, sub_v[:last_j], autojunk=False).ratio()
        if exact_ratio >= tight_ratio:
            chosen_len = last_j
            sim = exact_ratio
        else:
            chosen_len = end_j
            sim = tight_ratio

        if sim >= min_sim and chosen_len >= min_match_len:
            spatial_pen = 0.08 * (abs(float(s) - expected_pos) / max(1.0, float(n_vlm)))
            score = sim - spatial_pen
            if best_match is None or score > best_match[0] + 0.01:
                best_match = (score, sim, s, s + chosen_len)
            if sim >= 0.94 and spatial_pen <= 0.02:
                break

    if best_match is None:
        return None
    return (best_match[1], best_match[2], best_match[3])


def _reconstruct_vlm_slice_text(vlm_tokens: List[Tuple[str, str, int]], start: int, end: int) -> str:
    """Reconstrói o texto de uma fatia de tokens preservando quebras de linha originais."""
    if start >= end:
        return ""
    lines_out: List[str] = []
    curr_line_idx = vlm_tokens[start][2]
    curr_words: List[str] = []
    for k in range(start, end):
        raw_tok, _norm_tok, l_idx = vlm_tokens[k]
        if l_idx != curr_line_idx:
            if curr_words:
                lines_out.append(" ".join(curr_words))
            curr_words = [raw_tok]
            curr_line_idx = l_idx
        else:
            curr_words.append(raw_tok)
    if curr_words:
        lines_out.append(" ".join(curr_words))
    return "\n".join(lines_out)


def align_full_page_vlm_with_anchors(
    page_bgr: np.ndarray,
    tess_blocks: List[OcrBlock],
    vlm_text: str,
    dpi: int = 300,
) -> Tuple[bool, List[OcrBlock], str]:
    """
    Alinha uma transcrição VLM de página inteira (modo Preciso) preservando a geometria
    exata palavra a palavra dos blocos e linhas impressas sólidas do Tesseract (incluindo
    títulos curtos e layouts multicoluna) e ancorando os trechos restantes (manuscritos,
    preenchimentos inline em formulários ou páginas 100% manuscritas) diretamente sobre
    as faixas reais de tinta residual via alinhador 2D.
    """
    h_img, w_img = page_bgr.shape[:2] if page_bgr is not None and page_bgr.size > 0 else (100, 100)
    page_ink_bbox = compute_page_ink_bbox(page_bgr, dpi=dpi)

    # Validação preliminar contra vazio, [ilegível], recusas e loops repetitivos
    sentinel_block = OcrBlock(
        block_id=1,
        lines=[],
        bbox=page_ink_bbox,
        label="manuscrito",
        is_orphan=True,
    )
    guard = evaluate_vlm_block_transcription(sentinel_block, vlm_text, trust_vlm=True)
    if not guard.accepted:
        return (False, list(tess_blocks), guard.reason)

    cleaned_vlm = guard.final_text
    vlm_lines = [
        cleaned_ln
        for ln in cleaned_vlm.splitlines()
        if ln.strip() and not _is_markdown_separator_line(ln)
        for cleaned_ln in (_clean_markdown_line_for_ocr(ln),)
        if cleaned_ln
    ]
    vlm_tokens: List[Tuple[str, str, int]] = []
    for l_idx, ln in enumerate(vlm_lines):
        for raw_tok in ln.split():
            vlm_tokens.append((raw_tok, normalize_token_for_match(raw_tok), l_idx))

    if not vlm_tokens:
        return (False, list(tess_blocks), "rejected_empty_vlm")

    ordered_tess = sort_blocks_reading_order(list(tess_blocks or []))
    next_block_id = max((b.block_id for b in ordered_tess), default=0) + 1

    # Classifica âncoras primárias (blocos/linhas >= 3 palavras) e secundárias (títulos/rótulos 1-2 palavras)
    primary_anchors: List[OcrBlock] = []
    secondary_anchors: List[OcrBlock] = []
    for b in ordered_tess:
        if _is_solid_printed_anchor(b):
            primary_anchors.append(b)
        elif not getattr(b, "is_orphan", False) and getattr(b, "label", "impresso") == "impresso":
            for ln in getattr(b, "lines", []) or []:
                if _is_solid_printed_line(ln):
                    promoted = _line_to_anchor_block(ln, next_block_id)
                    next_block_id += 1
                    if len(ln.words) >= 3:
                        primary_anchors.append(promoted)
                    else:
                        secondary_anchors.append(promoted)

    vlm_norms = [t[1] for t in vlm_tokens]
    n_vlm = len(vlm_norms)
    claimed = [False] * n_vlm
    matched_pairs: List[Tuple[OcrBlock, int, int]] = []
    # Contabiliza âncoras sólidas antes da decomposição de primary_anchors para evitar dupla contagem em secondary_anchors
    total_solid_anchor_words = sum(
        len(getattr(a, "words", [])) for a in primary_anchors
    ) + sum(
        len(getattr(a, "words", [])) for a in secondary_anchors
    )

    # Passada 1: casa âncoras primárias (blocos sólidos); se um bloco multilinha falhar
    # como um todo (ex.: ruído parcial ou leitura em coluna), decompõe em suas linhas sólidas
    for anchor in primary_anchors:
        match = _find_best_vlm_span(
            anchor=anchor,
            vlm_norms=vlm_norms,
            claimed=claimed,
            h_img=h_img,
            min_sim=0.72,
            allow_fuzzy_head=True,
            ink_y0=page_ink_bbox.y0,
            ink_y1=page_ink_bbox.y1,
        )
        if match is not None:
            _sim, bs, be = match
            for p in range(bs, be):
                claimed[p] = True
            matched_pairs.append((anchor, bs, be))
        elif len(getattr(anchor, "lines", [])) >= 2:
            for ln in anchor.lines:
                if not _is_solid_printed_line(ln):
                    continue
                sub_anchor = _line_to_anchor_block(ln, next_block_id)
                next_block_id += 1
                if len(ln.words) >= 3:
                    sub_match = _find_best_vlm_span(
                        anchor=sub_anchor,
                        vlm_norms=vlm_norms,
                        claimed=claimed,
                        h_img=h_img,
                        min_sim=0.74,
                        allow_fuzzy_head=True,
                        ink_y0=page_ink_bbox.y0,
                        ink_y1=page_ink_bbox.y1,
                    )
                    if sub_match is not None:
                        _s_sim, s_bs, s_be = sub_match
                        for p in range(s_bs, s_be):
                            claimed[p] = True
                        matched_pairs.append((sub_anchor, s_bs, s_be))
                else:
                    secondary_anchors.append(sub_anchor)

    # Passada 2: casa âncoras curtas (1-2 palavras) somente em trechos não reivindicados
    for anchor in secondary_anchors:
        match = _find_best_vlm_span(
            anchor=anchor,
            vlm_norms=vlm_norms,
            claimed=claimed,
            h_img=h_img,
            min_sim=0.85,
            allow_fuzzy_head=False,
            ink_y0=page_ink_bbox.y0,
            ink_y1=page_ink_bbox.y1,
        )
        if match is not None:
            _sim, bs, be = match
            for p in range(bs, be):
                claimed[p] = True
            matched_pairs.append((anchor, bs, be))

    matched_pairs.sort(key=lambda item: item[1])

    # Guarda de cobertura e anti-loop: se a página possui texto impresso sólido (>= 15 palavras),
    # rejeita saídas em loop/truncamento severo para acionar fallback por blocos em vez de apagar a página.
    matched_anchor_words = sum(len(getattr(a, "words", [])) for a, _, _ in matched_pairs)

    if total_solid_anchor_words >= 15:
        if n_vlm < max(10, int(round(total_solid_anchor_words * 0.40))):
            return (False, list(tess_blocks), "rejected_full_page_low_coverage")
        if not matched_pairs:
            return (False, list(tess_blocks), "rejected_full_page_no_anchor_match")
        if (
            guard.reason in ("accepted_orphan_truncated", "truncated_repetition_loop")
            and matched_anchor_words < int(round(total_solid_anchor_words * 0.60))
        ):
            return (False, list(tess_blocks), "rejected_full_page_repetition_loop")

    # Sem âncoras impressas (folha 100% manuscrita ou degradada): alinha folha inteira em 2D
    if not matched_pairs:
        iy0 = max(0, min(h_img, int(round(page_ink_bbox.y0))))
        iy1 = max(0, min(h_img, int(round(page_ink_bbox.y1))))
        ix0 = max(0, min(w_img, int(round(page_ink_bbox.x0))))
        ix1 = max(0, min(w_img, int(round(page_ink_bbox.x1))))
        ink_crop = (
            page_bgr[iy0:iy1, ix0:ix1]
            if (page_bgr is not None and iy1 > iy0 and ix1 > ix0)
            else page_bgr
        )
        fp_lines = _align_orphan_block(bbox=page_ink_bbox, vlm_text="\n".join(vlm_lines), crop_bgr=ink_crop)
        if not fp_lines:
            return (False, list(tess_blocks), "empty_aligned_lines")
        sentinel_block.lines = fp_lines
        sentinel_block.routed_to_vlm = True
        sentinel_block.routing_reason = "accurate_full_page_vlm"
        sentinel_block.vlm_raw_text = vlm_text
        sentinel_block.guard_decision = guard.reason
        return (True, [sentinel_block], guard.reason)

    # Página mista: mascara por linha (preservando tinta vizinha como carimbos/valores inline)
    anchor_mask = np.zeros((h_img, w_img), dtype=np.uint8)
    for anchor, _, _ in matched_pairs:
        lines_to_mask = getattr(anchor, "lines", None) or []
        if lines_to_mask:
            for ln in lines_to_mask:
                ax0 = max(0, int(np.floor(ln.bbox.x0)) - 2)
                ay0 = max(0, int(np.floor(ln.bbox.y0)) - 2)
                ax1 = min(w_img, int(np.ceil(ln.bbox.x1)) + 2)
                ay1 = min(h_img, int(np.ceil(ln.bbox.y1)) + 2)
                if ax1 > ax0 and ay1 > ay0:
                    anchor_mask[ay0:ay1, ax0:ax1] = 255
        else:
            ax0 = max(0, int(np.floor(anchor.bbox.x0)) - 2)
            ay0 = max(0, int(np.floor(anchor.bbox.y0)) - 2)
            ax1 = min(w_img, int(np.ceil(anchor.bbox.x1)) + 2)
            ay1 = min(h_img, int(np.ceil(anchor.bbox.y1)) + 2)
            if ax1 > ax0 and ay1 > ay0:
                anchor_mask[ay0:ay1, ax0:ax1] = 255

    result_blocks: List[OcrBlock] = []

    def _emit_gap_block(gap_text: str, gap_bbox: BBox, gap_crop: Optional[np.ndarray]) -> None:
        nonlocal next_block_id
        gap_lines = _align_orphan_block(bbox=gap_bbox, vlm_text=gap_text, crop_bgr=gap_crop)
        if not gap_lines:
            return
        bx0 = min(ln.bbox.x0 for ln in gap_lines)
        by0 = min(ln.bbox.y0 for ln in gap_lines)
        bx1 = max(ln.bbox.x1 for ln in gap_lines)
        by1 = max(ln.bbox.y1 for ln in gap_lines)
        gap_block = OcrBlock(
            block_id=next_block_id,
            lines=gap_lines,
            bbox=_create_bbox(bx0, by0, bx1, by1),
            label="manuscrito",
            is_orphan=True,
            routed_to_vlm=True,
            routing_reason="accurate_full_page_vlm_gap",
            vlm_raw_text=gap_text,
            guard_decision=guard.reason,
        )
        next_block_id += 1
        result_blocks.append(gap_block)
        # Atualiza anchor_mask com as linhas recém-posicionadas para impedir colisões com lacunas subsequentes
        for ln in gap_lines:
            mx0 = max(0, int(np.floor(ln.bbox.x0)) - 2)
            my0 = max(0, int(np.floor(ln.bbox.y0)) - 2)
            mx1 = min(w_img, int(np.ceil(ln.bbox.x1)) + 2)
            my1 = min(h_img, int(np.ceil(ln.bbox.y1)) + 2)
            if mx1 > mx0 and my1 > my0:
                anchor_mask[my0:my1, mx0:mx1] = 255

    def _place_inline_strip(
        strip_text: str,
        ref_y0: float,
        ref_y1: float,
        sx0: int,
        sx1: int,
        align_right: bool = False,
    ) -> None:
        if not strip_text.strip() or sx1 <= sx0 + 4:
            return
        iy0 = max(0, int(round(ref_y0)) - 6)
        iy1 = min(h_img, int(round(ref_y1)) + 6)
        if iy1 <= iy0 + 4:
            return
        if page_bgr is not None:
            strip_bgr = page_bgr[iy0:iy1, sx0:sx1].copy()
            strip_mask = anchor_mask[iy0:iy1, sx0:sx1]
            if strip_bgr.size > 0 and np.any(strip_mask):
                strip_bgr[strip_mask > 0] = 255
            if strip_bgr.size > 0:
                strip_bbox = _create_bbox(float(sx0), float(iy0), float(sx1), float(iy1))
                ve, ch, cw, _ = _extract_visual_bands_with_mask(strip_bgr, strip_bbox)
                if ve and ch > 0 and cw > 0:
                    _emit_gap_block(strip_text, strip_bbox, strip_bgr)
                    return
        # Fallback limpo na mesma faixa vertical quando não há tinta detectável no recorte inline
        line_h = max(10.0, ref_y1 - ref_y0)
        est_w = min(float(sx1 - sx0), max(line_h * 1.5, float(len(strip_text)) * line_h * 0.55))
        if align_right:
            bx1 = float(sx1)
            bx0 = max(float(sx0), bx1 - est_w)
            box = _create_bbox(bx0, float(ref_y0), bx1, float(ref_y1))
        else:
            box = _create_bbox(float(sx0), float(ref_y0), float(sx0) + est_w, float(ref_y1))
        _emit_gap_block(strip_text, box, None)

    def _infer_column_x_bounds(
        a1: Optional[OcrBlock],
        a2: Optional[OcrBlock],
    ) -> Optional[Tuple[int, int]]:
        """
        Infere os limites horizontais de coluna [cx0, cx1] quando as âncoras delimitadoras
        ocupam claramente a mesma metade/coluna da página (ex.: layout de 2 colunas),
        evitando que lacunas sejam esticadas sobre tinta da coluna adjacente.
        """
        anchors = [a for a in (a1, a2) if a is not None]
        if not anchors or w_img < 200:
            return None
        min_x0 = min(float(a.bbox.x0) for a in anchors)
        max_x1 = max(float(a.bbox.x1) for a in anchors)
        col_span = max_x1 - min_x0
        if col_span > float(w_img) * 0.58:
            return None
        pad = max(16, int(round(w_img * 0.03)))
        if max_x1 <= float(w_img) * 0.56:
            return (max(0, int(np.floor(min_x0)) - pad), min(w_img, int(np.ceil(max_x1)) + pad))
        if min_x0 >= float(w_img) * 0.44:
            return (max(0, int(np.floor(min_x0)) - pad), min(w_img, int(np.ceil(max_x1)) + pad))
        return None

    def _place_unmatched_gap(
        tok_start: int,
        tok_end: int,
        prev_anchor: Optional[OcrBlock],
        next_anchor: Optional[OcrBlock],
    ) -> None:
        if tok_start >= tok_end:
            return

        # 1. Trata prefixo inline na mesma linha VLM que o final de prev_anchor (ex.: rótulo + manuscrito)
        if prev_anchor is not None and tok_start > 0 and vlm_tokens[tok_start][2] == vlm_tokens[tok_start - 1][2]:
            same_l_idx = vlm_tokens[tok_start][2]
            inline_end = tok_start
            while inline_end < tok_end and vlm_tokens[inline_end][2] == same_l_idx:
                inline_end += 1
            inline_text = " ".join(vlm_tokens[k][0] for k in range(tok_start, inline_end)).strip()
            prev_ref = prev_anchor.lines[-1].bbox if getattr(prev_anchor, "lines", None) else prev_anchor.bbox
            sx0 = min(w_img - 1, int(round(prev_ref.x1)) + 2)
            sx1 = w_img
            if next_anchor is not None:
                next_ref = next_anchor.lines[0].bbox if getattr(next_anchor, "lines", None) else next_anchor.bbox
                v_ov = min(prev_ref.y1, next_ref.y1) - max(prev_ref.y0, next_ref.y0)
                if v_ov > 0.3 * min(prev_ref.height, next_ref.height) and next_ref.x0 > prev_ref.x1:
                    sx1 = min(sx1, int(round(next_ref.x0)) - 2)
            _place_inline_strip(inline_text, prev_ref.y0, prev_ref.y1, sx0, sx1, align_right=False)
            tok_start = inline_end
            if tok_start >= tok_end:
                return

        # 2. Trata sufixo inline na mesma linha VLM que o início de next_anchor
        if next_anchor is not None and tok_end < n_vlm and vlm_tokens[tok_end - 1][2] == vlm_tokens[tok_end][2]:
            same_l_idx = vlm_tokens[tok_end][2]
            inline_start = tok_end
            while inline_start > tok_start and vlm_tokens[inline_start - 1][2] == same_l_idx:
                inline_start -= 1
            inline_text = " ".join(vlm_tokens[k][0] for k in range(inline_start, tok_end)).strip()
            next_ref = next_anchor.lines[0].bbox if getattr(next_anchor, "lines", None) else next_anchor.bbox
            sx0 = 0
            sx1 = max(1, int(round(next_ref.x0)) - 2)
            if prev_anchor is not None:
                prev_ref = prev_anchor.lines[-1].bbox if getattr(prev_anchor, "lines", None) else prev_anchor.bbox
                v_ov = min(prev_ref.y1, next_ref.y1) - max(prev_ref.y0, next_ref.y0)
                if v_ov > 0.3 * min(prev_ref.height, next_ref.height) and prev_ref.x1 < next_ref.x0:
                    sx0 = max(sx0, int(round(prev_ref.x1)) + 2)
            _place_inline_strip(inline_text, next_ref.y0, next_ref.y1, sx0, sx1, align_right=True)
            tok_end = inline_start
            if tok_start >= tok_end:
                return

        gap_text = _reconstruct_vlm_slice_text(vlm_tokens, tok_start, tok_end).strip()
        if not gap_text:
            return

        gy0 = 0 if prev_anchor is None else max(0, int(round(prev_anchor.bbox.y1)) + 1)
        gy1 = h_img if next_anchor is None else min(h_img, int(round(next_anchor.bbox.y0)) - 1)
        col_x_bounds: Optional[Tuple[int, int]] = None

        # Caso de quebra de coluna (prev_anchor no fim da coluna 1 e next_anchor no topo da coluna 2)
        if prev_anchor is not None and next_anchor is not None and prev_anchor.bbox.y0 > next_anchor.bbox.y1 + 12:
            # Escolhe entre a faixa abaixo de prev_anchor ou acima de next_anchor a que tiver mais tinta residual
            cand_slices = []
            for cy0, cy1, ref_anc in (
                (max(0, int(round(prev_anchor.bbox.y1)) + 1), h_img, prev_anchor),
                (0, min(h_img, int(round(next_anchor.bbox.y0)) - 1), next_anchor),
            ):
                if cy1 > cy0 + 10:
                    cx_b = _infer_column_x_bounds(ref_anc, None)
                    cx0_s, cx1_s = cx_b if cx_b is not None else (0, w_img)
                    if page_bgr is not None:
                        sl = page_bgr[cy0:cy1, cx0_s:cx1_s].copy()
                        ms = anchor_mask[cy0:cy1, cx0_s:cx1_s]
                        if np.any(ms):
                            sl[ms > 0] = 255
                        ink_cnt = int(np.count_nonzero(_binarize_crop_for_bands(sl)))
                    else:
                        ink_cnt = 0
                    cand_slices.append((ink_cnt, cy0, cy1, cx_b))
            if cand_slices:
                cand_slices.sort(key=lambda item: item[0], reverse=True)
                gy0, gy1, col_x_bounds = cand_slices[0][1], cand_slices[0][2], cand_slices[0][3]
        elif prev_anchor is not None and next_anchor is not None:
            col_x_bounds = _infer_column_x_bounds(prev_anchor, next_anchor)

        # Caso âncoras vizinhas dividam a mesma faixa vertical (cabeçalho multicoluna)
        if gy1 <= gy0 + 12:
            ref_y0 = int(round(prev_anchor.bbox.y0)) if prev_anchor is not None else 0
            ref_y1 = int(round(next_anchor.bbox.y1)) if next_anchor is not None else h_img
            gy0 = max(0, min(ref_y0, gy0))
            gy1 = min(h_img, max(ref_y1, gy0 + 20))

        slice_x0, slice_x1 = 0, w_img
        if col_x_bounds is not None and col_x_bounds[1] > col_x_bounds[0] + 10:
            if page_bgr is not None:
                c_sl = page_bgr[gy0:gy1, col_x_bounds[0] : col_x_bounds[1]].copy()
                c_ms = anchor_mask[gy0:gy1, col_x_bounds[0] : col_x_bounds[1]]
                if c_sl.size > 0 and np.any(c_ms):
                    c_sl[c_ms > 0] = 255
                if c_sl.size > 0 and int(np.count_nonzero(_binarize_crop_for_bands(c_sl))) >= 15:
                    slice_x0, slice_x1 = col_x_bounds
            else:
                slice_x0, slice_x1 = col_x_bounds

        if page_bgr is not None:
            gap_slice_bgr = page_bgr[gy0:gy1, slice_x0:slice_x1].copy()
            gap_mask = anchor_mask[gy0:gy1, slice_x0:slice_x1]
            if gap_slice_bgr.size > 0 and np.any(gap_mask):
                gap_slice_bgr[gap_mask > 0] = 255
        else:
            gap_slice_bgr = None

        if gap_slice_bgr is not None and gap_slice_bgr.size > 0:
            rel_ink = compute_page_ink_bbox(gap_slice_bgr, dpi=dpi)
            gx0 = max(0.0, min(float(w_img), float(slice_x0) + rel_ink.x0))
            gx1 = max(gx0 + 5.0, min(float(w_img), float(slice_x0) + rel_ink.x1))
            abs_y0 = max(0.0, min(float(h_img), float(gy0) + rel_ink.y0))
            abs_y1 = max(abs_y0 + 5.0, min(float(h_img), float(gy0) + rel_ink.y1))
            gap_bbox = _create_bbox(gx0, abs_y0, gx1, abs_y1)
            ry0 = max(0, min(gap_slice_bgr.shape[0], int(round(rel_ink.y0))))
            ry1 = max(0, min(gap_slice_bgr.shape[0], int(round(rel_ink.y1))))
            rx0 = max(0, min(gap_slice_bgr.shape[1], int(round(rel_ink.x0))))
            rx1 = max(0, min(gap_slice_bgr.shape[1], int(round(rel_ink.x1))))
            gap_crop = gap_slice_bgr[ry0:ry1, rx0:rx1] if (ry1 > ry0 and rx1 > rx0) else gap_slice_bgr
        else:
            gap_bbox = _create_bbox(page_ink_bbox.x0, float(gy0), page_ink_bbox.x1, float(max(gy0 + 10, gy1)))
            gap_crop = None

        _emit_gap_block(gap_text, gap_bbox, gap_crop)

    prev_end = 0
    prev_anchor: Optional[OcrBlock] = None

    for anchor, bs, be in matched_pairs:
        if bs > prev_end:
            _place_unmatched_gap(prev_end, bs, prev_anchor, anchor)
        anchor_text = " ".join(vlm_tokens[k][0] for k in range(bs, be))
        aligned_lines = align_vlm_to_tesseract_block(anchor, anchor_text)
        if aligned_lines:
            anchor.lines = aligned_lines
            anchor.bbox = _create_bbox(
                min(ln.bbox.x0 for ln in aligned_lines),
                min(ln.bbox.y0 for ln in aligned_lines),
                max(ln.bbox.x1 for ln in aligned_lines),
                max(ln.bbox.y1 for ln in aligned_lines),
            )
        anchor.routed_to_vlm = True
        anchor.routing_reason = "accurate_full_page_vlm_anchor"
        anchor.vlm_raw_text = anchor_text
        anchor.guard_decision = "accepted_trust_vlm"
        result_blocks.append(anchor)
        prev_end = be
        prev_anchor = anchor

    if prev_end < n_vlm:
        _place_unmatched_gap(prev_end, n_vlm, prev_anchor, None)

    if not result_blocks:
        return (False, list(tess_blocks), "empty_aligned_blocks")

    return (True, sort_blocks_reading_order(result_blocks), guard.reason)
