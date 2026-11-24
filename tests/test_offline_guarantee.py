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
from src.engines.table_extractor import TableExtractor
from src.ui.main_window import MainWindow


def test_zero_external_network_calls_guarantee(tmp_path, qapp, monkeypatch):
    """Garante que inicialização e operações locais não realizam conexões com a internet externa."""
    orig_connect = socket.socket.connect

    def blocked_connect(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        # Permite apenas IPC local de loopback caso o Qt ou sistema utilize
        if host in ("127.0.0.1", "localhost", "::1"):
            return orig_connect(self, address, *args, **kwargs)
        raise ConnectionRefusedError(f"VIOLAÇÃO DE AIRGAP: Tentativa de conexão externa com {host}!")

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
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

    # 4. Extrator de tabelas local sem rede
    with PDFStructuralEngine.open_document_as_pdf(str(test_pdf)) as d:
        grids = TableExtractor.extract_tables(d[0], page_number=1, method="stream")
        assert isinstance(grids, list)

    # 5. OCR Fast local sem rede
    ocr_out = tmp_path / "offline_ocr.pdf"
    res_ocr = OCREngine.generate_searchable_pdf(
        input_path=str(test_pdf),
        output_path=str(ocr_out),
        mode="fast",
        force_ocr=False,
    )
    assert res_ocr == str(ocr_out)
    assert ocr_out.is_file()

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
