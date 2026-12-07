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
Pipeline Unificado de OCR Híbrido (Tesseract 5 + VLM Local Qwen) - Fase 2e.
Executa streaming seguro em lotes de 50 páginas com injeção de camada invisível
lossless (PDF/A-2b ISO 19005-2), checkpoint incremental e controle rigoroso de RAM (< 2,0 GB).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import hashlib
import inspect
import logging
import os
import uuid
from pathlib import Path
from typing import Any, Optional, Union

import pymupdf as fitz

from src.config.constants import (
    BATCH_SIZE,
    CHECKPOINT_FREQUENCY,
    OCR_DPI,
)
from src.core.checkpoint_manager import CheckpointManager
from src.core.chunk_streamer import ChunkStreamer
from src.core.memory_governor import MemoryGovernor
from src.db.repository import get_active_prompt_rules
from src.engines.ocr.aligner import (
    align_full_page_vlm_with_anchors,
    validate_and_align,
)
from src.engines.ocr.guards import compute_text_similarity
from src.engines.ocr.models import (
    BBox,
    OcrBlock,
    OcrMode,
    PageResult,
    VlmProtocol,
    VlmRegion,
)
from src.engines.ocr.preprocess import (
    detect_unmapped_ink_regions,
    prepare_page,
)
from src.engines.ocr.region_router import (
    deduplicate_overlapping_lines,
    merge_vlm_regions_with_tesseract_blocks,
)
from src.engines.ocr.tesseract_layout import extract_tesseract_layout
from src.engines.ocr.text_layer import (
    apply_pdfa2b_metadata,
    build_placed_words,
    strip_existing_invisible_ocr_text,
    write_invisible_text_layer,
)
from src.utils.atomic_io import write_text_atomic
from src.utils.hasher import compute_file_sha256

logger = logging.getLogger("AuditPDF.OCR.Pipeline")

# Regras voltadas exclusivamente à transcrição documental em Markdown (local-ai)
# ou que juntam quebras de linha em conflito com o alinhador espacial do OCR pesquisável.
OCR_EXCLUDED_RULE_CODES = frozenset({"STRIP_HEADERS", "CONSOLIDATE_MD", "FIX_PUNCTUATION"})


def _should_transcribe_full_page_with_vlm(
    blocks: list[OcrBlock],
    active_mode: OcrMode,
) -> bool:
    """
    Determina se a folha deve ser enviada integralmente ao VLM em passada única.
    No modo Preciso (ACCURATE), todas as páginas usam transcrição VLM de página inteira
    alinhada com as âncoras sólidas do Tesseract (`align_full_page_vlm_with_anchors()`),
    preservando fallback automático para blocos (5.B) caso falhe ou seja rejeitada.
    """
    return active_mode == OcrMode.ACCURATE


def _merge_contiguous_handwriting_regions(regions: list[VlmRegion], dpi: int = 300) -> list[VlmRegion]:
    """
    Funde regiões de manuscrito/assinatura sobrepostas ou verticalmente contíguas na mesma
    coluna para que parágrafos manuscritos sejam enviados inteiros ao VLM sem cortes de linha.
    """
    if len(regions) <= 1:
        return list(regions)

    dpi_scale = max(0.5, min(2.0, float(dpi) / 300.0))
    max_v_gap = 42.0 * dpi_scale
    merged = list(regions)
    changed = True

    while changed:
        changed = False
        for i in range(len(merged)):
            r1 = merged[i]
            if r1.label not in ("manuscrito", "assinatura"):
                continue
            for j in range(i + 1, len(merged)):
                r2 = merged[j]
                if r2.label not in ("manuscrito", "assinatura"):
                    continue
                iou = r1.bbox.iou(r2.bbox)
                ix0 = max(r1.bbox.x0, r2.bbox.x0)
                ix1 = min(r1.bbox.x1, r2.bbox.x1)
                h_overlap = max(0.0, ix1 - ix0)
                min_w = max(1.0, min(r1.bbox.width, r2.bbox.width))
                v_gap = max(0.0, max(r1.bbox.y0, r2.bbox.y0) - min(r1.bbox.y1, r2.bbox.y1))

                if iou > 0.05 or (h_overlap / min_w >= 0.35 and v_gap <= max_v_gap):
                    new_lbl = "manuscrito" if "manuscrito" in (r1.label, r2.label) else r1.label
                    merged[i] = VlmRegion(bbox=r1.bbox.union(r2.bbox), label=new_lbl)
                    merged.pop(j)
                    changed = True
                    break
            if changed:
                break

    return merged


def _sanitize_err(exc: BaseException) -> str:
    """Mascara credenciais e URLs sensíveis em mensagens de erro do VLM."""
    try:
        from src.engines.providers.api_provider import sanitize_error_message
        return sanitize_error_message(str(exc))
    except Exception:
        return str(exc)


def _get_solid_printed_neighbors(target: OcrBlock, blocks: list[OcrBlock]) -> list[OcrBlock]:
    """Retorna blocos impressos sólidos vizinhos não roteados ao VLM."""
    return [
        ob
        for ob in blocks
        if ob is not target
        and not getattr(ob, "routed_to_vlm", False)
        and not getattr(ob, "is_orphan", False)
        and getattr(ob, "label", "impresso") == "impresso"
        and ob.bbox.area > 0.0
    ]


def _clamp_safe_crop_bbox(
    block: OcrBlock,
    exp_bbox: BBox,
    solid_neighbors: list[OcrBlock],
) -> BBox:
    """
    Clampa as bordas do recorte expandido para impedir invasão de blocos impressos
    sólidos adjacentes que não pertencem ao bloco alvo.
    """
    nx0, ny0, nx1, ny1 = float(exp_bbox.x0), float(exp_bbox.y0), float(exp_bbox.x1), float(exp_bbox.y1)
    bx0, by0, bx1, by1 = float(block.bbox.x0), float(block.bbox.y0), float(block.bbox.x1), float(block.bbox.y1)

    for ob in solid_neighbors:
        ix0 = max(bx0, ob.bbox.x0)
        iy0 = max(by0, ob.bbox.y0)
        ix1 = min(bx1, ob.bbox.x1)
        iy1 = min(by1, ob.bbox.y1)
        inter_b = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
        if (inter_b / ob.bbox.area) >= 0.05:
            continue

        h_overlap = min(bx1, ob.bbox.x1) > max(bx0, ob.bbox.x0)
        if not h_overlap:
            continue

        if ob.bbox.y1 <= by0 + 4.0 and ny0 < ob.bbox.y1:
            ny0 = max(ny0, min(by0, ob.bbox.y1 + 1.0))
        if ob.bbox.y0 >= by1 - 4.0 and ny1 > ob.bbox.y0:
            ny1 = min(ny1, max(by1, ob.bbox.y0 - 1.0))

    if nx1 <= nx0:
        nx0, nx1 = float(exp_bbox.x0), float(exp_bbox.x1)
    if ny1 <= ny0:
        ny0, ny1 = float(exp_bbox.y0), float(exp_bbox.y1)
    return BBox(x0=nx0, y0=ny0, x1=nx1, y1=ny1)


def _mask_neighbor_padding_strips(
    crop_rgb: Any,
    crop_x0: int,
    crop_y0: int,
    block: OcrBlock,
    solid_neighbors: list[OcrBlock],
) -> Any:
    """
    Mascara com branco eventual faixa residual de bloco impresso vizinho que
    ainda encoste na margem de padding estritamente fora de `block.bbox`.
    """
    if crop_rgb is None or getattr(crop_rgb, "size", 0) == 0:
        return crop_rgb
    ch, cw = crop_rgb.shape[:2]
    crop_x1 = crop_x0 + cw
    crop_y1 = crop_y0 + ch
    copied = None

    for ob in solid_neighbors:
        # Considera apenas a porção do vizinho que está dentro do crop e estritamente fora de block.bbox
        ox0 = max(crop_x0, int(round(ob.bbox.x0)))
        ox1 = min(crop_x1, int(round(ob.bbox.x1)))
        if ox1 <= ox0:
            continue

        strips: list[tuple[int, int]] = []
        if ob.bbox.y0 < block.bbox.y0:
            sy0 = max(crop_y0, int(round(ob.bbox.y0)))
            sy1 = min(crop_y1, int(round(min(ob.bbox.y1, block.bbox.y0))))
            if sy1 > sy0:
                strips.append((sy0, sy1))
        if ob.bbox.y1 > block.bbox.y1:
            sy0 = max(crop_y0, int(round(max(ob.bbox.y0, block.bbox.y1))))
            sy1 = min(crop_y1, int(round(ob.bbox.y1)))
            if sy1 > sy0:
                strips.append((sy0, sy1))

        for sy0, sy1 in strips:
            if copied is None:
                copied = crop_rgb.copy()
            copied[sy0 - crop_y0 : sy1 - crop_y0, ox0 - crop_x0 : ox1 - crop_x0] = 255

    return copied if copied is not None else crop_rgb


def _strip_boundary_echo_lines(
    vlm_text: str,
    block: OcrBlock,
    solid_neighbors: list[OcrBlock],
    dpi_scale: float = 1.0,
) -> str:
    """
    Remove eco da linha impressa imediatamente acima/abaixo quando o VLM captura
    acidentalmente a borda de um bloco impresso sólido vizinho no recorte.
    """
    if not vlm_text or not solid_neighbors:
        return vlm_text
    if getattr(block, "label", "impresso") not in ("manuscrito", "assinatura", "carimbo") and not getattr(
        block, "is_orphan", False
    ):
        return vlm_text

    vlm_lines = [ln for ln in vlm_text.splitlines() if ln.strip()]
    if len(vlm_lines) < 2:
        return vlm_text

    bw = max(1.0, block.bbox.width)

    def _has_horiz_overlap(ob: OcrBlock) -> bool:
        inter_x = max(0.0, min(block.bbox.x1, ob.bbox.x1) - max(block.bbox.x0, ob.bbox.x0))
        return (inter_x / max(1.0, min(bw, ob.bbox.width))) >= 0.25

    # Verifica linha superior ecoada
    top_neighbors = [
        ob
        for ob in solid_neighbors
        if ob.bbox.y1 <= block.bbox.y0 + 35.0 * dpi_scale
        and ob.bbox.y1 >= block.bbox.y0 - 80.0 * dpi_scale
        and _has_horiz_overlap(ob)
    ]
    for ob in top_neighbors:
        ob_lines = getattr(ob, "lines", []) or []
        cands = [ob_lines[-1].text] if ob_lines else []
        cands.append(ob.text)
        if any(compute_text_similarity(vlm_lines[0], c) >= 0.80 for c in cands if c.strip()):
            vlm_lines.pop(0)
            break

    if len(vlm_lines) >= 2:
        bot_neighbors = [
            ob
            for ob in solid_neighbors
            if ob.bbox.y0 >= block.bbox.y1 - 35.0 * dpi_scale
            and ob.bbox.y0 <= block.bbox.y1 + 80.0 * dpi_scale
            and _has_horiz_overlap(ob)
        ]
        for ob in bot_neighbors:
            ob_lines = getattr(ob, "lines", []) or []
            cands = [ob_lines[0].text] if ob_lines else []
            cands.append(ob.text)
            if any(compute_text_similarity(vlm_lines[-1], c) >= 0.80 for c in cands if c.strip()):
                vlm_lines.pop()
                break

    return "\n".join(vlm_lines)


class HybridOcrPipeline:
    """
    Pipeline mestre de OCR Híbrido multimodal para processos administrativos volumosos.
    Combina a velocidade e precisão geométrica do Tesseract 5 com o discernimento
    visual avançado do modelo multimodal VLM (Qwen) em blocos incertos, rasurados,
    manuscritos e carimbos institucionais da CGM-Rio.
    """

    def __init__(
        self,
        mode: Union[OcrMode, str] = OcrMode.HYBRID,
        lang: str = "por",
        vlm: Optional[VlmProtocol] = None,
        detect_handwriting: bool = True,
        force_ocr: bool = False,
        auto_deskew: bool = True,
        enable_osd: bool = True,
        remove_blank: bool = False,
        pdfa: bool = True,
        export_markdown: bool = False,
        acceleration: str = "auto",
        dpi: int = OCR_DPI,
        checkpoint_frequency: Optional[int] = None,
        pages: Optional[list[int]] = None,
        export_only_selected_pages: bool = False,
        model_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
    ):
        """
        Inicializa o pipeline de OCR Híbrido com parâmetros operacionais auditáveis.

        :param mode: Modo de operação ('fast', 'hybrid', 'accurate').
        :param lang: Idioma para o motor Tesseract (padrão 'por').
        :param vlm: Instância injetada compatível com VlmProtocol (ou None para gerenciar localmente).
        :param detect_handwriting: Ativa varredura global da página com VLM para localizar manuscritos e carimbos.
        :param force_ocr: Força reexecução do OCR eliminando camadas invisíveis prévias.
        :param auto_deskew: Aplica retificação automática de inclinação residual da prancha.
        :param enable_osd: Aplica rotação ortogonal automática baseada em orientação de texto.
        :param remove_blank: Descarta folhas identificadas como em branco no PDF final.
        :param pdfa: Injeta metadados de conformidade com a norma ISO 19005-2 (PDF/A-2b).
        :param export_markdown: Salva arquivo consolidado .md com as transcrições das páginas.
        :param acceleration: Modo de aceleração de hardware ('auto', 'gpu', 'cpu').
        :param dpi: Resolução de renderização em DPI (padrão 300).
        :param checkpoint_frequency: Intervalo de páginas para persistência de checkpoint em disco.
        :param pages: Lista de páginas 1-based para processamento (None processa todas).
        :param export_only_selected_pages: Se True, exporta no PDF final apenas as páginas selecionadas.
        """
        if isinstance(mode, str):
            self.mode = OcrMode(mode.strip().lower())
        else:
            self.mode = mode

        self.lang = lang
        self.vlm = vlm
        self.detect_handwriting = detect_handwriting
        self.force_ocr = force_ocr
        self.auto_deskew = auto_deskew
        self.enable_osd = enable_osd
        self.remove_blank = remove_blank
        self.pdfa = pdfa
        self.export_markdown = export_markdown
        self.acceleration = acceleration
        self.dpi = dpi
        raw_freq = CHECKPOINT_FREQUENCY if checkpoint_frequency is None else checkpoint_frequency
        self.checkpoint_frequency = max(1, int(raw_freq))
        self.pages = pages
        self.export_only_selected_pages = export_only_selected_pages
        self.model_path = model_path
        self.thinking_mode = bool(thinking_mode)

        # Rastreabilidade de contingência e fallback de hardware
        self.fallback_triggered: bool = False
        self.fallback_reason: str = ""
        self.effective_mode: OcrMode = self.mode
        self._progress_current: int = 0
        self._progress_total: int = 0

    def process_single_page(
        self,
        page: fitz.Page,
        page_number: int,
        active_vlm: Optional[VlmProtocol],
        rules_prompt: str = "",
        worker=None,
        effective_mode: Optional[OcrMode] = None,
    ) -> PageResult:
        """
        Processa individualmente uma única folha do documento PDF:
        1. Avalia existência prévia de texto digital vetorial nativo.
        2. Renderiza a prancha e executa pré-processamento geométrico (OSD + Deskew).
        3. Identifica e sinaliza folhas em branco.
        4. Extrai a geometria inicial via Tesseract 5.
        5. Se ativado, aciona o modelo VLM para regiões incertas/manuscritas e aplica guardrails.
        6. Posiciona as palavras no espaço de pontos PDF (72 DPI).
        7. Grava a camada de texto invisível (render_mode=3) com preservação de imagens originais.
        8. Retorna o PageResult consolidado.

        :param page: Objeto `fitz.Page` da folha a ser processada.
        :param page_number: Número ordinal da folha (1-based).
        :param active_vlm: Sessão ativa do modelo VLM ou None se em modo Fast/fallback.
        :param rules_prompt: Diretrizes institucionais de conformidade da CGM-Rio.
        :param worker: Objeto de controle assíncrono para pausas e cancelamentos.
        :return: Resultado estruturado `PageResult`.
        """
        active_mode = (
            effective_mode
            if effective_mode is not None
            else (getattr(self, "_active_run_mode", None) or self.mode)
        )
        # 1. Verificação de texto digital preexistente na folha
        raw_existing_text = page.get_text().strip()
        has_substantial_text = len(raw_existing_text) > 50
        visible_native_rects: list[fitz.Rect] = []

        if self.force_ocr:
            # Remoção cirúrgica e estritamente lossless de camadas OCR invisíveis prévias
            strip_existing_invisible_ocr_text(page)
        else:
            has_dominant_image = False
            try:
                page_area = max(1.0, float(page.rect.get_area()))
                for img in page.get_images(full=True):
                    for r in page.get_image_rects(img[0]):
                        if (float(r.get_area()) / page_area) >= 0.25:
                            has_dominant_image = True
                            break
                    if has_dominant_image:
                        break
            except Exception:
                has_dominant_image = False

            # Se não estamos forçando novo OCR e a página já possui texto digital vetorial nativo
            # (sem imagem escaneada dominante subjacente ou já amplamente transcrita)
            if has_substantial_text and (not has_dominant_image or len(raw_existing_text) >= 400):
                logger.info(
                    f"Folha {page_number}: Ignorada por já conter texto nativo vetorial "
                    f"({len(raw_existing_text)} caracteres)."
                )
                return PageResult(
                    page_number=page_number,
                    skipped_existing_text=True,
                    markdown_text=raw_existing_text,
                )
            if raw_existing_text:
                try:
                    # Usa get_texttrace() para ignorar texto invisível prévio (render_mode == 3)
                    for span in page.get_texttrace():
                        if span.get("type") == 3:
                            continue
                        bbox = span.get("bbox")
                        if bbox and len(bbox) == 4:
                            r = fitz.Rect(bbox)
                            if r.width > 0 and r.height > 0:
                                visible_native_rects.append(r)
                except Exception as exc_dict:
                    logger.debug(f"Falha ao extrair spans nativos na folha {page_number}: {exc_dict}")

        # 2. Renderização em alta definição e retificação geométrica (OSD e Deskew)
        prep = prepare_page(
            page=page,
            dpi=self.dpi,
            auto_deskew=self.auto_deskew,
            enable_osd=self.enable_osd,
        )
        if worker and worker.is_cancelled:
            return PageResult(
                page_number=page_number,
                osd_rotation_deg=prep.osd_rotation_deg,
                deskew_angle_deg=prep.deskew_angle_deg,
            )

        # 3. Diagnóstico de folha em branco
        if prep.is_blank:
            logger.info(f"Folha {page_number}: Diagnosticada como em branco.")
            return PageResult(
                page_number=page_number,
                is_blank=True,
                osd_rotation_deg=prep.osd_rotation_deg,
                deskew_angle_deg=prep.deskew_angle_deg,
            )

        # 4. Extração de layout e hierarquia geométrica de blocos via Tesseract 5
        # Desativa resgate CLAHE (--psm 6) quando o VLM está ativo para impedir fragmentação espúria de manuscritos
        use_tess_rescue = active_vlm is None or active_mode == OcrMode.FAST
        try:
            tess_sig = inspect.signature(extract_tesseract_layout)
            tess_params = tess_sig.parameters
            supports_rescue_kw = (
                "enable_rescue" in tess_params
                or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in tess_params.values())
            )
            if supports_rescue_kw:
                blocks: list[OcrBlock] = extract_tesseract_layout(
                    prep.rgb, lang=self.lang, enable_rescue=use_tess_rescue
                )
            else:
                blocks = extract_tesseract_layout(prep.rgb, lang=self.lang)
        except TypeError:
            blocks = extract_tesseract_layout(prep.rgb, lang=self.lang)

        if worker and worker.is_cancelled:
            return PageResult(
                page_number=page_number,
                osd_rotation_deg=prep.osd_rotation_deg,
                deskew_angle_deg=prep.deskew_angle_deg,
            )

        # 5. Roteamento inteligente e transcrição multimodal com VLM local
        if active_vlm is not None and active_mode in (OcrMode.HYBRID, OcrMode.ACCURATE):
            try:
                tc_sig = inspect.signature(active_vlm.transcribe_crop)
                tc_params = tc_sig.parameters
                accepts_kwargs = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in tc_params.values()
                )
                supports_thinking = accepts_kwargs or ("thinking_mode" in tc_params)
                supports_lang = accepts_kwargs or ("lang" in tc_params)
            except Exception:
                supports_thinking = True
                supports_lang = True

            # 5.A Modo Preciso (ACCURATE) em folhas manuscritas/degradadas: envia a página inteira direto ao VLM
            full_page_succeeded = False
            if _should_transcribe_full_page_with_vlm(blocks, active_mode):
                if worker:
                    worker.check_pause()
                    if worker.is_cancelled:
                        return PageResult(
                            page_number=page_number,
                            osd_rotation_deg=prep.osd_rotation_deg,
                            deskew_angle_deg=prep.deskew_angle_deg,
                        )
                    if hasattr(worker, "emit_progress"):
                        worker.emit_progress(
                            self._progress_current,
                            max(1, self._progress_total or page_number),
                            f"Folha {page_number}: transcrevendo página inteira via VLM (modo Preciso)...",
                        )
                try:
                    fp_kwargs: dict[str, Any] = {
                        "crop_rgb": prep.rgb,
                        "tesseract_hint": "",
                        "label": "pagina_completa",
                        "rules_prompt": rules_prompt,
                    }
                    if supports_thinking:
                        fp_kwargs["thinking_mode"] = self.thinking_mode
                    if supports_lang:
                        fp_kwargs["lang"] = self.lang
                    fp_vlm_txt = active_vlm.transcribe_crop(**fp_kwargs)
                except (PermissionError, ValueError):
                    raise
                except Exception as exc_fp:
                    logger.warning(
                        f"Folha {page_number}: Falha na transcrição VLM de página inteira ({_sanitize_err(exc_fp)}). "
                        "Recorrendo ao roteamento por blocos."
                    )
                    fp_vlm_txt = ""

                if worker and worker.is_cancelled:
                    return PageResult(
                        page_number=page_number,
                        osd_rotation_deg=prep.osd_rotation_deg,
                        deskew_angle_deg=prep.deskew_angle_deg,
                    )

                if fp_vlm_txt and fp_vlm_txt.strip():
                    accepted_fp, fp_blocks, fp_decision = align_full_page_vlm_with_anchors(
                        page_bgr=prep.cv_bgr,
                        tess_blocks=blocks,
                        vlm_text=fp_vlm_txt,
                        dpi=prep.dpi,
                    )
                    if accepted_fp and fp_blocks:
                        blocks = fp_blocks
                        full_page_succeeded = True
                        total_fp_lines = sum(len(getattr(b, "lines", [])) for b in fp_blocks)
                        logger.info(
                            f"Folha {page_number}: Transcrita integralmente via VLM em modo Preciso "
                            f"({len(fp_blocks)} bloco(s), {total_fp_lines} linhas, decisão={fp_decision})."
                        )

            # 5.B Fluxo híbrido por macro-regiões e blocos (ou contingência caso 5.A não se aplique)
            if not full_page_succeeded:
                vlm_regions: list[VlmRegion] = []
                if self.detect_handwriting:
                    if worker and worker.is_cancelled:
                        return PageResult(
                            page_number=page_number,
                            osd_rotation_deg=prep.osd_rotation_deg,
                            deskew_angle_deg=prep.deskew_angle_deg,
                        )
                    if worker and hasattr(worker, "emit_progress"):
                        worker.emit_progress(
                            self._progress_current,
                            max(1, self._progress_total or page_number),
                            f"Folha {page_number}: analisando regiões visuais e manuscritos (VLM)...",
                        )
                    try:
                        vlm_regions = active_vlm.locate_regions(prep.rgb)
                    except (PermissionError, ValueError):
                        raise
                    except Exception as exc_locate:
                        logger.warning(
                            f"Folha {page_number}: Erro ao localizar regiões via VLM ({_sanitize_err(exc_locate)}). "
                            "Prosseguindo apenas com os blocos mapeados pelo Tesseract."
                        )
                        vlm_regions = []

                    if worker and worker.is_cancelled:
                        return PageResult(
                            page_number=page_number,
                            osd_rotation_deg=prep.osd_rotation_deg,
                            deskew_angle_deg=prep.deskew_angle_deg,
                        )

                    # Detecção morfológica de tinta não mapeada preservando macro-regiões completas
                    try:
                        ink_regions = detect_unmapped_ink_regions(prep.bgr, blocks, dpi=prep.dpi)
                        for ir in ink_regions:
                            ir_area = max(1e-6, ir.bbox.area)
                            already_covered = False
                            remaining_vlm: list[VlmRegion] = []
                            unified_ir_bbox = ir.bbox

                            for vr in vlm_regions:
                                vr_area = max(1e-6, vr.bbox.area)
                                ix0 = max(ir.bbox.x0, vr.bbox.x0)
                                iy0 = max(ir.bbox.y0, vr.bbox.y0)
                                ix1 = min(ir.bbox.x1, vr.bbox.x1)
                                iy1 = min(ir.bbox.y1, vr.bbox.y1)
                                inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
                                iou = ir.bbox.iou(vr.bbox)

                                if iou >= 0.50 or (inter / ir_area) >= 0.70:
                                    vr.bbox = vr.bbox.union(ir.bbox)
                                    already_covered = True
                                    remaining_vlm.append(vr)
                                elif (
                                    vr.label in ("manuscrito", "assinatura")
                                    and (inter / vr_area) >= 0.55
                                    and ir_area > vr_area
                                ):
                                    # Sub-caixa menor do VLM contida dentro da mancha manuscrita maior:
                                    # unifica na macro-região ir em vez de suprimir o restante do manuscrito
                                    unified_ir_bbox = unified_ir_bbox.union(vr.bbox)
                                else:
                                    remaining_vlm.append(vr)

                            vlm_regions = remaining_vlm
                            if not already_covered:
                                ir.bbox = unified_ir_bbox
                                vlm_regions.append(ir)
                    except Exception as exc_ink:
                        logger.warning(
                            f"Folha {page_number}: Erro na detecção morfológica de tinta ({exc_ink})."
                        )

                    vlm_regions = _merge_contiguous_handwriting_regions(vlm_regions, dpi=prep.dpi)

                # Fusão de regiões visuais com blocos do Tesseract e decisão de roteamento
                blocks = merge_vlm_regions_with_tesseract_blocks(
                    tess_blocks=blocks,
                    vlm_regions=vlm_regions,
                    page_bgr=prep.cv_bgr,
                    mode=active_mode,
                )

                # Transcreve apenas os blocos elegíveis marcados pelo roteador no merge
                vlm_blocks = [b for b in blocks if getattr(b, "routed_to_vlm", False)]
                total_vlm_blocks = len(vlm_blocks)
                dpi_scale = max(0.5, min(2.0, float(prep.dpi) / 300.0))

                for idx_b, b in enumerate(vlm_blocks, start=1):
                    if worker:
                        worker.check_pause()
                        if worker.is_cancelled:
                            break
                        if hasattr(worker, "emit_progress"):
                            worker.emit_progress(
                                self._progress_current,
                                max(1, self._progress_total or page_number),
                                f"Folha {page_number}: transcrevendo bloco {idx_b}/{total_vlm_blocks} via VLM...",
                            )

                    # Expansão proporcional ao DPI (margem generosa para manuscritos/assinaturas evitando corte de borda)
                    base_pad = 24.0 if b.label in ("manuscrito", "assinatura") else 14.0
                    crop_pad = max(8.0, round(base_pad * dpi_scale, 1))
                    solid_neighbors = _get_solid_printed_neighbors(b, blocks)
                    exp_bbox = _clamp_safe_crop_bbox(
                        b,
                        b.bbox.expand(crop_pad, prep.width_px, prep.height_px),
                        solid_neighbors,
                    )
                    y0, y1 = int(round(exp_bbox.y0)), int(round(exp_bbox.y1))
                    x0, x1 = int(round(exp_bbox.x0)), int(round(exp_bbox.x1))

                    crop_rgb = _mask_neighbor_padding_strips(
                        prep.rgb[y0:y1, x0:x1], x0, y0, b, solid_neighbors
                    )
                    crop_bgr = prep.cv_bgr[y0:y1, x0:x1]

                    if crop_rgb.size == 0:
                        continue

                    # Transcrição visual via VLM local com dicas do Tesseract e regras de conformidade
                    try:
                        tc_kwargs = {
                            "crop_rgb": crop_rgb,
                            "tesseract_hint": b.text,
                            "label": b.label,
                            "rules_prompt": rules_prompt,
                        }
                        if supports_thinking:
                            tc_kwargs["thinking_mode"] = self.thinking_mode
                        if supports_lang:
                            tc_kwargs["lang"] = self.lang
                        vlm_txt = active_vlm.transcribe_crop(**tc_kwargs)
                    except (PermissionError, ValueError):
                        raise
                    except Exception as exc_trans:
                        logger.warning(
                            f"Folha {page_number}, bloco {b.block_id}: Falha ao transcrever com VLM ({_sanitize_err(exc_trans)}). "
                            "Mantendo texto original do Tesseract."
                        )
                        vlm_txt = ""

                    if worker and worker.is_cancelled:
                        break

                    vlm_txt = _strip_boundary_echo_lines(vlm_txt, b, solid_neighbors, dpi_scale=dpi_scale)
                    b.vlm_raw_text = vlm_txt

                    # Auditoria anti-alucinação e alinhamento geométrico de palavras
                    by0 = max(0, min(prep.height_px, int(round(b.bbox.y0))))
                    by1 = max(0, min(prep.height_px, int(round(b.bbox.y1))))
                    bx0 = max(0, min(prep.width_px, int(round(b.bbox.x0))))
                    bx1 = max(0, min(prep.width_px, int(round(b.bbox.x1))))
                    block_crop_bgr = prep.cv_bgr[by0:by1, bx0:bx1]

                    accepted, new_lines, decision = validate_and_align(
                        block=b,
                        vlm_text=vlm_txt,
                        crop_bgr=block_crop_bgr if block_crop_bgr.size > 0 else crop_bgr,
                        trust_vlm=(active_mode == OcrMode.ACCURATE),
                    )
                    b.guard_decision = decision
                    if accepted:
                        b.lines = new_lines
                    else:
                        backup_lines = getattr(b, "_pre_vlm_lines_backup", None)
                        absorbed = getattr(b, "_absorbed_blocks", None)
                        if backup_lines:
                            b.lines = backup_lines
                            b.is_orphan = False
                        if absorbed and b in blocks:
                            idx_rep = blocks.index(b)
                            if b.lines:
                                blocks[idx_rep + 1 : idx_rep + 1] = absorbed
                            else:
                                blocks[idx_rep : idx_rep + 1] = absorbed

        if worker and worker.is_cancelled:
            return PageResult(
                page_number=page_number,
                osd_rotation_deg=prep.osd_rotation_deg,
                deskew_angle_deg=prep.deskew_angle_deg,
            )

        # Deduplicação espacial determinística pós-VLM para eliminar sobreposições residuais
        blocks = deduplicate_overlapping_lines(blocks)

        # 6. Mapeamento matemático das palavras para coordenadas tipográficas PDF (72 DPI)
        placed_words = build_placed_words(page, prep, blocks)
        if visible_native_rects and placed_words:
            filtered_words = []
            for pw in placed_words:
                pr = fitz.Rect(pw.rect_pdf)
                cx = (pr.x0 + pr.x1) / 2.0
                cy = (pr.y0 + pr.y1) / 2.0
                overlaps_native = any(
                    vr.contains(fitz.Point(cx, cy))
                    or (
                        (pr & vr).get_area() / max(1e-6, min(pr.get_area(), vr.get_area())) >= 0.45
                    )
                    for vr in visible_native_rects
                )
                if not overlaps_native:
                    filtered_words.append(pw)
            placed_words = filtered_words

        # 7. Injeção da camada de texto invisível (render_mode=3) com fonte GlyphLessFont
        write_invisible_text_layer(page, placed_words)

        # 8. Compilação da transcrição estruturada em Markdown
        md_text = "\n\n".join(b.text for b in blocks if b.text.strip())

        return PageResult(
            page_number=page_number,
            skipped_existing_text=False,
            is_blank=False,
            osd_rotation_deg=prep.osd_rotation_deg,
            deskew_angle_deg=prep.deskew_angle_deg,
            blocks=blocks,
            placed_words=placed_words,
            markdown_text=md_text,
        )

    def run(
        self,
        input_path: str,
        output_path: str,
        worker=None,
        checkpoint_frequency: Optional[int] = None,
        pages: Optional[list[int]] = None,
        export_only_selected_pages: Optional[bool] = None,
        resume_state: Optional[dict[str, Any]] = None,
    ) -> str:
        """
        Executa o pipeline completo de processamento de OCR em streaming sobre o documento.
        Garante isolamento de processos volumosos em lotes de 50 páginas (RNF03),
        persistência atômica de checkpoints incrementais (RNF05) e geração de PDF/A-2b.
        """
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_ocr_{uuid.uuid4().hex}.pdf"

        freq = checkpoint_frequency or self.checkpoint_frequency or CHECKPOINT_FREQUENCY
        effective_pages = pages if pages is not None else self.pages
        only_selected = export_only_selected_pages if export_only_selected_pages is not None else self.export_only_selected_pages

        if worker and worker.is_cancelled:
            worker.emit_finished(False, "")
            return ""

        # Carrega regras ativas de conformidade documental cadastradas no banco local
        # (omitindo STRIP_HEADERS, CONSOLIDATE_MD e FIX_PUNCTUATION no OCR pesquisável)
        rules_prompt = ""
        try:
            active_rules = get_active_prompt_rules()
            if active_rules:
                filtered_rules = [
                    r
                    for r in active_rules
                    if not (
                        isinstance(r, dict)
                        and str(r.get("code", "")).strip().upper() in OCR_EXCLUDED_RULE_CODES
                    )
                ]
                rules_prompt = "\n".join(
                    r if isinstance(r, str) else f"- {r.get('title', '')}: {r.get('system_prompt', '')}"
                    for r in filtered_rules
                )
        except Exception as exc_rules:
            logger.debug(f"Não foi possível carregar regras de prompt ativas: {exc_rules}")

        # Gerenciamento de ciclo de vida do modelo VLM local sob demanda (lazy-init na primeira página elegível)
        from src.engines.local_ai_engine import VLMSession, VLMUnavailableError
        from src.engines.pdf_structural import PDFStructuralEngine

        vlm_session_managed: Optional[VLMSession] = None
        active_vlm: Optional[VlmProtocol] = self.vlm
        effective_mode: OcrMode = self.mode
        self.effective_mode = self.mode
        self.fallback_triggered = False
        self.fallback_reason = ""
        vlm_init_attempted = False

        def _ensure_vlm_ready() -> None:
            nonlocal vlm_session_managed, active_vlm, effective_mode, vlm_init_attempted
            if vlm_init_attempted or active_vlm is not None or effective_mode not in (OcrMode.HYBRID, OcrMode.ACCURATE):
                return
            vlm_init_attempted = True
            if worker and hasattr(worker, "emit_progress"):
                worker.emit_progress(0, 1, "Inicializando modelo de IA local (VLM)...")
            try:
                vlm_session_managed = VLMSession(
                    model_path=self.model_path,
                    acceleration=self.acceleration,
                )
                vlm_session_managed.__enter__()
                active_vlm = vlm_session_managed
                logger.info("Sessão VLM local inicializada com sucesso para o pipeline.")
            except (VLMUnavailableError, Exception) as exc_vlm:
                safe_exc_vlm = _sanitize_err(exc_vlm)
                logger.warning(
                    f"VLM indisponível ({safe_exc_vlm}). Ativando fallback automático para modo FAST (Tesseract puro)."
                )
                self.fallback_triggered = True
                self.fallback_reason = safe_exc_vlm
                effective_mode = OcrMode.FAST
                self.effective_mode = OcrMode.FAST
                active_vlm = None
                if vlm_session_managed is not None:
                    try:
                        vlm_session_managed.close()
                    except Exception:
                        pass
                    vlm_session_managed = None

        src_doc: Optional[fitz.Document] = None
        output_doc: Optional[fitz.Document] = None
        cancelled = False
        all_md_pages: list[str] = []
        doc_hash = ""
        self._active_run_mode = effective_mode
        try:
            src_doc = PDFStructuralEngine.open_document_as_pdf(input_path)
            total_pages = len(src_doc)

            try:
                doc_hash = compute_file_sha256(input_path)
            except Exception:
                doc_hash = hashlib.sha256(
                    str(Path(input_path).resolve()).encode("utf-8", errors="replace")
                ).hexdigest()

            job_dir = CheckpointManager.get_job_dir(doc_hash)
            partial_pdf_path = job_dir / "partial.pdf"
            if effective_pages is not None:
                selected_set = {p for p in effective_pages if 1 <= p <= total_pages}
            else:
                selected_set = set(range(1, total_pages + 1))
            total_to_ocr = max(1, len(selected_set))

            # Recuperação de estado anterior se retomado
            completed_pages_list: list[int] = []
            inserted_pages_list: list[int] = []
            output_doc = fitz.open()

            expected_sig = {
                "pages": sorted(selected_set),
                "export_only_selected_pages": only_selected,
                "remove_blank": self.remove_blank,
                "force_ocr": self.force_ocr,
            }

            if resume_state and partial_pdf_path.is_file() and partial_pdf_path.stat().st_size > 0:
                try:
                    saved_opts = resume_state.get("options") or {}
                    saved_sig = {
                        "pages": saved_opts.get("pages"),
                        "export_only_selected_pages": saved_opts.get("export_only_selected_pages"),
                        "remove_blank": saved_opts.get("remove_blank"),
                        "force_ocr": saved_opts.get("force_ocr"),
                    }
                    if any(v is not None for v in saved_sig.values()) and saved_sig != expected_sig:
                        raise ValueError("Opções do checkpoint incompatíveis com a execução atual.")

                    # Carrega para um documento novo em memória e fecha partial_pdf_path imediatamente,
                    # evitando lock de arquivo (PermissionError) no os.replace() dos checkpoints no Windows.
                    with fitz.open(str(partial_pdf_path)) as prev_doc:
                        completed_pages_list = list(resume_state.get("completed_pages", []))
                        inserted_pages_list = list(resume_state.get("inserted_pages", completed_pages_list))
                        if len(prev_doc) != len(inserted_pages_list):
                            raise ValueError(
                                f"Contagem divergente no checkpoint ({len(prev_doc)} != {len(inserted_pages_list)})."
                            )
                        output_doc.insert_pdf(prev_doc)
                    all_md_pages = list(resume_state.get("markdown_pages", []))
                    logger.info(
                        f"Retomando OCR: {len(completed_pages_list)} páginas reaproveitadas de checkpoint anterior."
                    )
                except Exception as e:
                    logger.warning(f"Falha ao reabrir PDF parcial de checkpoint, iniciando novo: {e}")
                    try:
                        output_doc.close()
                    except Exception:
                        pass
                    output_doc = fitz.open()
                    completed_pages_list = []
                    inserted_pages_list = []
                    all_md_pages = []

            completed_set = set(completed_pages_list)
            inserted_set = set(inserted_pages_list)
            completed_pages = len(completed_pages_list)
            pending_leading_blank_page: Optional[int] = None

            logger.info(
                f"Pipeline OCR ({self.mode.value.upper()}): {total_to_ocr} páginas (de {total_pages}) em {input_path}"
            )

            def _persist_partial_checkpoint(is_final: bool = False):
                """Grava incrementalmente o PDF parcial e o estado em disco."""
                tmp_part: Optional[Path] = None
                try:
                    if output_doc is not None and len(output_doc) > 0 and not is_final:
                        tmp_part = partial_pdf_path.with_name(
                            f"{partial_pdf_path.stem}.{uuid.uuid4().hex[:8]}.tmp"
                        )
                        output_doc.save(str(tmp_part), deflate=True)
                        with open(tmp_part, "r+b") as _fp:
                            _fp.flush()
                            os.fsync(_fp.fileno())
                        os.replace(str(tmp_part), str(partial_pdf_path))
                        tmp_part = None

                    saved_ok = CheckpointManager.save_job_state(
                        input_path=input_path,
                        input_hash=doc_hash,
                        output_path=output_path,
                        total_pages=total_to_ocr,
                        completed_pages=completed_pages_list,
                        partial_pdf_path=str(partial_pdf_path),
                        options={
                            "mode": self.mode.value,
                            "lang": self.lang,
                            **expected_sig,
                        },
                        inserted_pages=inserted_pages_list,
                        markdown_pages=all_md_pages,
                    )
                    if saved_ok is False:
                        logger.warning("Checkpoint v2 não pôde ser persistido em disco.")
                except Exception as ex_p:
                    if tmp_part is not None and tmp_part.exists():
                        try:
                            tmp_part.unlink()
                        except OSError:
                            pass
                    logger.warning(f"Falha ao persistir checkpoint parcial em disco: {ex_p}")

            for chunk in ChunkStreamer.get_chunks(total_pages, batch_size=BATCH_SIZE):
                if worker and worker.is_cancelled:
                    logger.info("Cancelamento detectado antes do início do lote.")
                    break

                for page_idx in chunk.page_indices:
                    if worker:
                        worker.check_pause()
                        if worker.is_cancelled:
                            logger.info(f"Cancelamento detectado na folha {page_idx + 1}.")
                            break

                    page_num = page_idx + 1

                    if page_num not in selected_set:
                        if not only_selected:
                            if page_num in inserted_set:
                                continue
                            output_doc.insert_pdf(src_doc, from_page=page_idx, to_page=page_idx)
                            inserted_pages_list.append(page_num)
                            inserted_set.add(page_num)
                        continue

                    # Se a página já foi processada no checkpoint anterior, pula
                    if page_num in completed_set:
                        continue

                    # Insere a folha original no documento de saída sem recomprimir imagens (lossless)
                    output_doc.insert_pdf(src_doc, from_page=page_idx, to_page=page_idx)
                    inserted_pages_list.append(page_num)
                    inserted_set.add(page_num)
                    target_page = output_doc[-1]

                    # Inicialização tardia do VLM sob demanda quando a folha realmente requer OCR
                    if (
                        active_vlm is None
                        and not vlm_init_attempted
                        and effective_mode in (OcrMode.HYBRID, OcrMode.ACCURATE)
                    ):
                        raw_txt_chk = target_page.get_text().strip()
                        has_img_chk = False
                        if len(raw_txt_chk) > 50 and not self.force_ocr:
                            try:
                                p_area = max(1.0, float(target_page.rect.get_area()))
                                has_img_chk = any(
                                    (float(r.get_area()) / p_area) >= 0.25
                                    for im in target_page.get_images(full=True)
                                    for r in target_page.get_image_rects(im[0])
                                )
                            except Exception:
                                has_img_chk = False
                        needs_ocr_chk = self.force_ocr or len(raw_txt_chk) <= 50 or (has_img_chk and len(raw_txt_chk) < 400)
                        if needs_ocr_chk:
                            _ensure_vlm_ready()
                            self._active_run_mode = effective_mode

                    # Executa o processamento e a injeção da camada de texto na folha
                    self._progress_current = completed_pages
                    self._progress_total = total_to_ocr
                    res = self.process_single_page(
                        page=target_page,
                        page_number=page_num,
                        active_vlm=active_vlm,
                        rules_prompt=rules_prompt,
                        worker=worker,
                    )

                    # Se cancelado durante o processamento da folha, descarta a página incompleta
                    if worker and worker.is_cancelled:
                        if len(output_doc) > 0:
                            output_doc.delete_page(len(output_doc) - 1)
                        if inserted_pages_list and inserted_pages_list[-1] == page_num:
                            inserted_pages_list.pop()
                        inserted_set.discard(page_num)
                        logger.info(f"Cancelamento detectado durante a folha {page_num}; página incompleta descartada.")
                        break

                    # Descarte de páginas em branco se solicitado (inclui folha 1 caso surjam folhas válidas depois)
                    if res.is_blank and self.remove_blank:
                        if len(output_doc) > 1:
                            output_doc.delete_page(len(output_doc) - 1)
                            if inserted_pages_list and inserted_pages_list[-1] == page_num:
                                inserted_pages_list.pop()
                            inserted_set.discard(page_num)
                            logger.info(f"Folha {page_num} removida por ter sido classificada em branco.")
                        else:
                            pending_leading_blank_page = page_num
                    elif (
                        self.remove_blank
                        and pending_leading_blank_page is not None
                        and len(output_doc) > 1
                        and inserted_pages_list
                        and inserted_pages_list[0] == pending_leading_blank_page
                    ):
                        output_doc.delete_page(0)
                        inserted_pages_list.pop(0)
                        inserted_set.discard(pending_leading_blank_page)
                        logger.info(
                            f"Folha inicial {pending_leading_blank_page} removida por ter sido classificada em branco."
                        )
                        pending_leading_blank_page = None

                    if res.markdown_text:
                        all_md_pages.append(f"# Folha {page_num}\n\n{res.markdown_text}")

                    completed_pages_list.append(page_num)
                    completed_set.add(page_num)
                    completed_pages += 1

                    # Notificação de progresso e eventos via worker
                    if worker:
                        worker.emit_progress(
                            completed_pages,
                            total_to_ocr,
                            f"Processando folha {page_num} ({completed_pages} de {total_to_ocr})...",
                        )
                        if hasattr(worker, "signals") and hasattr(worker.signals, "page_completed"):
                            worker.signals.page_completed.emit(page_num, "OK")

                    MemoryGovernor.check_and_reclaim()

                    # Persistência de checkpoint incremental
                    if completed_pages % freq == 0:
                        _persist_partial_checkpoint(is_final=False)

                # Nota: ChunkStreamer.get_chunks já executa MemoryGovernor.enforce_clean_cycle() entre lotes

            cancelled = bool(worker and worker.is_cancelled)

            if cancelled:
                # Preserva o checkpoint parcial para permitir retomada posterior
                if completed_pages > 0:
                    _persist_partial_checkpoint(is_final=False)
                logger.info(
                    f"Processamento OCR cancelado na folha {completed_pages} de {total_pages}. Checkpoint preservado."
                )
            else:
                if len(output_doc) == 0:
                    raise RuntimeError("Nenhuma página válida gerada para o PDF de saída.")

                # Aplicação de metadados ISO 19005-2 (PDF/A-2b)
                if self.pdfa:
                    apply_pdfa2b_metadata(output_doc, title=Path(input_path).stem)

                # Gravação atômica do documento final
                output_doc.save(str(tmp_file), deflate=True, garbage=3)
                with open(tmp_file, "r+b") as _fp_out:
                    _fp_out.flush()
                    os.fsync(_fp_out.fileno())
        except Exception:
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except OSError:
                    pass
            raise
        finally:
            self._active_run_mode = None
            if src_doc is not None:
                try:
                    src_doc.close()
                except Exception as exc_close:
                    logger.debug(f"Erro ao fechar src_doc no pipeline OCR: {exc_close}")
            if output_doc is not None:
                try:
                    output_doc.close()
                except Exception as exc_close:
                    logger.debug(f"Erro ao fechar output_doc no pipeline OCR: {exc_close}")
            if vlm_session_managed is not None:
                try:
                    vlm_session_managed.close()
                except Exception as exc_close:
                    logger.debug(f"Erro ao fechar sessão VLM gerenciada: {exc_close}")
            MemoryGovernor.enforce_clean_cycle()

        # Substituição atômica no disco para prevenir corrupção em caso de desligamento abrupto
        cancelled = bool(worker and worker.is_cancelled)
        if not cancelled:
            if not tmp_file.exists():
                raise RuntimeError("Arquivo PDF temporário de saída não foi gerado.")
            try:
                os.replace(str(tmp_file), str(out_file))
            except Exception:
                tmp_file.unlink(missing_ok=True)
                raise

            # Exportação opcional de transcrições consolidadas em Markdown após consolidação do PDF
            if self.export_markdown and all_md_pages:
                md_path = Path(output_path).with_suffix(".md")
                write_text_atomic(md_path, "\n\n---\n\n".join(all_md_pages))
                logger.info(f"Transcrição Markdown consolidada gerada em: {md_path}")

            # Limpa pasta do job apenas após substituição atômica bem-sucedida
            if doc_hash:
                CheckpointManager.clear_job(doc_hash)
            logger.info(f"Processamento de OCR concluído com sucesso: {output_path}")
        elif tmp_file.exists():
            tmp_file.unlink(missing_ok=True)

        if worker:
            status_info = {
                "fallback_triggered": self.fallback_triggered,
                "fallback_reason": self.fallback_reason,
                "effective_mode": self.effective_mode.value,
            }
            try:
                worker.ocr_status = status_info
            except Exception:
                pass
            worker.emit_finished(not cancelled, str(out_file) if not cancelled else "")

        return str(out_file) if not cancelled else ""
