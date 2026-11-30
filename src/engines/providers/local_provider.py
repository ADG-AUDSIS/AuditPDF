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
from typing import List, Dict, Any, Optional, Tuple

from src.engines.providers.base import BaseAIProvider
from src.engines.local_ai_engine import format_gpu_backend_label
from src.config.constants import get_model_display_name, resolve_model_path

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

    def test_connection(self) -> Tuple[bool, str]:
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
        from src.engines.local_ai_engine import encode_image_to_data_uri
        from src.engines.vlm.parsers import (
            _extract_choice_text,
            _should_enforce_thinking_closure,
            get_document_language_spec,
            strip_forbidden_doc_tags,
            strip_markdown_fences,
            strip_thinking_content,
        )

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
            data_uri, _, _ = encode_image_to_data_uri(image_bytes, max_megapixels=1.8)
            messages = [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_task},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ]
            from src.config.constants import (
                VLM_DEFAULT_TEMPERATURE,
                VLM_DEFAULT_THINKING_TEMPERATURE,
            )
            from src.config.settings import settings

            raw_temp = getattr(settings, "vlm_temperature", VLM_DEFAULT_TEMPERATURE)
            base_temp = float(VLM_DEFAULT_TEMPERATURE if raw_temp is None else raw_temp)
            temp = (
                float(VLM_DEFAULT_THINKING_TEMPERATURE)
                if (effective_thinking and base_temp <= 0.1)
                else base_temp
            )
            resp = vlm.create_chat_completion(
                messages=messages,
                max_tokens=2048,
                temperature=temp,
                thinking_mode=effective_thinking,
            )
            raw, finish_reason = _extract_choice_text(resp)
            enforce_think = _should_enforce_thinking_closure(
                raw, effective_thinking, finish_reason
            )
            cleaned = strip_thinking_content(raw, thinking_mode=enforce_think)
            return strip_forbidden_doc_tags(strip_markdown_fences(cleaned)).strip()

        return self._run_with_session(_invoke)

    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        def _invoke(vlm: Any) -> List[Dict[str, Any]]:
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
