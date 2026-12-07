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
Adaptador de OCR para Provedores de IA Externa (Google Gemini, OpenAI GPT, Anthropic Claude).
Permite que o OCR Híbrido do AuditPDF envie trechos degradados ou páginas complexas
para APIs de nuvem mantendo o alinhamento espacial de palavras do Tesseract.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
import re
from typing import Any, Optional

import cv2
import numpy as np

from src.config.secrets import get_api_key
from src.config.settings import settings
from src.engines.providers.api_provider import (
    DEFAULT_MODELS,
    ExternalAPIProvider,
    _enforce_offline_lock,
    sanitize_error_message,
)

logger = logging.getLogger("AuditPDF.ExternalVLMAdapter")


class ExternalAPIOCRAdapter:
    """Implementa VlmProtocol conectando o pipeline de OCR à API externa."""

    def __init__(
        self,
        provider_type: Optional[str] = None,
        model_name: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ):
        _enforce_offline_lock()
        saved_prov = getattr(settings, "api_provider_type", "gemini")
        p_type = provider_type or saved_prov
        m_name = model_name or (
            getattr(settings, "api_model_name", None)
            if p_type == saved_prov
            else DEFAULT_MODELS.get(p_type, "gemini-2.5-flash")
        ) or DEFAULT_MODELS.get(p_type, "gemini-2.5-flash")
        b_url = base_url or (settings.api_base_url if p_type == saved_prov else None)
        key = api_key or get_api_key(f"api_key_{p_type}") or ""
        self._fatal_error: Optional[str] = None

        self.provider = ExternalAPIProvider(
            base_url=b_url,
            model=m_name,
            api_key=key,
            provider_type=p_type,
            timeout_seconds=getattr(settings, "api_timeout_seconds", 60),
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def close(self):
        pass

    def locate_regions(self, image_rgb: Any = None) -> list[Any]:
        """
        Retorna regiões customizadas (VlmProtocol).
        O adaptador de nuvem não realiza detecção visual remota de layout e delega integralmente
        a localização de manuscritos/anotações ao detector morfológico local (`detect_unmapped_ink_regions`).
        """
        return []

    def transcribe_crop(
        self,
        crop_rgb: np.ndarray,
        tesseract_hint: str = "",
        label: str = "",
        rules_prompt: str = "",
        thinking_mode: bool = False,
        lang: str = "por",
    ) -> str:
        """Converte o recorte de imagem e envia para a API externa transcrever com máxima acurácia."""
        if crop_rgb is None or crop_rgb.size == 0 or self._fatal_error is not None:
            return ""

        try:
            from src.engines.vlm.parsers import (
                get_document_language_spec,
                is_portuguese_lang,
                strip_forbidden_crop_tags,
                strip_markdown_fences,
            )
            lang_name, _ = get_document_language_spec(lang)
            is_pt = is_portuguese_lang(lang)
            clean_label = (label or "impresso").strip().lower()

            # Redimensiona recortes excessivamente grandes (1.8 MPx para página completa, 1.2 MPx para blocos)
            h_c, w_c = crop_rgb.shape[:2]
            max_crop_px = 1_800_000 if clean_label in ("pagina_completa", "full_page") else 1_200_000
            if (h_c * w_c) > max_crop_px and h_c > 0 and w_c > 0:
                scale = (max_crop_px / float(h_c * w_c)) ** 0.5
                new_w = max(1, int(round(w_c * scale)))
                new_h = max(1, int(round(h_c * scale)))
                crop_rgb = cv2.resize(crop_rgb, (new_w, new_h), interpolation=cv2.INTER_AREA)

            # Converte numpy array para bytes PNG (tolerante a 2D/RGBA/1-canal)
            if crop_rgb.ndim == 2:
                crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_GRAY2BGR)
            elif crop_rgb.ndim == 3 and crop_rgb.shape[2] == 4:
                crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGBA2BGR)
            elif crop_rgb.ndim == 3 and crop_rgb.shape[2] == 1:
                crop_bgr = cv2.cvtColor(crop_rgb[:, :, 0], cv2.COLOR_GRAY2BGR)
            else:
                crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2BGR)
            success, encoded_img = cv2.imencode(".png", crop_bgr)
            if not success:
                return ""

            img_bytes = encoded_img.tobytes()
            clean_hint = (tesseract_hint or "").strip()
            if is_pt:
                if clean_label in ("pagina_completa", "full_page"):
                    prompt = (
                        "Transcreva todo o texto visível nesta página do documento em Português do Brasil (pt-BR) de cima para baixo "
                        "(texto impresso, cabeçalhos, carimbos, tabelas e anotações manuscritas), preservando grafia original, "
                        "acentos, números, porcentagens, frações e quebras de linha (NÃO traduza nem misture palavras em inglês).\n"
                        "NÃO emita tags HTML (<figure>, <img>, <table>) nem cercas de código Markdown. "
                        "Retorne estritamente o texto bruto transcrito, sem comentários."
                    )
                elif clean_label in ("manuscrito", "handwriting"):
                    prompt = (
                        "Transcreva com máxima precisão o texto manuscrito visível nesta imagem em Português do Brasil (pt-BR) "
                        "(NÃO traduza, NÃO adivinhe trechos ilegíveis e NUNCA substitua palavras incertas por palavras em inglês). "
                        "Preserve exatamente uma quebra de linha para cada linha física escrita ou pautada.\n"
                        "Retorne estritamente o texto bruto transcrito, sem comentários."
                    )
                elif clean_label in ("assinatura", "carimbo", "stamp", "signature"):
                    prompt = (
                        f"Transcreva com máxima precisão o texto manuscrito ou de carimbo ({clean_label}) visível nesta imagem "
                        "em Português do Brasil (pt-BR) (NÃO traduza nem adivinhe trechos ilegíveis).\n"
                        "Retorne estritamente o texto bruto transcrito, sem comentários."
                    )
                elif not clean_hint:
                    prompt = (
                        f"Transcreva com máxima precisão o texto visível nesta imagem ({clean_label}) em Português do Brasil (pt-BR) "
                        "(NÃO traduza nem adivinhe trechos ilegíveis).\n"
                        "Retorne estritamente o texto bruto transcrito, sem comentários."
                    )
                else:
                    prompt = (
                        f"Transcreva com máxima precisão o texto visível nesta imagem ({clean_label}) em Português do Brasil (pt-BR) "
                        "(NÃO traduza nem misture palavras em inglês).\n"
                        f"Rascunho preliminar de OCR: '{clean_hint}'\n"
                        "Retorne estritamente o texto bruto transcrito, sem comentários."
                    )
                default_rules_prompt = "Preserve acentos do Português do Brasil (pt-BR) e numerais com fidelidade exata, sem traduzir para o inglês."
            else:
                if clean_label in ("pagina_completa", "full_page"):
                    prompt = (
                        f"Transcribe all visible text on this document page in {lang_name} from top to bottom "
                        "(printed text, headers, stamps, tables, and handwritten notes), preserving original spelling, "
                        "accents, numbers, percentages, fractions, and line breaks (do NOT translate).\n"
                        "Do NOT emit HTML tags (<figure>, <img>, <table>) or Markdown code fences. "
                        "Return strictly the raw transcribed text, without comments."
                    )
                elif clean_label in ("manuscrito", "assinatura", "carimbo", "handwriting", "signature", "stamp"):
                    prompt = (
                        f"Transcribe with maximum accuracy the handwritten or stamped {clean_label} text visible in this image "
                        f"in {lang_name} (do NOT translate or guess unreadable fragments; preserve one line break per physical written line).\n"
                        "Return strictly the raw transcribed text, without comments."
                    )
                elif not clean_hint:
                    prompt = (
                        f"Transcribe with maximum accuracy the visible text in this {clean_label} image "
                        f"in {lang_name} (do NOT translate or guess unreadable fragments).\n"
                        "Return strictly the raw transcribed text, without comments."
                    )
                else:
                    prompt = (
                        f"Transcribe with maximum accuracy the visible text in this {clean_label} image in {lang_name} (do NOT translate).\n"
                        f"Preliminary OCR draft: '{clean_hint}'\n"
                        "Return strictly the raw transcribed text, without comments."
                    )
                default_rules_prompt = f"Preserve {lang_name} accents and numerals with exact fidelity."
            transcription = self.provider.transcribe_page(
                image_bytes=img_bytes,
                prompt=prompt,
                rules_prompt=rules_prompt or default_rules_prompt,
                thinking_mode=thinking_mode,
                lang=lang,
            )
            return strip_forbidden_crop_tags(strip_markdown_fences(transcription or "")).strip()
        except (PermissionError, ValueError):
            raise
        except Exception as e:
            safe_err = sanitize_error_message(str(e), getattr(self.provider, "api_key", ""))
            http_code = getattr(e, "code", None)
            if http_code in (401, 403, 404) or re.search(r"\bHTTP\s+(?:Error\s+)?(401|403|404)\b", safe_err, re.IGNORECASE):
                self._fatal_error = safe_err
            logger.warning(f"Falha ao transcrever recorte via API Externa ({self.provider.provider_name}): {safe_err}")
            return ""
