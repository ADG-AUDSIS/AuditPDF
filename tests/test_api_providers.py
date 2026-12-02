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
Testes automatizados para Provedores de IA Externa Multi-Modelo.
Cobre: Google Gemini, OpenAI (GPT), Anthropic (Claude), Ollama e integrações com formulários e configurações.
"""
import json
import os
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.config import secrets
from src.config.secrets import delete_api_key, get_api_key, set_api_key
from src.config.settings import settings
from src.db.schema import initialize_database
from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter
from src.engines.providers.api_provider import ExternalAPIProvider
from src.ui.drawers.tool_options import AIOptionsWidget, OCROptionsWidget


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


@pytest.fixture
def unlocked_offline_mode(monkeypatch):
    """Desbloqueia temporariamente strict_offline_lock apenas para testes unitários de API externa."""
    monkeypatch.setattr(settings, "strict_offline_lock", False)
    yield


def test_gemini_provider_payload_and_parsing(unlocked_offline_mode):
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


def test_openai_provider_payload_and_parsing(unlocked_offline_mode):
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


def test_anthropic_provider_payload_and_parsing(unlocked_offline_mode):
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
    orig_lock = settings.strict_offline_lock
    settings.strict_offline_lock = False
    try:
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
    finally:
        settings.strict_offline_lock = orig_lock


def test_ocr_options_widget_api_engine(qapp, isolated_secrets):
    """Valida alternância e configurações do motor de API no OCROptionsWidget."""
    initialize_database()
    orig_lock = settings.strict_offline_lock
    orig_engine = settings.ai_engine_type
    settings.strict_offline_lock = False
    settings.ai_engine_type = "local"
    try:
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
    finally:
        settings.strict_offline_lock = orig_lock
        settings.ai_engine_type = orig_engine


def test_external_ocr_adapter_transcribe_crop(unlocked_offline_mode):
    """Valida envio de recorte ao provedor de API externa e salvaguardas de falha fechada."""
    adapter = ExternalAPIOCRAdapter(provider_type="gemini", api_key="test-key")
    adapter.provider.transcribe_page = MagicMock(return_value="Texto transcrito pela API")

    # Valida método locate_regions (VlmProtocol)
    assert adapter.locate_regions() == []

    # 1. Imagem RGB 50x50x3 válida com assinatura de VlmProtocol (sem **kwargs permissivo)
    crop_rgb = np.full((50, 50, 3), 255, dtype=np.uint8)
    res = adapter.transcribe_crop(
        crop_rgb,
        tesseract_hint="hint prévia",
        label="impresso",
        rules_prompt="Regras CGM",
        thinking_mode=True,
        lang="por",
    )
    assert res == "Texto transcrito pela API"
    adapter.provider.transcribe_page.assert_called_once()
    with pytest.raises(TypeError):
        adapter.transcribe_crop(crop_rgb, extra_kwargs=123)

    # 2. Imagem nula ou vazia -> retorna string vazia
    assert adapter.transcribe_crop(None, tesseract_hint="hint") == ""
    assert adapter.transcribe_crop(np.zeros((0, 0, 3), dtype=np.uint8), tesseract_hint="hint") == ""

    # 3. Exceção na API -> retorna string vazia (nunca tesseract_hint como vlm_aligned)
    adapter.provider.transcribe_page.side_effect = RuntimeError("Erro de conexão com API")
    fallback_res = adapter.transcribe_crop(crop_rgb, tesseract_hint="hint fallback")
    assert fallback_res == ""


def test_api_key_persistence_and_retrieval(isolated_secrets):
    """Valida gravação, isolamento por provedor, exclusão e recuperação via cofre DPAPI."""
    ok_gem = set_api_key("segredo_gemini", "api_key_gemini")
    assert ok_gem is True
    ok_oai = set_api_key("segredo_openai", "api_key_openai")
    assert ok_oai is True

    # Isolamento estrito por provedor
    assert get_api_key("api_key_gemini") == "segredo_gemini"
    assert get_api_key("api_key_openai") == "segredo_openai"

    # Limpa cache em memória para forçar leitura persistente via keyring (multiplataforma)
    secrets._IN_MEMORY_SECRETS.clear()
    assert get_api_key("api_key_gemini") == "segredo_gemini"
    assert get_api_key("api_key_openai") == "segredo_openai"

    # No Windows, testa também a recuperação via cofre DPAPI real quando o keyring estiver vazio
    if os.name == "nt":
        secrets._IN_MEMORY_SECRETS.clear()
        isolated_secrets.clear()
        assert get_api_key("api_key_gemini") == "segredo_gemini"
        assert get_api_key("api_key_openai") == "segredo_openai"

    # Deletar chave específica de um provedor não apaga chave de outro provedor nem a padrão
    delete_api_key("api_key_openai")
    assert get_api_key("api_key_gemini") == "segredo_gemini"

    # Chave não cadastrada retorna None (isolamento estrito por chave)
    unk_val = get_api_key("api_key_desconhecido")
    assert unk_val is None


def test_test_connection_endpoint_normalization(unlocked_offline_mode):
    """Valida que endpoints com /v1 ou /v1beta pré-existentes na base_url não sofrem duplicação de path."""
    mock_urlopen = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.read.return_value = json.dumps({
        "models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]}]
    }).encode("utf-8")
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
    orig_lock = settings.strict_offline_lock
    orig_engine = settings.ai_engine_type
    orig_prov = settings.api_provider_type
    orig_model = settings.api_model_name

    try:
        settings.strict_offline_lock = False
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
        idx_ner = modal.combo_tool.findData("auditner")
        idx_ai = modal.combo_tool.findData("local-ai")

        modal.combo_tool.setCurrentIndex(idx_ocr)
        assert not modal.ai_engine_box.isHidden()

        modal.combo_tool.setCurrentIndex(idx_ner)
        assert modal.ai_engine_box.isHidden()

        modal.combo_tool.setCurrentIndex(idx_ai)
        assert not modal.ai_engine_box.isHidden()
        assert modal.rb_batch_api.isChecked()
    finally:
        settings.strict_offline_lock = orig_lock
        settings.ai_engine_type = orig_engine
        settings.api_provider_type = orig_prov
        settings.api_model_name = orig_model


def test_prompt_rules_compilation_no_key_error(qapp):
    """
    Valida a compilação de regras institucionais ativas sem KeyError 'instruction'.
    O banco SQLite armazena 'system_prompt' (e 'description'), nunca 'instruction'.
    """
    from src.db.repository import get_all_prompt_rules
    from src.db.schema import initialize_database
    from src.db.seed import seed_database

    initialize_database()
    seed_database()

    rules_all = get_all_prompt_rules()
    assert len(rules_all) > 0

    active_rule_codes = [r["code"] for r in rules_all]

    # Extração resiliente implementada na MainWindow
    active_rules_list = [
        r.get("system_prompt") or r.get("description") or r.get("instruction", "")
        for r in rules_all
        if r.get("code") in active_rule_codes
    ]
    assert len(active_rules_list) == len(rules_all)
    assert all(isinstance(rule_str, str) and len(rule_str) > 0 for rule_str in active_rules_list)

    # Verifica códigos institucionais padrão
    codes = {r["code"] for r in rules_all}
    assert "KEEP_LAYOUT" in codes
    assert "STRIP_HEADERS" in codes


def test_external_ai_transcription_task_success_and_audit_log(qapp, tmp_path, isolated_secrets):
    """
    Valida execução da tarefa de transcrição via API Externa com mock HTTP 200,
    garantindo gravação na trilha de auditoria (RNF06) com status='SUCCESS'
    e geração do arquivo Markdown final.
    """
    import time
    from unittest.mock import MagicMock, patch

    import pymupdf as fitz
    from PySide6.QtWidgets import QMessageBox

    from src.core.job_controller import JobController
    from src.db.repository import get_recent_audit_logs
    from src.db.schema import initialize_database
    from src.db.seed import seed_database
    from src.ui.components.external_ai_consent import ExternalAIConsentModal
    from src.ui.components.progress_modal import ProgressModal
    from src.ui.main_window import MainWindow

    initialize_database()
    seed_database()

    # Cria PDF de teste com 2 páginas
    test_pdf = tmp_path / "doc_teste_api.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((50, 50), "Página 1 de teste institucional")
    p2 = doc.new_page()
    p2.insert_text((50, 50), "Página 2 de teste institucional")
    doc.save(str(test_pdf))
    doc.close()

    orig_lock = settings.strict_offline_lock
    settings.strict_offline_lock = False
    win = MainWindow()
    try:
        win.load_pdf_file(str(test_pdf))
        qapp.processEvents()

        fake_resp = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "Transcrição Mock Gemini para auditoria."}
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

        def fake_modal_exec(self_modal):
            w = JobController._current_worker
            t0 = time.time()
            while w and not w._finished_emitted and (time.time() - t0 < 5.0):
                qapp.processEvents()
                time.sleep(0.02)
            qapp.processEvents()
            return 1

        out_md = tmp_path / "resultado_api.md"

        with patch("urllib.request.urlopen", mock_urlopen), \
             patch.object(ExternalAIConsentModal, "request_consent_if_needed", return_value=True), \
             patch.object(QMessageBox, "information"), \
             patch.object(QMessageBox, "warning"), \
             patch.object(QMessageBox, "critical"), \
             patch.object(ProgressModal, "exec", fake_modal_exec):
            win._run_ai_task({
                "ai_engine": "api",
                "api_provider": "gemini",
                "api_key": "test-gemini-key",
                "active_rules": ["KEEP_LAYOUT", "STRIP_HEADERS"],
                "output_path": str(out_md),
                "page_scope": "all",
            })

        qapp.processEvents()
        logs = get_recent_audit_logs(limit=5)
        api_logs = [log for log in logs if log["action"] == "EXTERNAL_AI_TRANSCRIPTION"]
        assert len(api_logs) > 0
        latest_log = api_logs[0]
        assert latest_log["status"] == "SUCCESS"
        assert latest_log["pages_affected"] == 2
        assert "GEMINI" in latest_log["details"]

        # Valida que o arquivo markdown foi gerado e gravado
        assert out_md.is_file()
        md_text = out_md.read_text(encoding="utf-8")
        assert "Transcrição Mock Gemini para auditoria." in md_text
        assert "## Folha 1" in md_text
        assert "## Folha 2" in md_text
    finally:
        settings.strict_offline_lock = orig_lock
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_external_ai_transcription_failure_and_audit_log_error(qapp, tmp_path, isolated_secrets):
    """
    Valida resiliência a falhas de rede/API externa, garantindo registro na trilha
    de auditoria com status='ERROR', emissão do sinal de erro e término sem crash.
    """
    import time
    from unittest.mock import patch

    import pymupdf as fitz
    from PySide6.QtWidgets import QMessageBox

    from src.core.job_controller import JobController
    from src.db.repository import get_recent_audit_logs
    from src.db.schema import initialize_database
    from src.db.seed import seed_database
    from src.ui.components.external_ai_consent import ExternalAIConsentModal
    from src.ui.components.progress_modal import ProgressModal
    from src.ui.main_window import MainWindow

    initialize_database()
    seed_database()

    test_pdf = tmp_path / "doc_fail_api.pdf"
    doc = fitz.open()
    p_fail = doc.new_page()
    p_fail.insert_text((50, 50), "Página para teste de falha de conexão")
    doc.save(str(test_pdf))
    doc.close()

    orig_lock = settings.strict_offline_lock
    settings.strict_offline_lock = False
    win = MainWindow()
    try:
        win.load_pdf_file(str(test_pdf))
        qapp.processEvents()

        def fake_modal_exec(self_modal):
            w = JobController._current_worker
            t0 = time.time()
            while w and not w._finished_emitted and (time.time() - t0 < 5.0):
                qapp.processEvents()
                time.sleep(0.02)
            qapp.processEvents()
            return 1

        with patch("src.engines.providers.api_provider.ExternalAPIProvider.transcribe_page", side_effect=RuntimeError("Simulated HTTP 503 Service Unavailable")), \
             patch.object(ExternalAIConsentModal, "request_consent_if_needed", return_value=True), \
             patch.object(QMessageBox, "information"), \
             patch.object(QMessageBox, "warning"), \
             patch.object(QMessageBox, "critical"), \
             patch.object(ProgressModal, "exec", fake_modal_exec):
            win._run_ai_task({
                "ai_engine": "api",
                "api_provider": "gemini",
                "api_key": "test-key",
                "active_rules": ["KEEP_LAYOUT"],
                "page_scope": "all",
            })

        qapp.processEvents()
        logs = get_recent_audit_logs(limit=5)
        api_logs = [log for log in logs if log["action"] == "EXTERNAL_AI_TRANSCRIPTION"]
        assert len(api_logs) > 0
        latest_log = api_logs[0]
        assert latest_log["status"] == "ERROR"
        assert "Simulated HTTP 503" in latest_log["details"]
    finally:
        settings.strict_offline_lock = orig_lock
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_runner_selection_fallback_when_ai_engine_omitted(qapp, tmp_path, isolated_secrets):
    """
    Valida fallback para settings.ai_engine_type == 'api' quando options.get('ai_engine')
    é omitido ou None em:
    1. MainWindow._run_ai_task
    2. BatchProcessor.process_single_file
    3. AIOptionsWidget.reset_options
    """
    import time
    from pathlib import Path
    from unittest.mock import MagicMock, patch

    import pymupdf as fitz
    from PySide6.QtWidgets import QMessageBox

    from src.core.batch_processor import BatchProcessor
    from src.core.job_controller import JobController
    from src.db.repository import get_recent_audit_logs
    from src.db.schema import initialize_database
    from src.db.seed import seed_database
    from src.engines.local_ai_engine import LocalAIEngine
    from src.engines.providers.api_provider import ExternalAPIProvider
    from src.ui.components.external_ai_consent import ExternalAIConsentModal
    from src.ui.components.progress_modal import ProgressModal
    from src.ui.drawers.tool_options import AIOptionsWidget
    from src.ui.main_window import MainWindow

    initialize_database()
    seed_database()

    # 1. Valida AIOptionsWidget.reset_options respeitando settings.ai_engine_type
    orig_lock = settings.strict_offline_lock
    orig_engine = settings.ai_engine_type
    try:
        settings.strict_offline_lock = False
        settings.ai_engine_type = "api"
        ai_widget = AIOptionsWidget()
        ai_widget.reset_options()
        assert ai_widget.rb_engine_api.isChecked()

        settings.ai_engine_type = "local"
        ai_widget.reset_options()
        assert ai_widget.rb_engine_local.isChecked()

        # 2. Valida MainWindow._run_ai_task com ai_engine omitido
        settings.ai_engine_type = "api"
        test_pdf = tmp_path / "fallback_test.pdf"
        doc = fitz.open()
        p_fb = doc.new_page()
        p_fb.insert_text((50, 50), "Fallback Page")
        doc.save(str(test_pdf))
        doc.close()

        win = MainWindow()
        try:
            win.load_pdf_file(str(test_pdf))
            qapp.processEvents()

            fake_resp = {
                "candidates": [
                    {"content": {"parts": [{"text": "Fallback Transcribed Text"}]}}
                ]
            }
            mock_urlopen = MagicMock()
            mock_resp = MagicMock()
            mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
            mock_resp.__enter__.return_value = mock_resp
            mock_urlopen.return_value = mock_resp

            def fake_modal_exec(self_modal):
                w = JobController._current_worker
                t0 = time.time()
                while w and not w._finished_emitted and (time.time() - t0 < 5.0):
                    qapp.processEvents()
                    time.sleep(0.02)
                qapp.processEvents()
                return 1

            with patch("urllib.request.urlopen", mock_urlopen), \
                 patch.object(ExternalAIConsentModal, "request_consent_if_needed", return_value=True), \
                 patch.object(QMessageBox, "information"), \
                 patch.object(QMessageBox, "warning"), \
                 patch.object(QMessageBox, "critical"), \
                 patch.object(ProgressModal, "exec", fake_modal_exec):
                # Omissão deliberada de 'ai_engine'
                win._run_ai_task({
                    "page_scope": "all",
                    "api_provider": "gemini",
                    "api_key": "test-key",
                })

            logs = get_recent_audit_logs(limit=3)
            api_logs = [log for log in logs if log["action"] == "EXTERNAL_AI_TRANSCRIPTION"]
            assert len(api_logs) > 0
            assert api_logs[0]["status"] == "SUCCESS"
        finally:
            JobController.shutdown(wait_ms=1000)
            win.close()

        # 3. Valida BatchProcessor.process_single_file exigindo ai_engine='api' explícito
        out_batch_md = tmp_path / "out_batch.md"
        with patch.object(ExternalAPIProvider, "transcribe_page", return_value="Batch API Text") as mock_api_trans, \
             patch.object(LocalAIEngine, "transcribe_document") as mock_local_trans:
            res = BatchProcessor.process_single_file(
                file_path=Path(test_pdf),
                tool_id="local-ai",
                output_file=out_batch_md,
                options={},  # 'ai_engine' omitido -> mantém IA local segura por padrão!
            )
            assert res["status"] == "OK"
            assert mock_local_trans.called
            assert not mock_api_trans.called

            mock_local_trans.reset_mock()
            res_api = BatchProcessor.process_single_file(
                file_path=Path(test_pdf),
                tool_id="local-ai",
                output_file=out_batch_md,
                options={"ai_engine": "api", "api_provider": "gemini", "api_key": "test-key"},
            )
            assert res_api["status"] == "OK"
            assert mock_api_trans.called
            assert not mock_local_trans.called
    finally:
        settings.strict_offline_lock = orig_lock
        settings.ai_engine_type = orig_engine


def test_gemini_model_name_normalization():
    """
    Valida normalização de nomes de modelos do Google Gemini para evitar
    erro HTTP 400 ('GenerateContentRequest.model: unexpected model name format')
    quando o usuário digita 'Gemini', 'models/gemini-2.5-flash', '2.5-flash', etc.
    """
    from src.engines.providers.api_provider import normalize_model_name

    assert normalize_model_name("gemini", "Gemini") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "gemini") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "Google") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "models/gemini-2.5-flash") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "models/gemini-1.5-pro") == "gemini-1.5-pro"
    assert normalize_model_name("gemini", "2.5-flash") == "gemini-2.5-flash"
    assert normalize_model_name("gemini", "Gemini 2.0 Flash") == "gemini-2.0-flash"

    # Valida que ExternalAPIProvider aplica a normalização na URL do endpoint
    prov = ExternalAPIProvider(
        base_url="https://generativelanguage.googleapis.com",
        model="Gemini",
        api_key="test-key",
        provider_type="gemini",
    )
    assert prov.model == "gemini-2.5-flash"


def test_strict_offline_lock_enforcement(qapp, isolated_secrets, tmp_path, monkeypatch):
    """
    Valida que a opção 'Travar modo 100% Offline' em SettingsWorkspace e UserSettings:
    - Inicia sempre travada em modo local (strict_offline_lock=True, ai_engine_type='local')
      no construtor padrão e ao carregar settings.json mesmo se salvo como destravado;
    - Oculta e desativa os controles de API externa nas configurações;
    - Força ai_engine_type = 'local' e persiste strict_offline_lock = True;
    - Oculta e desativa a opção de API externa em OCROptionsWidget e AIOptionsWidget;
    - Reabilita os controles ao desmarcar a trava.
    """
    from src.config.settings import UserSettings
    from src.ui.components.settings_workspace import SettingsWorkspace

    # 0. Garante que UserSettings() e UserSettings.load() sempre iniciam travados no modo local
    default_cfg = UserSettings()
    assert default_cfg.strict_offline_lock is True
    assert default_cfg.ai_engine_type == "local"

    unlocked_json = tmp_path / "unlocked_settings.json"
    unlocked_json.write_text(
        json.dumps({"strict_offline_lock": False, "ai_engine_type": "api"}),
        encoding="utf-8",
    )
    monkeypatch.setattr("src.config.settings.SETTINGS_PATH", unlocked_json)
    loaded_cfg = UserSettings.load()
    assert loaded_cfg.strict_offline_lock is True
    assert loaded_cfg.ai_engine_type == "local"

    initialize_database()
    orig_lock = getattr(settings, "strict_offline_lock", True)
    orig_engine = settings.ai_engine_type

    try:
        settings.strict_offline_lock = False
        settings.ai_engine_type = "api"

        ws = SettingsWorkspace()
        ocr_w = OCROptionsWidget()
        ai_w = AIOptionsWidget()
        try:
            assert not ws.chk_offline_lock.isChecked()
            assert ws.rb_mode_api.isEnabled()

            # Ativa trava 100% Offline
            ws.chk_offline_lock.setChecked(True)
            assert settings.strict_offline_lock is True
            assert settings.ai_engine_type == "local"
            assert ws.rb_mode_local.isChecked()
            assert not ws.rb_mode_api.isEnabled()
            assert ws.rb_mode_api.isHidden()
            assert ws.api_form.isHidden()

            # Sincroniza widgets das ferramentas
            ocr_w.sync_from_settings()
            ai_w.sync_from_settings()

            assert ocr_w.rb_ocr_engine_local.isChecked()
            assert not ocr_w.rb_ocr_engine_api.isEnabled()
            assert ocr_w.rb_ocr_engine_api.isHidden()
            assert ocr_w.ocr_api_box.isHidden()
            assert ocr_w.get_options()["ai_engine"] == "local"

            assert ai_w.rb_engine_local.isChecked()
            assert not ai_w.rb_engine_api.isEnabled()
            assert ai_w.rb_engine_api.isHidden()
            assert ai_w.api_box.isHidden()
            assert ai_w.get_options()["ai_engine"] == "local"

            # Desativa trava 100% Offline e ativa API externa
            ws.chk_offline_lock.setChecked(False)
            assert settings.strict_offline_lock is False
            assert ws.rb_mode_api.isEnabled()
            assert not ws.rb_mode_api.isHidden()

            ws.rb_mode_api.setChecked(True)
            assert settings.ai_engine_type == "api"
            assert ws.api_form.isEnabled()

            ocr_w.sync_from_settings()
            ai_w.sync_from_settings()
            assert ocr_w.rb_ocr_engine_api.isEnabled()
            assert ai_w.rb_engine_api.isEnabled()
        finally:
            ws.close()
            ocr_w.close()
            ai_w.close()
    finally:
        settings.strict_offline_lock = orig_lock
        settings.ai_engine_type = orig_engine
        settings.save()


def test_gemini_auto_detect_and_fallback_on_deprecated_model(unlocked_offline_mode):
    """
    Valida auto-detecção dinâmica de modelos via GET /v1beta/models quando:
    1) model='auto' ou test_connection() encontra apenas modelos diferentes de gemini-2.5-flash;
    2) transcribe_page() recebe HTTP 404/400 por modelo descontinuado e alterna automaticamente
       para o melhor modelo suportado pela chave de API.
    """
    import io
    import urllib.error

    models_payload = {
        "models": [
            {
                "name": "models/text-embedding-004",
                "supportedGenerationMethods": ["embedContent"],
            },
            {
                "name": "models/gemini-2.0-flash",
                "supportedGenerationMethods": ["generateContent", "countTokens"],
            },
            {
                "name": "models/gemini-2.0-flash-lite",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-3-flash-preview",
                "supportedGenerationMethods": ["generateContent"],
            },
        ]
    }

    # 1. test_connection detecta e atualiza modelo indisponível (ex: gemini-2.5-flash ausente na chave)
    mock_resp_models = MagicMock()
    mock_resp_models.status = 200
    mock_resp_models.read.return_value = json.dumps(models_payload).encode("utf-8")
    mock_resp_models.__enter__.return_value = mock_resp_models

    with patch("urllib.request.urlopen", return_value=mock_resp_models):
        prov = ExternalAPIProvider(
            model="gemini-2.5-flash",
            api_key="test-key",
            provider_type="gemini",
        )
        ok, msg = prov.test_connection()
        assert ok is True
        assert "gemini-2.0-flash" in prov.detected_models
        assert "text-embedding-004" not in prov.detected_models
        # Não sobrescreve prov.model durante test_connection; expõe recommended_model detectado
        assert prov.model == "gemini-2.5-flash"
        assert prov.recommended_model is not None
        assert prov.recommended_model in prov.detected_models

    # 2. transcribe_page com model='auto' consulta /models antes e transcreve com modelo detectado
    call_urls = []

    def fake_urlopen_auto(req, timeout=60):
        call_urls.append(req.full_url)
        resp = MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        if req.method == "GET" or "/models?" in req.full_url:
            resp.read.return_value = json.dumps(models_payload).encode("utf-8")
        else:
            resp.read.return_value = json.dumps({
                "candidates": [{"content": {"parts": [{"text": "Texto Auto-Detectado"}]}}]
            }).encode("utf-8")
        return resp

    with patch("urllib.request.urlopen", side_effect=fake_urlopen_auto):
        prov_auto = ExternalAPIProvider(model="auto", api_key="test-key", provider_type="gemini")
        out = prov_auto.transcribe_page(b"png-bytes")
        assert out == "Texto Auto-Detectado"
        assert any(":generateContent" in u and "gemini-2.5-flash" not in u for u in call_urls)

    # 3. transcribe_page com modelo obsoleto recebendo HTTP 404 faz fallback automático para modelo da chave
    def fake_urlopen_404_fallback(req, timeout=60):
        if "gemini-2.5-flash:generateContent" in req.full_url:
            raise urllib.error.HTTPError(
                req.full_url,
                404,
                "Not Found",
                {},
                io.BytesIO(b'{"error":{"code":404,"message":"models/gemini-2.5-flash is not found"}}'),
            )
        resp = MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        if req.method == "GET":
            resp.read.return_value = json.dumps(models_payload).encode("utf-8")
        else:
            resp.read.return_value = json.dumps({
                "candidates": [{"content": {"parts": [{"text": "Recuperado após 404"}]}}]
            }).encode("utf-8")
        return resp

    with patch("urllib.request.urlopen", side_effect=fake_urlopen_404_fallback):
        prov_fb = ExternalAPIProvider(model="gemini-2.5-flash", api_key="test-key", provider_type="gemini")
        out_fb = prov_fb.transcribe_page(b"png-bytes")
        assert out_fb == "Recuperado após 404"
        assert prov_fb.model in ("gemini-3-flash-preview", "gemini-2.0-flash")


def test_settings_workspace_detect_models_button(qapp, isolated_secrets, unlocked_offline_mode):
    """Valida que SettingsWorkspace._detect_api_models popula o combo e salva em settings."""
    from PySide6.QtWidgets import QMessageBox

    from src.ui.components.external_ai_consent import ExternalAIConsentModal
    from src.ui.components.settings_workspace import SettingsWorkspace

    initialize_database()
    orig_model = settings.api_model_name
    orig_detected = list(getattr(settings, "api_detected_models", []))
    orig_prov = settings.api_provider_type

    try:
        ws = SettingsWorkspace()
        try:
            ws.txt_api_key.setText("fake-gemini-key")
            with patch.object(
                ExternalAIConsentModal,
                "request_consent_if_needed",
                return_value=True,
            ), patch.object(
                ExternalAPIProvider,
                "list_available_models",
                return_value=["gemini-2.0-flash", "gemini-2.5-pro"],
            ), patch.object(
                ExternalAPIProvider,
                "probe_model",
                return_value=(True, "OK"),
            ), patch.object(QMessageBox, "information"):
                ws._detect_api_models()

            assert ws.txt_api_model.text() == "gemini-2.0-flash"
            assert ws.combo_api_model.count() >= 2
            assert settings.api_model_name == "gemini-2.0-flash"
            assert settings.api_detected_models == ["gemini-2.0-flash", "gemini-2.5-pro"]
        finally:
            ws.close()
    finally:
        settings.api_provider_type = orig_prov
        settings.api_model_name = orig_model
        settings.api_detected_models = orig_detected
        settings.save()


def test_gemini_failover_on_quota_and_high_demand(unlocked_offline_mode):
    """
    Valida failover automático multi-modelo em transcribe_page() quando:
    - O modelo atual falha com HTTP 429 (quota esgotada);
    - O próximo candidato falha com HTTP 503 (alta demanda / sobrecarga);
    - O terceiro modelo disponível responde com sucesso e permanece ativo nas páginas seguintes.
    """
    import io
    import urllib.error

    models_payload = {
        "models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.0-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]
    }
    attempted_urls = []

    def fake_urlopen(req, timeout=60):
        attempted_urls.append(req.full_url)
        if req.method == "GET" or "/models?" in req.full_url:
            resp = MagicMock()
            resp.status = 200
            resp.__enter__.return_value = resp
            resp.read.return_value = json.dumps(models_payload).encode("utf-8")
            return resp
        if "gemini-2.5-flash:generateContent" in req.full_url:
            raise urllib.error.HTTPError(
                req.full_url,
                429,
                "Too Many Requests",
                {},
                io.BytesIO(b'{"error":{"code":429,"status":"RESOURCE_EXHAUSTED","message":"Quota exceeded"}}'),
            )
        if "gemini-2.0-flash:generateContent" in req.full_url:
            raise urllib.error.HTTPError(
                req.full_url,
                503,
                "Service Unavailable",
                {},
                io.BytesIO(b'{"error":{"code":503,"status":"UNAVAILABLE","message":"Model overloaded due to high demand"}}'),
            )
        resp = MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps({
            "candidates": [{"content": {"parts": [{"text": "Transcrito pelo modelo fallback saudável"}]}}]
        }).encode("utf-8")
        return resp

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        prov = ExternalAPIProvider(model="gemini-2.5-flash", api_key="test-key", provider_type="gemini")
        out_p1 = prov.transcribe_page(b"fake-png-1")
        assert out_p1 == "Transcrito pelo modelo fallback saudável"
        assert prov.model == "gemini-2.0-flash-lite"
        assert "gemini-2.5-flash" in prov.skipped_models
        assert "gemini-2.0-flash" in prov.skipped_models

        # Na página seguinte, deve ir direto ao modelo saudável sem tentar novamente os esgotados
        attempted_urls.clear()
        out_p2 = prov.transcribe_page(b"fake-png-2")
        assert out_p2 == "Transcrito pelo modelo fallback saudável"
        assert len(attempted_urls) == 1
        assert "gemini-2.0-flash-lite:generateContent" in attempted_urls[0]


def test_gemini_auto_detect_probes_and_skips_quota_and_overloaded_models(unlocked_offline_mode):
    """
    Valida que auto_detect_model(force=True, probe=True):
    1) Prioriza modelos estáveis de produção antes de previews;
    2) Testa disponibilidade real com ping de 1 token;
    3) Descarta modelos com erro 429 (quota) ou 503 (alta demanda) e seleciona o primeiro operacional.
    """
    import io
    import urllib.error

    models_payload = {
        "models": [
            {"name": "models/gemini-3-flash-preview", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.0-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]
    }
    probed_models = []

    def fake_urlopen(req, timeout=60):
        if req.method == "GET" or "/models?" in req.full_url:
            resp = MagicMock()
            resp.status = 200
            resp.__enter__.return_value = resp
            resp.read.return_value = json.dumps(models_payload).encode("utf-8")
            return resp

        if "gemini-2.5-flash:generateContent" in req.full_url:
            probed_models.append("gemini-2.5-flash")
            raise urllib.error.HTTPError(
                req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error":{"code":429,"message":"Quota exceeded"}}')
            )
        if "gemini-2.0-flash:generateContent" in req.full_url:
            probed_models.append("gemini-2.0-flash")
            raise urllib.error.HTTPError(
                req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b'{"error":{"code":503,"message":"High demand"}}')
            )
        if "gemini-2.0-flash-lite:generateContent" in req.full_url:
            probed_models.append("gemini-2.0-flash-lite")
            resp = MagicMock()
            resp.status = 200
            resp.__enter__.return_value = resp
            resp.read.return_value = json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}).encode("utf-8")
            return resp
        raise AssertionError(f"Modelo inesperado sondado: {req.full_url}")

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        prov = ExternalAPIProvider(model="auto", api_key="test-key", provider_type="gemini")
        best = prov.auto_detect_model(force=True, probe=True)

        assert best == "gemini-2.0-flash-lite"
        assert prov.model == "gemini-2.0-flash-lite"
        # Modelos estáveis devem ter sido testados antes do preview
        assert probed_models == ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.0-flash-lite"]
        assert "gemini-2.5-flash" in prov.skipped_models
        assert "gemini-2.0-flash" in prov.skipped_models
        assert prov.detected_models[0] == "gemini-2.0-flash-lite"


def test_auto_detect_never_selects_skipped_model_on_timeout_or_quota(unlocked_offline_mode):
    """
    Reproduz o cenário em que os primeiros modelos falham por 429/503, o modelo seguinte
    sofre TimeoutError na sondagem e o quarto modelo (gemini-2.0-flash) responde 200 OK.
    Garante que auto_detect_model e _select_best_model nunca selecionam um modelo ignorado.
    """
    import io
    import urllib.error

    models_payload = {
        "models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash-001", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
        ]
    }
    probed = []

    def fake_urlopen(req, timeout=60):
        if req.method == "GET" or "/models?" in req.full_url:
            resp = MagicMock()
            resp.status = 200
            resp.__enter__.return_value = resp
            resp.read.return_value = json.dumps(models_payload).encode("utf-8")
            return resp

        if "gemini-2.5-flash:generateContent" in req.full_url:
            probed.append("gemini-2.5-flash")
            raise urllib.error.HTTPError(
                req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error":{"code":429}}')
            )
        if "gemini-2.5-flash-lite:generateContent" in req.full_url:
            probed.append("gemini-2.5-flash-lite")
            raise urllib.error.HTTPError(
                req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b'{"error":{"code":503}}')
            )
        if "gemini-2.5-flash-001:generateContent" in req.full_url:
            probed.append("gemini-2.5-flash-001")
            raise TimeoutError("The read operation timed out")
        if "gemini-2.0-flash:generateContent" in req.full_url:
            probed.append("gemini-2.0-flash")
            resp = MagicMock()
            resp.status = 200
            resp.__enter__.return_value = resp
            resp.read.return_value = json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}).encode("utf-8")
            return resp
        raise AssertionError(f"Modelo inesperado sondado: {req.full_url}")

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        prov = ExternalAPIProvider(model="auto", api_key="test-key", provider_type="gemini")
        best = prov.auto_detect_model(force=True, probe=True)

        assert best == "gemini-2.0-flash"
        assert prov.model == "gemini-2.0-flash"
        assert best not in prov.skipped_models
        assert "gemini-2.5-flash" in prov.skipped_models
        assert "gemini-2.5-flash-lite" in prov.skipped_models
        assert "gemini-2.5-flash-001" in prov.skipped_models
        assert probed == [
            "gemini-2.5-flash",
            "gemini-2.5-flash-001",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
        ]
        # Garante também que _select_best_model nunca retorna modelos presentes em skipped_models/_exhausted_models
        assert prov._select_best_model(
            ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-flash-001", "gemini-2.0-flash"]
        ) == "gemini-2.0-flash"
        assert prov._select_best_model(["gemini-2.5-flash", "gemini-2.5-flash-lite"]) is None


def test_gemini_never_puts_api_key_in_url_and_sanitizes_errors():
    """Garante que ?key= não vai na URL do Gemini e segredos são mascarados em erros."""
    from src.engines.providers.api_provider import sanitize_error_message

    secret = "AIzaSySecretKey1234567890"
    prov = ExternalAPIProvider(
        base_url="https://generativelanguage.googleapis.com",
        model="gemini-2.5-flash",
        api_key=secret,
        provider_type="gemini",
    )
    models_url, models_hdrs = prov._models_endpoint_and_headers()
    gen_url, gen_hdrs = prov._build_generation_endpoint_and_headers("gemini-2.5-flash")

    assert "?key=" not in models_url
    assert secret not in models_url
    assert models_hdrs.get("x-goog-api-key") == secret
    assert "?key=" not in gen_url
    assert secret not in gen_url
    assert gen_hdrs.get("x-goog-api-key") == secret

    sanitized = sanitize_error_message(
        f"GET https://example.com?key={secret}&foo=1 failed with token {secret}",
        secret=secret,
    )
    assert secret not in sanitized
    assert "key=********" in sanitized


def test_secrets_isolated_per_provider_and_consent_tracks_targets(
    qapp, isolated_secrets, unlocked_offline_mode, monkeypatch
):
    """Valida isolamento de chaves por provedor e rastreamento de consentimento por destino."""
    from PySide6.QtWidgets import QDialog

    from src.ui.components import external_ai_consent

    set_api_key("only-gemini-secret", "api_key_gemini")
    assert get_api_key("api_key_gemini") == "only-gemini-secret"
    assert get_api_key("api_key_openai") is None

    monkeypatch.setattr(external_ai_consent, "_SESSION_CONSENTED_TARGETS", set())

    prompted_urls = []

    class FakeDialog:
        def __init__(self, target_url, model_name, parent=None):
            prompted_urls.append((target_url, model_name))

        def exec(self):
            return QDialog.Accepted

    monkeypatch.setattr(external_ai_consent, "ExternalAIConsentDialog", FakeDialog)

    # Primeiro destino: solicita consentimento
    assert external_ai_consent.ExternalAIConsentModal.request_consent_if_needed(
        target_url="https://generativelanguage.googleapis.com",
        model_name="gemini-2.5-flash",
    ) is True
    # Mesmo destino e modelo: reutiliza consentimento da sessão
    assert external_ai_consent.ExternalAIConsentModal.request_consent_if_needed(
        target_url="https://generativelanguage.googleapis.com/v1beta",
        model_name="gemini-2.5-flash",
    ) is True
    # Mesmo host com modelo diferente: exige novo consentimento
    assert external_ai_consent.ExternalAIConsentModal.request_consent_if_needed(
        target_url="https://generativelanguage.googleapis.com/v1beta",
        model_name="gemini-2.5-pro",
    ) is True
    # Destino diferente: exige novo consentimento
    assert external_ai_consent.ExternalAIConsentModal.request_consent_if_needed(
        target_url="https://api.openai.com/v1",
        model_name="gpt-4o-mini",
    ) is True

    assert len(prompted_urls) == 3
    assert prompted_urls[0][0].startswith("https://generativelanguage.googleapis.com")
    assert prompted_urls[1][0].startswith("https://generativelanguage.googleapis.com")
    assert prompted_urls[2][0].startswith("https://api.openai.com")


def test_gemini_filters_thought_parts_and_uses_app_version_user_agent(unlocked_offline_mode):
    """Gemini 2.5 ignora parts com thought=True e envia User-Agent com APP_VERSION."""
    from src.config.constants import APP_VERSION

    provider = ExternalAPIProvider(
        base_url="https://generativelanguage.googleapis.com",
        model="gemini-2.5-flash",
        api_key="test-key",
        provider_type="gemini",
    )
    fake_resp = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Raciocínio interno sigiloso", "thought": True},
                        {"text": "Transcrição oficial."},
                    ]
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen = MagicMock(return_value=mock_resp)

    with patch("urllib.request.urlopen", mock_urlopen):
        out = provider.transcribe_page(b"fake_png")

    assert out == "Transcrição oficial."
    req = mock_urlopen.call_args[0][0]
    assert req.headers.get("User-agent") == f"AuditPDF-Desktop/{APP_VERSION}"


def test_api_provider_failover_passes_effective_bool_thinking_mode(unlocked_offline_mode):
    """Failover em transcribe_page repassa eff_thinking (bool) e não Optional[bool]=None."""
    provider = ExternalAPIProvider(
        base_url="https://generativelanguage.googleapis.com",
        model="gemini-old",
        api_key="test-key",
        provider_type="gemini",
    )
    provider.detected_models = ["gemini-2.5-flash"]
    seen_thinking = []

    def fake_dispatch(b64_img, prompt_text, system_instruction, mime_type="image/png", thinking_mode=False):
        seen_thinking.append(thinking_mode)
        if len(seen_thinking) == 1:
            raise RuntimeError("HTTP 404 model not found")
        return "ok-failover"

    with patch.object(provider, "_dispatch_transcribe", side_effect=fake_dispatch):
        out = provider.transcribe_page(b"fake_png", thinking_mode=None)

    assert out == "ok-failover"
    assert seen_thinking == [False, False]
    assert all(isinstance(v, bool) for v in seen_thinking)


def test_openai_vision_tokens_recognize_qwen35_models(unlocked_offline_mode):
    """Endpoints OpenAI-compatíveis/Ollama com Qwen3.5-4B devem receber prioridade multimodal."""
    provider = ExternalAPIProvider(
        base_url="http://localhost:11434/v1",
        model="auto",
        api_key="",
        provider_type="ollama",
    )
    ranked = provider._parse_models_response(
        {
            "data": [
                {"id": "llama3.1:8b"},
                {"id": "qwen3.5:4b"},
                {"id": "Qwen3.5-4B"},
            ]
        }
    )
    assert "qwen3.5:4b" in ranked[:2]
    assert "Qwen3.5-4B" in ranked[:2]
    assert ranked[-1] == "llama3.1:8b"
