"""
Ponto de Entrada Principal (Entry Point) do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import sys
import os
import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from typing import Optional
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QFontDatabase

from src.config.constants import APP_NAME, APP_VERSION, FONTS_DIR, ICONS_DIR, LOGS_DIR, PACK_CGM_DIR, STYLES_DIR
from src.core.single_instance import SingleInstanceGuard
from src.db.schema import initialize_database
from src.db.seed import seed_database
from src.ui.main_window import MainWindow
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import load_application_fonts, get_theme_stylesheet, DESIGN_TOKENS

# Configuração de Logs Locais com rotação (RNF01 / RNF06 - sem telemetria externa)
LOG_FILE = LOGS_DIR / "auditpdf.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] (%(name)s) %(message)s",
    handlers=[
        RotatingFileHandler(str(LOG_FILE), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("AuditPDF.Main")

def load_cgm_fonts() -> None:
    """Registra as famílias tipográficas institucionais oficiais da CGM-Rio no QFontDatabase."""
    load_application_fonts()


def load_stylesheet() -> str:
    """Carrega o QSS e resolve seus tokens de design para valores Qt."""
    from src.config.settings import settings
    return get_theme_stylesheet(getattr(settings, "theme", "light"))

def excepthook(exc_type, exc_value, exc_traceback):
    """Interceptador global de exceções para prevenir crash silencioso."""
    try:
        from src.engines.providers.api_provider import sanitize_error_message
    except Exception:
        sanitize_error_message = lambda msg, secret="": str(msg or "")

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

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    window: Optional[MainWindow] = None

    def handle_instance_message(message: str) -> None:
        """Callback acionado quando outra instância tenta ser aberta."""
        if window is not None:
            window.showNormal()
            window.activateWindow()
            window.raise_()
            if message and message != "ACTIVATE":
                p = Path(message)
                if p.is_file() and p.suffix.lower() == ".pdf":
                    window.load_pdf_file(str(p.resolve()))

    guard = SingleInstanceGuard()
    if not guard.try_acquire(handle_instance_message):
        logger.info("Outra instância já está em execução. Trazendo para o foco.")
        sys.exit(0)

    app.aboutToQuit.connect(guard.release)

    logger.info(f"Iniciando {APP_NAME} v{APP_VERSION}...")

    # Inicializa banco SQLite local e sementes das 8 regras institucionais
    try:
        initialize_database()
        seed_database()
    except Exception as e:
        logger.exception("Falha crítica ao inicializar banco de dados local:")
        print(f"Erro fatal ao abrir banco SQLite: {e}")
        sys.exit(1)

    # 1. Carrega fontes corporativas da CGM (Barlow Semi Condensed e Hepta Slab)
    load_cgm_fonts()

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

    # Carrega arquivo PDF se passado como argumento na primeira execução
    for arg in sys.argv[1:]:
        if not arg.startswith("-"):
            arg_p = Path(arg)
            if arg_p.is_file() and arg_p.suffix.lower() == ".pdf":
                window.load_pdf_file(str(arg_p.resolve()))
                break

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
