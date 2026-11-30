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
Testes unitários automatizados para Tema Escuro (Dark Mode) e SettingsWorkspace.
Verifica chaveamento dinâmico de tokens QSS e navegação para a Central de Configurações.
"""
from src.ui.theme import get_theme_stylesheet, apply_theme, DARK_DESIGN_TOKENS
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


from src.core.job_controller import JobController


def test_apply_theme_runtime(qapp):
    orig_theme = settings.theme
    orig_ss = qapp.styleSheet()
    try:
        apply_theme("dark")
        assert "#13161c" in qapp.styleSheet()
        apply_theme("light")
        assert "#f4f6f9" in qapp.styleSheet()
    finally:
        settings.theme = orig_theme
        qapp.setStyleSheet(orig_ss)


def test_settings_workspace_components(qapp):
    orig_theme = settings.theme
    orig_ss = qapp.styleSheet()
    ws = SettingsWorkspace()
    try:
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
    finally:
        settings.theme = orig_theme
        settings.save()
        qapp.setStyleSheet(orig_ss)
        ws.close()


def test_main_window_navigates_to_settings(qapp):
    win = MainWindow()
    try:
        win._on_nav_view_changed("settings")
        assert win.center_workspace.stack.currentIndex() == 2
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_dark_mode_center_workspace_and_contrast(qapp):
    """Valida contraste do tema escuro no centro da aplicação."""
    assert DARK_DESIGN_TOKENS["@grafite@"] == "#f1f5f9"
    assert DARK_DESIGN_TOKENS["@navy@"] == "#f1f5f9"
    assert DARK_DESIGN_TOKENS["@bg-app@"] == "#13161c"
    assert DARK_DESIGN_TOKENS["@bg-surface@"] == "#1c202a"
    assert DARK_DESIGN_TOKENS["@bg-elevated@"] == "#242936"

    dark_ss = get_theme_stylesheet("dark")
    # Não deve existir background hardcoded branco no CenterWorkspace e Dropzone
    assert "QFrame#DropzoneCard, QFrame.BentoCard {\n    background-color: #ffffff;" not in dark_ss
    assert "QFrame#DropzoneBox, QFrame.DropzoneBox {\n    border: 2px dashed #475569;\n    border-radius: 8px;\n    background-color: #fafbfd;" not in dark_ss
    assert "QWidget#CenterWorkspace" in dark_ss


def test_settings_workspace_persists_all_local_controls_and_top_bar_offline_mode(qapp, tmp_path, monkeypatch):
    """
    Valida persistência de vlm_ctx_size, thinking_mode_default, tesseract_cmd_path,
    output_destination_mode e custom_output_dir via SettingsWorkspace._save_all_settings(),
    além do alias win.top_bar.set_offline_mode(False).
    """
    import pytesseract
    from PySide6.QtWidgets import QMessageBox
    from src.config.constants import resolve_tesseract_cmd
    from src.engines.local_ai_engine import VLMSession

    orig_pytess_cmd = pytesseract.pytesseract.tesseract_cmd
    orig_state = {
        "theme": settings.theme,
        "vlm_ctx_size": settings.vlm_ctx_size,
        "vlm_acceleration": settings.vlm_acceleration,
        "thinking_mode_default": settings.thinking_mode_default,
        "tesseract_cmd_path": settings.tesseract_cmd_path,
        "output_destination_mode": settings.output_destination_mode,
        "custom_output_dir": settings.custom_output_dir,
    }
    fake_tess = tmp_path / "tesseract.exe"
    fake_tess.write_bytes(b"MZ")
    out_dir = tmp_path / "lote_saida"
    out_dir.mkdir()

    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    try:
        ws = SettingsWorkspace()
        try:
            assert hasattr(ws, "combo_accel")
            assert hasattr(ws, "lbl_accel_status")
            assert ws.combo_accel.count() == 3
            assert ws.combo_accel.itemData(0) == "auto"
            assert ws.combo_accel.itemData(1) == "cpu"
            assert ws.combo_accel.itemData(2) == "gpu"
            assert "Hardware detectado:" in ws.lbl_accel_status.text()

            ws.combo_ctx.setCurrentIndex(2)  # 16384 tokens
            ws.combo_accel.setCurrentIndex(1)  # cpu
            assert settings.vlm_acceleration == "cpu"
            ws.chk_thinking_default.setChecked(False)
            ws.txt_tesseract.setText(str(fake_tess))
            ws.rb_dest_custom.setChecked(True)
            ws.txt_custom_out.setText(str(out_dir))

            ws._save_all_settings()
        finally:
            ws.close()

        assert settings.vlm_ctx_size == 16384
        assert settings.vlm_acceleration == "cpu"
        assert settings.thinking_mode_default is False
        assert settings.tesseract_cmd_path == str(fake_tess)
        assert settings.output_destination_mode == "custom_folder"
        assert settings.custom_output_dir == str(out_dir)

        assert resolve_tesseract_cmd() == str(fake_tess)
        vlm = VLMSession()
        assert vlm.n_ctx == 16384
        assert vlm.acceleration == "cpu"

        # Reabre SettingsWorkspace para garantir que os controles lêem os valores salvos
        ws2 = SettingsWorkspace()
        try:
            assert ws2.combo_ctx.currentData() == 16384
            assert ws2.combo_accel.currentData() == "cpu"
            assert ws2.chk_thinking_default.isChecked() is False
            assert ws2.txt_tesseract.text() == str(fake_tess)
            assert ws2.rb_dest_custom.isChecked() is True
            assert ws2.txt_custom_out.text() == str(out_dir)
        finally:
            ws2.close()

        # Valida AppTopBar.set_offline_mode
        win = MainWindow()
        try:
            win.top_bar.set_offline_mode(False)
            assert win.top_bar.offline_label.text() == "IA Externa Ativa"
            win.top_bar.set_offline_mode(True)
            assert win.top_bar.offline_label.text() == "100% Offline"
        finally:
            JobController.shutdown(wait_ms=1000)
            win.close()
    finally:
        pytesseract.pytesseract.tesseract_cmd = orig_pytess_cmd
        for k, v in orig_state.items():
            setattr(settings, k, v)
        settings.save()


def test_vlm_sampling_defaults_and_qss_tokens(qapp):
    """Valida valores padrão dos 7 campos de sampling em UserSettings e tokens QSS."""
    import pytest
    from src.config.constants import (
        VLM_DEFAULT_MIN_P,
        VLM_DEFAULT_PRESENCE_PENALTY,
        VLM_DEFAULT_REPEAT_PENALTY,
        VLM_DEFAULT_TEMPERATURE,
        VLM_DEFAULT_TOP_K,
        VLM_DEFAULT_TOP_P,
        VLM_DEFAULT_TYPICAL_P,
    )
    from src.config.settings import UserSettings

    fresh = UserSettings()
    assert fresh.vlm_temperature == pytest.approx(VLM_DEFAULT_TEMPERATURE)
    assert fresh.vlm_top_p == pytest.approx(VLM_DEFAULT_TOP_P)
    assert fresh.vlm_top_k == VLM_DEFAULT_TOP_K
    assert fresh.vlm_min_p == pytest.approx(VLM_DEFAULT_MIN_P)
    assert fresh.vlm_typical_p == pytest.approx(VLM_DEFAULT_TYPICAL_P)
    assert fresh.vlm_repeat_penalty == pytest.approx(VLM_DEFAULT_REPEAT_PENALTY)
    assert fresh.vlm_presence_penalty == pytest.approx(VLM_DEFAULT_PRESENCE_PENALTY)

    for theme_name in ("light", "dark"):
        ss = get_theme_stylesheet(theme_name)
        assert "QFrame#SettingsSamplingBox" in ss
        assert "@bg-elevated@" not in ss
        assert "@border-subtle@" not in ss


def test_settings_workspace_vlm_sampling_controls_and_persistence(qapp, monkeypatch):
    """
    Valida renderização, edição, botão 'Restaurar Padrões', persistência em
    SettingsWorkspace._save_all_settings(), recarga ao reabrir e propagação para VLMSession.
    """
    import pytest
    from PySide6.QtWidgets import QMessageBox
    from src.config.constants import (
        VLM_DEFAULT_MIN_P,
        VLM_DEFAULT_PRESENCE_PENALTY,
        VLM_DEFAULT_REPEAT_PENALTY,
        VLM_DEFAULT_TEMPERATURE,
        VLM_DEFAULT_TOP_K,
        VLM_DEFAULT_TOP_P,
        VLM_DEFAULT_TYPICAL_P,
    )
    from src.engines.local_ai_engine import VLMSession

    sampling_keys = (
        "vlm_temperature",
        "vlm_top_p",
        "vlm_top_k",
        "vlm_min_p",
        "vlm_typical_p",
        "vlm_repeat_penalty",
        "vlm_presence_penalty",
    )
    orig_state = {k: getattr(settings, k) for k in sampling_keys}
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    try:
        # Garante estado inicial padrão para validar renderização
        settings.vlm_temperature = VLM_DEFAULT_TEMPERATURE
        settings.vlm_top_p = VLM_DEFAULT_TOP_P
        settings.vlm_top_k = VLM_DEFAULT_TOP_K
        settings.vlm_min_p = VLM_DEFAULT_MIN_P
        settings.vlm_typical_p = VLM_DEFAULT_TYPICAL_P
        settings.vlm_repeat_penalty = VLM_DEFAULT_REPEAT_PENALTY
        settings.vlm_presence_penalty = VLM_DEFAULT_PRESENCE_PENALTY

        ws = SettingsWorkspace()
        try:
            assert hasattr(ws, "btn_reset_sampling")
            assert ws.spin_vlm_temperature.value() == pytest.approx(VLM_DEFAULT_TEMPERATURE)
            assert ws.spin_vlm_top_p.value() == pytest.approx(VLM_DEFAULT_TOP_P)
            assert ws.spin_vlm_top_k.value() == VLM_DEFAULT_TOP_K
            assert ws.spin_vlm_min_p.value() == pytest.approx(VLM_DEFAULT_MIN_P)
            assert ws.spin_vlm_typical_p.value() == pytest.approx(VLM_DEFAULT_TYPICAL_P)
            assert ws.spin_vlm_repeat_penalty.value() == pytest.approx(VLM_DEFAULT_REPEAT_PENALTY)
            assert ws.spin_vlm_presence_penalty.value() == pytest.approx(VLM_DEFAULT_PRESENCE_PENALTY)

            # Edita os 7 controles e valida o botão "Restaurar Padrões"
            ws.spin_vlm_temperature.setValue(0.35)
            ws.spin_vlm_top_p.setValue(0.85)
            ws.spin_vlm_top_k.setValue(40)
            ws.spin_vlm_min_p.setValue(0.08)
            ws.spin_vlm_typical_p.setValue(0.95)
            ws.spin_vlm_repeat_penalty.setValue(1.15)
            ws.spin_vlm_presence_penalty.setValue(0.45)

            ws.btn_reset_sampling.click()
            assert ws.spin_vlm_temperature.value() == pytest.approx(VLM_DEFAULT_TEMPERATURE)
            assert ws.spin_vlm_top_p.value() == pytest.approx(VLM_DEFAULT_TOP_P)
            assert ws.spin_vlm_top_k.value() == VLM_DEFAULT_TOP_K
            assert ws.spin_vlm_min_p.value() == pytest.approx(VLM_DEFAULT_MIN_P)
            assert ws.spin_vlm_typical_p.value() == pytest.approx(VLM_DEFAULT_TYPICAL_P)
            assert ws.spin_vlm_repeat_penalty.value() == pytest.approx(VLM_DEFAULT_REPEAT_PENALTY)
            assert ws.spin_vlm_presence_penalty.value() == pytest.approx(VLM_DEFAULT_PRESENCE_PENALTY)

            # Edita novamente e persiste via _save_all_settings()
            ws.spin_vlm_temperature.setValue(0.35)
            ws.spin_vlm_top_p.setValue(0.85)
            ws.spin_vlm_top_k.setValue(40)
            ws.spin_vlm_min_p.setValue(0.08)
            ws.spin_vlm_typical_p.setValue(0.95)
            ws.spin_vlm_repeat_penalty.setValue(1.15)
            ws.spin_vlm_presence_penalty.setValue(0.45)

            ws._save_all_settings()
        finally:
            ws.close()

        assert settings.vlm_temperature == pytest.approx(0.35)
        assert settings.vlm_top_p == pytest.approx(0.85)
        assert settings.vlm_top_k == 40
        assert settings.vlm_min_p == pytest.approx(0.08)
        assert settings.vlm_typical_p == pytest.approx(0.95)
        assert settings.vlm_repeat_penalty == pytest.approx(1.15)
        assert settings.vlm_presence_penalty == pytest.approx(0.45)

        # Reabre SettingsWorkspace e confirma recarga dos valores salvos
        ws2 = SettingsWorkspace()
        try:
            assert ws2.spin_vlm_temperature.value() == pytest.approx(0.35)
            assert ws2.spin_vlm_top_p.value() == pytest.approx(0.85)
            assert ws2.spin_vlm_top_k.value() == 40
            assert ws2.spin_vlm_min_p.value() == pytest.approx(0.08)
            assert ws2.spin_vlm_typical_p.value() == pytest.approx(0.95)
            assert ws2.spin_vlm_repeat_penalty.value() == pytest.approx(1.15)
            assert ws2.spin_vlm_presence_penalty.value() == pytest.approx(0.45)
        finally:
            ws2.close()

        # Valida propagação para VLMSession
        vlm = VLMSession()
        assert vlm.temperature == pytest.approx(0.35)
        assert vlm.top_p == pytest.approx(0.85)
        assert vlm.top_k == 40
        assert vlm.min_p == pytest.approx(0.08)
        assert vlm.typical_p == pytest.approx(0.95)
        assert vlm.repeat_penalty == pytest.approx(1.15)
        assert vlm.presence_penalty == pytest.approx(0.45)
    finally:
        for k, v in orig_state.items():
            setattr(settings, k, v)
        settings.save()
