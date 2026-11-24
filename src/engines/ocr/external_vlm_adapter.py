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
        """Retorna regiões customizadas (VlmProtocol). Detecção por fallback analítico."""
        return []

    def transcribe_crop(
        self,
        crop_rgb: np.ndarray,
        tesseract_hint: str = "",
        label: str = "",
        rules_prompt: str = "",
        thinking_mode: bool = False,
        lang: str = "por",
        **kwargs,
    ) -> str:
        """Converte o recorte de imagem e envia para a API externa transcrever com máxima acurácia."""
        if crop_rgb is None or crop_rgb.size == 0 or self._fatal_error is not None:
            return ""

        try:
            from src.engines.local_ai_engine import get_document_language_spec
            lang_name, _ = get_document_language_spec(lang)

            # Converte RGB numpy array para PNG bytes
            crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2BGR)
            success, encoded_img = cv2.imencode(".png", crop_bgr)
            if not success:
                return ""

            img_bytes = encoded_img.tobytes()
            prompt = (
                f"Transcribe with maximum accuracy the visible text in this image in {lang_name} (do NOT translate).\n"
                f"Preliminary OCR draft: '{tesseract_hint}'\n"
                "Return strictly the raw transcribed text, without comments."
            )
            transcription = self.provider.transcribe_page(
                image_bytes=img_bytes,
                prompt=prompt,
                rules_prompt=rules_prompt or f"Preserve {lang_name} accents and numerals with exact fidelity.",
                thinking_mode=thinking_mode,
                lang=lang,
            )
            return transcription.strip()
        except (PermissionError, ValueError):
            raise
        except Exception as e:
            safe_err = sanitize_error_message(str(e), getattr(self.provider, "api_key", ""))
            if any(code in safe_err for code in ("HTTP 401", "HTTP 403", "HTTP 404", "401", "403", "404")):
                self._fatal_error = safe_err
            logger.warning(f"Falha ao transcrever recorte via API Externa ({self.provider.provider_name}): {safe_err}")
            return ""
