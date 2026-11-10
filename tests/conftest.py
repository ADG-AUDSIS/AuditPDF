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


@pytest.fixture(autouse=True)
def _cleanup_top_level_widgets(qapp):
    """Fecha e agenda destruição limpa de janelas/widgets órfãos após cada teste para evitar crash C++ no shutdown."""
    yield
    for widget in list(qapp.topLevelWidgets()):
        try:
            widget.close()
            widget.deleteLater()
        except Exception:
            pass
    qapp.processEvents()
