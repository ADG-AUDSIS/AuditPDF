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
Provedor de IA Local 100% Offline (Tier 2 — llama-cpp-python / VLMSession).
Garante execução estritamente local sem sockets de rede e sem telemetria.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
from typing import Any, Optional

from src.config.constants import get_model_display_name, resolve_model_path
from src.engines.local_ai_engine import format_gpu_backend_label
from src.engines.providers.base import BaseAIProvider

logger = logging.getLogger("AuditPDF.LocalProvider")


class LocalAIProvider(BaseAIProvider):
    """Encapsula o motor local de visão e linguagem executado via llama-cpp."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        acceleration: Optional[str] = None,
        thinking_mode: bool = False,
    ):
        self.model_path = model_path
        if acceleration is None:
            from src.config.settings import settings
            self.acceleration = getattr(settings, "vlm_acceleration", "auto") or "auto"
        elif str(acceleration).strip().lower() == "auto":
            from src.config.settings import settings
            saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
            self.acceleration = saved_accel if saved_accel in ("cpu", "gpu") else "auto"
        else:
            self.acceleration = acceleration
        self.thinking_mode = thinking_mode
        self._session: Optional[Any] = None

    def __enter__(self) -> "LocalAIProvider":
        if self._session is None:
            import src.engines.local_ai_engine as _lae
            sess = _lae.VLMSession(model_path=self.model_path, acceleration=self.acceleration)
            sess.__enter__()
            self._session = sess
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            finally:
                self._session = None

    def _run_with_session(self, fn):
        if self._session is not None:
            return fn(self._session)
        import src.engines.local_ai_engine as _lae
        with _lae.VLMSession(model_path=self.model_path, acceleration=self.acceleration) as vlm:
            return fn(vlm)

    @property
    def is_local(self) -> bool:
        return True

    @property
    def provider_name(self) -> str:
        name = get_model_display_name(self.model_path)
        return f"IA Local Offline ({name})"

    def test_connection(self) -> tuple[bool, str]:
        import src.engines.local_ai_engine as _lae
        avail = _lae.VLMSession.check_availability(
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
        from src.engines.local_ai_engine import run_vlm_page_markdown
        from src.engines.vlm.parsers import get_document_language_spec

        lang_name, _ = get_document_language_spec(lang)
        effective_rules = rules_prompt.strip() if rules_prompt else ""
        user_task = (
            prompt.strip()
            if prompt and prompt.strip()
            else f"Transcribe the full content of this document page with maximum accuracy in {lang_name} using clean Markdown."
        )
        system_prompt = (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe verbatim in {lang_name} without translating.\n"
            f"{effective_rules}\n"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe headings, paragraphs, stamps, and tables directly in clean Markdown."
        ).strip()
        effective_thinking = self.thinking_mode if thinking_mode is None else bool(thinking_mode)

        def _invoke(vlm: Any) -> str:
            return run_vlm_page_markdown(
                vlm_session=vlm,
                image_bytes=image_bytes,
                system_prompt=system_prompt,
                user_task=user_task,
                thinking_mode=effective_thinking,
                max_megapixels=1.8,
                max_tokens_cap=4096 if effective_thinking else 2048,
            )

        return self._run_with_session(_invoke)

    def locate_regions(self, image_bytes: bytes) -> list[dict[str, Any]]:
        def _invoke(vlm: Any) -> list[dict[str, Any]]:
            regs = vlm.locate_regions(image_bytes)
            return [
                {
                    "bbox": (r.bbox.x0, r.bbox.y0, r.bbox.x1, r.bbox.y1),
                    "type": r.label,
                    "label": r.label,
                }
                for r in regs
            ]

        return self._run_with_session(_invoke)
