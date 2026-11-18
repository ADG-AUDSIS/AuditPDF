"""
Provedor de IA Local 100% Offline (Tier 2 — llama-cpp-python / VLMSession).
Garante execução estritamente local sem sockets de rede e sem telemetria.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path

from src.engines.providers.base import BaseAIProvider
from src.engines.local_ai_engine import VLMSession, VLMUnavailableError
from src.config.constants import resolve_model_path

logger = logging.getLogger("AuditPDF.LocalProvider")


class LocalAIProvider(BaseAIProvider):
    """Encapsula o motor local de visão e linguagem executado via llama-cpp."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        acceleration: str = "auto",
        thinking_mode: bool = True,
    ):
        self.model_path = model_path
        self.acceleration = acceleration
        self.thinking_mode = thinking_mode

    @property
    def is_local(self) -> bool:
        return True

    @property
    def provider_name(self) -> str:
        name = Path(self.model_path).stem if self.model_path else "NuExtract3"
        return f"IA Local Offline ({name})"

    def test_connection(self) -> Tuple[bool, str]:
        avail = VLMSession.check_availability(
            model_path=resolve_model_path(self.model_path)
        )
        if avail.get("available", False):
            gpu_str = "CUDA Acelerado" if avail.get("gpu_supported") else "CPU"
            return True, f"Modelo local pronto para inferência ({gpu_str})."
        return False, avail.get("reason", "Modelo ou dependências não disponíveis.")

    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: bool = False,
    ) -> str:
        from src.engines.local_ai_engine import VLMSession
        with VLMSession(model_path=self.model_path, acceleration=self.acceleration) as vlm:
            # Converte bytes para matriz ou formato aceito
            import numpy as np
            import cv2
            nparr = np.frombuffer(image_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            return vlm.transcribe_crop(
                crop_rgb=img,
                rules_prompt=rules_prompt,
                thinking_mode=thinking_mode or self.thinking_mode,
            )

    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        from src.engines.local_ai_engine import VLMSession
        with VLMSession(model_path=self.model_path, acceleration=self.acceleration) as vlm:
            import numpy as np
            import cv2
            nparr = np.frombuffer(image_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            regs = vlm.locate_regions(img)
            return [
                {"bbox": (r.bbox.x0, r.bbox.y0, r.bbox.x1, r.bbox.y1), "type": r.type}
                for r in regs
            ]
