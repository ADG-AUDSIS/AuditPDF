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
    - Remove pontuação das extremidades periféricas (strip).
    - Preserva o token intacto caso seja composto exclusivamente por pontuações (miolo).
    """
    if not token:
        return ""
    norm = unicodedata.normalize("NFKC", token).lower()
    norm = "".join(
        ch for ch in unicodedata.normalize("NFKD", norm) if unicodedata.category(ch) != "Mn"
    )
    chars_to_strip = '.,;:!?()[]{}"\'«»-'
    stripped = norm.strip(chars_to_strip)
    return stripped if stripped else norm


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

    # Distribuição proporcional ponderada pela contagem de caracteres
    char_weights = [max(1, len(tok)) for tok in tokens]
    # Espaço virtual de 1 unidade entre palavras adjacentes
    virtual_spaces = n_tokens - 1
    total_weight = sum(char_weights) + float(virtual_spaces)

    unit_width = total_width / total_weight
    gap_width = 1.0 * unit_width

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
    valid = [c for c in clusters if c[2] >= min_cluster_ink or (c[1] - c[0]) >= 6]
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


def _extract_visual_bands_from_crop(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
) -> Tuple[List[Tuple[int, int, List[Tuple[int, int]]]], int, int]:
    """
    Detecta faixas verticais reais de tinta em crop_bgr após remoção de pautas finas
    e mede os segmentos horizontais de tinta de cada faixa.
    Retorna (lista de (sy, ey, horizontal_segments), crop_h, crop_w).
    """
    if crop_bgr is None or not isinstance(crop_bgr, np.ndarray) or crop_bgr.size == 0:
        return ([], 0, 0)

    crop_h, crop_w = crop_bgr.shape[:2]
    if crop_h < 5 or crop_w < 5:
        return ([], crop_h, crop_w)

    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if len(crop_bgr.shape) == 3 else crop_bgr
    otsu_val, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    eff_thresh = min(float(otsu_val), 185.0) if otsu_val > 0 else 185.0
    thresh_raw = (gray < eff_thresh).astype(np.uint8) * 255
    thresh = _strip_thin_ruled_lines(thresh_raw, crop_h, crop_w)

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
        return ([], crop_h, crop_w)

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
      quando existirem antes de subdividir faixas altas) e só recorre à divisão uniforme se
      crop_bgr for None ou não houver tinta detectável.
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
        visual_entries, crop_h, crop_w = _extract_visual_bands_from_crop(crop_bgr, bbox)
        if visual_entries and crop_h > 0 and crop_w > 0:
            # Cada item: (sy, ey, cx0, cx1, segments)
            reconciled: List[Tuple[int, int, int, int, List[Tuple[int, int]]]] = [
                (sy, ey, segs[0][0], segs[-1][1], segs)
                for sy, ey, segs in visual_entries
            ]

            # Se detectou menos faixas verticais que linhas esperadas, expande primeiro faixas multicoluna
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

            # Se detectou mais faixas que linhas esperadas, funde os pares verticalmente mais próximos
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
                merged_item = (
                    min(a[0], b[0]),
                    max(a[1], b[1]),
                    min(a[2], b[2]),
                    max(a[3], b[3]),
                    [(min(a[2], b[2]), max(a[3], b[3]))],
                )
                reconciled[best_idx : best_idx + 2] = [merged_item]

            # Se ainda houver menos faixas que linhas esperadas, subdivide a faixa mais alta
            while len(reconciled) < n_lines:
                tallest_idx = max(
                    range(len(reconciled)),
                    key=lambda idx: reconciled[idx][1] - reconciled[idx][0],
                )
                sy, ey, cx0, cx1, segs = reconciled[tallest_idx]
                if (ey - sy) < 4:
                    break
                mid = (sy + ey) // 2
                reconciled[tallest_idx : tallest_idx + 1] = [
                    (sy, mid, cx0, cx1, segs),
                    (mid, ey, cx0, cx1, segs),
                ]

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
    tok_weights = [float(max(1, len(t)) + 1) for t in tokens]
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
    - Detecta faixas visuais reais em crop_bgr (com remoção de pautas e largura real por linha).
    - Quando o VLM retorna parágrafos longos em menos linhas lógicas que as faixas físicas
      detectadas, distribui proporcionalmente os tokens pelas faixas reais sem fundir linhas.
    - Interpola palavras limitando a altura individual a no máximo 90.0 px centralizadas na faixa.
    """
    vlm_text = unwrap_markdown_fences(vlm_text or "", strip_inline_code_blocks=False)
    if not vlm_text:
        return []

    raw_lines = [ln.strip() for ln in vlm_text.splitlines() if ln.strip()]
    if not raw_lines:
        return []

    line_assignments: List[Tuple[List[str], BBox]] = []

    visual_entries, crop_h, crop_w = _extract_visual_bands_from_crop(crop_bgr, bbox)
    if visual_entries and crop_h > 0 and crop_w > 0 and len(visual_entries) > len(raw_lines):
        # Converte faixas visuais em BBoxes reais (largura ajustada à tinta de cada linha)
        visual_rects: List[Tuple[int, int, int, int]] = [
            (sy, ey, segs[0][0], segs[-1][1])
            for sy, ey, segs in visual_entries
        ]
        n_raw = len(raw_lines)
        toks_per_line = [ln.split() for ln in raw_lines]
        char_lens = [float(max(1, len(ln))) for ln in raw_lines]
        alloc = [1] * n_raw

        # Expande apenas linhas lógicas longas que de fato comportam quebra em múltiplas faixas físicas
        while sum(alloc) < len(visual_rects):
            best_i = -1
            best_density = 0.0
            for idx in range(n_raw):
                n_toks = len(toks_per_line[idx])
                if n_toks < alloc[idx] + 1:
                    continue
                density = char_lens[idx] / float(alloc[idx])
                if density >= 22.0 and n_toks >= (alloc[idx] + 1) * 2 and density > best_density:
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
                (min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3]))
            ]

        visual_bboxes = [
            _crop_rect_to_bbox(cx0, sy, cx1, ey, crop_w, crop_h, bbox)
            for sy, ey, cx0, cx1 in visual_rects
        ]

        vb_cursor = 0
        for idx, tokens in enumerate(toks_per_line):
            k_bands = alloc[idx]
            sub_bands = visual_bboxes[vb_cursor : vb_cursor + k_bands]
            vb_cursor += k_bands
            if not sub_bands and visual_bboxes:
                sub_bands = [visual_bboxes[-1]]
            line_assignments.extend(_distribute_tokens_across_bands(tokens, sub_bands))
    else:
        # Sem imagem (crop_bgr=None) ou com linhas lógicas >= faixas visuais
        if (not visual_entries) and bbox.height > 60.0:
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

        bands = detect_horizontal_text_bands(crop_bgr, bbox, len(raw_lines))
        for idx, line_str in enumerate(raw_lines):
            line_bbox = bands[idx] if idx < len(bands) else bands[-1]
            line_assignments.append((line_str.split(), line_bbox))

    ocr_lines: List[OcrLine] = []
    for idx, (words_tokens, line_bbox) in enumerate(line_assignments):
        if words_tokens:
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
                # Substituição 1:1: cada palavra do VLM recebe exatamente a caixa e linha do Tesseract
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
                        max(1.0, float(sum(len(w.text) for w in words_in_l)))
                        for _, words_in_l in line_items
                    ]
                    sum_chars = max(1.0, sum(char_counts))
                    weights = [
                        0.70 * (char_counts[idx] / sum_chars) + 0.30 * (widths[idx] / sum_w)
                        for idx in range(n_lines_count)
                    ]

                    # Reparte tokens ponderando quantidade de caracteres originais e largura da linha
                    if total_m >= n_lines_count:
                        counts = [max(1, int(round(total_m * w))) for w in weights]
                        diff = total_m - sum(counts)
                        while diff > 0:
                            best_i = max(range(n_lines_count), key=lambda idx_w: weights[idx_w])
                            counts[best_i] += 1
                            diff -= 1
                        while diff < 0:
                            reducible = [idx_c for idx_c in range(n_lines_count) if counts[idx_c] > 1]
                            if not reducible:
                                break
                            worst_i = max(reducible, key=lambda idx_c: (counts[idx_c], -weights[idx_c]))
                            counts[worst_i] -= 1
                            diff += 1
                    else:
                        counts = [
                            1 if c_i < total_m else 0 for c_i in range(n_lines_count)
                        ]

                    vlm_idx = 0
                    for l_i, (l_idx, _) in enumerate(line_items):
                        n_toks = counts[l_i]
                        toks_for_l = sub_vlm[vlm_idx : vlm_idx + n_toks]
                        vlm_idx += n_toks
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
                pw = max(10.0, float(prev_word.bbox.x1) - float(prev_word.bbox.x0))
                ax0 = float(prev_word.bbox.x1)
                ax1 = min(float(block.bbox.x1), ax0 + pw * len(insert_vlm))
                if ax1 <= ax0 + 2.0:
                    ax0 = max(float(block.bbox.x0), float(prev_word.bbox.x0) + 0.65 * pw)
                    ax1 = max(ax0 + 4.0, min(float(block.bbox.x1), ax0 + pw * len(insert_vlm)))
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            elif next_word is not None:
                target_l_idx = getattr(next_word, "line_index", 0)
                ay0 = float(next_word.bbox.y0)
                ay1 = float(next_word.bbox.y1)
                nw = max(10.0, float(next_word.bbox.x1) - float(next_word.bbox.x0))
                ax1 = float(next_word.bbox.x0)
                ax0 = max(float(block.bbox.x0), ax1 - nw * len(insert_vlm))
                if ax0 >= ax1 - 2.0:
                    ax1 = min(float(block.bbox.x1), float(next_word.bbox.x1) - 0.65 * nw)
                    ax0 = min(ax1 - 4.0, max(float(block.bbox.x0), ax1 - nw * len(insert_vlm)))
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
    exata palavra a palavra dos blocos impressos sólidos do Tesseract e ancorando os
    trechos restantes (manuscritos, anotações ou páginas 100% manuscritas) diretamente
    sobre as faixas reais de tinta residual via alinhador 2D.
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
    vlm_lines = [ln.strip() for ln in cleaned_vlm.splitlines() if ln.strip()]
    vlm_tokens: List[Tuple[str, str, int]] = []
    for l_idx, ln in enumerate(vlm_lines):
        for raw_tok in ln.split():
            vlm_tokens.append((raw_tok, normalize_token_for_match(raw_tok), l_idx))

    if not vlm_tokens:
        return (False, list(tess_blocks), "rejected_empty_vlm")

    ordered_tess = sort_blocks_reading_order(list(tess_blocks or []))
    solid_anchors = [b for b in ordered_tess if _is_solid_printed_anchor(b)]

    # Casamento monotônico de cada âncora impressa sólida contra fatias contíguas do texto VLM
    vlm_norms = [t[1] for t in vlm_tokens]
    n_vlm = len(vlm_norms)
    matched_pairs: List[Tuple[OcrBlock, int, int]] = []
    cursor = 0

    for anchor in solid_anchors:
        if cursor >= n_vlm:
            break
        a_norms = [normalize_token_for_match(w.text) for w in anchor.words]
        a_norms = [t for t in a_norms if t]
        m = len(a_norms)
        if m < 2:
            continue

        min_match_len = max(2, int(round(m * 0.65)))
        max_win_len = max(m + 4, int(round(m * 1.45)))

        # Seleciona posições candidatas onde o início do bloco coincide com o VLM
        head_tokens = set(a_norms[: min(2, m)])
        cand_starts: List[int] = []
        for s in range(cursor, n_vlm):
            if vlm_norms[s] in head_tokens:
                cand_starts.append(s)

        best_match: Optional[Tuple[float, int, int]] = None
        for s in cand_starts:
            win_end = min(n_vlm, s + max_win_len)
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
            # Inclui eventuais 1-2 tokens finais substituídos quando o bloco termina com correção
            end_j = min(len(sub_v), max(last_j, m if last_j >= m - 2 else last_j))
            tight_ratio = difflib.SequenceMatcher(
                None, a_norms, sub_v[:end_j], autojunk=False
            ).ratio()
            exact_ratio = difflib.SequenceMatcher(
                None, a_norms, sub_v[:last_j], autojunk=False
            ).ratio()
            if exact_ratio >= tight_ratio:
                chosen_len = last_j
                sim = exact_ratio
            else:
                chosen_len = end_j
                sim = tight_ratio

            if sim >= 0.72 and chosen_len >= min_match_len:
                if best_match is None or sim > best_match[0] + 0.05:
                    best_match = (sim, s, s + chosen_len)
                # Prioriza o primeiro casamento excelente evitando saltar sobre texto repetido
                if sim >= 0.88:
                    break

        if best_match is not None:
            _sim, bs, be = best_match
            matched_pairs.append((anchor, bs, be))
            cursor = be

    # Sem âncoras impressas (folha 100% manuscrita ou degradada): alinha folha inteira em 2D
    if not matched_pairs:
        iy0 = max(0, min(h_img, int(round(page_ink_bbox.y0))))
        iy1 = max(0, min(h_img, int(round(page_ink_bbox.y1))))
        ix0 = max(0, min(w_img, int(round(page_ink_bbox.x0))))
        ix1 = max(0, min(w_img, int(round(page_ink_bbox.x1))))
        ink_crop = page_bgr[iy0:iy1, ix0:ix1] if (iy1 > iy0 and ix1 > ix0) else page_bgr
        fp_lines = _align_orphan_block(bbox=page_ink_bbox, vlm_text=cleaned_vlm, crop_bgr=ink_crop)
        if not fp_lines:
            return (False, list(tess_blocks), "empty_aligned_lines")
        sentinel_block.lines = fp_lines
        sentinel_block.routed_to_vlm = True
        sentinel_block.routing_reason = "accurate_full_page_vlm"
        sentinel_block.vlm_raw_text = vlm_text
        sentinel_block.guard_decision = guard.reason
        return (True, [sentinel_block], guard.reason)

    # Página mista: combina âncoras impressas com geometria exata + blocos 2D nas lacunas residuais
    anchor_mask = np.zeros((h_img, w_img), dtype=np.uint8)
    for anchor, _, _ in matched_pairs:
        ax0 = max(0, int(np.floor(anchor.bbox.x0)) - 2)
        ay0 = max(0, int(np.floor(anchor.bbox.y0)) - 2)
        ax1 = min(w_img, int(np.ceil(anchor.bbox.x1)) + 2)
        ay1 = min(h_img, int(np.ceil(anchor.bbox.y1)) + 2)
        if ax1 > ax0 and ay1 > ay0:
            anchor_mask[ay0:ay1, ax0:ax1] = 255

    result_blocks: List[OcrBlock] = []
    next_block_id = max((b.block_id for b in ordered_tess), default=0) + 1

    def _place_unmatched_gap(
        tok_start: int,
        tok_end: int,
        prev_anchor: Optional[OcrBlock],
        next_anchor: Optional[OcrBlock],
    ) -> None:
        nonlocal next_block_id
        gap_text = _reconstruct_vlm_slice_text(vlm_tokens, tok_start, tok_end).strip()
        if not gap_text:
            return

        gy0 = 0 if prev_anchor is None else max(0, int(round(prev_anchor.bbox.y1)) + 1)
        gy1 = h_img if next_anchor is None else min(h_img, int(round(next_anchor.bbox.y0)) - 1)

        # Caso âncoras vizinhas dividam a mesma faixa vertical (cabeçalho multicoluna)
        if gy1 <= gy0 + 12:
            ref_y0 = int(round(prev_anchor.bbox.y0)) if prev_anchor is not None else 0
            ref_y1 = int(round(next_anchor.bbox.y1)) if next_anchor is not None else h_img
            gy0 = max(0, min(ref_y0, gy0))
            gy1 = min(h_img, max(ref_y1, gy0 + 20))

        gap_slice_bgr = page_bgr[gy0:gy1, :].copy()
        gap_mask = anchor_mask[gy0:gy1, :]
        if gap_slice_bgr.size > 0 and np.any(gap_mask):
            gap_slice_bgr[gap_mask > 0] = 255

        if gap_slice_bgr.size > 0:
            rel_ink = compute_page_ink_bbox(gap_slice_bgr, dpi=dpi)
            gx0 = max(0.0, min(float(w_img), rel_ink.x0))
            gx1 = max(gx0 + 5.0, min(float(w_img), rel_ink.x1))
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

        gap_lines = _align_orphan_block(bbox=gap_bbox, vlm_text=gap_text, crop_bgr=gap_crop)
        if gap_lines:
            gap_block = OcrBlock(
                block_id=next_block_id,
                lines=gap_lines,
                bbox=gap_bbox,
                label="manuscrito",
                is_orphan=True,
                routed_to_vlm=True,
                routing_reason="accurate_full_page_vlm_gap",
                vlm_raw_text=gap_text,
                guard_decision=guard.reason,
            )
            next_block_id += 1
            result_blocks.append(gap_block)

    prev_end = 0
    prev_anchor: Optional[OcrBlock] = None

    for anchor, bs, be in matched_pairs:
        if bs > prev_end:
            _place_unmatched_gap(prev_end, bs, prev_anchor, anchor)
        anchor_text = " ".join(vlm_tokens[k][0] for k in range(bs, be))
        aligned_lines = align_vlm_to_tesseract_block(anchor, anchor_text)
        if aligned_lines:
            anchor.lines = aligned_lines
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
