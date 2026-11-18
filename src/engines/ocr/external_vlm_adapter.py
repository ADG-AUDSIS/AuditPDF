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

from src.engines.providers.api_provider import ExternalAPIProvider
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
        p_type = provider_type or getattr(settings, "api_provider_type", "gemini")
        m_name = model_name or getattr(settings, "api_model_name", "gemini-2.5-flash")
        saved_prov = getattr(settings, "api_provider_type", "gemini")
        b_url = base_url or (settings.api_base_url if p_type == saved_prov else None)
        key = api_key or get_api_key(f"api_key_{p_type}") or get_api_key() or ""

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
        if crop_rgb is None or crop_rgb.size == 0:
            return ""

        try:
            from src.engines.local_ai_engine import get_document_language_spec
            lang_name, _ = get_document_language_spec(lang)

            # Converte RGB numpy array para PNG bytes
            crop_bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2BGR)
            success, encoded_img = cv2.imencode(".png", crop_bgr)
            if not success:
                return tesseract_hint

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
            return transcription.strip() or tesseract_hint
        except Exception as e:
            logger.warning(f"Falha ao transcrever recorte via API Externa ({self.provider.provider_name}): {e}")
            return tesseract_hint
