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
Ponto de Entrada Principal (Entry Point) do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication, QMessageBox

from src.config.constants import (
    APP_NAME,
    APP_VERSION,
    LOGS_DIR,
    configure_tesseract_runtime,
    ensure_app_dirs,
    is_image_file,
)
from src.core.single_instance import SingleInstanceGuard
from src.db.schema import initialize_database
from src.db.seed import seed_database
from src.ui.components.icon_provider import IconProvider
from src.ui.main_window import MainWindow
from src.ui.theme import get_theme_stylesheet, load_application_fonts

# Configuração de Logs Locais com rotação (RNF01 / RNF06 - sem telemetria externa)
LOG_FILE = LOGS_DIR / "auditpdf.log"
logger = logging.getLogger("AuditPDF.Main")
_SUPPORTED_OPEN_SUFFIXES = (".pdf", ".md", ".markdown")


def _is_supported_open_file(path: Path) -> bool:
    """Retorna True se o caminho apontar para arquivo suportado (PDF, imagem ou Markdown)."""
    return path.is_file() and (
        path.suffix.lower() in _SUPPORTED_OPEN_SUFFIXES or is_image_file(path)
    )


def configure_logging() -> None:
    """Configura logging local rotativo apenas na instância principal e protege ausência de console."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(str(LOG_FILE), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    ]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] (%(name)s) %(message)s",
        handlers=handlers,
        force=True,
    )

def load_stylesheet() -> str:
    """Carrega o QSS e resolve seus tokens de design para valores Qt."""
    from src.config.settings import settings
    return get_theme_stylesheet(getattr(settings, "theme", "light"))

def excepthook(exc_type, exc_value, exc_traceback):
    """Interceptador global de exceções para prevenir crash silencioso."""
    try:
        from src.engines.providers.api_provider import sanitize_error_message
    except Exception:
        def sanitize_error_message(msg, secret=""):
            return str(msg or "")

    raw_tb = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    safe_tb = sanitize_error_message(raw_tb)
    safe_exc = sanitize_error_message(str(exc_value))
    logger.critical("Exceção não tratada capturada pelo interceptador global: %s\n%s", safe_exc, safe_tb)
    if sys.stderr is not None:
        try:
            sys.stderr.write(safe_tb)
            sys.stderr.flush()
        except Exception:
            pass
    app = QApplication.instance()
    if app is not None and QThread.currentThread() == app.thread():
        try:
            QMessageBox.critical(
                None,
                "Erro Inesperado — AuditPDF",
                f"Ocorreu uma falha não tratada na aplicação:\n{safe_exc}\n\n"
                f"Os detalhes técnicos foram gravados no log local de auditoria."
            )
        except Exception:
            pass

def main():
    sys.excepthook = excepthook
    ensure_app_dirs()

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"CGM-Rio.AuditPDF.{APP_VERSION}")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    window: Optional[MainWindow] = None
    pending_ipc_messages: list[str] = []

    def handle_instance_message(message: str) -> None:
        """Callback acionado quando outra instância tenta ser aberta (enfileira se a janela ainda não existir)."""
        if window is None:
            pending_ipc_messages.append(message)
            return
        window.showNormal()
        window.activateWindow()
        window.raise_()
        if message and message != "ACTIVATE":
            p = Path(message)
            if _is_supported_open_file(p):
                window.load_pdf_file(str(p.resolve()))

    guard = SingleInstanceGuard()
    if not guard.try_acquire(handle_instance_message):
        sys.exit(0)

    configure_logging()
    app.aboutToQuit.connect(guard.release)
    configure_tesseract_runtime()

    logger.info(f"Iniciando {APP_NAME} v{APP_VERSION}...")

    # Inicializa banco SQLite local e sementes das 8 regras institucionais
    try:
        initialize_database()
        seed_database()
    except Exception as e:
        logger.exception("Falha crítica ao inicializar banco de dados local:")
        try:
            QMessageBox.critical(
                None,
                f"{APP_NAME} — Erro Crítico",
                f"Não foi possível inicializar o banco de dados local:\n\n{e}",
            )
        except Exception:
            pass
        guard.release()
        sys.exit(1)

    # 1. Carrega fontes corporativas da CGM (Barlow Semi Condensed e Hepta Slab)
    load_application_fonts()

    # 2. Define o ícone oficial da aplicação (Losango vetorial AuditPDF)
    app_icon = IconProvider.get_diamond_logo_icon(size=64)
    app.setWindowIcon(app_icon)

    # 3. Aplica QSS institucional da CGM-Rio
    stylesheet = load_stylesheet()
    if stylesheet:
        app.setStyleSheet(stylesheet)

    window = MainWindow()
    window.setWindowIcon(app_icon)
    window.show()

    # Drena eventuais mensagens IPC recebidas durante o cold start
    while pending_ipc_messages:
        handle_instance_message(pending_ipc_messages.pop(0))

    # Carrega documento suportado (PDF, imagem ou Markdown) se passado como argumento
    for arg in sys.argv[1:]:
        if not arg.startswith("-"):
            arg_p = Path(arg)
            if _is_supported_open_file(arg_p):
                window.load_pdf_file(str(arg_p.resolve()))
                break

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
