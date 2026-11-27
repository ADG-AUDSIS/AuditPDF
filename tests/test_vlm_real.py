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
Teste de integração real com o modelo multimodal VLM local descoberto em models/.
AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Fase 5B - Inferência real em recorte de imagem com verificação de prontidão.
"""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

# Importação defensiva para evitar circular import
import src.engines.ocr.models
from src.engines.local_ai_engine import VLMSession


@pytest.mark.slow
class TestVlmRealInference:
    """Valida a inferência real do modelo multimodal local sobre recorte documental."""

    def test_transcribe_crop_real_model(self):
        """
        Cria uma imagem simples com texto nítido ('CGM-Rio Auditoria 2026'),
        instancia uma sessão real VLMSession, transcreve o recorte
        e verifica que 'CGM' ou '2026' está contido na saída.
        """
        avail = VLMSession.check_availability()
        if not avail.get("available", False):
            pytest.skip(avail.get("reason") or "Modelo VLM local ou RAM livre indisponível")
        img = Image.new("RGB", (500, 120), color="white")
        draw = ImageDraw.Draw(img)

        try:
            font = ImageFont.truetype("arial.ttf", 36)
        except Exception:
            font = ImageFont.load_default()

        draw.text((20, 40), "CGM-Rio Auditoria 2026", fill="black", font=font)
        crop_rgb = np.array(img)

        with VLMSession(require_available_ram=False) as session:
            assert session.model is not None, "O modelo VLM deve estar carregado na memória."
            transcription = session.transcribe_crop(
                crop_rgb=crop_rgb,
                tesseract_hint="",
                label="impresso",
            )

        assert transcription, "A transcrição do modelo VLM não deve ser vazia."
        # Verifica se o texto transcreveu ao menos um dos identificadores chaves
        upper_text = transcription.upper()
        assert "CGM" in upper_text or "2026" in upper_text, (
            f"Esperava 'CGM' ou '2026' na transcrição do VLM. Obtido: {transcription!r}"
        )
