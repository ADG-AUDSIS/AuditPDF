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
Módulo de Roteamento Inteligente de Regiões para OCR Híbrido (Fase 2e).
Avalia a incerteza estatística de blocos detectados pelo Tesseract 5 e
funde regiões de interesse localizadas visualmente pelo modelo VLM
(manuscritos, carimbos, assinaturas e anotações marginais).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from typing import Optional, Union

import numpy as np

from src.config.constants import (
    ROUTER_BLOCK_CONF,
    ROUTER_LOW_WORD_CONF,
    ROUTER_LOW_WORD_RATIO,
    ROUTER_NUMERIC_WORD_CONF,
)
from src.engines.ocr.guards import compute_text_similarity, validate_orphan_region_ink
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrMode, VlmRegion
from src.engines.ocr.tesseract_layout import sort_blocks_reading_order

logger = logging.getLogger("AuditPDF.OCR.RegionRouter")


_RE_BROKEN_MONETARY_SPACE = re.compile(
    r"(?:R\$\s*\d{1,3}(?:\.\d{3})*(?:,\s+\d{2}|\s+,\d{2})|\b\d{1,3}(?:\.\d{3})+(?:,\s+\d{2}|\s+,\d{2}))\b"
)


def should_route_block_to_vlm(
    block: OcrBlock,
    mode: Union[OcrMode, str],
    block_conf_threshold: float = ROUTER_BLOCK_CONF,
    low_word_conf_threshold: float = ROUTER_LOW_WORD_CONF,
    low_word_ratio_threshold: float = ROUTER_LOW_WORD_RATIO,
    numeric_word_conf_threshold: float = ROUTER_NUMERIC_WORD_CONF,
) -> tuple[bool, str]:
    """
    Decide de forma determinística se um bloco textual deve ser submetido à
    revisão e transcrição pelo modelo VLM local.

    Regras de Roteamento:
    1. Se mode == FAST: nunca envia ao VLM (retorna False, 'fast_mode').
    2. Se mode == ACCURATE: todos os blocos vão ao VLM (retorna True, 'accurate_mode').
    3. Se mode == HYBRID:
       - Se for bloco órfão (sem palavras no Tesseract): envia ao VLM.
       - Se rotulado visualmente como manuscrito, carimbo ou assinatura: envia ao VLM.
       - Se a confiança média do bloco < block_conf_threshold: envia ao VLM.
       - Se a proporção de palavras com baixa confiança > low_word_ratio_threshold: envia ao VLM.
       - Caso contrário: mantido com alta confiança no Tesseract.

    :param block: Bloco de texto `OcrBlock` a avaliar.
    :param mode: Modo de operação (`OcrMode.FAST`, `HYBRID` ou `ACCURATE`).
    :param block_conf_threshold: Limiar de confiança média do bloco (padrão 80.0%).
    :param low_word_conf_threshold: Limiar individual de palavra incerta (padrão 60.0%).
    :param low_word_ratio_threshold: Limiar de taxa de palavras incertas (padrão 15.0%).
    :return: Tupla contendo (deve_rotear: bool, motivo: str).
    """
    if isinstance(mode, str):
        mode_val = OcrMode(mode.strip().lower())
    else:
        mode_val = mode

    # 1. Modo Rápido (apenas Tesseract puro)
    if mode_val == OcrMode.FAST:
        return (False, "fast_mode")

    # 2. Modo Acurado (transcrição e revisão integral de todos os blocos pelo VLM)
    if mode_val == OcrMode.ACCURATE:
        return (True, "accurate_mode")

    # 3. Modo Híbrido (intervenção seletiva baseada em layout e confiança estatística)
    # 3.1 Bloco órfão sem âncora textual do Tesseract
    if getattr(block, "is_orphan", False):
        lbl = getattr(block, "label", "orfao")
        return (True, f"orphan_{lbl}")

    # 3.2 Bloco com rótulo visual crítico (manuscrito, carimbo, assinatura)
    current_label = getattr(block, "label", "impresso")
    if current_label in ("manuscrito", "carimbo", "assinatura"):
        return (True, f"vlm_label_{current_label}")

    # 3.3 Confiança média ponderada do bloco abaixo do limiar institucional
    mean_conf = float(getattr(block, "mean_confidence", 0.0))
    if mean_conf < block_conf_threshold:
        return (True, f"low_mean_conf_{mean_conf:.1f}")

    # 3.3b Anomalia monetária (espaço em centavos como "4.280, 00") ou token numérico longo com baixa confiança
    # Avaliada ANTES do curto-circuito de ruído isolado (3.4) para não ignorar valores/CPFs incertos em blocos longos
    words = getattr(block, "words", [])
    block_text = getattr(block, "text", "") or ""
    if _RE_BROKEN_MONETARY_SPACE.search(block_text):
        return (True, "uncertain_numeric_token")
    for w in words:
        w_txt = str(getattr(w, "text", ""))
        if (
            sum(1 for ch in w_txt if ch.isdigit()) >= 4
            and float(getattr(w, "confidence", 100.0)) < numeric_word_conf_threshold
        ):
            return (True, "uncertain_numeric_token")

    # 3.4 Proporção elevada de palavras com baixa confiança individual
    uncertain_ratio = block.low_confidence_word_ratio(low_word_conf_threshold)
    if uncertain_ratio > low_word_ratio_threshold:
        # Se for bloco impresso de alta qualidade geral (mean_conf >= 80.0 e >= 10 palavras com conf >= 85.0),
        # evita enviar ao VLM se o único ruído forem tokens isolados de logotipo/brasão ou pontuação na margem
        lbl = getattr(block, "label", "impresso")
        if lbl == "impresso" and mean_conf >= block_conf_threshold:
            high_conf_count = sum(1 for w in words if getattr(w, "confidence", 0.0) >= 85.0)
            if high_conf_count >= 10:
                low_conf_words = [w for w in words if getattr(w, "confidence", 0.0) < low_word_conf_threshold]
                # Se há apenas 1 ou 2 tokens isolados ruidosos em um bloco majoritariamente excelente
                if len(low_conf_words) <= 2:
                    return (False, "high_conf_tesseract_isolated_noise")
        return (True, "high_uncertain_words_ratio")

    # 3.5 Blocos curtos fragmentados com palavra duvidosa ou apenas tokens minúsculos/isolados
    if 1 <= len(words) <= 4:
        min_w_conf = min(float(getattr(w, "confidence", 0.0)) for w in words)
        all_tiny = all(len(re.sub(r"\W+", "", str(getattr(w, "text", "")))) <= 2 for w in words)
        if min_w_conf < 75.0 or (all_tiny and mean_conf < 90.0):
            return (True, "short_fragment_uncertain")

    # 3.6 Bloco confiável mantido pelo Tesseract sem custo de inferência VLM
    return (False, "high_conf_tesseract")


def _is_absorbable_by_handwriting(block: OcrBlock) -> bool:
    """
    Avalia se um bloco do Tesseract sobreposto a uma região 'manuscrito'/'assinatura'
    é um fragmento ruidoso absorvível pelo bloco unificado do VLM, preservando blocos
    impressos sólidos (>= 3 palavras substantivas com conf >= 85% ou >= 2 com conf >= 88%).
    """
    if getattr(block, "is_orphan", False):
        return False
    mean_conf = float(getattr(block, "mean_confidence", 0.0))
    if mean_conf < 85.0:
        return True
    words = getattr(block, "words", [])
    solid_words = sum(
        1
        for w in words
        if float(getattr(w, "confidence", 0.0)) >= 85.0
        and len(re.sub(r"\W+", "", str(getattr(w, "text", "")))) >= 3
    )
    if mean_conf >= 88.0 and solid_words >= 2:
        return False
    return solid_words < 3


def _area_covered_by_solid_blocks(target_bbox: BBox, blocks: list[OcrBlock]) -> float:
    """
    Calcula a fração exata da área de `target_bbox` já coberta pela união
    dos blocos impressos sólidos (não órfãos e não absorvíveis).
    """
    target_area = target_bbox.area
    if target_area <= 0.0:
        return 0.0

    rects: list[tuple[float, float, float, float]] = []
    for b in blocks:
        if getattr(b, "is_orphan", False) or _is_absorbable_by_handwriting(b):
            continue
        ix0 = max(target_bbox.x0, b.bbox.x0)
        iy0 = max(target_bbox.y0, b.bbox.y0)
        ix1 = min(target_bbox.x1, b.bbox.x1)
        iy1 = min(target_bbox.y1, b.bbox.y1)
        if ix1 > ix0 and iy1 > iy0:
            rects.append((ix0, iy0, ix1, iy1))

    if not rects:
        return 0.0

    xs = sorted({r[0] for r in rects} | {r[2] for r in rects})
    ys = sorted({r[1] for r in rects} | {r[3] for r in rects})
    covered = 0.0
    for xi in range(len(xs) - 1):
        mx = (xs[xi] + xs[xi + 1]) * 0.5
        dx = xs[xi + 1] - xs[xi]
        for yi in range(len(ys) - 1):
            my = (ys[yi] + ys[yi + 1]) * 0.5
            if any(rx0 <= mx <= rx1 and ry0 <= my <= ry1 for rx0, ry0, rx1, ry1 in rects):
                covered += dx * (ys[yi + 1] - ys[yi])
    return min(1.0, covered / target_area)


def _norm_tokens_for_dedup(text: str) -> list[str]:
    """Normaliza tokens alfanuméricos de uma linha para comparação de redundância."""
    nfkd = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text or ""))
    no_acc = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn").lower()
    return [tok for tok in re.findall(r"[a-z0-9]+", no_acc) if tok]


def _line_quality_key(block: OcrBlock, line: OcrLine) -> tuple[int, int, int, float]:
    """Pontuação determinística para escolher a melhor linha em caso de duplicata sobreposta."""
    words = getattr(line, "words", []) or []
    is_vlm = int(any(str(getattr(w, "source", "")).startswith("vlm") for w in words))
    alnum_len = len(re.sub(r"\W+", "", line.text or ""))
    mean_conf = float(getattr(line, "mean_confidence", 0.0))
    return (1 if alnum_len >= 6 else 0, is_vlm if alnum_len >= 8 else 0, alnum_len, mean_conf)


def deduplicate_overlapping_lines(blocks: list[OcrBlock]) -> list[OcrBlock]:
    """
    Remove linhas espacialmente sobrepostas entre blocos distintos quando possuem
    alta redundância textual (duplicatas exatas ou fragmentos truncados contidos),
    preservando a versão mais completa e geometricamente confiável.
    """
    if len(blocks) <= 1:
        return list(blocks)

    entries: list[tuple[int, int, OcrBlock, OcrLine]] = []
    for b_idx, blk in enumerate(blocks):
        for l_idx, ln in enumerate(getattr(blk, "lines", []) or []):
            if (ln.text or "").strip() and ln.bbox.area > 0.0:
                entries.append((b_idx, l_idx, blk, ln))

    removed: set[tuple[int, int]] = set()
    n_entries = len(entries)

    for i in range(n_entries):
        b_i, l_i, blk_i, ln_i = entries[i]
        if (b_i, l_i) in removed:
            continue
        for j in range(i + 1, n_entries):
            b_j, l_j, blk_j, ln_j = entries[j]
            if b_i == b_j or (b_j, l_j) in removed:
                continue

            v_inter = max(0.0, min(ln_i.bbox.y1, ln_j.bbox.y1) - max(ln_i.bbox.y0, ln_j.bbox.y0))
            if v_inter <= 0.0:
                continue
            h_inter = max(0.0, min(ln_i.bbox.x1, ln_j.bbox.x1) - max(ln_i.bbox.x0, ln_j.bbox.x0))
            if h_inter <= 0.0:
                continue

            v_ratio = v_inter / max(1.0, min(ln_i.bbox.height, ln_j.bbox.height))
            h_ratio = h_inter / max(1.0, min(ln_i.bbox.width, ln_j.bbox.width))
            if v_ratio < 0.55 or h_ratio < 0.45:
                continue

            txt_i = (ln_i.text or "").strip()
            txt_j = (ln_j.text or "").strip()
            sim = compute_text_similarity(txt_i, txt_j)

            toks_i = _norm_tokens_for_dedup(txt_i)
            toks_j = _norm_tokens_for_dedup(txt_j)
            containment = 0.0
            if toks_i and toks_j:
                short_t, long_t = (toks_i, toks_j) if len(toks_i) <= len(toks_j) else (toks_j, toks_i)
                long_set = set(long_t)
                has_meaningful = len(short_t) >= 2 or any(len(t) >= 3 for t in short_t)
                if has_meaningful:
                    # Verifica também prefixo de palavra única truncada (ex.: "protoc" em "protocolo")
                    matched = sum(
                        1
                        for st in short_t
                        if st in long_set or (len(st) >= 4 and any(lt.startswith(st) for lt in long_set))
                    )
                    containment = matched / float(len(short_t))

            if sim < 0.72 and containment < 0.75:
                continue

            len_i = len("".join(toks_i))
            len_j = len("".join(toks_j))

            # Escolhe o vencedor preservando a linha mais completa ou geometricamente exata
            if len_i >= max(1, int(len_j * 1.15)) and containment >= 0.75:
                winner_is_i = True
            elif len_j >= max(1, int(len_i * 1.15)) and containment >= 0.75:
                winner_is_i = False
            elif sim >= 0.90:
                i_solid_printed = not getattr(blk_i, "is_orphan", False) and getattr(blk_i, "label", "impresso") == "impresso"
                j_solid_printed = not getattr(blk_j, "is_orphan", False) and getattr(blk_j, "label", "impresso") == "impresso"
                if i_solid_printed != j_solid_printed:
                    winner_is_i = i_solid_printed
                else:
                    winner_is_i = _line_quality_key(blk_i, ln_i) >= _line_quality_key(blk_j, ln_j)
            else:
                winner_is_i = _line_quality_key(blk_i, ln_i) >= _line_quality_key(blk_j, ln_j)

            if winner_is_i:
                removed.add((b_j, l_j))
            else:
                removed.add((b_i, l_i))
                break

    if not removed:
        return list(blocks)

    cleaned_blocks: list[OcrBlock] = []
    for b_idx, blk in enumerate(blocks):
        orig_lines = getattr(blk, "lines", []) or []
        kept_lines = [ln for l_idx, ln in enumerate(orig_lines) if (b_idx, l_idx) not in removed]
        if not kept_lines:
            continue
        if len(kept_lines) != len(orig_lines):
            for new_idx, ln in enumerate(kept_lines):
                ln.line_index = new_idx
                for w in getattr(ln, "words", []) or []:
                    w.line_index = new_idx
            new_bbox = kept_lines[0].bbox
            for ln in kept_lines[1:]:
                new_bbox = new_bbox.union(ln.bbox)
            blk.lines = kept_lines
            blk.bbox = new_bbox
        cleaned_blocks.append(blk)

    return cleaned_blocks


def select_blocks_for_vlm(
    blocks: list[OcrBlock],
    mode: Union[OcrMode, str] = OcrMode.HYBRID,
) -> list[OcrBlock]:
    """
    Filtra e seleciona a lista de blocos elegíveis para transcrição multimodal via VLM.
    Evita enviar blocos impressos de alta confiança (mean_confidence >= 80.0 e >= 10 palavras
    com confidence >= 85.0) cujo único ruído sejam tokens isolados na margem extrema.
    """
    selected: list[OcrBlock] = []
    for b in blocks:
        routed, reason = should_route_block_to_vlm(b, mode)
        b.routed_to_vlm = routed
        b.routing_reason = reason
        if routed:
            selected.append(b)
    return selected


def merge_vlm_regions_with_tesseract_blocks(
    tess_blocks: list[OcrBlock],
    vlm_regions: list[VlmRegion],
    page_bgr: np.ndarray,
    iou_orphan_threshold: float = 0.30,
    min_ink_ratio: float = 0.01,
    mode: Union[OcrMode, str] = OcrMode.HYBRID,
) -> list[OcrBlock]:
    """
    Funde regiões visuais identificadas pelo modelo VLM com os blocos geométricos
    extraídos previamente pelo Tesseract 5:
    1. Absorção por contenção: quando uma região "manuscrito" ou "assinatura" contiver
       fragmentos ruidosos do Tesseract, substitui esses fragmentos pelo bloco unificado.
    2. Se a região do VLM sobrepõe um bloco do Tesseract (IoU >= threshold), expande
       a bbox pela união geométrica e atualiza rótulo; se fragmento ruidoso, converte em órfão.
    3. Se a região do VLM não sobrepõe nenhum bloco existente (IoU < threshold),
       ignora se label == "impresso" e cria bloco órfão se validada presença de tinta.
    4. Reordena todos os blocos na ordem natural de leitura e anota decisões de roteamento.
    """
    mode_val = OcrMode(mode.strip().lower()) if isinstance(mode, str) else mode
    merged_blocks: list[OcrBlock] = list(tess_blocks)

    if mode_val == OcrMode.FAST or not vlm_regions:
        ordered_blocks = sort_blocks_reading_order(merged_blocks)
        for b in ordered_blocks:
            routed, reason = should_route_block_to_vlm(b, mode_val)
            b.routed_to_vlm = routed
            b.routing_reason = reason
        return ordered_blocks

    next_id = max((b.block_id for b in merged_blocks), default=0) + 1
    h_img, w_img = page_bgr.shape[:2] if page_bgr is not None else (0, 0)

    for reg in vlm_regions:
        # Absorção por contenção:
        # quando uma região "manuscrito" ou "assinatura" maior contiver (intersection_area / b.bbox.area >= 0.55)
        # fragmentos ruidosos/curtos do Tesseract, substitui todos pela macro-região unificada.
        if reg.label in ("manuscrito", "assinatura"):
            absorbed_blocks = []
            for b in list(merged_blocks):
                b_area = b.bbox.area
                if b_area > 0.0 and _is_absorbable_by_handwriting(b):
                    ix0 = max(reg.bbox.x0, b.bbox.x0)
                    iy0 = max(reg.bbox.y0, b.bbox.y0)
                    ix1 = min(reg.bbox.x1, b.bbox.x1)
                    iy1 = min(reg.bbox.y1, b.bbox.y1)
                    if ix1 > ix0 and iy1 > iy0:
                        inter_area = (ix1 - ix0) * (iy1 - iy0)
                        if (inter_area / b_area) >= 0.55:
                            absorbed_blocks.append(b)
                            merged_blocks.remove(b)

            if absorbed_blocks:
                unified_box = reg.bbox
                for ab in absorbed_blocks:
                    unified_box = unified_box.union(ab.bbox)
                orphan_block = OcrBlock(
                    block_id=next_id,
                    lines=[],
                    bbox=unified_box,
                    label=reg.label,
                    is_orphan=True,
                )
                orphan_block._absorbed_blocks = list(absorbed_blocks)  # type: ignore[attr-defined]
                next_id += 1
                merged_blocks.append(orphan_block)
                logger.info(
                    f"Região '{reg.label}' {orphan_block.block_id} absorveu {len(absorbed_blocks)} "
                    f"fragmentos ruidosos do Tesseract."
                )
                continue

        best_score = 0.0
        best_iou = 0.0
        best_block: Optional[OcrBlock] = None

        for b in merged_blocks:
            curr_iou = reg.bbox.iou(b.bbox)
            min_area = min(reg.bbox.area, b.bbox.area)
            ix0 = max(reg.bbox.x0, b.bbox.x0)
            iy0 = max(reg.bbox.y0, b.bbox.y0)
            ix1 = min(reg.bbox.x1, b.bbox.x1)
            iy1 = min(reg.bbox.y1, b.bbox.y1)
            contain_ratio = (
                ((ix1 - ix0) * (iy1 - iy0)) / min_area
                if (min_area > 0.0 and ix1 > ix0 and iy1 > iy0)
                else 0.0
            )
            score = max(curr_iou, contain_ratio * 0.6) if contain_ratio >= 0.55 else curr_iou
            if score > best_score:
                best_score = score
                best_iou = curr_iou
                best_block = b

        if best_score >= iou_orphan_threshold and best_block is not None:
            # Ao fundir regiões, expande a BBox do bloco para abranger a região VLM
            best_block.bbox = best_block.bbox.union(reg.bbox)

            if reg.label in ("manuscrito", "carimbo", "assinatura"):
                best_block.label = reg.label

            # Absorve outros sub-fragmentos vizinhos englobados pela expansão de best_block.bbox
            extra_absorbed = list(getattr(best_block, "_absorbed_blocks", []) or [])
            for other in list(merged_blocks):
                if other is best_block or other.bbox.area <= 0.0:
                    continue
                ox0 = max(best_block.bbox.x0, other.bbox.x0)
                oy0 = max(best_block.bbox.y0, other.bbox.y0)
                ox1 = min(best_block.bbox.x1, other.bbox.x1)
                oy1 = min(best_block.bbox.y1, other.bbox.y1)
                if ox1 <= ox0 or oy1 <= oy0:
                    continue
                o_inter = (ox1 - ox0) * (oy1 - oy0)
                if (o_inter / other.bbox.area) < 0.60:
                    continue
                # Protege blocos impressos sólidos mesmo quando sobrepostos a carimbo;
                # achata _absorbed_blocks de blocos órfãos anteriores para preservar restauração
                other_is_orphan = bool(getattr(other, "is_orphan", False))
                other_conf = float(getattr(other, "mean_confidence", 0.0))
                can_absorb = (
                    _is_absorbable_by_handwriting(other)
                    or (not other_is_orphan and other_conf < 82.0)
                    or (other_is_orphan and other.label == reg.label)
                )
                if can_absorb:
                    nested = list(getattr(other, "_absorbed_blocks", []) or [])
                    if nested:
                        extra_absorbed.extend(nested)
                    if not other_is_orphan:
                        extra_absorbed.append(other)
                    merged_blocks.remove(other)
                    best_block.bbox = best_block.bbox.union(other.bbox)
            if extra_absorbed:
                best_block._absorbed_blocks = extra_absorbed  # type: ignore[attr-defined]

            # Se reg.label in ("manuscrito", "assinatura") e o bloco não for parágrafo impresso sólido,
            # marcar is_orphan = True mas preservar backup para restaurar caso o VLM falhe/rejeite
            if reg.label in ("manuscrito", "assinatura") and _is_absorbable_by_handwriting(best_block):
                if best_block.lines and not getattr(best_block, "_pre_vlm_lines_backup", None):
                    best_block._pre_vlm_lines_backup = list(best_block.lines)  # type: ignore[attr-defined]
                best_block.is_orphan = True
                best_block.lines = []
                logger.debug(
                    f"Bloco {best_block.block_id} convertido em órfão '{reg.label}' "
                    f"descartando ruído do Tesseract."
                )
            else:
                logger.debug(
                    f"Bloco {best_block.block_id} rotulado como '{reg.label}' "
                    f"via sobreposição VLM (IoU={best_iou:.2f})."
                )
        else:
            # Ignorar regiões label == "impresso" para criação de blocos órfãos
            if reg.label == "impresso":
                continue

            # Evita criar bloco órfão redundante quando a região já está amplamente coberta por blocos sólidos
            solid_cov = _area_covered_by_solid_blocks(reg.bbox, merged_blocks)
            if solid_cov >= 0.55:
                logger.debug(
                    f"Região '{reg.label}' ignorada para criação de órfão: {solid_cov:.0%} "
                    "já coberta por blocos impressos sólidos."
                )
                continue

            if page_bgr is not None and h_img > 0 and w_img > 0:
                y0 = max(0, min(h_img, int(round(reg.bbox.y0))))
                y1 = max(0, min(h_img, int(round(reg.bbox.y1))))
                x0 = max(0, min(w_img, int(round(reg.bbox.x0))))
                x1 = max(0, min(w_img, int(round(reg.bbox.x1))))

                if y1 > y0 and x1 > x0:
                    crop_bgr = page_bgr[y0:y1, x0:x1]
                    has_ink, ink_ratio, _ = validate_orphan_region_ink(
                        crop_bgr, min_ink_ratio=min_ink_ratio
                    )
                    if has_ink:
                        orphan_block = OcrBlock(
                            block_id=next_id,
                            lines=[],
                            bbox=reg.bbox,
                            label=reg.label,
                            is_orphan=True,
                        )
                        next_id += 1
                        merged_blocks.append(orphan_block)
                        logger.info(
                            f"Região órfã adicionada: bloco {orphan_block.block_id} "
                            f"(tipo='{reg.label}', tinta={ink_ratio:.3f})."
                        )
                    else:
                        logger.debug(
                            f"Região órfã descartada por ausência de tinta física "
                            f"(tipo='{reg.label}', tinta={ink_ratio:.4f})."
                        )
            else:
                orphan_block = OcrBlock(
                    block_id=next_id,
                    lines=[],
                    bbox=reg.bbox,
                    label=reg.label,
                    is_orphan=True,
                )
                next_id += 1
                merged_blocks.append(orphan_block)

    ordered_blocks = sort_blocks_reading_order(merged_blocks)
    for b in ordered_blocks:
        routed, reason = should_route_block_to_vlm(b, mode)
        b.routed_to_vlm = routed
        b.routing_reason = reason

    return ordered_blocks
