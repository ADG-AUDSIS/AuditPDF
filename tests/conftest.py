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
Configurações globais e fixtures compartilhadas do PyTest para o AuditPDF.
Garante inicialização de QApplication em modo offscreen para testes de GUI e QPixmap.
"""
import gc
import os
import shutil
import tempfile

import pytest

# Isola diretórios de perfil (Windows/POSIX) e temporários antes de importar módulos do app
_TEST_PROFILE_DIR = tempfile.mkdtemp(prefix="auditpdf_test_profile_")
os.environ["APPDATA"] = _TEST_PROFILE_DIR
os.environ["LOCALAPPDATA"] = _TEST_PROFILE_DIR
os.environ["HOME"] = _TEST_PROFILE_DIR
os.environ["XDG_CONFIG_HOME"] = _TEST_PROFILE_DIR
os.environ["XDG_DATA_HOME"] = _TEST_PROFILE_DIR
os.environ["TMPDIR"] = _TEST_PROFILE_DIR

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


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
def _cleanup_top_level_widgets(qapp, monkeypatch, tmp_path):
    """Isola keyring/vault/estado global e fecha janelas órfãs entre testes."""
    import sys
    import types

    fake_kr_store: dict = {}
    fake_kr = types.ModuleType("keyring")
    fake_kr.set_password = lambda svc, k, v: fake_kr_store.__setitem__((svc, k), v)
    fake_kr.get_password = lambda svc, k: fake_kr_store.get((svc, k))
    fake_kr.delete_password = lambda svc, k: fake_kr_store.pop((svc, k), None)
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)

    sec_mod = sys.modules.get("src.config.secrets")
    if sec_mod is not None:
        monkeypatch.setattr(sec_mod, "_IN_MEMORY_SECRETS", {})
        monkeypatch.setattr(sec_mod, "_get_vault_file", lambda: tmp_path / ".vault_default.dat")

    yield

    jc_mod = sys.modules.get("src.core.job_controller")
    if jc_mod is not None and hasattr(jc_mod, "JobController"):
        try:
            jc_mod.JobController.shutdown(wait_ms=1000)
        except Exception:
            pass

    for widget in list(qapp.topLevelWidgets()):
        try:
            widget.close()
            widget.deleteLater()
        except Exception:
            pass
    qapp.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()

    pdf_mod = sys.modules.get("src.engines.pdf_structural")
    if pdf_mod is not None and hasattr(pdf_mod, "PDFStructuralEngine"):
        try:
            pdf_mod.PDFStructuralEngine.clear_session_passwords()
        except Exception:
            pass

    consent_mod = sys.modules.get("src.ui.components.external_ai_consent")
    if consent_mod is not None and hasattr(consent_mod, "_SESSION_CONSENTED_TARGETS"):
        consent_mod._SESSION_CONSENTED_TARGETS.clear()

    mem_mod = sys.modules.get("src.core.memory_governor")
    if mem_mod is not None and hasattr(mem_mod, "MemoryGovernor"):
        with mem_mod.MemoryGovernor._lock:
            mem_mod.MemoryGovernor._reserved_model_mb = 0.0

