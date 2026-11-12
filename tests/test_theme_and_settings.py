"""
Testes unitários automatizados para Tema Escuro (Dark Mode) e SettingsWorkspace.
Verifica chaveamento dinâmico de tokens QSS e navegação para a Central de Configurações.
"""
import pytest
from PySide6.QtWidgets import QApplication

from src.ui.theme import get_theme_stylesheet, apply_theme, DESIGN_TOKENS, DARK_DESIGN_TOKENS
from src.ui.components.settings_workspace import SettingsWorkspace
from src.ui.main_window import MainWindow
from src.config.settings import settings


def test_theme_stylesheets_tokens(qapp):
    light_ss = get_theme_stylesheet("light")
    dark_ss = get_theme_stylesheet("dark")

    assert light_ss != ""
    assert dark_ss != ""
    assert "@icons-dir@" not in light_ss
    assert "@icons-dir@" not in dark_ss

    # Dark mode deve conter tons de fundo escuro
    assert "#13161c" in dark_ss or "#1c202a" in dark_ss


def test_apply_theme_runtime(qapp):
    apply_theme("dark")
    assert settings is not None
    apply_theme("light")


def test_settings_workspace_components(qapp):
    ws = SettingsWorkspace()
    assert ws.rb_light is not None
    assert ws.rb_dark is not None
    assert ws.txt_api_url is not None
    assert ws.combo_default_model is not None
    assert ws.txt_custom_out is not None

    # Testa alternância de tema na UI
    ws.rb_dark.setChecked(True)
    assert settings.theme == "dark"
    ws.rb_light.setChecked(True)
    assert settings.theme == "light"


def test_main_window_navigates_to_settings(qapp):
    win = MainWindow()
    win._on_nav_view_changed("settings")
    assert win.center_workspace.stack.currentIndex() == 2
    win.close()
