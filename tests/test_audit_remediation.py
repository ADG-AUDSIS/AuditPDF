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
Testes de regressão das remediações de segurança, LGPD, OCR, Core e UI
identificadas na auditoria técnica (AUDIT_REPORT.md).
"""
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
import pytest

from src.config.settings import settings
from src.core.batch_processor import BatchProcessor
from src.core.job_controller import JobController, JobWorker
from src.engines.audit_ner import AuditNER, NEREntity
from src.engines.local_ai_engine import LocalAIEngine
from src.engines.ocr.models import PlacedWord
from src.engines.ocr.text_layer import write_invisible_text_layer
from src.engines.providers.api_provider import (
    _ValidatedRedirectHandler,
    validate_external_url,
)
from src.ui.components.audit_log_dialog import AuditLogDialog
from src.ui.components.external_ai_consent import (
    ExternalAIConsentDialog,
    clear_session_consent,
    ensure_external_ai_consent,
)
from src.ui.window_helpers import resolve_output_path
from src.utils.formatters import parse_brazilian_currency_to_float


# ---------------------------------------------------------------------------
# 1. AuditNER: Tarjamento Parcial de CPF fail-closed & AcroForm/Anexos
# ---------------------------------------------------------------------------
def test_cpf_partial_redaction_fail_closed_glued_multiline_rotated_and_widgets(tmp_path):
    pdf_in = tmp_path / "lgpd_edge_cases.pdf"
    pdf_out = tmp_path / "lgpd_edge_cases_tarjado.pdf"

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Caso A: prefixo colado CPF:123.456.789-09
    page.insert_text((60, 100), "CPF:123.456.789-09", fontsize=12)
    # Caso B: CPF em texto rotacionado (90 graus)
    page.insert_text((300, 300), "987.654.321-00", fontsize=12, rotate=90)
    # Widget AcroForm contendo CPF
    widget = fitz.Widget()
    widget.field_name = "cpf_field"
    widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    widget.field_value = "123.456.789-09"
    widget.rect = fitz.Rect(60, 400, 260, 425)
    page.add_widget(widget)
    doc.save(str(pdf_in))
    doc.close()

    with fitz.open(str(pdf_in)) as d_check:
        pg = d_check[0]
        glued_rects = pg.search_for("123.456.789-09")
        rot_rects = pg.search_for("987.654.321-00")
        assert glued_rects and rot_rects
        glued_box = tuple(glued_rects[0])
        rot_box = tuple(rot_rects[0])
        # Verifica fail-closed em texto rotacionado (deve devolver box integral, não fatiar errado)
        rot_slices = AuditNER._compute_cpf_partial_redaction_boxes(pg, "987.654.321-00", rot_box)
        assert rot_slices == [rot_box]

    entities = [
        NEREntity(
            entity_type="CPF",
            raw_value="123.456.789-09",
            normalized_value="123.456.789-09",
            page_number=1,
            is_valid_mod11=True,
            bbox=glued_box,
        ),
        NEREntity(
            entity_type="CPF",
            raw_value="987.654.321-00",
            normalized_value="987.654.321-00",
            page_number=1,
            is_valid_mod11=True,
            bbox=rot_box,
        ),
    ]
    AuditNER.apply_redactions_to_pdf(str(pdf_in), str(pdf_out), entities, partial_cpf=True)

    with fitz.open(str(pdf_out)) as d_out:
        out_pg = d_out[0]
        out_text = out_pg.get_text("text")
        # Os 3 primeiros dígitos e os 2 verificadores do CPF não podem vazar
        assert "123.456.789-09" not in out_text
        assert "987.654.321-00" not in out_text
        # Widgets AcroForm devem ter sido removidos
        assert list(out_pg.widgets()) == []


# ---------------------------------------------------------------------------
# 2. SSRF & Redirect Hardening
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_url",
    [
        "https://100.64.0.1/v1/models",
        "https://2130706433/v1/models",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://169.254.169.254/latest/meta-data/",
        "https://host.internal/api",
        "https://[::1]/api",
    ],
)
def test_validate_external_url_blocks_ssrf_targets(bad_url):
    with pytest.raises(ValueError):
        validate_external_url(bad_url)


def test_redirect_handler_blocks_downgrade_and_strips_sensitive_headers(monkeypatch):
    import socket

    monkeypatch.setattr(settings, "strict_offline_lock", False)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    handler = _ValidatedRedirectHandler()
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": "Bearer secret-token",
            "x-api-key": "top-secret",
            "Accept": "application/json",
        },
    )
    # 1. Downgrade HTTPS -> HTTP deve ser bloqueado (inclusive para localhost)
    with pytest.raises(ValueError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://api.openai.com/v1/other")
    with pytest.raises(ValueError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1:8080/v1/other")

    # 2. Redirecionamento cross-origin HTTPS -> HTTPS deve remover cabeçalhos sensíveis
    new_req = handler.redirect_request(req, None, 302, "Found", {}, "https://cdn.example.com/v1/other")
    assert new_req is not None
    header_keys = {k.lower() for k, _v in new_req.header_items()}
    assert "authorization" not in header_keys
    assert "x-api-key" not in header_keys
    assert "accept" in header_keys


# ---------------------------------------------------------------------------
# 3. Consentimento por finalidade (connection_test != document_transmission)
# ---------------------------------------------------------------------------
def test_external_ai_consent_separates_connection_test_from_document_transmission(qapp, monkeypatch):
    from PySide6.QtWidgets import QDialog

    clear_session_consent()
    url = "https://generativelanguage.googleapis.com"
    dialog_calls = []

    def _fake_exec(self):
        dialog_calls.append(self)
        return QDialog.Accepted

    monkeypatch.setattr(ExternalAIConsentDialog, "exec", _fake_exec)
    try:
        # 1. Teste de conexão pede consentimento uma vez
        assert ensure_external_ai_consent(url, "gemini-2.5-flash", provider_type="gemini", purpose="connection_test") is True
        assert len(dialog_calls) == 1
        # 2. Repetir teste de conexão usa cache
        assert ensure_external_ai_consent(url, "gemini-2.5-flash", provider_type="gemini", purpose="connection_test") is True
        assert len(dialog_calls) == 1
        # 3. Envio documental para o mesmo destino/modelo DEVE exigir novo consentimento
        assert ensure_external_ai_consent(url, "gemini-2.5-flash", provider_type="gemini", purpose="document_transmission") is True
        assert len(dialog_calls) == 2
        # 4. Segundo envio documental usa cache
        assert ensure_external_ai_consent(url, "gemini-2.5-flash", provider_type="gemini", purpose="document_transmission") is True
        assert len(dialog_calls) == 2
    finally:
        clear_session_consent()


# ---------------------------------------------------------------------------
# 4. Camada de texto invisível em OSD 90° e 270°
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("osd_rot,expected_dir", [(90, (0.0, -1.0)), (270, (0.0, 1.0))])
def test_text_layer_osd_90_and_270_direction_and_placement(osd_rot, expected_dir):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    pw = PlacedWord(
        text="AUDITORIA",
        rect_pdf=(100.0, 200.0, 130.0, 320.0),
        skew_angle_deg=0.0,
        osd_rotation_deg=osd_rot,
    )

    count = write_invisible_text_layer(page=page, placed_words=[pw])
    assert count == 1
    raw = page.get_text("dict")
    lines = [ln for blk in raw["blocks"] for ln in blk.get("lines", [])]
    assert len(lines) == 1
    dx, dy = lines[0]["dir"]
    assert abs(dx - expected_dir[0]) < 0.05
    assert abs(dy - expected_dir[1]) < 0.05
    assert "AUDITORIA" in page.get_text("text")
    doc.close()


# ---------------------------------------------------------------------------
# 5. JobController: limpeza de _current_worker e is_background_probe
# ---------------------------------------------------------------------------
def test_job_controller_clears_worker_and_preserves_main_for_background_probe(qapp):
    main_w = JobWorker(lambda w: None)
    probe_w = JobWorker(lambda w: None)
    probe_w.is_background_probe = True

    JobController._current_worker = main_w
    JobController._track_worker(probe_w)
    # Probe em segundo plano não sobrescreve _current_worker
    assert JobController._current_worker is main_w

    # Ao executar um worker, is_running volta para False antes de emitir finished
    states_at_finish: list[bool] = []
    done_w = JobWorker(lambda w: None)
    done_w.signals.finished.connect(lambda _ok, _msg: states_at_finish.append(done_w.is_running))
    done_w.run()
    qapp.processEvents()
    assert states_at_finish == [False]
    JobController._current_worker = None


# ---------------------------------------------------------------------------
# 6. AuditLogDialog: escape HTML em tooltips e resiliência a erro no banco
# ---------------------------------------------------------------------------
def test_audit_log_dialog_escapes_html_tooltips_and_handles_loader_error(qapp):
    evil_logs = [
        {
            "timestamp": "2026-12-07T10:00:00Z",
            "action": "OCR",
            "file_name": "<img src=x onerror=alert(1)>.pdf",
            "pages_affected": 1,
            "duration_ms": 1200,
            "status": "ERROR",
            "details": "<b>erro</b> key=AIzaSySecret1234567890",
        }
    ]
    dlg = AuditLogDialog(logs_loader=lambda _limit: evil_logs)
    try:
        fn_item = dlg.table.item(0, 2)
        det_item = dlg.table.item(0, 6)
        assert "&lt;img" in fn_item.toolTip()
        assert "&lt;b&gt;" in det_item.toolTip()
    finally:
        dlg.close()

    def _broken_loader(_limit):
        raise RuntimeError("database is locked")

    dlg_err = AuditLogDialog(logs_loader=_broken_loader)
    try:
        assert dlg_err.table.rowCount() == 0
        assert dlg_err.table.isHidden()
        assert not dlg_err.lbl_empty.isHidden()
        assert "database is locked" in dlg_err.lbl_empty.text()
    finally:
        dlg_err.close()


# ---------------------------------------------------------------------------
# 7. Formatters: parse_brazilian_currency_to_float
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1234.500", 1234.5),
        ("00.500", 0.5),
        ("1.234", 1234.0),
        ("1.234.567,89", 1234567.89),
        ("(+100,00)", 100.0),
        ("(100,00)", -100.0),
        ("-0,00", 0.0),
    ],
)
def test_parse_brazilian_currency_edge_cases(raw, expected):
    val = parse_brazilian_currency_to_float(raw)
    assert val == pytest.approx(expected)
    if expected == 0.0:
        assert str(val) != "-0.0"


# ---------------------------------------------------------------------------
# 8. BatchProcessor: desambiguação de colisão de stem
# ---------------------------------------------------------------------------
def test_batch_output_filepaths_disambiguate_same_stem_collisions(tmp_path):
    in_pdf = tmp_path / "nota.pdf"
    in_png = tmp_path / "nota.png"
    in_pdf.write_bytes(b"pdf")
    in_png.write_bytes(b"png")

    outputs = BatchProcessor.resolve_batch_output_filepaths(
        input_files=[in_pdf, in_png],
        tool_id="ocr",
        destination_mode="same_folder",
    )
    assert len(outputs) == 2
    assert outputs[in_pdf] != outputs[in_png]
    assert outputs[in_pdf].name != outputs[in_png].name


# ---------------------------------------------------------------------------
# 9. Card 4: resolve_output_path respeita pasta de saída padrão configurada
# ---------------------------------------------------------------------------
def test_resolve_output_path_uses_card4_custom_folder(tmp_path, monkeypatch):
    src_file = tmp_path / "origem" / "processo.pdf"
    src_file.parent.mkdir(parents=True)
    src_file.write_bytes(b"%PDF-1.4")
    custom_dir = tmp_path / "destino_unificado"

    monkeypatch.setattr(settings, "output_destination_mode", "custom_folder")
    monkeypatch.setattr(settings, "custom_output_dir", str(custom_dir))

    resolved = resolve_output_path(str(src_file), {}, "processo_pesquisavel.pdf", ".pdf")
    assert Path(resolved) == custom_dir / "processo_pesquisavel.pdf"
    assert custom_dir.is_dir()


# ---------------------------------------------------------------------------
# 10. SettingsWorkspace: salvar com trava offline não apaga chave de API
# ---------------------------------------------------------------------------
def test_settings_save_with_offline_lock_preserves_api_key(qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from src.config.settings import UserSettings
    from src.ui.components.settings_workspace import SettingsWorkspace

    monkeypatch.setattr(settings, "strict_offline_lock", True)
    monkeypatch.setattr(UserSettings, "save", lambda self: True)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)

    deleted_keys: list[str] = []
    monkeypatch.setattr("src.ui.components.settings_workspace.delete_api_key", lambda k: deleted_keys.append(k) or True)
    monkeypatch.setattr("src.ui.components.settings_workspace.get_api_key", lambda _k: "")

    ws = SettingsWorkspace()
    try:
        ws.chk_offline_lock.setChecked(True)
        ws.txt_api_key.setText("")
        ws._save_all_settings()
        assert deleted_keys == []
    finally:
        ws.close()


# ---------------------------------------------------------------------------
# 11. LocalAIEngine.transcribe_document com VLMSession mockada
# ---------------------------------------------------------------------------
def test_local_ai_engine_transcribe_document_end_to_end_mocked(tmp_path):
    pdf_path = tmp_path / "doc_ia.pdf"
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((60, 80), "Despacho administrativo de auditoria")
    doc.save(str(pdf_path))
    doc.close()

    class _FakeSession:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def create_chat_completion(self, messages, **_kwargs):
            assert isinstance(messages, list) and len(messages) >= 2
            return {
                "choices": [
                    {
                        "message": {
                            "content": "### Transcrição Validada\nDespacho administrativo de auditoria"
                        }
                    }
                ]
            }

    with patch("src.engines.local_ai_engine.VLMSession", _FakeSession):
        md = LocalAIEngine.transcribe_document(
            input_path=str(pdf_path),
            pages=[1],
            custom_prompt="Extraia o despacho.",
        )

    assert "Transcrição Validada" in md
    assert "Despacho administrativo de auditoria" in md


# ---------------------------------------------------------------------------
# 12. VLM Thinking Mode: retry automático quando finish_reason == "length"
# ---------------------------------------------------------------------------
def test_run_vlm_page_markdown_retries_on_partial_length_truncation():
    import io

    from PIL import Image

    from src.engines.local_ai_engine import run_vlm_page_markdown

    calls = []

    class _FakeTruncatingSession:
        n_ctx = 8192

        def create_chat_completion(self, messages, max_tokens=512, temperature=0.1, thinking_mode=False, **_kw):
            calls.append((max_tokens, thinking_mode))
            if thinking_mode:
                return {
                    "choices": [
                        {
                            "message": {"content": "<think>longo raciocínio</think>\nInício cortado..."},
                            "finish_reason": "length",
                        }
                    ]
                }
            return {
                "choices": [
                    {
                        "message": {"content": "## Folha 1\nTexto completo sem cortes até o rodapé."},
                        "finish_reason": "stop",
                    }
                ]
            }

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buf, format="PNG")
    out = run_vlm_page_markdown(
        vlm_session=_FakeTruncatingSession(),
        image_bytes=buf.getvalue(),
        system_prompt="sys",
        user_task="task",
        thinking_mode=True,
        max_tokens_cap=4096,
    )
    assert len(calls) == 2
    assert calls[0] == (4096, True)
    assert calls[1][1] is False
    assert "Texto completo sem cortes" in out


# ---------------------------------------------------------------------------
# 13. Tooltips nos Motores OCR, Dicas NuExtract3/Qwen3.5 e Copy do AuditNER
# ---------------------------------------------------------------------------
def test_ocr_engine_tooltips_vlm_guidance_and_ner_copy(qapp, monkeypatch):
    from src.ui.drawers.tool_options import AIOptionsWidget, NEROptionsWidget, OCROptionsWidget

    fake_models = [
        ("NuExtract3-Q5_K_M", "models/NuExtract3-Q5_K_M.gguf"),
        ("Qwen3.5-4B-UD-Q4_K_XL", "models/Qwen3.5-4B-UD-Q4_K_XL.gguf"),
    ]
    monkeypatch.setattr("src.ui.drawers.tool_options.get_available_vlm_models", lambda: fake_models)
    monkeypatch.setattr(settings, "selected_model_path", "models/NuExtract3-Q5_K_M.gguf")
    monkeypatch.setattr(settings, "thinking_mode_default", True)

    ocr_w = OCROptionsWidget()
    try:
        # Tooltips nos 3 botões do motor de reconhecimento
        tip_hybrid = ocr_w.seg_mode._buttons["hybrid"].toolTip()
        tip_fast = ocr_w.seg_mode._buttons["fast"].toolTip()
        tip_acc = ocr_w.seg_mode._buttons["accurate"].toolTip()
        assert "Tesseract" in tip_hybrid and "VLM" in tip_hybrid
        assert "Tesseract" in tip_fast
        assert "VLM" in tip_acc

        # Troca para Qwen3.5 no OCR -> recomendação positiva (ok)
        ocr_w.combo_model.setCurrentIndex(1)
        assert ocr_w.lbl_model_hint.property("hintTone") == "ok"
        assert "OCR" in ocr_w.lbl_model_hint.text()
    finally:
        ocr_w.close()

    ai_w = AIOptionsWidget()
    try:
        # Com NuExtract3 na Transcrição -> recomendado (ok) e thinking_mode ativo
        ai_w.combo_model.setCurrentIndex(0)
        assert ai_w.chk_thinking.isChecked() is True
        assert ai_w.lbl_model_hint.property("hintTone") == "ok"

        # Ao trocar para Qwen3.5 na Transcrição -> desmarca thinking_mode automaticamente
        ai_w.combo_model.setCurrentIndex(1)
        assert ai_w.chk_thinking.isChecked() is False
        assert ai_w.lbl_model_hint.property("hintTone") == "info"

        # Se o usuário marcar thinking_mode manualmente no Qwen3.5 -> exibe aviso discreto (warn)
        ai_w.chk_thinking.setChecked(True)
        assert ai_w.lbl_model_hint.property("hintTone") == "warn"
        assert "Qwen3.5" in ai_w.lbl_model_hint.text()
    finally:
        ai_w.close()

    ner_w = NEROptionsWidget()
    try:
        assert ner_w.chk_strict_mod11.text() == "Validar CPFs e CNPJs na regra da Receita (ignorar simulados/erros de OCR)"
        assert "Módulo 11" in ner_w.chk_strict_mod11.toolTip()
        assert "LGPD" in ner_w.chk_strict_mod11.toolTip()
    finally:
        ner_w.close()


# ---------------------------------------------------------------------------
# 14. HelpModal refatorado: 5 abas didáticas e conformidade preservada
# ---------------------------------------------------------------------------
def test_help_modal_didactic_guide_tabs_and_recommendations(qapp):
    from PySide6.QtWidgets import QTextBrowser

    from src.ui.components.help_modal import HelpModal

    dlg = HelpModal()
    try:
        tab_titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        assert tab_titles == [
            "Guia de Uso",
            "Ferramentas e IA",
            "Atalhos e Dicas",
            "Privacidade e LGPD",
            "Licença e Avisos Legais",
        ]
        all_html = "\n".join(b.toHtml() for b in dlg.findChildren(QTextBrowser))
        assert "NuExtract3" in all_html
        assert "Qwen3.5-4B" in all_html
        assert "Híbrido (IA)" in all_html
        assert "Desenhar Tarja Manual" in all_html
        assert "Processar Pasta Inteira" in all_html
    finally:
        dlg.close()
