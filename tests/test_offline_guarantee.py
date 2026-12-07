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
Teste de Garantia e Isolamento 100% Offline (Airgap Test).
Garante que em modo padrão a inicialização da UI e todos os pipelines locais
(Estrutural, AuditNER, Tabelas, OCR Fast e MainWindow) operam com zero conexões externas
e que strict_offline_lock=True bloqueia efetivamente ExternalAPIProvider / urlopen.
"""
import socket
import urllib.request
from unittest.mock import patch

import pymupdf as fitz
import pytest

from src.config.settings import settings
from src.db.schema import initialize_database
from src.engines.audit_ner import AuditNER
from src.engines.ocr_engine import OCREngine
from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.providers.api_provider import ExternalAPIProvider
from src.engines.providers.local_provider import LocalAIProvider
from src.ui.main_window import MainWindow


def test_zero_external_network_calls_guarantee(tmp_path, qapp, monkeypatch):
    """Garante que inicialização e operações locais não realizam conexões com a internet externa."""
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex
    orig_sendto = socket.socket.sendto
    orig_getaddrinfo = socket.getaddrinfo

    def _check_host(host: str):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ConnectionRefusedError(f"VIOLAÇÃO DE AIRGAP: Tentativa de conexão externa com {host}!")

    def blocked_connect(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        _check_host(host)
        return orig_connect(self, address, *args, **kwargs)

    def blocked_connect_ex(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        _check_host(host)
        return orig_connect_ex(self, address, *args, **kwargs)

    def blocked_sendto(self, data, *args, **kwargs):
        addr = args[-1] if args else None
        if isinstance(addr, tuple):
            _check_host(addr[0])
        return orig_sendto(self, data, *args, **kwargs)

    def blocked_getaddrinfo(host, port, *args, **kwargs):
        if host and str(host) not in ("127.0.0.1", "localhost", "::1"):
            raise ConnectionRefusedError(f"VIOLAÇÃO DE AIRGAP DNS: Resolução externa bloqueada para {host}!")
        return orig_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked_connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", blocked_sendto)
    monkeypatch.setattr(socket, "getaddrinfo", blocked_getaddrinfo)
    monkeypatch.setattr(settings, "strict_offline_lock", True)

    # 1. Cria PDF localmente
    test_pdf = tmp_path / "offline_check.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), "Documento seguro da CGM-Rio CPF 123.456.789-09 Valor R$ 1.250,00")
    doc.save(str(test_pdf))
    doc.close()

    # 2. Operações estruturais locais sem rede
    info = PDFStructuralEngine.get_document_info(str(test_pdf))
    assert info["page_count"] == 1

    # 3. AuditNER local sem rede
    entities = AuditNER.scan_document(str(test_pdf))
    assert isinstance(entities, list)
    assert any(e.entity_type == "CPF" for e in entities)

    # 4. OCR Fast local sem rede (incluindo force_ocr=True para exercitar Tesseract e text_layer)
    ocr_out = tmp_path / "offline_ocr.pdf"
    res_ocr = OCREngine.generate_searchable_pdf(
        input_path=str(test_pdf),
        output_path=str(ocr_out),
        mode="fast",
        force_ocr=True,
    )
    assert res_ocr == str(ocr_out)
    assert ocr_out.is_file()

    # 5. Visualizador Markdown bloqueia incondicionalmente recursos remotos, file:// e UNC
    from PySide6.QtCore import QUrl

    from src.ui.components.markdown_viewer import _OfflineMarkdownBrowser

    browser = _OfflineMarkdownBrowser()
    try:
        for blocked_url in (
            "https://example.com/pixel.png",
            "http://127.0.0.1/leak.png",
            "file:///C:/Windows/win.ini",
            r"file://attacker/share/ntlm.png",
        ):
            assert browser.loadResource(0, QUrl(blocked_url)) is None
    finally:
        browser.close()

    # 6. Inicialização da MainWindow sem rede
    initialize_database()
    win = MainWindow()
    try:
        assert win.isEnabled()
    finally:
        win.close()

    # 7. Provedores e bloqueio efetivo de ExternalAPIProvider sob strict_offline_lock=True
    local_p = LocalAIProvider()
    assert local_p.is_local is True

    api_p = ExternalAPIProvider(api_key="dummy-key", provider_type="gemini")
    assert api_p.is_local is False
    with patch.object(urllib.request, "urlopen") as mock_open:
        with pytest.raises(PermissionError):
            api_p.transcribe_page(b"png")
        with pytest.raises(PermissionError):
            api_p.list_available_models()
        ok, msg = api_p.test_connection()
        assert ok is False
        assert "Offline" in msg
        mock_open.assert_not_called()
