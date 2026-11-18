"""
Configurações globais e fixtures compartilhadas do PyTest para o AuditPDF.
Garante inicialização de QApplication em modo offscreen para testes de GUI e QPixmap.
"""
import os
import shutil
import tempfile
import pytest

# Isola APPDATA e LOCALAPPDATA antes de qualquer importação de módulos do app
_TEST_PROFILE_DIR = tempfile.mkdtemp(prefix="auditpdf_test_profile_")
os.environ["APPDATA"] = _TEST_PROFILE_DIR
os.environ["LOCALAPPDATA"] = _TEST_PROFILE_DIR

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session", autouse=True)
def _isolate_test_profile():
    """Garante limpeza segura do diretório temporário de perfil após a sessão de testes."""
    yield
    shutil.rmtree(_TEST_PROFILE_DIR, ignore_errors=True)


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

