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
Fachada unificada e retrocompatível do Motor de OCR do AuditPDF.
Encapsula o pipeline de OCR Híbrido (Tesseract 5 + VLM Local Qwen) mantendo
compatibilidade estrita com a interface legada consumida pela UI e testes.

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Union

from src.config.constants import CHECKPOINT_FREQUENCY, OCR_DPI
from src.engines.ocr.models import OcrMode, VlmProtocol
from src.engines.ocr.pipeline import HybridOcrPipeline

logger = logging.getLogger("AuditPDF.OCREngine")


class OCREngine:
    """
    Fachada corporativa para OCR determinístico e híbrido de alto rendimento.
    Delega a execução para o HybridOcrPipeline.
    """

    @classmethod
    def generate_searchable_pdf(
        cls,
        input_path: str,
        output_path: str,
        lang: str = "por",
        force_ocr: bool = False,
        auto_deskew: bool = True,
        remove_blank: bool = False,
        worker=None,
        mode: Union[OcrMode, str] = "fast",
        detect_handwriting: bool = True,
        enable_osd: bool = True,
        pdfa: bool = True,
        export_markdown: bool = False,
        acceleration: str = "auto",
        vlm: Optional[VlmProtocol] = None,
        dpi: int = OCR_DPI,
        pages: Optional[list[int]] = None,
        export_only_selected_pages: bool = False,
        model_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        resume_state: Optional[Dict[str, Any]] = None,
        checkpoint_frequency: Optional[int] = None,
        status_out: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Gera PDF pesquisável utilizando streaming por lotes de 50 páginas (RNF03),
        com suporte a checkpoints incrementais (RNF05) e modos Fast/Hybrid/Accurate.

        Delega a orquestração completa para `HybridOcrPipeline`.

        :param input_path: Caminho do documento PDF de origem.
        :param output_path: Caminho de saída para o PDF pesquisável.
        :param lang: Idioma para o OCR Tesseract (padrão 'por').
        :param force_ocr: Executa OCR mesmo se houver texto prévio, removendo camada invisível antiga.
        :param auto_deskew: Retificação automática de inclinação da página.
        :param remove_blank: Exclui páginas diagnosticadas como em branco.
        :param worker: Objeto de controle assíncrono para telemetria de progresso e cancelamento.
        :param mode: Modo de OCR ('fast', 'hybrid', 'accurate'). Padrão 'fast' para retrocompatibilidade.
        :param detect_handwriting: Mapeamento multimodal prévio para localizar carimbos e manuscritos.
        :param enable_osd: Rotação ortogonal automática baseada em orientação de texto.
        :param pdfa: Aplica metadados ISO 19005-2 (PDF/A-2b).
        :param export_markdown: Gera arquivo .md consolidado com a transcrição das folhas.
        :param acceleration: Modo de aceleração ('auto', 'gpu', 'cpu').
        :param vlm: Instância do protocolo VlmProtocol ou None para gerenciamento local.
        :param dpi: Resolução em DPI para rasterização das páginas.
        :param pages: Lista de páginas 1-based para processamento (None processa todas).
        :param export_only_selected_pages: Se True, exporta no PDF final apenas as páginas selecionadas.
        :return: Caminho do arquivo final gerado, ou string vazia se cancelado.
        """
        # Lê dinamicamente o valor de CHECKPOINT_FREQUENCY do módulo para respeitar
        # sobreescritas e monkeypatches aplicados durante a execução de testes automatizados
        current_chk_freq = (
            int(checkpoint_frequency)
            if checkpoint_frequency is not None
            else getattr(sys.modules[__name__], "CHECKPOINT_FREQUENCY", CHECKPOINT_FREQUENCY)
        )

        pipeline = HybridOcrPipeline(
            mode=mode,
            lang=lang,
            vlm=vlm,
            detect_handwriting=detect_handwriting,
            force_ocr=force_ocr,
            auto_deskew=auto_deskew,
            enable_osd=enable_osd,
            remove_blank=remove_blank,
            pdfa=pdfa,
            export_markdown=export_markdown,
            acceleration=acceleration,
            dpi=dpi,
            checkpoint_frequency=current_chk_freq,
            pages=pages,
            export_only_selected_pages=export_only_selected_pages,
            model_path=model_path,
            thinking_mode=thinking_mode,
        )

        result = pipeline.run(
            input_path=input_path,
            output_path=output_path,
            worker=worker,
            resume_state=resume_state,
        )
        status_info = {
            "fallback_triggered": pipeline.fallback_triggered,
            "fallback_reason": pipeline.fallback_reason,
            "effective_mode": pipeline.effective_mode.value,
        }
        if status_out is not None:
            status_out.update(status_info)
        if worker is not None:
            try:
                setattr(worker, "ocr_status", status_info)
            except Exception:
                pass
        return result
