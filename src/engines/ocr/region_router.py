"""
Módulo de Roteamento Inteligente de Regiões para OCR Híbrido (Fase 2e).
Avalia a incerteza estatística de blocos detectados pelo Tesseract 5 e
funde regiões de interesse localizadas visualmente pelo modelo VLM
(manuscritos, carimbos, assinaturas e anotações marginais).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import logging
from typing import List, Optional, Tuple, Union

import cv2
import numpy as np

from src.config.constants import (
    ROUTER_BLOCK_CONF,
    ROUTER_LOW_WORD_CONF,
    ROUTER_LOW_WORD_RATIO,
)
from src.engines.ocr.guards import validate_orphan_region_ink
from src.engines.ocr.models import BBox, OcrBlock, OcrMode, VlmRegion
from src.engines.ocr.tesseract_layout import sort_blocks_reading_order

logger = logging.getLogger("AuditPDF.OCR.RegionRouter")


def should_route_block_to_vlm(
    block: OcrBlock,
    mode: Union[OcrMode, str],
    block_conf_threshold: float = ROUTER_BLOCK_CONF,
    low_word_conf_threshold: float = ROUTER_LOW_WORD_CONF,
    low_word_ratio_threshold: float = ROUTER_LOW_WORD_RATIO,
) -> Tuple[bool, str]:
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
        mode_val = OcrMode(mode.lower())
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

    # 3.4 Proporção elevada de palavras com baixa confiança individual
    uncertain_ratio = block.low_confidence_word_ratio(low_word_conf_threshold)
    if uncertain_ratio > low_word_ratio_threshold:
        # Se for bloco impresso de alta qualidade geral (mean_conf >= 80.0 e >= 10 palavras com conf >= 85.0),
        # evita enviar ao VLM se o único ruído forem tokens isolados de logotipo/brasão ou pontuação na margem
        lbl = getattr(block, "label", "impresso")
        if lbl == "impresso" and mean_conf >= 80.0:
            words = getattr(block, "words", [])
            high_conf_count = sum(1 for w in words if getattr(w, "confidence", 0.0) >= 85.0)
            if high_conf_count >= 10:
                low_conf_words = [w for w in words if getattr(w, "confidence", 0.0) < low_word_conf_threshold]
                # Se há apenas 1 ou 2 tokens isolados ruidosos em um bloco majoritariamente excelente
                if len(low_conf_words) <= 2:
                    return (False, "high_conf_tesseract_isolated_noise")
        return (True, "high_uncertain_words_ratio")

    # 3.5 Bloco confiável mantido pelo Tesseract sem custo de inferência VLM
    return (False, "high_conf_tesseract")


def select_blocks_for_vlm(
    blocks: List[OcrBlock],
    mode: Union[OcrMode, str] = OcrMode.HYBRID,
) -> List[OcrBlock]:
    """
    Filtra e seleciona a lista de blocos elegíveis para transcrição multimodal via VLM.
    Evita enviar blocos impressos de alta confiança (mean_confidence >= 80.0 e >= 10 palavras
    com confidence >= 85.0) cujo único ruído sejam tokens isolados na margem extrema.
    """
    selected: List[OcrBlock] = []
    for b in blocks:
        routed, reason = should_route_block_to_vlm(b, mode)
        b.routed_to_vlm = routed
        b.routing_reason = reason
        if routed:
            selected.append(b)
    return selected


def merge_vlm_regions_with_tesseract_blocks(
    tess_blocks: List[OcrBlock],
    vlm_regions: List[VlmRegion],
    page_bgr: np.ndarray,
    iou_orphan_threshold: float = 0.30,
    min_ink_ratio: float = 0.01,
    mode: Union[OcrMode, str] = OcrMode.HYBRID,
) -> List[OcrBlock]:
    """
    Funde regiões visuais identificadas pelo modelo VLM com os blocos geométricos
    extraídos previamente pelo Tesseract 5:
    1. Absorção por contenção: quando uma região "manuscrito" contiver fragmentos
       de baixa confiança (< 65.0), substitui esses fragmentos pelo bloco unificado.
    2. Se a região do VLM sobrepõe um bloco do Tesseract (IoU >= threshold), expande
       a bbox pela união geométrica e atualiza rótulo; se baixa confiança, descarta ruído.
    3. Se a região do VLM não sobrepõe nenhum bloco existente (IoU < threshold),
       ignora se label == "impresso" e cria bloco órfão se validada presença de tinta.
    4. Reordena todos os blocos na ordem natural de leitura e anota decisões de roteamento.
    """
    merged_blocks: List[OcrBlock] = list(tess_blocks)

    if not vlm_regions:
        ordered_blocks = sort_blocks_reading_order(merged_blocks)
        for b in ordered_blocks:
            routed, reason = should_route_block_to_vlm(b, mode)
            b.routed_to_vlm = routed
            b.routing_reason = reason
        return ordered_blocks

    next_id = max((b.block_id for b in merged_blocks), default=0) + 1
    h_img, w_img = page_bgr.shape[:2] if page_bgr is not None else (0, 0)

    for reg in vlm_regions:
        # Absorção por contenção:
        # quando uma região "manuscrito" ou "assinatura" maior contiver (intersection_area / b.bbox.area >= 0.60)
        # blocos fragmentados de baixa confiança do Tesseract (mean_confidence < 65.0),
        # remover esses fragmentos da lista e substituí-los pela região unificada.
        if reg.label in ("manuscrito", "assinatura"):
            absorbed_blocks = []
            for b in list(merged_blocks):
                b_area = b.bbox.area
                if b_area > 0.0 and not getattr(b, "is_orphan", False) and b.mean_confidence < 65.0:
                    ix0 = max(reg.bbox.x0, b.bbox.x0)
                    iy0 = max(reg.bbox.y0, b.bbox.y0)
                    ix1 = min(reg.bbox.x1, b.bbox.x1)
                    iy1 = min(reg.bbox.y1, b.bbox.y1)
                    if ix1 > ix0 and iy1 > iy0:
                        inter_area = (ix1 - ix0) * (iy1 - iy0)
                        if (inter_area / b_area) >= 0.60:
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
                next_id += 1
                merged_blocks.append(orphan_block)
                logger.info(
                    f"Região '{reg.label}' {orphan_block.block_id} absorveu {len(absorbed_blocks)} "
                    f"fragmentos ruidosos do Tesseract."
                )
                continue

        best_iou = 0.0
        best_block: Optional[OcrBlock] = None

        for b in merged_blocks:
            curr_iou = reg.bbox.iou(b.bbox)
            if curr_iou > best_iou:
                best_iou = curr_iou
                best_block = b

        if best_iou >= iou_orphan_threshold and best_block is not None:
            # Ao fundir regiões, expande a BBox do bloco para abranger a região VLM
            best_block.bbox = best_block.bbox.union(reg.bbox)

            if reg.label in ("manuscrito", "carimbo", "assinatura"):
                best_block.label = reg.label

            # Se reg.label in ("manuscrito", "assinatura") e best_block.mean_confidence < 65.0,
            # marcar is_orphan = True e descartar as palavras de ruído do Tesseract
            if reg.label in ("manuscrito", "assinatura") and best_block.mean_confidence < 65.0:
                best_block.is_orphan = True
                best_block.lines = []
                logger.debug(
                    f"Bloco {best_block.block_id} convertido em órfão '{reg.label}' "
                    f"descartando ruído de baixa confiança do Tesseract."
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
