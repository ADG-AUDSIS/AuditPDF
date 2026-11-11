"""
Ponto de Entrada Principal (Entry Point) do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import sys
import os
import logging
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase

from src.config.constants import APP_NAME, APP_VERSION, FONTS_DIR, ICONS_DIR, LOGS_DIR, PACK_CGM_DIR, STYLES_DIR
from src.db.schema import initialize_database
from src.db.seed import seed_database
from src.ui.main_window import MainWindow
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import load_application_fonts, get_theme_stylesheet, DESIGN_TOKENS

# Configuração de Logs Locais (RNF01 / RNF06 - sem telemetria externa)
LOG_FILE = LOGS_DIR / "auditpdf.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] (%(name)s) %(message)s",
    handlers=[
        logging.FileHandler(str(LOG_FILE), encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("AuditPDF.Main")

def load_cgm_fonts() -> None:
    """Registra as famílias tipográficas institucionais oficiais da CGM-Rio no QFontDatabase."""
    load_application_fonts()


def load_stylesheet() -> str:
    """Carrega o QSS e resolve seus tokens de design para valores Qt."""
    return get_theme_stylesheet()

def excepthook(exc_type, exc_value, exc_traceback):
    """Interceptador global de exceções para prevenir crash silencioso."""
    logger.critical("Exceção não tratada capturada pelo interceptador global:", exc_info=(exc_type, exc_value, exc_traceback))
    sys.__excepthook__(exc_type, exc_value, exc_traceback)
    app = QApplication.instance()
    if app is not None:
        try:
            QMessageBox.critical(
                None,
                "Erro Inesperado — AuditPDF",
                f"Ocorreu uma falha não tratada na aplicação:\n{exc_value}\n\n"
                f"Os detalhes técnicos foram gravados no log local de auditoria."
            )
        except Exception:
            pass

def main():
    sys.excepthook = excepthook

    logger.info(f"Iniciando {APP_NAME} v{APP_VERSION}...")

    # Inicializa banco SQLite local e sementes das 8 regras institucionais
    try:
        initialize_database()
        seed_database()
    except Exception as e:
        logger.exception("Falha crítica ao inicializar banco de dados local:")
        print(f"Erro fatal ao abrir banco SQLite: {e}")
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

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

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
