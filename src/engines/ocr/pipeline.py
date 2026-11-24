"""
Pipeline Unificado de OCR Híbrido (Tesseract 5 + VLM Local Qwen) - Fase 2e.
Executa streaming seguro em lotes de 50 páginas com injeção de camada invisível
lossless (PDF/A-2b ISO 19005-2), checkpoint incremental e controle rigoroso de RAM (< 2,0 GB).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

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
from src.utils.atomic_io import write_text_atomic
from src.utils.hasher import compute_file_sha256
from src.engines.ocr.aligner import (
    align_vlm_to_tesseract_block,
    layout_orphan_block_lines,
    validate_and_align,
)
from src.engines.ocr.guards import evaluate_vlm_block_transcription
from src.engines.ocr.models import (
    BBox,
    OcrBlock,
    OcrMode,
    PageResult,
    VlmProtocol,
    VlmRegion,
)
from src.engines.ocr.preprocess import detect_unmapped_ink_regions, prepare_page
from src.engines.ocr.region_router import (
    merge_vlm_regions_with_tesseract_blocks,
    select_blocks_for_vlm,
    should_route_block_to_vlm,
)
from src.engines.ocr.tesseract_layout import extract_tesseract_layout
from src.engines.ocr.text_layer import (
    apply_pdfa2b_metadata,
    build_placed_words,
    strip_existing_invisible_ocr_text,
    write_invisible_text_layer,
)

logger = logging.getLogger("AuditPDF.OCR.Pipeline")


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
        pages: Optional[List[int]] = None,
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
            self.mode = OcrMode(mode.lower())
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
        self.checkpoint_frequency = checkpoint_frequency or CHECKPOINT_FREQUENCY
        self.pages = pages
        self.export_only_selected_pages = export_only_selected_pages
        self.model_path = model_path
        self.thinking_mode = bool(thinking_mode)

        # Rastreabilidade de contingência e fallback de hardware
        self.fallback_triggered: bool = False
        self.fallback_reason: str = ""
        self._progress_current: int = 0
        self._progress_total: int = 0

    def process_single_page(
        self,
        page: fitz.Page,
        page_number: int,
        active_vlm: Optional[VlmProtocol],
        rules_prompt: str = "",
        worker=None,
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
        # 1. Verificação de texto digital preexistente na folha
        raw_existing_text = page.get_text().strip()
        has_substantial_text = len(raw_existing_text) > 50

        if self.force_ocr:
            # Remoção cirúrgica e estritamente lossless de camadas OCR invisíveis prévias
            strip_existing_invisible_ocr_text(page)
        else:
            # Se não estamos forçando novo OCR e a página já possui texto digital vetorial nativo
            if has_substantial_text:
                logger.info(
                    f"Folha {page_number}: Ignorada por já conter texto nativo vetorial "
                    f"({len(raw_existing_text)} caracteres)."
                )
                return PageResult(
                    page_number=page_number,
                    skipped_existing_text=True,
                    markdown_text=raw_existing_text,
                )

        # 2. Renderização em alta definição e retificação geométrica (OSD e Deskew)
        prep = prepare_page(
            page=page,
            dpi=self.dpi,
            auto_deskew=self.auto_deskew,
            enable_osd=self.enable_osd,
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
        blocks: List[OcrBlock] = extract_tesseract_layout(prep.rgb, lang=self.lang)

        # 5. Roteamento inteligente e transcrição multimodal com VLM local
        if active_vlm is not None and self.mode in (OcrMode.HYBRID, OcrMode.ACCURATE):
            vlm_regions: List[VlmRegion] = []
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
                except Exception as exc_locate:
                    logger.warning(
                        f"Folha {page_number}: Erro ao localizar regiões via VLM ({exc_locate}). "
                        "Prosseguindo apenas com os blocos mapeados pelo Tesseract."
                    )
                    vlm_regions = []

                if worker and worker.is_cancelled:
                    return PageResult(
                        page_number=page_number,
                        osd_rotation_deg=prep.osd_rotation_deg,
                        deskew_angle_deg=prep.deskew_angle_deg,
                    )

                # Detecção morfológica de tinta não mapeada (manuscritos negligenciados pelo Tesseract)
                try:
                    ink_regions = detect_unmapped_ink_regions(prep.bgr, blocks)
                    for ir in ink_regions:
                        if not any(ir.bbox.iou(vr.bbox) >= 0.50 for vr in vlm_regions):
                            vlm_regions.append(ir)
                except Exception as exc_ink:
                    logger.warning(
                        f"Folha {page_number}: Erro na detecção morfológica de tinta ({exc_ink})."
                    )

            # Fusão de regiões visuais com blocos do Tesseract e decisão de roteamento
            blocks = merge_vlm_regions_with_tesseract_blocks(
                tess_blocks=blocks,
                vlm_regions=vlm_regions,
                page_bgr=prep.cv_bgr,
                mode=self.mode,
            )

            # Transcreve apenas os blocos elegíveis selecionados pelo roteador
            vlm_blocks = select_blocks_for_vlm(blocks, mode=self.mode)
            total_vlm_blocks = len(vlm_blocks)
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

                # Expansão suave da bounding box com margem de 8 pixels para contexto
                exp_bbox = b.bbox.expand(8.0, prep.width_px, prep.height_px)
                y0, y1 = int(round(exp_bbox.y0)), int(round(exp_bbox.y1))
                x0, x1 = int(round(exp_bbox.x0)), int(round(exp_bbox.x1))

                crop_rgb = prep.rgb[y0:y1, x0:x1]
                crop_bgr = prep.cv_bgr[y0:y1, x0:x1]

                if crop_rgb.size == 0:
                    continue

                # Transcrição visual via VLM local com dicas do Tesseract e regras de conformidade
                try:
                    try:
                        vlm_txt = active_vlm.transcribe_crop(
                            crop_rgb=crop_rgb,
                            tesseract_hint=b.text,
                            label=b.label,
                            rules_prompt=rules_prompt,
                            thinking_mode=self.thinking_mode,
                            lang=self.lang,
                        )
                    except TypeError:
                        try:
                            vlm_txt = active_vlm.transcribe_crop(
                                crop_rgb=crop_rgb,
                                tesseract_hint=b.text,
                                label=b.label,
                                rules_prompt=rules_prompt,
                                thinking_mode=self.thinking_mode,
                            )
                        except TypeError:
                            vlm_txt = active_vlm.transcribe_crop(
                                crop_rgb=crop_rgb,
                                tesseract_hint=b.text,
                                label=b.label,
                                rules_prompt=rules_prompt,
                            )
                except Exception as exc_trans:
                    logger.warning(
                        f"Folha {page_number}, bloco {b.block_id}: Falha ao transcrever com VLM ({exc_trans}). "
                        "Mantendo texto original do Tesseract."
                    )
                    vlm_txt = ""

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
                )
                b.guard_decision = decision
                if accepted:
                    b.lines = new_lines

        # 6. Mapeamento matemático das palavras para coordenadas tipográficas PDF (72 DPI)
        placed_words = build_placed_words(page, prep, blocks)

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
        pages: Optional[List[int]] = None,
        export_only_selected_pages: Optional[bool] = None,
        resume_state: Optional[Dict[str, Any]] = None,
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

        # Identificação unívoca do documento para persistência de checkpoint por job
        doc_hash = ""
        try:
            doc_hash = compute_file_sha256(input_path)
        except Exception:
            doc_hash = Path(input_path).name

        job_dir = CheckpointManager.get_job_dir(doc_hash)
        partial_pdf_path = job_dir / "partial.pdf"

        # Carrega regras ativas de conformidade documental cadastradas no banco local
        rules_prompt = ""
        try:
            active_rules = get_active_prompt_rules()
            if active_rules:
                rules_prompt = "\n".join(
                    r if isinstance(r, str) else f"- {r.get('title', '')}: {r.get('system_prompt', '')}"
                    for r in active_rules
                )
        except Exception as exc_rules:
            logger.debug(f"Não foi possível carregar regras de prompt ativas: {exc_rules}")

        # Gerenciamento de ciclo de vida do modelo VLM local sob demanda
        from src.engines.local_ai_engine import VLMSession, VLMUnavailableError
        vlm_session_managed: Optional[VLMSession] = None
        active_vlm: Optional[VlmProtocol] = self.vlm

        if active_vlm is None and self.mode in (OcrMode.HYBRID, OcrMode.ACCURATE):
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
                logger.warning(
                    f"VLM indisponível ({exc_vlm}). Ativando fallback automático para modo FAST (Tesseract puro)."
                )
                self.fallback_triggered = True
                self.fallback_reason = str(exc_vlm)
                self.mode = OcrMode.FAST
                active_vlm = None
                if vlm_session_managed is not None:
                    try:
                        vlm_session_managed.close()
                    except Exception:
                        pass
                    vlm_session_managed = None

        from src.engines.pdf_structural import PDFStructuralEngine

        src_doc = PDFStructuralEngine.open_document_as_pdf(input_path)
        total_pages = len(src_doc)
        if effective_pages is not None:
            selected_set = {p for p in effective_pages if 1 <= p <= total_pages}
        else:
            selected_set = set(range(1, total_pages + 1))
        total_to_ocr = max(1, len(selected_set))

        # Recuperação de estado anterior se retomado
        completed_pages_list: List[int] = []
        inserted_pages_list: List[int] = []
        all_md_pages: List[str] = []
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

        logger.info(
            f"Pipeline OCR ({self.mode.value.upper()}): {total_to_ocr} páginas (de {total_pages}) em {input_path}"
        )

        def _persist_partial_checkpoint(is_final: bool = False):
            """Grava incrementalmente o PDF parcial e o estado em disco."""
            tmp_part: Optional[Path] = None
            try:
                if len(output_doc) > 0 and not is_final:
                    tmp_part = partial_pdf_path.with_name(
                        f"{partial_pdf_path.stem}.{uuid.uuid4().hex[:8]}.tmp"
                    )
                    output_doc.save(str(tmp_part), deflate=True)
                    with open(tmp_part, "r+b") as _fp:
                        _fp.flush()
                        os.fsync(_fp.fileno())
                    os.replace(str(tmp_part), str(partial_pdf_path))
                    tmp_part = None

                CheckpointManager.save_job_state(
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
                # Mantém legado para testes unitários
                CheckpointManager.save_checkpoint(
                    job_id=0,
                    session_hash=doc_hash,
                    total_pages=total_to_ocr,
                    last_completed_page=completed_pages,
                    batch_size=BATCH_SIZE,
                    output_partial_file=str(out_file),
                )
            except Exception as ex_p:
                if tmp_part is not None and tmp_part.exists():
                    try:
                        tmp_part.unlink()
                    except OSError:
                        pass
                logger.warning(f"Falha ao persistir checkpoint parcial em disco: {ex_p}")

        try:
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

                    # Descarte de páginas em branco se solicitado (preserva ao menos 1 página)
                    if res.is_blank and self.remove_blank:
                        if len(output_doc) > 1:
                            output_doc.delete_page(len(output_doc) - 1)
                            if inserted_pages_list and inserted_pages_list[-1] == page_num:
                                inserted_pages_list.pop()
                            inserted_set.discard(page_num)
                            logger.info(f"Folha {page_num} removida por ter sido classificada em branco.")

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

        finally:
            src_doc.close()
            output_doc.close()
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

            # Limpa checkpoint e pasta do job apenas após substituição atômica bem-sucedida
            CheckpointManager.clear_job(doc_hash)
            CheckpointManager.clear_checkpoint()
            logger.info(f"Processamento de OCR concluído com sucesso: {output_path}")
        elif tmp_file.exists():
            tmp_file.unlink(missing_ok=True)

        if worker:
            worker.emit_finished(not cancelled, str(out_file) if not cancelled else "")

        return str(out_file) if not cancelled else ""
