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
Funções puras de análise morfológica de tinta, remoção de pautas, projeção vertical/horizontal
e extração de faixas visuais para o alinhador OCR Híbrido.

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from src.engines.ocr.models import BBox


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
) -> list[tuple[int, int]]:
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

    clusters: list[tuple[int, int, int]] = []  # (start_x, end_x_excl, ink_pixels)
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
    valid: list[tuple[int, int, int]] = []
    for cs, ce, c_px in clusters:
        if c_px >= min_cluster_ink:
            valid.append((cs, ce, c_px))
        elif (ce - cs) >= 6:
            v_span = int(np.count_nonzero(np.any(band_slice[:, cs:ce] > 0, axis=1)))
            if v_span >= min_v_span:
                valid.append((cs, ce, c_px))
    if not valid:
        valid = clusters

    segments: list[tuple[int, int]] = []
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
) -> tuple[list[tuple[int, int, list[tuple[int, int]]]], int, int, Optional[np.ndarray]]:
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

    raw_bands: list[tuple[int, int]] = []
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
    merged_bands: list[tuple[int, int]] = []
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
            split_bands: list[tuple[int, int]] = []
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
        filtered: list[tuple[int, int]] = []
        for (sy, ey), b_ink, b_h in zip(merged_bands, band_inks, band_hs, strict=False):
            if b_ink < max(8, int(round(med_ink * 0.03))) and b_h < max(5, int(round(med_h * 0.25))):
                continue
            filtered.append((sy, ey))
        if filtered:
            merged_bands = filtered

    visual_entries: list[tuple[int, int, list[tuple[int, int]]]] = []
    for sy, ey in merged_bands:
        segs = _measure_band_horizontal_segments(thresh[sy:ey, :], crop_w)
        visual_entries.append((sy, ey, segs))

    return (visual_entries, crop_h, crop_w, thresh)


def _extract_visual_bands_from_crop(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
) -> tuple[list[tuple[int, int, list[tuple[int, int]]]], int, int]:
    """
    Detecta faixas verticais reais de tinta em crop_bgr após remoção de pautas finas
    e mede os segmentos horizontais de tinta de cada faixa.
    Retorna (lista de (sy, ey, horizontal_segments), crop_h, crop_w).
    """
    visual_entries, crop_h, crop_w, _ = _extract_visual_bands_with_mask(crop_bgr, bbox)
    return (visual_entries, crop_h, crop_w)
