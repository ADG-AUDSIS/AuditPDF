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
import cv2
import logging
import numpy as np
from typing import Optional, Any, List

from src.engines.providers.api_provider import (
    DEFAULT_MODELS,
    ExternalAPIProvider,
    _enforce_offline_lock,
    sanitize_error_message,
)
from src.config.secrets import get_api_key
from src.config.settings import settings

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

    def locate_regions(self, image_rgb: Any = None) -> List[Any]:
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
                strip_forbidden_crop_tags,
                strip_markdown_fences,
            )
            lang_name, _ = get_document_language_spec(lang)
            clean_label = (label or "impresso").strip().lower()

            # Redimensiona recortes excessivamente grandes (1.8 MPx para página completa, 1.2 MPx para blocos)
            h_c, w_c = crop_rgb.shape[:2]
            max_crop_px = 1_800_000 if clean_label in ("pagina_completa", "full_page") else 1_200_000
            if (h_c * w_c) > max_crop_px and h_c > 0 and w_c > 0:
                scale = (max_crop_px / float(h_c * w_c)) ** 0.5
                new_w = max(1, int(round(w_c * scale)))
                new_h = max(1, int(round(h_c * scale)))
                crop_rgb = cv2.resize(crop_rgb, (new_w, new_h), interpolation=cv2.INTER_AREA)

            # Converte RGB numpy array para bytes PNG
            crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2BGR)
            success, encoded_img = cv2.imencode(".png", crop_bgr)
            if not success:
                return ""

            img_bytes = encoded_img.tobytes()
            clean_hint = (tesseract_hint or "").strip()
            if clean_label in ("pagina_completa", "full_page"):
                prompt = (
                    f"Transcribe all visible text on this document page in {lang_name} from top to bottom "
                    "(printed text, headers, stamps, tables, and handwritten notes), preserving original spelling, "
                    "accents, numbers, percentages, and line breaks (do NOT translate).\n"
                    "Do NOT emit HTML tags (<figure>, <img>, <table>) or Markdown code fences. "
                    "Return strictly the raw transcribed text, without comments."
                )
            elif clean_label in ("manuscrito", "assinatura") or not clean_hint:
                prompt = (
                    f"Transcribe with maximum accuracy the handwritten or stamped {clean_label} text visible in this image "
                    f"in {lang_name} (do NOT translate or guess unreadable fragments).\n"
                    "Return strictly the raw transcribed text, without comments."
                )
            else:
                prompt = (
                    f"Transcribe with maximum accuracy the visible text in this {clean_label} image in {lang_name} (do NOT translate).\n"
                    f"Preliminary OCR draft: '{clean_hint}'\n"
                    "Return strictly the raw transcribed text, without comments."
                )
            transcription = self.provider.transcribe_page(
                image_bytes=img_bytes,
                prompt=prompt,
                rules_prompt=rules_prompt or f"Preserve {lang_name} accents and numerals with exact fidelity.",
                thinking_mode=thinking_mode,
                lang=lang,
            )
            return strip_forbidden_crop_tags(strip_markdown_fences(transcription or "")).strip()
        except (PermissionError, ValueError):
            raise
        except Exception as e:
            safe_err = sanitize_error_message(str(e), getattr(self.provider, "api_key", ""))
            if any(code in safe_err for code in ("HTTP 401", "HTTP 403", "HTTP 404", "401", "403", "404")):
                self._fatal_error = safe_err
            logger.warning(f"Falha ao transcrever recorte via API Externa ({self.provider.provider_name}): {safe_err}")
            return ""
