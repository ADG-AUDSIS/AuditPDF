"""
Teste de Garantia e Isolamento 100% Offline (Airgap Test).
Garante que em modo padrão a aplicação e os pipelines locais não abrem conexões com a internet externa.
"""
import socket
import pytest
from PySide6.QtWidgets import QApplication

from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.audit_ner import AuditNER
from src.engines.providers.local_provider import LocalAIProvider
from src.engines.providers.api_provider import ExternalAPIProvider


def test_zero_external_network_calls_guarantee(tmp_path, qapp, monkeypatch):
    """Garante que operações locais não realizam conexões com a internet externa."""
    orig_connect = socket.socket.connect

    def blocked_connect(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        # Permite apenas IPC local de loopback caso o Qt ou sistema utilize
        if host in ("127.0.0.1", "localhost", "::1"):
            return orig_connect(self, address, *args, **kwargs)
        raise ConnectionRefusedError(f"VIOLAÇÃO DE AIRGAP: Tentativa de conexão externa com {host}!")

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)

    # 1. Cria e valida PDF localmente
    test_pdf = tmp_path / "offline_check.pdf"
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Documento seguro da CGM-Rio CPF 123.456.789-00")
    doc.save(str(test_pdf))
    doc.close()

    # 2. Executa operações estruturais locais sem rede
    info = PDFStructuralEngine.get_document_info(str(test_pdf))
    assert info["page_count"] == 1

    # 3. Executa NER local sem rede
    entities = AuditNER.scan_document(str(test_pdf))
    assert isinstance(entities, list)

    # 4. Provedores
    local_p = LocalAIProvider()
    assert local_p.is_local is True

    api_p = ExternalAPIProvider()
    assert api_p.is_local is False
