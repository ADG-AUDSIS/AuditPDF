"""
Provedor de IA Local 100% Offline (Tier 2 — llama-cpp-python / VLMSession).
Garante execução estritamente local sem sockets de rede e sem telemetria.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path

from src.engines.providers.base import BaseAIProvider
from src.engines.local_ai_engine import VLMSession, VLMUnavailableError, format_gpu_backend_label
from src.config.constants import get_model_display_name, resolve_model_path

logger = logging.getLogger("AuditPDF.LocalProvider")


class LocalAIProvider(BaseAIProvider):
    """Encapsula o motor local de visão e linguagem executado via llama-cpp."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        acceleration: Optional[str] = None,
        thinking_mode: bool = True,
    ):
        self.model_path = model_path
        if acceleration is None or str(acceleration).strip().lower() == "auto":
            from src.config.settings import settings
            self.acceleration = acceleration or getattr(settings, "vlm_acceleration", "auto")
        else:
            self.acceleration = acceleration
        self.thinking_mode = thinking_mode

    @property
    def is_local(self) -> bool:
        return True

    @property
    def provider_name(self) -> str:
        name = get_model_display_name(self.model_path)
        return f"IA Local Offline ({name})"

    def test_connection(self) -> Tuple[bool, str]:
        avail = VLMSession.check_availability(
            model_path=resolve_model_path(self.model_path),
            acceleration=self.acceleration,
        )
        if avail.get("available", False):
            eff_dev = avail.get("effective_device")
            is_gpu = (eff_dev == "gpu") if eff_dev is not None else bool(avail.get("gpu_supported"))
            if is_gpu:
                backend_label = format_gpu_backend_label(avail.get("gpu_backend"))
                gpu_name = str(avail.get("gpu_name", "") or "").strip()
                gpu_str = f"{backend_label} Acelerado ({gpu_name})" if gpu_name else f"{backend_label} Acelerado"
            else:
                gpu_str = "CPU"
            return True, f"Modelo local pronto para inferência ({gpu_str})."
        return False, avail.get("reason", "Modelo ou dependências não disponíveis.")

    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: Optional[bool] = None,
        lang: str = "por",
    ) -> str:
        from src.engines.local_ai_engine import VLMSession

        effective_rules = "\n\n".join(
            part.strip() for part in (rules_prompt or "", prompt or "") if part and part.strip()
        )
        effective_thinking = self.thinking_mode if thinking_mode is None else bool(thinking_mode)

        with VLMSession(model_path=self.model_path, acceleration=self.acceleration) as vlm:
            return vlm.transcribe_crop(
                crop_rgb=image_bytes,
                rules_prompt=effective_rules,
                thinking_mode=effective_thinking,
                lang=lang,
            )

    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        from src.engines.local_ai_engine import VLMSession
        with VLMSession(model_path=self.model_path, acceleration=self.acceleration) as vlm:
            regs = vlm.locate_regions(image_bytes)
            return [
                {
                    "bbox": (r.bbox.x0, r.bbox.y0, r.bbox.x1, r.bbox.y1),
                    "type": r.label,
                    "label": r.label,
                }
                for r in regs
            ]
