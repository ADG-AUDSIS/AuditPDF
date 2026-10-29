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
        return (True, "high_uncertain_words_ratio")

    # 3.5 Bloco confiável mantido pelo Tesseract sem custo de inferência VLM
    return (False, "high_conf_tesseract")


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
    1. Se a região do VLM sobrepõe um bloco do Tesseract (IoU >= threshold), atualiza
       o rótulo do bloco caso seja manuscrito, carimbo ou assinatura.
    2. Se a região do VLM não sobrepõe nenhum bloco existente (IoU < threshold),
       é considerada candidata a região órfã (ex: anotação à caneta na margem ignorada
       pelo Tesseract). Valida a presença física de tinta na imagem via Otsu invertido
       e, se confirmada, cria um novo `OcrBlock` marcado com `is_orphan=True`.
    3. Reordena todos os blocos na ordem natural de leitura (top-down, left-to-right)
       e aplica a avaliação de roteamento `should_route_block_to_vlm` em cada um.

    :param tess_blocks: Lista original de blocos estruturados pelo Tesseract.
    :param vlm_regions: Regiões de interesse localizadas visualmente pelo VLM na página.
    :param page_bgr: Imagem BGR pré-processada da página para validação de tinta em órfãos.
    :param iou_orphan_threshold: Limiar de IoU abaixo do qual a região é considerada órfã.
    :param min_ink_ratio: Proporção mínima de pixels de tinta para aceitar região órfã.
    :param mode: Modo de OCR (`OcrMode.FAST`, `HYBRID` ou `ACCURATE`).
    :return: Lista consolidada de `OcrBlock` ordenada e com flags de roteamento preenchidas.
    """
    merged_blocks: List[OcrBlock] = list(tess_blocks)

    if not vlm_regions:
        # Reordena e anota decisões de roteamento para cada bloco existente
        ordered_blocks = sort_blocks_reading_order(merged_blocks)
        for b in ordered_blocks:
            routed, reason = should_route_block_to_vlm(b, mode)
            b.routed_to_vlm = routed
            b.routing_reason = reason
        return ordered_blocks

    # Determina o próximo ID livre para novos blocos órfãos
    next_id = max((b.block_id for b in merged_blocks), default=0) + 1
    h_img, w_img = page_bgr.shape[:2] if page_bgr is not None else (0, 0)

    for reg in vlm_regions:
        best_iou = 0.0
        best_block: Optional[OcrBlock] = None

        # Calcula a máxima sobreposição espacial (IoU) contra os blocos existentes
        for b in merged_blocks:
            curr_iou = reg.bbox.iou(b.bbox)
            if curr_iou > best_iou:
                best_iou = curr_iou
                best_block = b

        if best_iou >= iou_orphan_threshold and best_block is not None:
            # Sobreposição significativa com bloco conhecido: atualiza o rótulo semântico
            if reg.label in ("manuscrito", "carimbo", "assinatura"):
                best_block.label = reg.label
                logger.debug(
                    f"Bloco {best_block.block_id} rotulado como '{reg.label}' "
                    f"via sobreposição VLM (IoU={best_iou:.2f})."
                )
        else:
            # Candidato a região órfã (o Tesseract não detectou texto nesta área)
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
                # Caso a matriz de imagem não esteja disponível, confia na região do VLM
                orphan_block = OcrBlock(
                    block_id=next_id,
                    lines=[],
                    bbox=reg.bbox,
                    label=reg.label,
                    is_orphan=True,
                )
                next_id += 1
                merged_blocks.append(orphan_block)

    # Reordena todos os blocos na ordem natural de leitura
    ordered_blocks = sort_blocks_reading_order(merged_blocks)

    # Aplica decisão determinística de roteamento para cada bloco consolidado
    for b in ordered_blocks:
        routed, reason = should_route_block_to_vlm(b, mode)
        b.routed_to_vlm = routed
        b.routing_reason = reason

    return ordered_blocks
