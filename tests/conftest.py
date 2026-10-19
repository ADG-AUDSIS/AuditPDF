"""
Configurações globais e fixtures compartilhadas do PyTest para o AuditPDF.
Garante inicialização de QApplication em modo offscreen para testes de GUI e QPixmap.
"""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="session", autouse=True)
def qapp():
    """Garante uma instância de QApplication ativa durante toda a sessão de testes."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app
