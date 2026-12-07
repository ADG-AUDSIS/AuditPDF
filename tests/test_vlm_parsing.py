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
Testes unitários para parsing de saídas do VLM, codificação de imagens e controle de sessão VLM.
AuditPDF - CGM-Rio.
"""
import base64
import io

import numpy as np
import pytest
from PIL import Image

from src.core.memory_governor import MemoryGovernor
from src.engines.local_ai_engine import (
    VLMSession,
    VLMUnavailableError,
    encode_image_to_data_uri,
    parse_vlm_regions_json,
    resolve_mmproj_path,
    strip_forbidden_crop_tags,
    strip_forbidden_doc_tags,
    strip_markdown_fences,
    strip_thinking_content,
)
from src.engines.ocr.models import VlmRegion


class TestVlmParsing:
    """Valida o parser robusto de respostas estruturadas de detecção de regiões do VLM."""

    def test_parse_vlm_regions_json_fenced_markdown(self):
        """Converte coordenadas normalizadas [0-1000] para pixels na resolução 1000x800."""
        json_markdown = """```json
[
  {
    "bbox_2d": [100, 250, 500, 750],
    "label": "manuscrito"
  }
]
```"""
        image_w = 1000
        image_h = 800

        regions = parse_vlm_regions_json(json_markdown, image_width=image_w, image_height=image_h)

        assert len(regions) == 1
        reg = regions[0]
        assert isinstance(reg, VlmRegion)
        assert reg.label == "manuscrito"

        # 100 / 1000 * 1000 = 100.0
        # 250 / 1000 * 800  = 200.0
        # 500 / 1000 * 1000 = 500.0
        # 750 / 1000 * 800  = 600.0
        assert reg.bbox.x0 == 100.0
        assert reg.bbox.y0 == 200.0
        assert reg.bbox.x1 == 500.0
        assert reg.bbox.y1 == 600.0

    def test_parse_vlm_regions_json_dict_wrapper(self):
        """Suporta JSON envelopado em dict sob chaves 'regions' ou 'bboxes'."""
        raw_json = '{"regions": [{"bbox": [50, 50, 200, 200], "label": "stamp"}]}'
        regions = parse_vlm_regions_json(raw_json, image_width=1000, image_height=1000)
        assert len(regions) == 1
        assert regions[0].label == "carimbo"
        assert regions[0].bbox.x0 == 50.0
        assert regions[0].bbox.y0 == 50.0

    def test_parse_vlm_regions_json_malformed_returns_empty(self):
        """JSON malformado ou texto puro não lança exceção e retorna lista vazia."""
        assert parse_vlm_regions_json("Texto sem JSON algum", 1000, 800) == []
        assert parse_vlm_regions_json("{ chave_quebrada: [", 1000, 800) == []
        assert parse_vlm_regions_json("", 1000, 800) == []

    def test_parse_vlm_regions_json_truncated_array_recovered(self):
        """Array JSON iniciado com [ e truncado no meio antes de ] recupera os objetos já fechados."""
        truncated_json = (
            '[\n'
            '  {"bbox_2d": [100, 100, 300, 300], "label": "manuscrito"},\n'
            '  {"bbox_2d": [400, 400, 600, 600], "label": "assinatura"},\n'
            '  {"bbox_2d": [700, 700'
        )
        regions = parse_vlm_regions_json(truncated_json, 1000, 1000)
        assert len(regions) == 2
        assert regions[0].label == "manuscrito"
        assert regions[1].label == "assinatura"
        assert regions[0].bbox.x0 == 100.0
        assert regions[1].bbox.x0 == 400.0

    def test_strip_markdown_fences(self):
        """Remove cercas ``` e tags de linguagem no início e fim do texto."""
        fenced = "```markdown\nTexto limpo da página\n```"
        assert strip_markdown_fences(fenced) == "Texto limpo da página"

        fenced_txt = "```\nOutro texto\n```"
        assert strip_markdown_fences(fenced_txt) == "Outro texto"

        clean = "Texto sem cercas"
        assert strip_markdown_fences(clean) == "Texto sem cercas"


class TestVlmImageEncoding:
    """Valida codificação para Data URI base64 e redimensionamento para teto de megapixels."""

    def test_encode_large_image_resizes_preserving_aspect_ratio(self):
        """Imagem de 2000x2000 (4 MP) com max_megapixels=1.0 é reduzida mantendo 1:1."""
        large_img = np.zeros((2000, 2000, 3), dtype=np.uint8)
        data_uri, orig_w, orig_h = encode_image_to_data_uri(large_img, max_megapixels=1.0)

        assert orig_w == 2000
        assert orig_h == 2000
        assert data_uri.startswith("data:image/png;base64,")

        # Decodifica base64 para inspecionar dimensões reais geradas
        b64_data = data_uri.split(",", 1)[1]
        decoded_bytes = base64.b64decode(b64_data)
        result_img = Image.open(io.BytesIO(decoded_bytes))

        # A imagem resultante deve ter no máximo 1.000.000 de pixels (~1000x1000)
        assert result_img.width * result_img.height <= 1_000_000
        assert abs(result_img.width - result_img.height) <= 2  # Aspect ratio 1:1 mantido

    def test_encode_image_from_pil_and_bytes(self):
        """Aceita PIL Image e bytes em formato PNG."""
        pil_img = Image.new("RGB", (300, 200), color="blue")
        data_uri_pil, w, h = encode_image_to_data_uri(pil_img)
        assert w == 300 and h == 200
        assert data_uri_pil.startswith("data:image/png;base64,")

        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        bytes_data = buf.getvalue()
        data_uri_bytes, w_b, h_b = encode_image_to_data_uri(bytes_data)
        assert w_b == 300 and h_b == 200
        assert data_uri_bytes.startswith("data:image/png;base64,")


class TestVLMSessionAndMemory:
    """Valida guardrails de memória RAM e reserva dinâmica do modelo no MemoryGovernor."""

    def test_vlm_session_insufficient_ram_raises_vlm_unavailable(self, tmp_path, monkeypatch):
        """Quando a RAM livre do sistema é inferior ao requisito (5120 MB), levanta VLMUnavailableError."""
        import sys
        import types

        fake_model = tmp_path / "model.gguf"
        fake_mmproj = tmp_path / "model-mmproj.gguf"
        for f in (fake_model, fake_mmproj):
            f.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 32)

        monkeypatch.setitem(sys.modules, "llama_cpp", types.SimpleNamespace())
        monkeypatch.setattr(MemoryGovernor, "get_available_system_ram_mb", lambda: 2048.0)

        session = VLMSession(
            model_path=fake_model,
            mmproj_path=fake_mmproj,
            min_free_ram_mb=5120,
            require_available_ram=True,
        )
        with pytest.raises(VLMUnavailableError) as exc_info:
            session.__enter__()

        assert "Memória RAM livre insuficiente" in str(exc_info.value)
        assert "2048 MB" in str(exc_info.value)

    def test_memory_governor_model_reservation_accounting(self, monkeypatch):
        """Reserva desconta de get_pipeline_rss_mb e release_model zera a reserva."""
        # Fixa o RSS do processo em 2500 MB para teste determinístico
        monkeypatch.setattr(MemoryGovernor, "get_current_rss_mb", lambda: 2500.0)

        # Inicialmente sem reserva
        MemoryGovernor.release_model()
        assert MemoryGovernor.get_reserved_model_mb() == 0.0
        assert MemoryGovernor.get_pipeline_rss_mb() == 2500.0

        # Reserva de 1500 MB pelo carregamento do VLM
        MemoryGovernor.reserve_model_mb(1500.0)
        assert MemoryGovernor.get_reserved_model_mb() == 1500.0
        # Pipeline RSS líquido: 2500 - 1500 = 1000 MB
        assert MemoryGovernor.get_pipeline_rss_mb() == 1000.0

        # Liberação do modelo restaura a reserva a zero
        MemoryGovernor.release_model()
        assert MemoryGovernor.get_reserved_model_mb() == 0.0
        assert MemoryGovernor.get_pipeline_rss_mb() == 2500.0


class TestThinkingModeAndMmprojResolution:
    """Valida o suporte a thinking_mode, limpeza determinística de raciocínio e resolução de mmproj."""

    def test_strip_thinking_content_scenarios(self):
        """Valida remoção de blocos <think>, truncamento e tags residuais."""
        # 1. Bloco normal completo
        assert strip_thinking_content("<think>Raciocínio aqui</think>Texto final") == "Texto final"

        # 2. Com quebras de linha e markdown
        raw_output = "<think>\nPasso 1: ler imagem\nPasso 2: transcrever\n</think>\n\n# Despacho\nDeferido."
        assert strip_thinking_content(raw_output) == "# Despacho\nDeferido."

        # 3. Prefixo <think> já preenchido no template do NuExtract3 (apenas </think> na resposta)
        nu_out = "Analisando carimbo...</think>\n\nAUDITADO EM 2026"
        assert strip_thinking_content(nu_out, thinking_mode=True) == "AUDITADO EM 2026"

        # 4. Truncamento com thinking_mode ativo sem tag de fechamento (deve retornar vazio de forma segura)
        truncated_nu = "Analisando carimbo e dados do processo municipal mas sem fechar"
        assert strip_thinking_content(truncated_nu, thinking_mode=True) == ""

        # 5. Truncamento com <think> aberto sem fechamento (com thinking_mode desativado)
        truncated_open = "<think>Raciocínio que não fechou"
        assert strip_thinking_content(truncated_open, thinking_mode=False) == ""

        # 6. Texto normal sem tags de pensamento permanece inalterado
        assert strip_thinking_content("Texto puro sem tags", thinking_mode=False) == "Texto puro sem tags"

        # 7. Tags residuais e tokens especiais
        residual = "Texto com tag <think> residual e especial <|im_end|>"
        assert strip_thinking_content(residual, thinking_mode=False) == "Texto com tag"

        # 8. Delimitadores e tokens de modelo NuExtract
        nu_delims = "Analisando...</think>\n\nProcesso 123【document_end】<|vision_start|><|image_pad|><|vision_end|>"
        assert strip_thinking_content(nu_delims, thinking_mode=True) == "Processo 123"

    def test_strip_forbidden_tags(self):
        """Valida expurgo determinístico de tags HTML, <figure> e <img>."""
        # 1. strip_forbidden_crop_tags converte <br> em \n e elimina table, tr, td, figure, img
        raw_crop = "<table><tr><td>Valor: R$ 100,00</td></tr></table><br/>Despacho deferido.<figure><img src='test.png'/>Carimbo</figure>"
        cleaned_crop = strip_forbidden_crop_tags(raw_crop)
        assert "<table" not in cleaned_crop
        assert "<tr>" not in cleaned_crop
        assert "<td>" not in cleaned_crop
        assert "<br" not in cleaned_crop
        assert "<figure" not in cleaned_crop
        assert "<img" not in cleaned_crop
        assert "Valor: R$ 100,00" in cleaned_crop
        assert "Despacho deferido." in cleaned_crop

        # 2. strip_forbidden_doc_tags remove <figure> e <img> preservando markdown
        raw_doc = "# Relatório\n\nTexto com <figure>figura institucional</figure> e <img src='logo.png'/> brasão."
        cleaned_doc = strip_forbidden_doc_tags(raw_doc)
        assert "<figure" not in cleaned_doc
        assert "<img" not in cleaned_doc
        assert "# Relatório" in cleaned_doc
        assert "brasão." in cleaned_doc

    def test_resolve_mmproj_path_dynamic(self, tmp_path, monkeypatch):
        """Resolve projetor multimodal dinamicamente para qualquer modelo GGUF em models/."""
        models_dir = tmp_path / "models"
        models_dir.mkdir()
        monkeypatch.setattr("src.config.constants.BASE_DIR", tmp_path)
        monkeypatch.setattr("src.config.constants.MODELS_DIR", models_dir)

        m_alpha = models_dir / "ModeloAlpha-Q5_K_M.gguf"
        p_alpha = models_dir / "ModeloAlpha-Q5_K_M-mmproj-BF16.gguf"
        m_beta = models_dir / "ModeloBeta.gguf"
        p_beta = models_dir / "ModeloBeta-mmproj.gguf"
        m_gama = models_dir / "ModeloGama.gguf"
        p_gama = models_dir / "mmproj-ModeloGama.gguf"

        for f in (m_alpha, p_alpha, m_beta, p_beta, m_gama, p_gama):
            f.write_bytes(b"GGUF\x00\x00\x00\x00")

        # 1. Caminho com subpasta
        assert resolve_mmproj_path("models/ModeloAlpha-Q5_K_M.gguf") == p_alpha
        assert resolve_mmproj_path("models/ModeloBeta.gguf") == p_beta
        assert resolve_mmproj_path("models/ModeloGama.gguf") == p_gama

        # 2. Apenas o nome do arquivo (sem prefixo de diretório)
        assert resolve_mmproj_path("ModeloBeta.gguf") == p_beta
        assert resolve_mmproj_path("ModeloAlpha-Q5_K_M.gguf") == p_alpha

        # 3. Apenas stem
        assert resolve_mmproj_path("ModeloBeta") == p_beta

        # 4. None resolve dinamicamente para o primeiro modelo descoberto
        p_none = resolve_mmproj_path(None)
        assert p_none.is_file()
        assert "mmproj" in p_none.name.lower()

        # 5. Modelo inexistente não rouba o mmproj de outro modelo
        p_missing = resolve_mmproj_path("models/inexistente.gguf")
        assert p_missing.name == "inexistente-mmproj.gguf"
        assert not p_missing.is_file()

    def test_compat_create_chat_completion_positional_messages(self):
        """Valida que VLMSession.create_chat_completion propaga messages, enable_thinking e eleva temperatura."""
        captured = []

        class MockHandler:
            def __call__(self, *, llama, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": "ok"}}]}

        session = VLMSession(require_available_ram=False)
        session.chat_handler = MockHandler()

        class MockBaseModel:
            def create_chat_completion(self, *args, **kwargs):
                return {"choices": [{"message": {"content": "fallback"}}]}

        session.model = MockBaseModel()

        test_msgs = [{"role": "user", "content": "teste"}]
        res = session.create_chat_completion(test_msgs, temperature=0.0, thinking_mode=True)
        assert res["choices"][0]["message"]["content"] == "ok"
        assert len(captured) == 1
        msgs_arg, kw_arg = captured[0]
        assert msgs_arg == test_msgs
        assert kw_arg.get("enable_thinking") is True
        assert kw_arg.get("temperature") == 0.6

    def test_vlm_prompt_isolation_and_tag_prohibitions(self, monkeypatch):
        """Valida formato text + image_url no turno user, supressão de hint em carimbo e proibições HTML no system."""
        captured_messages = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured_messages.append((messages, kwargs))
                return {"choices": [{"message": {"content": "Resultado mock"}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        # 1. transcribe_crop (carimbo deve suprimir tesseract_hint e levar instrução no turno user)
        crop = np.zeros((100, 100, 3), dtype=np.uint8)
        session.transcribe_crop(
            crop_rgb=crop,
            tesseract_hint="Rascunho",
            label="carimbo",
            rules_prompt="Regra CGM",
            thinking_mode=True,
        )

        msgs, kwargs = captured_messages[0]
        sys_msg = next(m for m in msgs if m["role"] == "system")
        usr_msg = next(m for m in msgs if m["role"] == "user")

        # user deve conter instrução textual direta seguida de image_url
        assert len(usr_msg["content"]) == 2
        assert usr_msg["content"][0]["type"] == "text"
        assert usr_msg["content"][1]["type"] == "image_url"
        usr_text = usr_msg["content"][0]["text"]
        assert "carimbo" in usr_text
        assert "Rascunho" not in usr_text

        # system deve conter instruções em PT-BR, regra explícita de idioma, proibições HTML e suprimir hint em carimbo
        assert "<table>" in sys_msg["content"]
        assert "<figure>" in sys_msg["content"]
        assert "Rascunho" not in sys_msg["content"]
        assert "Regra CGM" in sys_msg["content"]
        assert "Português do Brasil (pt-BR)" in sys_msg["content"]
        assert "NÃO traduza" in sys_msg["content"]
        assert kwargs.get("temperature") == 0.6
        assert kwargs.get("thinking_mode") is True

    def test_vlm_sampling_defaults_thinking_rule_and_settings_override(self, monkeypatch):
        """Valida repasse explícito dos 7 parâmetros de sampling, regra de thinking_mode e customização via settings."""
        from src.config.constants import VLM_DEFAULT_PRESENCE_PENALTY
        from src.config.settings import settings

        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": "ok"}}]}

        monkeypatch.setattr(settings, "vlm_temperature", 0.1)
        monkeypatch.setattr(settings, "vlm_top_p", 0.9)
        monkeypatch.setattr(settings, "vlm_top_k", 20)
        monkeypatch.setattr(settings, "vlm_min_p", 0.05)
        monkeypatch.setattr(settings, "vlm_typical_p", 1.0)
        monkeypatch.setattr(settings, "vlm_repeat_penalty", 1.0)
        monkeypatch.setattr(settings, "vlm_presence_penalty", VLM_DEFAULT_PRESENCE_PENALTY)

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()
        msgs = [{"role": "user", "content": "teste"}]

        # 1. Padrões explícitos enviados sem thinking_mode (sobrescrevendo repeat_penalty=1.1 do handler)
        session.create_chat_completion(messages=msgs, max_tokens=256, thinking_mode=False)
        _, kw_default = captured[-1]
        assert kw_default["temperature"] == pytest.approx(0.1)
        assert kw_default["top_p"] == pytest.approx(0.9)
        assert kw_default["top_k"] == 20
        assert kw_default["min_p"] == pytest.approx(0.05)
        assert kw_default["typical_p"] == pytest.approx(1.0)
        assert kw_default["repeat_penalty"] == pytest.approx(1.0)
        assert kw_default["presence_penalty"] == pytest.approx(VLM_DEFAULT_PRESENCE_PENALTY)
        assert kw_default["enable_thinking"] is False
        assert kw_default["thinking_mode"] is False

        # 2. Regra de thinking_mode: temperatura <= 0.1 é elevada para 0.6
        session.create_chat_completion(messages=msgs, max_tokens=256, thinking_mode=True)
        _, kw_think_low = captured[-1]
        assert kw_think_low["temperature"] == pytest.approx(0.6)
        assert kw_think_low["enable_thinking"] is True
        assert kw_think_low["thinking_mode"] is True

        # 3. Regra de thinking_mode: temperatura configurada > 0.1 (ex.: 0.7) é respeitada
        session_high = VLMSession(require_available_ram=False, temperature=0.7)
        session_high.model = MockModel()
        session_high.create_chat_completion(messages=msgs, max_tokens=256, thinking_mode=True)
        _, kw_think_high = captured[-1]
        assert kw_think_high["temperature"] == pytest.approx(0.7)

        # 4. Customizações salvas em settings são propagadas para novas sessões
        monkeypatch.setattr(settings, "vlm_temperature", 0.25)
        monkeypatch.setattr(settings, "vlm_top_p", 0.85)
        monkeypatch.setattr(settings, "vlm_top_k", 32)
        monkeypatch.setattr(settings, "vlm_min_p", 0.08)
        monkeypatch.setattr(settings, "vlm_typical_p", 0.95)
        monkeypatch.setattr(settings, "vlm_repeat_penalty", 1.05)
        monkeypatch.setattr(settings, "vlm_presence_penalty", 0.35)

        session_custom = VLMSession(require_available_ram=False)
        session_custom.model = MockModel()
        session_custom.create_chat_completion(messages=msgs, max_tokens=256, thinking_mode=False)
        _, kw_custom = captured[-1]
        assert kw_custom["temperature"] == pytest.approx(0.25)
        assert kw_custom["top_p"] == pytest.approx(0.85)
        assert kw_custom["top_k"] == 32
        assert kw_custom["min_p"] == pytest.approx(0.08)
        assert kw_custom["typical_p"] == pytest.approx(0.95)
        assert kw_custom["repeat_penalty"] == pytest.approx(1.05)
        assert kw_custom["presence_penalty"] == pytest.approx(0.35)

        # 5. locate_regions preserva temperature=0.0 e repeat_penalty=1.0 mesmo com settings customizados
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        session_custom.locate_regions(img)
        loc_msgs, kw_loc = captured[-1]
        assert kw_loc["temperature"] == pytest.approx(0.0)
        assert kw_loc["repeat_penalty"] == pytest.approx(1.0)
        loc_usr = next(m for m in loc_msgs if m["role"] == "user")["content"]
        assert len(loc_usr) == 2
        assert loc_usr[0]["type"] == "text"
        assert "JSON array" in loc_usr[0]["text"]
        assert loc_usr[1]["type"] == "image_url"


class TestVlmHandwritingOptimization:
    """Valida otimizações específicas para detecção e transcrição de manuscrito e assinaturas."""

    def test_locate_regions_focuses_only_on_handwriting_stamps_signatures(self):
        """locate_regions solicita exclusivamente handwriting, stamp e signature em macro-regiões, limitando a 512 tokens."""
        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": '[{"bbox_2d": [10, 10, 50, 50], "label": "handwriting"}]'}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        img = np.zeros((200, 200, 3), dtype=np.uint8)
        regs = session.locate_regions(img)

        assert len(regs) == 1
        assert regs[0].label == "manuscrito"
        assert len(captured) == 1
        msgs, kwargs = captured[0]
        sys_msg = next(m for m in msgs if m["role"] == "system")
        assert "handwriting|stamp|signature" in sys_msg["content"]
        assert "macro-regions" in sys_msg["content"]
        assert "impresso" not in sys_msg["content"].lower()
        assert "printed" not in sys_msg["content"].lower()
        assert kwargs.get("max_tokens") == 512

    def test_transcribe_crop_suppresses_tess_hint_for_handwriting_and_scales_tokens(self):
        """transcribe_crop omite tesseract_hint para manuscrito/assinatura e escala max_tokens para 768."""
        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": "Despacho deferido."}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        crop = np.zeros((100, 100, 3), dtype=np.uint8)
        # 1. Manuscrito suprime hint e usa 768 tokens
        res_m = session.transcribe_crop(
            crop_rgb=crop,
            tesseract_hint="|||| ruído tesseract",
            label="manuscrito",
        )
        assert res_m == "Despacho deferido."
        msgs_m, kw_m = captured[0]
        sys_m = next(m for m in msgs_m if m["role"] == "system")["content"]
        usr_m = next(m for m in msgs_m if m["role"] == "user")["content"][0]["text"]
        assert "ruído tesseract" not in sys_m
        assert "ruído tesseract" not in usr_m
        assert "manuscrita" in usr_m.lower()
        assert "uma quebra de linha para cada linha física" in usr_m.lower()
        assert kw_m.get("max_tokens") == 768

        # 2. Assinatura suprime hint
        session.transcribe_crop(
            crop_rgb=crop,
            tesseract_hint="rubrica torta",
            label="assinatura",
        )
        msgs_s, kw_s = captured[1]
        sys_s = next(m for m in msgs_s if m["role"] == "system")["content"]
        usr_s = next(m for m in msgs_s if m["role"] == "user")["content"][0]["text"]
        assert "rubrica torta" not in sys_s
        assert "rubrica torta" not in usr_s
        assert "assinatura" in usr_s.lower()

        # 3. Grande recorte órfão escala para 768 tokens mesmo se não for manuscrito
        large_crop = np.zeros((400, 400, 3), dtype=np.uint8)  # 160.000 pixels > 150.000
        session.transcribe_crop(
            crop_rgb=large_crop,
            tesseract_hint="texto impresso grande",
            label="impresso",
        )
        msgs_l, kw_l = captured[2]
        assert kw_l.get("max_tokens") == 768

    def test_transcribe_crop_language_rule_por_and_eng(self):
        """Prompts usam PT-BR homogêneo para 'por' e inglês para 'eng', ambos proibindo tradução e code-switching."""
        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append(messages)
                return {"choices": [{"message": {"content": "OK"}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()
        crop = np.zeros((100, 100, 3), dtype=np.uint8)

        session.transcribe_crop(crop_rgb=crop, label="impresso", lang="por")
        sys_por = next(m for m in captured[0] if m["role"] == "system")["content"]
        assert "Português do Brasil (pt-BR)" in sys_por
        assert "[ilegível]" in sys_por
        assert "NÃO traduza" in sys_por
        assert "NUNCA substitua palavras manuscritas incertas por palavras em inglês" in sys_por

        session.transcribe_crop(crop_rgb=crop, label="impresso", lang="eng")
        sys_eng = next(m for m in captured[1] if m["role"] == "system")["content"]
        assert "English" in sys_eng
        assert "[illegible]" in sys_eng
        assert "Do NOT translate" in sys_eng

    def test_transcribe_crop_full_page_scales_to_1536_and_suppresses_fragmented_hint(self):
        """Página inteira (> 600k px) escala max_tokens para 1536, preserva símbolos exatos e omite hint fragmentado."""
        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": "50%(aproximadamente) - 2/3 (1ºe irregular)."}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        full_page_crop = np.zeros((1000, 800, 3), dtype=np.uint8)  # 800.000 pixels > 600.000
        out = session.transcribe_crop(
            crop_rgb=full_page_crop,
            tesseract_hint="o s a b c d",
            label="impresso",
        )
        assert "50%(aproximadamente)" in out
        msgs, kw = captured[0]
        sys_content = next(m for m in msgs if m["role"] == "system")["content"]
        assert kw.get("max_tokens") == 1536
        assert "o s a b c d" not in sys_content
        assert "parênteses" in sys_content.lower()
        assert "parafraseie" in sys_content.lower()

    def test_transcribe_crop_pagina_completa_neutral_prompt(self):
        """label='pagina_completa' usa instrução neutra de página inteira em PT-BR, suprime hint e escala para 1536 tokens."""
        captured = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured.append((messages, kwargs))
                return {"choices": [{"message": {"content": "PREFEITURA DA CIDADE DO RIO DE JANEIRO"}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        small_page = np.zeros((200, 200, 3), dtype=np.uint8)
        out = session.transcribe_crop(
            crop_rgb=small_page,
            tesseract_hint="ruído espúrio",
            label="pagina_completa",
            lang="por",
        )
        assert "PREFEITURA" in out
        msgs, kw = captured[0]
        sys_content = next(m for m in msgs if m["role"] == "system")["content"]
        usr_text = next(m for m in msgs if m["role"] == "user")["content"][0]["text"]
        assert kw.get("max_tokens") == 1536
        assert "ruído espúrio" not in sys_content
        assert "texto impresso, cabeçalhos, carimbos, tabelas e anotações manuscritas" in usr_text
        assert "NÃO agrupe múltiplas linhas físicas" not in usr_text

    def test_parse_vlm_regions_normalizes_administrative_labels(self):
        """Valida que termos administrativos como 'rubrica', 'anotação' e 'selo' são normalizados corretamente."""
        raw_json = (
            '[\n'
            '  {"bbox_2d": [100, 100, 300, 300], "label": "anotação do auditor"},\n'
            '  {"bbox_2d": [350, 100, 450, 200], "label": "rubrica"},\n'
            '  {"bbox_2d": [500, 100, 600, 200], "label": "selo institucional"}\n'
            ']'
        )
        regions = parse_vlm_regions_json(raw_json, 1000, 1000)
        assert len(regions) == 3
        assert regions[0].label == "manuscrito"
        assert regions[1].label == "assinatura"
        assert regions[2].label == "carimbo"


class TestVlmHardwareAccelerationDetection:
    """Valida reconhecimento automático GPU/CPU, modos explícitos e fallback seguro."""

    def test_resolve_effective_acceleration_auto_cpu_gpu(self, monkeypatch):
        """Modo auto seleciona GPU quando suportada e CPU caso contrário; modos explícitos respeitam hardware."""
        monkeypatch.setattr(VLMSession, "detect_gpu_support", staticmethod(lambda: True))
        assert VLMSession.resolve_effective_acceleration("auto") == ("auto", -1, True)
        assert VLMSession.resolve_effective_acceleration("cpu") == ("cpu", 0, True)
        assert VLMSession.resolve_effective_acceleration("gpu") == ("gpu", -1, True)

        monkeypatch.setattr(VLMSession, "detect_gpu_support", staticmethod(lambda: False))
        assert VLMSession.resolve_effective_acceleration("auto") == ("auto", 0, False)
        assert VLMSession.resolve_effective_acceleration("cpu") == ("cpu", 0, False)
        assert VLMSession.resolve_effective_acceleration("gpu") == ("gpu", 0, False)

    def test_detect_gpu_support_initializes_backend_and_checks_sys_info(self, monkeypatch):
        """detect_gpu_support inicializa backend e usa llama_print_system_info como fallback."""
        import sys
        import types

        calls = []
        fake_llama_mod = types.ModuleType("llama_cpp")
        fake_llama_mod.llama_backend_init = lambda: calls.append("init")
        fake_llama_mod.llama_supports_gpu_offload = lambda: True
        monkeypatch.setitem(sys.modules, "llama_cpp", fake_llama_mod)
        monkeypatch.setattr(VLMSession, "_query_ggml_devices", staticmethod(lambda: None))

        assert VLMSession.detect_gpu_support() is True
        assert calls == ["init"]

        # Sem llama_supports_gpu_offload, inspeciona llama_print_system_info
        fake_llama_info = types.ModuleType("llama_cpp")
        fake_llama_info.llama_backend_init = lambda: calls.append("init2")
        fake_llama_info.llama_print_system_info = lambda: b"CPU : AVX2 = 1 | CUDA = 1 | "
        monkeypatch.setitem(sys.modules, "llama_cpp", fake_llama_info)

        assert VLMSession.detect_gpu_support() is True
        assert calls == ["init", "init2"]

    def test_vlm_session_enter_auto_gpu_and_cpu_fallback(self, tmp_path, monkeypatch):
        """VLMSession.__enter__ ativa GPU em auto quando suportado e faz fallback para CPU se Llama falhar na GPU."""
        import sys
        import types

        model_file = tmp_path / "fake_model.gguf"
        mmproj_file = tmp_path / "fake_mmproj.gguf"
        model_file.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)
        mmproj_file.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)

        llama_calls = []

        class FakeHandler:
            def __init__(self, **kwargs):
                pass

        class FakeLlama:
            def __init__(self, **kwargs):
                llama_calls.append(kwargs.get("n_gpu_layers"))
                if kwargs.get("n_gpu_layers", 0) != 0:
                    raise RuntimeError("CUDA out of memory")

            def create_chat_completion(self, *args, **kwargs):
                return {"choices": [{"message": {"content": "ok"}}]}

        fake_llama_mod = types.ModuleType("llama_cpp")
        fake_llama_mod.Llama = FakeLlama
        fake_llama_mod.llama_backend_init = lambda: None
        fake_llama_mod.llama_supports_gpu_offload = lambda: True

        fake_chat_fmt = types.ModuleType("llama_cpp.llama_chat_format")
        fake_chat_fmt.MTMDChatHandler = FakeHandler

        monkeypatch.setitem(sys.modules, "llama_cpp", fake_llama_mod)
        monkeypatch.setitem(sys.modules, "llama_cpp.llama_chat_format", fake_chat_fmt)

        session = VLMSession(
            model_path=model_file,
            mmproj_path=mmproj_file,
            acceleration="auto",
            require_available_ram=False,
        )
        with session:
            assert session.model is not None

        # Primeiro tentou GPU (-1) e fez fallback automático para CPU (0)
        assert llama_calls == [-1, 0]

    def test_read_gguf_layer_count_parses_block_count(self, tmp_path):
        """read_gguf_layer_count extrai <arch>.block_count de GGUF estrutural (mesmo após arrays longos) e compacto."""
        import struct

        from src.engines.local_ai_engine import format_gpu_backend_label, read_gguf_layer_count

        # 1. GGUF v3 estrutural completo com string e array antes de block_count
        struct_gguf = tmp_path / "structural.gguf"
        k1 = b"general.architecture"
        v1 = b"qwen35"
        k2 = b"tokenizer.ggml.tokens"
        k3 = b"qwen35.block_count"
        parts = [
            b"GGUF",
            struct.pack("<IQQ", 3, 0, 3),  # version=3, tensors=0, kv_count=3
            # KV 1: string
            struct.pack("<Q", len(k1)), k1, struct.pack("<IQ", 8, len(v1)), v1,
            # KV 2: array de 500 uint32 (simula metadado longo antes de block_count)
            struct.pack("<Q", len(k2)), k2, struct.pack("<IIQ", 9, 4, 500), b"\x00" * (500 * 4),
            # KV 3: block_count = 33
            struct.pack("<Q", len(k3)), k3, struct.pack("<II", 4, 33),
        ]
        struct_gguf.write_bytes(b"".join(parts))
        assert read_gguf_layer_count(struct_gguf) == 33

        # 2. Cabeçalho compacto (fallback)
        fake_gguf = tmp_path / "model.gguf"
        payload = b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + b"qwen35.block_count" + struct.pack("<II", 4, 33)
        fake_gguf.write_bytes(payload)
        assert read_gguf_layer_count(fake_gguf) == 33

        # 3. Arquivo não-GGUF
        non_gguf = tmp_path / "not_gguf.bin"
        non_gguf.write_bytes(b"NOT_A_GGUF_HEADER_AT_ALL_00000000")
        assert read_gguf_layer_count(non_gguf) is None

        # 4. Formatação universal de rótulos de backend GPU
        assert format_gpu_backend_label("vulkan") == "VULKAN"
        assert format_gpu_backend_label("cuda") == "CUDA"
        assert format_gpu_backend_label("rocm") == "ROCM"
        assert format_gpu_backend_label("metal") == "METAL"
        assert format_gpu_backend_label("sycl") == "SYCL"
        assert format_gpu_backend_label("cpu") == "GPU"
        assert format_gpu_backend_label("") == "GPU"

    def test_hardware_diagnostics_prioritizes_discrete_gpu_and_detects_cpu_only_binary(self, monkeypatch):
        """Prioriza GPU discreta sobre iGPU integrada e sinaliza binário CPU-only quando há GPU física."""
        monkeypatch.setattr(VLMSession, "detect_gpu_support", classmethod(lambda cls: True))
        monkeypatch.setattr(VLMSession, "detect_gpu_backend", classmethod(lambda cls: "vulkan"))
        monkeypatch.setattr(
            VLMSession,
            "detect_gpu_devices",
            staticmethod(
                lambda: [
                    {
                        "gpu_index": 0,
                        "ggml_index": 0,
                        "name": "Vulkan0",
                        "description": "Intel(R) HD Graphics 630",
                        "backend": "vulkan",
                        "is_discrete": False,
                        "dev_type": 2,
                        "vram_free_mb": 7400.0,
                        "vram_total_mb": 8126.0,
                    },
                    {
                        "gpu_index": 1,
                        "ggml_index": 1,
                        "name": "Vulkan1",
                        "description": "NVIDIA GeForce GTX 1050 Ti",
                        "backend": "vulkan",
                        "is_discrete": True,
                        "dev_type": 1,
                        "vram_free_mb": 3618.0,
                        "vram_total_mb": 4219.0,
                    },
                ]
            ),
        )
        monkeypatch.setattr(
            "src.utils.system_info.detect_gpu_hardware",
            lambda force_refresh=False: {
                "has_gpu": True,
                "has_discrete_gpu": True,
                "vendor": "nvidia",
                "name": "NVIDIA GeForce GTX 1050 Ti",
                "vram_total_mb": 4096.0,
                "vram_free_mb": 4000.0,
                "vulkan_dll_present": True,
                "gpus": [],
            },
        )

        diag = VLMSession.get_hardware_diagnostics()
        assert diag["gpu_supported"] is True
        assert diag["backend"] == "vulkan"
        # Em híbrido iGPU + 1 dGPU, llama.cpp filtra a iGPU e indexa a dGPU como 0
        assert diag["multi_gpu_detected"] is False
        assert diag["selected_gpu_index"] == 0
        assert diag["selected_gpu_name"] == "NVIDIA GeForce GTX 1050 Ti"
        assert diag["selected_gpu_is_discrete"] is True
        assert diag["binary_missing_gpu_support"] is False

        # Cenário com GPU física presente, porém binário llama_cpp somente CPU
        monkeypatch.setattr(VLMSession, "detect_gpu_support", classmethod(lambda cls: False))
        diag_cpu = VLMSession.get_hardware_diagnostics()
        assert diag_cpu["gpu_supported"] is False
        assert diag_cpu["hardware_gpu_detected"] is True
        assert diag_cpu["binary_missing_gpu_support"] is True
        assert diag_cpu["hardware_gpu_name"] == "NVIDIA GeForce GTX 1050 Ti"

    def test_compute_adaptive_gpu_plan_partial_4gb_vs_full_12gb_vs_cpu(self, tmp_path, monkeypatch):
        """Calcula offload parcial seguro em GPU 4 GB, offload total em 12 GB e CPU=0 em modo cpu."""
        from pathlib import Path

        model_file = tmp_path / "NuExtract3-Q5_K_M.gguf"
        mmproj_file = tmp_path / "NuExtract3-Q5_K_M-mmproj-BF16.gguf"
        model_file.write_bytes(b"GGUF")
        mmproj_file.write_bytes(b"GGUF")

        # Simula tamanhos reais (3015 MB LLM + 644 MB mmproj) e 33 camadas sem alocar GBs em disco
        orig_stat = Path.stat

        class FakeStat:
            def __init__(self, real_stat, size_bytes):
                self._real = real_stat
                self.st_size = size_bytes
                self.st_mode = real_stat.st_mode

            def __getattr__(self, item):
                return getattr(self._real, item)

        def fake_stat(self, *args, **kwargs):
            st = orig_stat(self, *args, **kwargs)
            try:
                if os.path.normcase(str(self)) == os.path.normcase(str(model_file)):
                    return FakeStat(st, int(3015 * 1024 * 1024))
                if os.path.normcase(str(self)) == os.path.normcase(str(mmproj_file)):
                    return FakeStat(st, int(644 * 1024 * 1024))
            except Exception:
                pass
            return st

        import os
        monkeypatch.setattr(Path, "stat", fake_stat)
        monkeypatch.setattr("src.engines.local_ai_engine.read_gguf_layer_count", lambda _p: 33)
        monkeypatch.setattr(VLMSession, "detect_gpu_support", classmethod(lambda cls: True))

        # 1. GPU 4 GB (3618 MB livres — perfil GTX 1050 Ti) com multi-GPU
        diag_4gb = {
            "gpu_supported": True,
            "backend": "vulkan",
            "multi_gpu_detected": True,
            "selected_gpu_index": 1,
            "selected_gpu_name": "NVIDIA GeForce GTX 1050 Ti",
            "vram_free_mb": 3618.0,
            "vram_total_mb": 4219.0,
        }
        plan_4gb = VLMSession.compute_adaptive_gpu_plan(
            model_path=model_file,
            mmproj_path=mmproj_file,
            n_ctx=8192,
            acceleration="auto",
            diagnostics=diag_4gb,
        )
        assert plan_4gb["offload_mode"] == "partial"
        assert 4 <= plan_4gb["n_gpu_layers"] < 33
        assert plan_4gb["mmproj_use_gpu"] is False
        assert plan_4gb["main_gpu"] == 1
        assert plan_4gb["use_explicit_gpu_selection"] is True
        assert plan_4gb["step_down_candidates"][-1] == 0

        # Com janela menor (4096 tokens), deve alocar mais camadas na GPU do que em 16384 tokens
        plan_4gb_small_ctx = VLMSession.compute_adaptive_gpu_plan(
            model_path=model_file,
            mmproj_path=mmproj_file,
            n_ctx=4096,
            acceleration="auto",
            diagnostics=diag_4gb,
        )
        plan_4gb_large_ctx = VLMSession.compute_adaptive_gpu_plan(
            model_path=model_file,
            mmproj_path=mmproj_file,
            n_ctx=16384,
            acceleration="auto",
            diagnostics=diag_4gb,
        )
        assert plan_4gb_small_ctx["n_gpu_layers"] > plan_4gb_large_ctx["n_gpu_layers"]

        # 2. GPU 12 GB (11000 MB livres) -> offload total com mmproj na GPU
        diag_12gb = dict(diag_4gb, vram_free_mb=11000.0, vram_total_mb=12288.0, multi_gpu_detected=False, selected_gpu_index=0)
        plan_12gb = VLMSession.compute_adaptive_gpu_plan(
            model_path=model_file,
            mmproj_path=mmproj_file,
            n_ctx=8192,
            acceleration="auto",
            diagnostics=diag_12gb,
        )
        assert plan_12gb["offload_mode"] == "full"
        assert plan_12gb["n_gpu_layers"] == -1
        assert plan_12gb["mmproj_use_gpu"] is True

        # 3. Modo CPU explícito -> tudo em CPU (incluindo mmproj_use_gpu=False)
        plan_cpu = VLMSession.compute_adaptive_gpu_plan(
            model_path=model_file,
            mmproj_path=mmproj_file,
            n_ctx=8192,
            acceleration="cpu",
            diagnostics=diag_12gb,
        )
        assert plan_cpu["offload_mode"] == "cpu"
        assert plan_cpu["n_gpu_layers"] == 0
        assert plan_cpu["mmproj_use_gpu"] is False

    def test_vlm_session_passes_use_gpu_to_handler_and_step_down_on_oom(self, tmp_path, monkeypatch):
        """VLMSession respeita use_gpu no MTMDChatHandler, passa main_gpu e faz step-down em OOM."""
        import sys
        import types

        model_file = tmp_path / "fake_model.gguf"
        mmproj_file = tmp_path / "fake_mmproj.gguf"
        model_file.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)
        mmproj_file.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)

        handler_use_gpu_calls = []
        llama_calls = []

        class FakeHandler:
            def __init__(self, clip_model_path, verbose=False, use_gpu=True):
                handler_use_gpu_calls.append(use_gpu)

        class FakeLlama:
            def __init__(self, **kwargs):
                llama_calls.append(
                    (
                        kwargs.get("n_gpu_layers"),
                        kwargs.get("main_gpu"),
                        kwargs.get("split_mode"),
                        kwargs.get("offload_kqv"),
                        kwargs.get("op_offload"),
                    )
                )
                if kwargs.get("n_gpu_layers", 0) > 15:
                    raise RuntimeError("Vulkan OOM")

            def create_chat_completion(self, *args, **kwargs):
                return {"choices": [{"message": {"content": "ok"}}]}

        fake_llama_mod = types.ModuleType("llama_cpp")
        fake_llama_mod.Llama = FakeLlama
        fake_llama_mod.llama_backend_init = lambda: None
        fake_llama_mod.llama_supports_gpu_offload = lambda: True

        fake_chat_fmt = types.ModuleType("llama_cpp.llama_chat_format")
        fake_chat_fmt.MTMDChatHandler = FakeHandler

        monkeypatch.setitem(sys.modules, "llama_cpp", fake_llama_mod)
        monkeypatch.setitem(sys.modules, "llama_cpp.llama_chat_format", fake_chat_fmt)

        # 1. Step-down: 26 (falha) -> 16 (falha) -> 9 (sucesso) com main_gpu=1
        monkeypatch.setattr(
            VLMSession,
            "compute_adaptive_gpu_plan",
            classmethod(
                lambda cls, **kw: {
                    "accel_mode": "auto",
                    "gpu_supported": True,
                    "backend": "vulkan",
                    "n_gpu_layers": 26,
                    "mmproj_use_gpu": False,
                    "main_gpu": 1,
                    "split_mode": 0,
                    "use_explicit_gpu_selection": True,
                    "offload_mode": "partial",
                    "total_layers": 33,
                    "vram_free_mb": 3618.0,
                    "gpu_name": "NVIDIA GeForce GTX 1050 Ti",
                    "step_down_candidates": [26, 16, 9, 0],
                }
            ),
        )

        with VLMSession(model_path=model_file, mmproj_path=mmproj_file, acceleration="auto", require_available_ram=False) as s:
            assert s.active_gpu_layers == 9
            assert s.active_gpu_backend == "vulkan"
            assert s.active_gpu_name == "NVIDIA GeForce GTX 1050 Ti"

        assert handler_use_gpu_calls == [False]
        assert llama_calls == [
            (26, 1, 0, None, None),
            (16, 1, 0, None, None),
            (9, 1, 0, None, None),
        ]

        # 2. Modo CPU explícito deve passar use_gpu=False ao MTMDChatHandler e desativar todo offload no Llama
        handler_use_gpu_calls.clear()
        llama_calls.clear()
        monkeypatch.setattr(
            VLMSession,
            "compute_adaptive_gpu_plan",
            classmethod(
                lambda cls, **kw: {
                    "accel_mode": "cpu",
                    "gpu_supported": True,
                    "backend": "cpu",
                    "n_gpu_layers": 0,
                    "mmproj_use_gpu": False,
                    "main_gpu": 0,
                    "split_mode": 0,
                    "use_explicit_gpu_selection": False,
                    "offload_mode": "cpu",
                    "total_layers": 33,
                    "vram_free_mb": 3618.0,
                    "gpu_name": "",
                    "step_down_candidates": [0],
                }
            ),
        )
        with VLMSession(model_path=model_file, mmproj_path=mmproj_file, acceleration="cpu", require_available_ram=False) as s_cpu:
            assert s_cpu.active_gpu_layers == 0
            assert s_cpu.active_gpu_backend == "cpu"

        assert handler_use_gpu_calls == [False]
        assert llama_calls == [(0, None, 0, False, False)]

    def test_strict_cpu_devices_context_sets_and_restores_devices(self, monkeypatch):
        """_strict_cpu_devices_context injeta devices CPU-only e restaura llama_model_default_params."""
        import types

        import src.engines.local_ai_engine as lae

        class FakeParams:
            def __init__(self):
                self.devices = None

        def orig_fn():
            return FakeParams()
        fake_inner = types.ModuleType("llama_cpp.llama_cpp")
        fake_inner.llama_model_default_params = orig_fn
        fake_mod = types.ModuleType("llama_cpp")
        fake_mod.llama_cpp = fake_inner

        monkeypatch.setattr(lae, "_get_ggml_cpu_device_ptrs", lambda _mod: [0x1111])

        with lae._strict_cpu_devices_context(fake_mod, enabled=True) as cpu_arr:
            assert cpu_arr is not None
            params = fake_inner.llama_model_default_params()
            assert params.devices is not None
        assert fake_inner.llama_model_default_params is orig_fn

        # Também restaura em caso de exceção
        try:
            with lae._strict_cpu_devices_context(fake_mod, enabled=True):
                raise RuntimeError("falha simulada")
        except RuntimeError:
            pass
        assert fake_inner.llama_model_default_params is orig_fn

    def test_cpu_handler_fallback_forces_mtmd_use_gpu_false(self, tmp_path, monkeypatch):
        """Fallback Qwen25VLChatHandler/MTMDChatHandler sem use_gpu respeita use_gpu=False no mtmd_context_params."""
        import sys
        import types

        mmproj_file = tmp_path / "fake_mmproj.gguf"
        mmproj_file.write_bytes(b"mmproj")

        seen_use_gpu = []

        class FakeMtmdParams:
            def __init__(self):
                self.use_gpu = True
                self.device = b"Vulkan0"

        fake_mtmd_cpp = types.SimpleNamespace(mtmd_context_params_default=lambda: FakeMtmdParams())

        class FakeQwenHandler:
            def __init__(self, clip_model_path, verbose=False):
                self._mtmd_cpp = fake_mtmd_cpp

            def _init_mtmd_context(self, llama_model):
                p = self._mtmd_cpp.mtmd_context_params_default()
                seen_use_gpu.append((p.use_gpu, p.device))

        class FailingMTMD:
            def __init__(self, *args, **kwargs):
                raise RuntimeError("MTMD indisponível")

        fake_chat_fmt = types.ModuleType("llama_cpp.llama_chat_format")
        fake_chat_fmt.MTMDChatHandler = FailingMTMD
        fake_chat_fmt.Qwen25VLChatHandler = FakeQwenHandler
        monkeypatch.setitem(sys.modules, "llama_cpp.llama_chat_format", fake_chat_fmt)

        session = VLMSession(model_path=tmp_path / "m.gguf", mmproj_path=mmproj_file, acceleration="cpu")
        handler = session._build_chat_handler(use_gpu=False)
        handler._init_mtmd_context(object())
        assert seen_use_gpu == [(False, None)]

    def test_local_provider_and_load_model_respect_cpu_setting(self, tmp_path, monkeypatch):
        """LocalAIProvider(acceleration='auto') e LocalAIEngine.load_model respeitam settings.vlm_acceleration='cpu'."""
        import src.engines.local_ai_engine as lae
        from src.config.settings import settings
        from src.engines.providers.local_provider import LocalAIProvider

        orig_accel = settings.vlm_acceleration
        model_file = tmp_path / "fake_model.gguf"
        model_file.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)
        created_accels = []

        class FakeSession:
            def __init__(self, model_path=None, acceleration=None, require_available_ram=False):
                eff = acceleration or settings.vlm_acceleration
                self.acceleration = str(eff).strip().lower()
                self.model = f"model_{self.acceleration}"
                created_accels.append(self.acceleration)

            def __enter__(self):
                return self

            def close(self):
                pass

        try:
            settings.vlm_acceleration = "cpu"
            prov = LocalAIProvider(acceleration="auto")
            assert prov.acceleration == "cpu"

            monkeypatch.setattr(lae, "VLMSession", FakeSession)
            lae.LocalAIEngine.unload_model()
            settings.vlm_acceleration = "auto"
            assert lae.LocalAIEngine.load_model(model_path=model_file) == "model_auto"

            settings.vlm_acceleration = "cpu"
            assert lae.LocalAIEngine.load_model(model_path=model_file) == "model_cpu"
            assert created_accels == ["auto", "cpu"]
        finally:
            lae.LocalAIEngine.unload_model()
            settings.vlm_acceleration = orig_accel

    def test_filter_supported_kwargs_keeps_valid_sampling_without_broad_fallback(self):
        """_filter_supported_kwargs omite apenas kwargs incompatíveis, preservando os suportados."""
        def fake_create(messages, max_tokens=512, temperature=0.0, top_p=0.9, top_k=40):
            return {"messages": messages, "top_p": top_p, "top_k": top_k}

        filtered = VLMSession._filter_supported_kwargs(
            fake_create,
            {
                "enable_thinking": True,
                "thinking_mode": True,
                "top_p": 0.85,
                "top_k": 30,
                "min_p": 0.05,
            },
        )
        assert filtered == {"top_p": 0.85, "top_k": 30}
        res = fake_create(messages=[], **filtered)
        assert res["top_p"] == 0.85 and res["top_k"] == 30

    def test_run_vlm_page_markdown_retries_without_thinking_when_truncated(self):
        """Se thinking_mode truncar dentro de <think> sem resposta, refaz 1x com thinking_mode=False."""
        import io

        from PIL import Image

        from src.engines.local_ai_engine import run_vlm_page_markdown

        calls = []

        class FakeSess:
            n_ctx = 4096
            temperature = 0.0

            def create_chat_completion(self, messages, max_tokens=512, temperature=0.0, thinking_mode=False):
                calls.append((max_tokens, temperature, thinking_mode))
                if thinking_mode:
                    return {"choices": [{"message": {"content": "<think>raciocínio inacabado"}, "finish_reason": "length"}]}
                return {"choices": [{"message": {"content": "```markdown\n## Folha 1\nConteúdo final\n```"}, "finish_reason": "stop"}]}

        buf = io.BytesIO()
        Image.new("RGB", (32, 32), color="white").save(buf, format="PNG")
        out = run_vlm_page_markdown(
            vlm_session=FakeSess(),
            image_bytes=buf.getvalue(),
            system_prompt="sys",
            user_task="task",
            thinking_mode=True,
        )
        assert out == "## Folha 1\nConteúdo final"
        assert len(calls) == 2
        assert calls[0][2] is True and calls[1][2] is False

    def test_pt_br_language_helpers_and_codeswitch_detector(self):
        """Valida is_portuguese_lang, detect_suspected_english_codeswitch e _build_rules_system_prompt em PT-BR."""
        from src.engines.local_ai_engine import LocalAIEngine
        from src.engines.vlm.parsers import (
            detect_suspected_english_codeswitch,
            is_portuguese_lang,
        )

        assert is_portuguese_lang("por") is True
        assert is_portuguese_lang("pt-BR") is True
        assert is_portuguese_lang("pt") is True
        assert is_portuguese_lang("eng") is False
        assert is_portuguese_lang("spa") is False

        # Detecta vazamento em inglês não-técnico sem penalizar siglas de TI legítimas
        suspected = detect_suspected_english_codeswitch(
            "Completeness do inventário de Monitor LED Full HD 16GB RAM SSD 512GB.", lang="por"
        )
        assert suspected == ["completeness"]
        assert detect_suspected_english_codeswitch("Estação 16GB RAM SSD 512GB Full HD", lang="por") == []
        assert detect_suspected_english_codeswitch("Completeness summary", lang="eng") == []

        sys_pt = LocalAIEngine._build_rules_system_prompt(lang="por", active_rules=[])
        assert "Português do Brasil (pt-BR)" in sys_pt
        assert "NUNCA misture palavras em inglês" in sys_pt
        assert "não omitir" in sys_pt.lower() or "sem omitir cabeçalhos" in sys_pt.lower()
        assert "You are a specialist" not in sys_pt

        sys_en = LocalAIEngine._build_rules_system_prompt(lang="eng", active_rules=[])
        assert "You are a specialist public audit document transcription assistant." in sys_en



