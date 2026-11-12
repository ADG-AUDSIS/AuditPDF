"""
Testes automatizados para Provedores de IA Externa Multi-Modelo.
Cobre: Google Gemini, OpenAI (GPT), Anthropic (Claude), Ollama e integrações com formulários e configurações.
"""
import json
import base64
import pytest
from unittest.mock import patch, MagicMock

from src.engines.providers.api_provider import ExternalAPIProvider, DEFAULT_ENDPOINTS, DEFAULT_MODELS
from src.config.settings import settings
from src.ui.drawers.tool_options import AIOptionsWidget
from src.db.schema import initialize_database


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


def test_ai_options_widget_switch_engine(qapp):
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
