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

# Design tokens do AuditPDF. Qt QSS não implementa custom properties CSS;
# load_stylesheet resolve os tokens abaixo antes de aplicar o tema.
DESIGN_TOKENS = {
    # Paleta Oficial CGM (Guia de uso oficial / ui-refinement-spec.md)
    "@brand-yellow@": "#D6C841",
    "@brand-green@": "#7DCD85",
    "@brand-peach@": "#FFAC81",
    "@brand-orange@": "#FC814A",
    "@brand-blue-gray@": "#AAB9CF",
    "@brand-blue@": "#3D5A80",
    "@brand-charcoal@": "#293241",

    # Superfícies e Fundos
    "@bg-app@": "#f8fafc",
    "@bg-surface@": "#ffffff",
    "@bg-elevated@": "#f1f5f9",

    # Mapeamento Semântico Institucional
    "@text-primary@": "#293241",
    "@text-secondary@": "#3D5A80",
    "@text-muted@": "#64748b",
    "@primary@": "#3D5A80",
    "@primary-hover@": "#334d6d",
    "@primary-pressed@": "#293f59",
    "@primary-soft@": "#eef3f9",
    "@primary-border@": "#c7d5e5",
    "@navy@": "#293241",
    "@navy-hover@": "#1e2530",
    "@orange@": "#FC814A",
    "@orange-soft@": "#fff7ed",
    "@border-subtle@": "#aab9cf",
    "@border-hover@": "#8b9cb5",
    "@success@": "#7DCD85",
    "@success-soft@": "#f0fbf2",
    "@success-border@": "#b2e7b8",
    "@warning@": "#D6C841",
    "@warning-soft@": "#fefde8",
    "@warning-border@": "#f3e779",
    "@danger@": "#b42318",
    "@danger-soft@": "#fff1f0",
    "@danger-border@": "#f2c7c4",
    "@danger-hover@": "#ffe2df",
    "@focus-ring@": "#3D5A80",

    # Controles e Rolagem
    "@scroll-thumb@": "#cbd5e1",
    "@scroll-thumb-hover@": "#94a3b8",
    "@control-border@": "#7b8aa0",
    "@control-border-hover@": "#3d5a80",
}

def load_cgm_fonts() -> None:
    """Registra as famílias tipográficas institucionais oficiais da CGM-Rio no QFontDatabase."""
    count = 0
    if FONTS_DIR.exists():
        for font_file in FONTS_DIR.glob("**/*.ttf"):
            if font_file.name.lower() == "glyphlessfont.ttf":
                continue
            font_id = QFontDatabase.addApplicationFont(str(font_file))
            if font_id != -1:
                count += 1

    # Fallback para pasta externa legada caso nenhuma fonte de interface seja encontrada em FONTS_DIR
    if count == 0:
        font_root = PACK_CGM_DIR / "fontes"
        if font_root.exists():
            for font_file in font_root.glob("**/*.ttf"):
                font_id = QFontDatabase.addApplicationFont(str(font_file))
                if font_id != -1:
                    count += 1
        else:
            logger.warning(f"Diretório de fontes não encontrado: {FONTS_DIR} nem {font_root}")
            return

    logger.info(f"Tipografia CGM carregada com sucesso: {count} variações registradas.")

def load_stylesheet() -> str:
    """Carrega o QSS e resolve seus tokens de design para valores Qt."""
    qss_path = STYLES_DIR / "theme.qss"
    if qss_path.exists():
        try:
            with open(qss_path, "r", encoding="utf-8") as f:
                stylesheet = f.read()
                # Resolve tokens de design estáticos
                for token, value in DESIGN_TOKENS.items():
                    stylesheet = stylesheet.replace(token, value)
                # Resolve token dinâmico de caminho de ícones para o QSS (as_posix para compatibilidade Windows)
                stylesheet = stylesheet.replace("@icons-dir@", ICONS_DIR.as_posix())
                return stylesheet
        except Exception as e:
            logger.warning(f"Não foi possível carregar theme.qss: {e}")
    return ""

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
