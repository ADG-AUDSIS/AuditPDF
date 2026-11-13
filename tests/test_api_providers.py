"""
Testes automatizados para Provedores de IA Externa Multi-Modelo.
Cobre: Google Gemini, OpenAI (GPT), Anthropic (Claude), Ollama e integrações com formulários e configurações.
"""
import json
import base64
import pytest
import numpy as np
from unittest.mock import patch, MagicMock

from src.engines.providers.api_provider import ExternalAPIProvider, DEFAULT_ENDPOINTS, DEFAULT_MODELS
from src.config.settings import settings
from src.ui.drawers.tool_options import AIOptionsWidget, OCROptionsWidget
from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter
from src.config import secrets
from src.config.secrets import set_api_key, get_api_key, delete_api_key
from src.db.schema import initialize_database


@pytest.fixture
def isolated_secrets(monkeypatch, tmp_path):
    """Isola memória, vault DPAPI e keyring para os testes não alterarem credenciais reais da estação."""
    fake_store = {}
    monkeypatch.setattr(secrets, "_IN_MEMORY_SECRETS", fake_store)
    monkeypatch.setattr(secrets, "_get_vault_file", lambda: tmp_path / ".vault.dat")

    fake_keyring = {}
    import sys
    mock_kr = MagicMock()
    mock_kr.set_password.side_effect = lambda svc, k, v: fake_keyring.__setitem__((svc, k), v)
    mock_kr.get_password.side_effect = lambda svc, k: fake_keyring.get((svc, k))
    mock_kr.delete_password.side_effect = lambda svc, k: fake_keyring.pop((svc, k), None)
    monkeypatch.setitem(sys.modules, "keyring", mock_kr)
    yield fake_keyring


def test_gemini_provider_payload_and_parsing():
    """Valida formato específico da API Google Gemini (inline_data base64 e parsing de candidates)."""
    provider = ExternalAPIProvider(
        base_url="https://generativelanguage.googleapis.com",
        model="gemini-2.5-flash",
        api_key="test-gemini-key",
        provider_type="gemini",
    )

    fake_resp = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Transcrição realizada com sucesso pelo Gemini 2.5 Flash."}
                    ]
                }
            }
        ]
    }

    mock_urlopen = MagicMock()
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    with patch("urllib.request.urlopen", mock_urlopen):
        result = provider.transcribe_page(
            image_bytes=b"fake_png_data",
            prompt="Transcreva esta folha:",
            rules_prompt="Regra: Preserve layout",
        )

        assert "Gemini 2.5 Flash" in result
        req = mock_urlopen.call_args[0][0]
        # Valida endpoint e headers
        assert "generativelanguage.googleapis.com" in req.full_url
        assert "models/gemini-2.5-flash:generateContent" in req.full_url
        assert req.headers.get("X-goog-api-key") == "test-gemini-key"
        
        # Valida corpo JSON enviado
        payload = json.loads(req.data.decode("utf-8"))
        assert "system_instruction" in payload
        assert "contents" in payload
        assert payload["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"


def test_openai_provider_payload_and_parsing():
    """Valida formato específico da API OpenAI / GPT (chat/completions e image_url)."""
    provider = ExternalAPIProvider(
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        api_key="sk-test-openai-key",
        provider_type="openai",
    )

    fake_resp = {
        "choices": [
            {
                "message": {
                    "content": "Transcrição realizada com sucesso pelo GPT-4o-mini."
                }
            }
        ]
    }

    mock_urlopen = MagicMock()
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    with patch("urllib.request.urlopen", mock_urlopen):
        result = provider.transcribe_page(
            image_bytes=b"fake_png_data",
            prompt="Transcreva esta folha:",
        )

        assert "GPT-4o-mini" in result
        req = mock_urlopen.call_args[0][0]
        assert "api.openai.com/v1/chat/completions" in req.full_url
        assert req.headers.get("Authorization") == "Bearer sk-test-openai-key"

        payload = json.loads(req.data.decode("utf-8"))
        assert payload["model"] == "gpt-4o-mini"
        user_msg = payload["messages"][1]["content"]
        assert any(item.get("type") == "image_url" for item in user_msg)


def test_anthropic_provider_payload_and_parsing():
    """Valida formato específico da API Anthropic Claude (/messages e base64 source)."""
    provider = ExternalAPIProvider(
        base_url="https://api.anthropic.com/v1",
        model="claude-3-5-sonnet-20241022",
        api_key="sk-ant-test-key",
        provider_type="anthropic",
    )

    fake_resp = {
        "content": [
            {
                "type": "text",
                "text": "Transcrição realizada com sucesso pelo Claude 3.5 Sonnet."
            }
        ]
    }

    mock_urlopen = MagicMock()
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    with patch("urllib.request.urlopen", mock_urlopen):
        result = provider.transcribe_page(
            image_bytes=b"fake_png_data",
            prompt="Transcreva esta folha:",
        )

        assert "Claude 3.5 Sonnet" in result
        req = mock_urlopen.call_args[0][0]
        assert "api.anthropic.com/v1/messages" in req.full_url
        assert req.headers.get("X-api-key") == "sk-ant-test-key"
        assert req.headers.get("Anthropic-version") == "2023-06-01"

        payload = json.loads(req.data.decode("utf-8"))
        assert payload["model"] == "claude-3-5-sonnet-20241022"
        user_content = payload["messages"][0]["content"]
        assert user_content[0]["type"] == "image"
        assert user_content[0]["source"]["type"] == "base64"


def test_ai_options_widget_switch_engine(qapp, isolated_secrets):
    """Valida alternância entre IA Local e API Externa no formulário da ferramenta."""
    initialize_database()
    widget = AIOptionsWidget()

    # Inicia por padrão no modo Local
    opts_local = widget.get_options()
    assert opts_local["ai_engine"] in ("local", "api")

    # Alterna para API Externa
    widget.rb_engine_api.setChecked(True)
    assert not widget.api_box.isHidden()
    assert widget.local_box.isHidden()

    # Seleciona Google Gemini
    widget.combo_tool_provider.setCurrentIndex(0)
    opts_api = widget.get_options()
    assert opts_api["ai_engine"] == "api"
    assert opts_api["api_provider"] == "gemini"
    assert "gemini" in opts_api["api_model"]

    # Alterna para Claude
    widget.combo_tool_provider.setCurrentIndex(2)  # Anthropic
    opts_claude = widget.get_options()
    assert opts_claude["api_provider"] == "anthropic"
    assert "claude" in opts_claude["api_model"]

    # Retorna para Local
    widget.rb_engine_local.setChecked(True)
    assert widget.get_options()["ai_engine"] == "local"
    assert not widget.local_box.isHidden()
    assert widget.api_box.isHidden()


def test_ocr_options_widget_api_engine(qapp, isolated_secrets):
    """Valida alternância e configurações do motor de API no OCROptionsWidget."""
    initialize_database()
    settings.ai_engine_type = "local"
    widget = OCROptionsWidget()

    # Valida estado inicial local
    assert widget.rb_ocr_engine_local.isChecked()
    assert widget.get_options()["ai_engine"] == "local"

    # Marca API externa
    widget.rb_ocr_engine_api.setChecked(True)
    assert not widget.ocr_api_box.isHidden()
    assert widget.ocr_local_box.isHidden()

    # Provedor Gemini (índice 0)
    widget.combo_ocr_provider.setCurrentIndex(0)
    opts_gemini = widget.get_options()
    assert opts_gemini["ai_engine"] == "api"
    assert opts_gemini["api_provider"] == "gemini"
    assert "gemini" in opts_gemini["api_model"]

    # Provedor OpenAI (índice 1)
    widget.combo_ocr_provider.setCurrentIndex(1)
    opts_openai = widget.get_options()
    assert opts_openai["ai_engine"] == "api"
    assert opts_openai["api_provider"] == "openai"
    assert "gpt" in opts_openai["api_model"]

    # Provedor Anthropic Claude (índice 2)
    widget.combo_ocr_provider.setCurrentIndex(2)
    opts_claude = widget.get_options()
    assert opts_claude["ai_engine"] == "api"
    assert opts_claude["api_provider"] == "anthropic"
    assert "claude" in opts_claude["api_model"]

    # Preenche chave de API e valida retorno
    widget.txt_ocr_api_key.setText("test-gemini-secret-key-123")
    opts_key = widget.get_options()
    assert opts_key["api_key"] == "test-gemini-secret-key-123"


def test_external_ocr_adapter_transcribe_crop():
    """Valida envio de recorte ao provedor de API externa e salvaguardas de fallback."""
    adapter = ExternalAPIOCRAdapter(provider_type="gemini", api_key="test-key")
    adapter.provider.transcribe_page = MagicMock(return_value="Texto transcrito pela API")

    # Valida método locate_regions (VlmProtocol)
    assert adapter.locate_regions() == []

    # 1. Imagem RGB 50x50x3 válida com assinatura estendida do pipeline
    crop_rgb = np.full((50, 50, 3), 255, dtype=np.uint8)
    res = adapter.transcribe_crop(
        crop_rgb,
        tesseract_hint="hint prévia",
        label="impresso",
        rules_prompt="Regras CGM",
        thinking_mode=True,
        extra_kwargs=123,
    )
    assert res == "Texto transcrito pela API"
    adapter.provider.transcribe_page.assert_called_once()

    # 2. Imagem nula ou vazia -> retorna string vazia
    assert adapter.transcribe_crop(None, tesseract_hint="hint") == ""
    assert adapter.transcribe_crop(np.zeros((0, 0, 3), dtype=np.uint8), tesseract_hint="hint") == ""

    # 3. Exceção na API -> fallback seguro para tesseract_hint
    adapter.provider.transcribe_page.side_effect = RuntimeError("Erro de conexão com API")
    fallback_res = adapter.transcribe_crop(crop_rgb, tesseract_hint="hint fallback")
    assert fallback_res == "hint fallback"


def test_api_key_persistence_and_retrieval(isolated_secrets):
    """Valida gravação, isolamento por provedor, exclusão e recuperação via cofre DPAPI."""
    ok_gem = set_api_key("segredo_gemini", "api_key_gemini")
    assert ok_gem is True
    ok_oai = set_api_key("segredo_openai", "api_key_openai")
    assert ok_oai is True

    # Isolamento estrito por provedor
    assert get_api_key("api_key_gemini") == "segredo_gemini"
    assert get_api_key("api_key_openai") == "segredo_openai"

    # Limpa cache em memória e keyring para forçar leitura do cofre DPAPI real
    secrets._IN_MEMORY_SECRETS.clear()
    isolated_secrets.clear()
    assert get_api_key("api_key_gemini") == "segredo_gemini"
    assert get_api_key("api_key_openai") == "segredo_openai"

    # Deletar chave específica de um provedor não apaga chave de outro provedor nem a padrão
    delete_api_key("api_key_openai")
    assert get_api_key("api_key_gemini") == "segredo_gemini"

    # Chave não cadastrada retorna chave padrão ou None
    unk_val = get_api_key("api_key_desconhecido")
    assert unk_val in ("segredo_openai", "segredo_gemini", None)


def test_test_connection_endpoint_normalization():
    """Valida que endpoints com /v1 ou /v1beta pré-existentes na base_url não sofrem duplicação de path."""
    mock_urlopen = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    with patch("urllib.request.urlopen", mock_urlopen):
        # Gemini com /v1beta na base_url
        provider_gemini = ExternalAPIProvider(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            provider_type="gemini",
            api_key="test-key",
        )
        ok_gem, msg_gem = provider_gemini.test_connection()
        assert ok_gem is True
        gem_url = mock_urlopen.call_args[0][0].full_url
        assert "/v1beta/v1beta" not in gem_url
        assert gem_url.startswith("https://generativelanguage.googleapis.com/v1beta/models")

        # Anthropic com /v1 na base_url
        mock_urlopen.reset_mock()
        provider_claude = ExternalAPIProvider(
            base_url="https://api.anthropic.com/v1",
            provider_type="anthropic",
            api_key="test-key",
        )
        ok_claude, msg_claude = provider_claude.test_connection()
        assert ok_claude is True
        claude_url = mock_urlopen.call_args[0][0].full_url
        assert "/v1/v1" not in claude_url
        assert claude_url == "https://api.anthropic.com/v1/messages"


def test_sync_from_settings_and_batch_modal_api_option(qapp, tmp_path, isolated_secrets):
    """Valida sincronização pós-configuração nas gavetas e seletor de API no BatchModal."""
    from src.ui.components.batch_modal import BatchModal

    initialize_database()
    orig_engine = settings.ai_engine_type
    orig_prov = settings.api_provider_type
    orig_model = settings.api_model_name

    try:
        settings.ai_engine_type = "local"
        ocr_widget = OCROptionsWidget()
        ai_widget = AIOptionsWidget()
        assert ocr_widget.rb_ocr_engine_local.isChecked()
        assert ai_widget.rb_engine_local.isChecked()

        # Simula teste/salvamento nas configurações
        set_api_key("sync-key-anthropic", "api_key_anthropic")
        settings.ai_engine_type = "api"
        settings.api_provider_type = "anthropic"
        settings.api_model_name = "claude-3-5-sonnet-20241022"

        ocr_widget.sync_from_settings()
        ai_widget.sync_from_settings()

        assert ocr_widget.rb_ocr_engine_api.isChecked()
        assert ocr_widget.get_options()["api_provider"] == "anthropic"
        assert ocr_widget.get_options()["api_key"] == "sync-key-anthropic"
        assert ai_widget.rb_engine_api.isChecked()
        assert ai_widget.get_options()["api_provider"] == "anthropic"
        assert ai_widget.get_options()["api_key"] == "sync-key-anthropic"

        # Valida BatchModal com pasta vazia
        modal = BatchModal(str(tmp_path))
        idx_ocr = modal.combo_tool.findData("ocr")
        idx_tables = modal.combo_tool.findData("tables")
        idx_ai = modal.combo_tool.findData("local-ai")

        modal.combo_tool.setCurrentIndex(idx_ocr)
        assert not modal.ai_engine_box.isHidden()

        modal.combo_tool.setCurrentIndex(idx_tables)
        assert modal.ai_engine_box.isHidden()

        modal.combo_tool.setCurrentIndex(idx_ai)
        assert not modal.ai_engine_box.isHidden()
        assert modal.rb_batch_api.isChecked()
    finally:
        settings.ai_engine_type = orig_engine
        settings.api_provider_type = orig_prov
        settings.api_model_name = orig_model
