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
    strip_markdown_fences,
    strip_thinking_content,
    strip_forbidden_crop_tags,
    strip_forbidden_doc_tags,
    resolve_mmproj_path,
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

    def test_vlm_session_insufficient_ram_raises_vlm_unavailable(self, monkeypatch):
        """Quando a RAM livre do sistema é inferior ao requisito (5120 MB), levanta VLMUnavailableError."""
        monkeypatch.setattr(MemoryGovernor, "get_available_system_ram_mb", lambda: 2048.0)

        session = VLMSession(min_free_ram_mb=5120, require_available_ram=True)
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
        """Valida que o wrapper de compatibilidade aceita mensagens posicionais (*args)."""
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

        # Instancia wrapper idêntico ao de __enter__
        orig_chat = session.model.create_chat_completion
        def _compat(*args, **call_kwargs):
            thinking = call_kwargs.pop("thinking_mode", None)
            if thinking is not None:
                call_kwargs.setdefault("enable_thinking", bool(thinking))
                if thinking and call_kwargs.get("temperature", 0.0) == 0.0:
                    call_kwargs["temperature"] = 0.6
            enable_th = call_kwargs.get("enable_thinking")
            if enable_th is not None and session.chat_handler is not None:
                handler_kwargs = dict(call_kwargs)
                if args and "messages" not in handler_kwargs:
                    handler_kwargs["messages"] = args[0]
                try:
                    return session.chat_handler(
                        llama=session.model,
                        **handler_kwargs,
                    )
                except TypeError:
                    pass
            call_kwargs.pop("enable_thinking", None)
            return orig_chat(*args, **call_kwargs)

        session.model.create_chat_completion = _compat

        # Chamada com messages posicional
        test_msgs = [{"role": "user", "content": "teste"}]
        res = session.model.create_chat_completion(test_msgs, thinking_mode=True)
        assert res["choices"][0]["message"]["content"] == "ok"
        assert len(captured) == 1
        msgs_arg, kw_arg = captured[0]
        assert msgs_arg == test_msgs
        assert kw_arg.get("enable_thinking") is True
        assert kw_arg.get("temperature") == 0.6

    def test_vlm_prompt_isolation_and_tag_prohibitions(self, monkeypatch):
        """Valida que mensagens user contêm apenas a imagem e que system prompt proíbe tags HTML/figuras."""
        captured_messages = []

        class MockModel:
            def create_chat_completion(self, messages, **kwargs):
                captured_messages.append((messages, kwargs))
                return {"choices": [{"message": {"content": "Resultado mock"}}]}

        session = VLMSession(require_available_ram=False)
        session.model = MockModel()

        # 1. transcribe_crop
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

        # user deve conter apenas image_url
        assert len(usr_msg["content"]) == 1
        assert usr_msg["content"][0]["type"] == "image_url"

        # system deve conter instruções em inglês, regra explícita de idioma e proibições HTML
        assert "<table>" in sys_msg["content"]
        assert "<figure>" in sys_msg["content"]
        assert "carimbo" in sys_msg["content"]
        assert "Rascunho" in sys_msg["content"]
        assert "Regra CGM" in sys_msg["content"]
        assert "Brazilian Portuguese (pt-BR)" in sys_msg["content"]
        assert "Do NOT translate" in sys_msg["content"]
        assert kwargs.get("temperature") == 0.6
        assert kwargs.get("thinking_mode") is True


class TestVlmHandwritingOptimization:
    """Valida otimizações específicas para detecção e transcrição de manuscrito e assinaturas."""

    def test_locate_regions_focuses_only_on_handwriting_stamps_signatures(self):
        """locate_regions solicita exclusivamente handwriting, stamp e signature em inglês, limitando a 256 tokens."""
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
        assert "impresso" not in sys_msg["content"].lower()
        assert "printed" not in sys_msg["content"].lower()
        assert kwargs.get("max_tokens") == 256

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
        assert "ruído tesseract" not in sys_m
        assert "handwritten" in sys_m.lower()
        assert kw_m.get("max_tokens") == 768

        # 2. Assinatura suprime hint
        session.transcribe_crop(
            crop_rgb=crop,
            tesseract_hint="rubrica torta",
            label="assinatura",
        )
        msgs_s, kw_s = captured[1]
        sys_s = next(m for m in msgs_s if m["role"] == "system")["content"]
        assert "rubrica torta" not in sys_s
        assert "signature" in sys_s.lower()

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
        """Prompts em inglês injetam regra explícita do idioma selecionado ('por' vs 'eng') sem tradução."""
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
        assert "Brazilian Portuguese (pt-BR)" in sys_por
        assert "[ilegível]" in sys_por
        assert "Do NOT translate" in sys_por

        session.transcribe_crop(crop_rgb=crop, label="impresso", lang="eng")
        sys_eng = next(m for m in captured[1] if m["role"] == "system")["content"]
        assert "English" in sys_eng
        assert "[illegible]" in sys_eng
        assert "Do NOT translate" in sys_eng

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
        model_file.write_bytes(b"gguf")
        mmproj_file.write_bytes(b"mmproj")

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


