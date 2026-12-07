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
Central de Configurações Locais e Governança do AuditPDF (SettingsWorkspace).
Interface Modular Bento com 5 seções funcionais:
1. Aparência e Tema (Claro / Escuro)
2. Inteligência Artificial & Conexão Externa (Segurança & Chaves)
3. Parâmetros dos Modelos Locais (VLM / Tesseract)
4. Lotes e Destino de Arquivos de Saída
5. Privacidade e Limpeza de Dados Locais (LGPD)

Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.config.constants import (
    APP_NAME,
    APP_VERSION,
    MODELS_DIR,
    VLM_DEFAULT_MIN_P,
    VLM_DEFAULT_PRESENCE_PENALTY,
    VLM_DEFAULT_REPEAT_PENALTY,
    VLM_DEFAULT_TEMPERATURE,
    VLM_DEFAULT_THINKING_TEMPERATURE,
    VLM_DEFAULT_TOP_K,
    VLM_DEFAULT_TOP_P,
    VLM_DEFAULT_TYPICAL_P,
    get_available_vlm_models,
    resolve_tesseract_cmd,
)
from src.config.secrets import delete_api_key, get_api_key, set_api_key
from src.config.settings import settings
from src.core.checkpoint_manager import JOBS_DIR
from src.core.job_controller import JobController
from src.engines.providers.api_provider import (
    DEFAULT_ENDPOINTS,
    DEFAULT_MODELS,
    ExternalAPIProvider,
    normalize_model_name,
    sanitize_error_message,
    validate_external_url,
)
from src.ui.components.external_ai_consent import ExternalAIConsentModal, clear_session_consent
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import apply_theme, get_theme_tokens, get_token

logger = logging.getLogger("AuditPDF.SettingsWorkspace")


class SettingsWorkspace(QWidget):
    """Visualizador central Bento para configurações gerais do aplicativo."""
    theme_changed = Signal(str)
    settings_saved = Signal()
    view_history_requested = Signal()
    recent_files_cleared = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SettingsWorkspace")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(20, 20, 20, 20)
        outer_layout.setSpacing(16)
        outer_layout.setAlignment(Qt.AlignHCenter)

        # Cabeçalho da Seção de Configurações
        header_box = QFrame(self)
        header_box.setObjectName("SettingsHeader")
        header_box.setMaximumWidth(680)
        header_layout = QHBoxLayout(header_box)
        header_layout.setContentsMargins(0, 0, 0, 10)

        title_col = QVBoxLayout()
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        self._header_icon_lbl = QLabel(header_box)
        self._header_icon_lbl.setFixedSize(20, 20)
        self._header_icon_lbl.setAlignment(Qt.AlignCenter)
        title_row.addWidget(self._header_icon_lbl)
        title_lbl = QLabel(f"Configurações Locais — {APP_NAME} v{APP_VERSION}", header_box)
        title_lbl.setObjectName("SettingsTitleLabel")
        title_row.addWidget(title_lbl)
        title_row.addStretch()
        title_col.addLayout(title_row)
        subtitle_lbl = QLabel("Preferências de estação de trabalho, parâmetros de IA e governança de dados", header_box)
        subtitle_lbl.setObjectName("SettingsSubtitleLabel")
        title_col.addWidget(subtitle_lbl)
        header_layout.addLayout(title_col)
        header_layout.addStretch()

        btn_save = QPushButton(" Salvar Configurações", header_box)
        btn_save.setObjectName("BtnSaveSettings")
        btn_save.setIcon(IconProvider.get_icon("check-white", color=get_token("@on-primary@"), size=14))
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self._save_all_settings)
        header_layout.addWidget(btn_save)

        outer_layout.addWidget(header_box)

        # Área de Rolagem para os Cards Bento
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setObjectName("SettingsScrollArea")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setAlignment(Qt.AlignHCenter)
        scroll.setMaximumWidth(680)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll = scroll

        content_widget = QWidget()
        content_widget.setObjectName("SettingsContentWidget")
        content_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        content_widget.setMaximumWidth(680)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 10, 20)
        content_layout.setSpacing(14)

        # 1. Card Bento: Aparência e Tema
        content_layout.addWidget(self._build_appearance_card())

        # 2. Card Bento: Inteligência Artificial e API Externa
        content_layout.addWidget(self._build_ai_connection_card())

        # 3. Card Bento: Parâmetros dos Modelos Locais
        content_layout.addWidget(self._build_local_models_card())

        # 4. Card Bento: Lote e Destino de Exportação
        content_layout.addWidget(self._build_batch_export_card())

        # 5. Card Bento: Privacidade e Limpeza de Dados (LGPD)
        content_layout.addWidget(self._build_privacy_card())

        scroll.setWidget(content_widget)
        outer_layout.addWidget(scroll)
        self.update_theme_icons(getattr(settings, "theme", "light"))

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza os ícones vetoriais de cards e botões conforme o tema ativo."""
        tokens = get_theme_tokens(theme_name)
        accent = tokens["@accent-info@"]
        fg = tokens["@text-primary@"]
        danger = tokens["@danger-text@"]
        if hasattr(self, "_header_icon_lbl"):
            self._header_icon_lbl.setPixmap(IconProvider.get_pixmap("sliders", color=accent, size=18))
        for icon_lbl, icon_name in getattr(self, "_bento_card_icons", []):
            icon_lbl.setPixmap(IconProvider.get_pixmap(icon_name, color=accent, size=18))
        if hasattr(self, "btn_reload_models"):
            self.btn_reload_models.setIcon(IconProvider.get_icon("rotate-cw", color=fg, size=14))
        if hasattr(self, "btn_open_models_dir"):
            self.btn_open_models_dir.setIcon(IconProvider.get_icon("folder-open", color=fg, size=14))
        if hasattr(self, "btn_clear_temp"):
            self.btn_clear_temp.setIcon(IconProvider.get_icon("trash-2", color=danger, size=14))
        if hasattr(self, "btn_clear_recents"):
            self.btn_clear_recents.setIcon(IconProvider.get_icon("trash-2", color=fg, size=14))
        if hasattr(self, "btn_view_logs"):
            self.btn_view_logs.setIcon(IconProvider.get_icon("file-text", color=accent, size=14))

    def _create_bento_box(self, title: str, icon_name: str) -> tuple[QFrame, QVBoxLayout]:
        """Cria container Bento Card padrão."""
        box = QFrame()
        box.setObjectName("SettingsBentoCard")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        icon_lbl = QLabel(box)
        if not hasattr(self, "_bento_card_icons"):
            self._bento_card_icons: list[tuple[QLabel, str]] = []
        self._bento_card_icons.append((icon_lbl, icon_name))
        accent = get_token("@accent-info@")
        icon_lbl.setPixmap(IconProvider.get_pixmap(icon_name, color=accent, size=18))
        lbl = QLabel(title, box)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setProperty("class", "SettingsCardTitle")
        header.addWidget(icon_lbl)
        header.addWidget(lbl)
        header.addStretch()
        layout.addLayout(header)

        return box, layout

    def _build_appearance_card(self) -> QWidget:
        card, layout = self._create_bento_box("Aparência e Interface", "sliders")

        theme_layout = QHBoxLayout()
        theme_layout.addWidget(QLabel("Tema Visual da Aplicação:", card))

        self.theme_group = QButtonGroup(card)
        self.rb_light = QRadioButton(" Claro (Padrão CGM)", card)
        self.rb_dark = QRadioButton(" Escuro (Dark Mode)", card)
        self.theme_group.addButton(self.rb_light)
        self.theme_group.addButton(self.rb_dark)

        current_theme = getattr(settings, "theme", "light")
        if current_theme == "dark":
            self.rb_dark.setChecked(True)
        else:
            self.rb_light.setChecked(True)

        self.rb_light.toggled.connect(lambda c: self._on_theme_toggled("light") if c else None)
        self.rb_dark.toggled.connect(lambda c: self._on_theme_toggled("dark") if c else None)

        theme_layout.addWidget(self.rb_light)
        theme_layout.addWidget(self.rb_dark)
        theme_layout.addStretch()
        layout.addLayout(theme_layout)

        return card

    def _build_ai_connection_card(self) -> QWidget:
        card, layout = self._create_bento_box("Inteligência Artificial e Conexão Externa", "bot")

        # Seleção de Provedor
        prov_layout = QVBoxLayout()
        prov_layout.setSpacing(4)
        prov_layout.addWidget(QLabel("Motor Preferencial:", card))
        self.rb_mode_local = QRadioButton(" IA Local (100% Offline — Seguro)", card)
        self.rb_mode_api = QRadioButton(" API Externa (Nuvem / Servidor Remoto)", card)
        self.ai_mode_group = QButtonGroup(card)
        self.ai_mode_group.addButton(self.rb_mode_local)
        self.ai_mode_group.addButton(self.rb_mode_api)

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        current_engine = "local" if is_locked else getattr(settings, "ai_engine_type", "local")
        if current_engine == "api":
            self.rb_mode_api.setChecked(True)
        else:
            self.rb_mode_local.setChecked(True)

        prov_layout.addWidget(self.rb_mode_local)
        prov_layout.addWidget(self.rb_mode_api)
        layout.addLayout(prov_layout)

        # Campos de API (Habilitados dinamicamente)
        api_form = QFrame(card)
        api_form.setObjectName("SettingsApiFormBox")
        self.api_form = api_form
        api_layout = QVBoxLayout(api_form)

        # 1. Seletor de Ecossistema / Provedor
        provider_row = QHBoxLayout()
        provider_row.addWidget(QLabel("Provedor de Nuvem:", api_form))
        self.combo_api_provider = QComboBox(api_form)
        self.combo_api_provider.addItem("Google Gemini (Recomendado)", "gemini")
        self.combo_api_provider.addItem("OpenAI (GPT-4o)", "openai")
        self.combo_api_provider.addItem("Anthropic (Claude 3.5)", "anthropic")
        self.combo_api_provider.addItem("Ollama Local (vLLM)", "ollama")
        self.combo_api_provider.addItem("Personalizado / Compatível OpenAI", "custom")

        # Define valor salvo
        saved_provider = getattr(settings, "api_provider_type", "gemini")
        for idx in range(self.combo_api_provider.count()):
            if self.combo_api_provider.itemData(idx) == saved_provider:
                self.combo_api_provider.setCurrentIndex(idx)
                break
        provider_row.addWidget(self.combo_api_provider)
        api_layout.addLayout(provider_row)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("URL Base da API:", api_form))
        saved_url = getattr(settings, "api_base_url", "https://generativelanguage.googleapis.com")
        self.txt_api_url = QLineEdit(saved_url, api_form)
        url_row.addWidget(self.txt_api_url)
        api_layout.addLayout(url_row)

        model_row = QHBoxLayout()
        model_row.setSpacing(6)
        model_row.addWidget(QLabel("Modelo de IA:", api_form))
        saved_model = normalize_model_name(
            saved_provider,
            getattr(settings, "api_model_name", "gemini-2.5-flash"),
        )
        self.combo_api_model = QComboBox(api_form)
        self.combo_api_model.setEditable(True)
        self.combo_api_model.setInsertPolicy(QComboBox.NoInsert)
        self.combo_api_model.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.txt_api_model = self.combo_api_model.lineEdit()
        self._populate_api_model_combo(
            getattr(settings, "api_detected_models", []),
            saved_model,
        )
        model_row.addWidget(self.combo_api_model, 1)

        self.btn_detect_models = QPushButton(" Auto-Detectar", api_form)
        self.btn_detect_models.setCursor(Qt.PointingHandCursor)
        self.btn_detect_models.setToolTip("Consulta a API com a chave informada e lista os modelos disponíveis")
        self.btn_detect_models.clicked.connect(self._detect_api_models)
        model_row.addWidget(self.btn_detect_models)
        api_layout.addLayout(model_row)

        key_layout = QVBoxLayout()
        key_layout.setSpacing(4)
        key_lbl = QLabel("Chave de API:", api_form)
        key_layout.addWidget(key_lbl)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.txt_api_key = QLineEdit(api_form)
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Armazenada com segurança no Windows Credential Manager")
        saved_key = get_api_key(f"api_key_{saved_provider}") or ""
        if saved_key:
            self.txt_api_key.setText(saved_key)
        key_row.addWidget(self.txt_api_key, 1)

        self.btn_test_conn = QPushButton(" Testar Conexão", api_form)
        self.btn_test_conn.setCursor(Qt.PointingHandCursor)
        self.btn_test_conn.clicked.connect(self._test_api_connection)
        key_row.addWidget(self.btn_test_conn)
        key_layout.addLayout(key_row)
        api_layout.addLayout(key_layout)

        layout.addWidget(api_form)

        # Alterna visibilidade conforme o modo
        api_form.setEnabled(self.rb_mode_api.isChecked() and not is_locked)
        self.combo_api_provider.currentIndexChanged.connect(self._on_provider_changed)

        # Trava institucional
        self.chk_offline_lock = QCheckBox("Travar modo 100% Offline (Oculta e desativa qualquer saída para a nuvem)", card)
        self.chk_offline_lock.setChecked(is_locked)
        self._apply_offline_lock_ui(is_locked)
        self.chk_offline_lock.toggled.connect(self._on_offline_lock_toggled)
        self.rb_mode_api.toggled.connect(self._on_ai_mode_toggled)
        layout.addWidget(self.chk_offline_lock)

        return card

    def _apply_offline_lock_ui(self, locked: bool) -> None:
        """Aplica visualmente o bloqueio estrito 100% Offline nos controles de API externa."""
        if locked:
            self.rb_mode_local.blockSignals(True)
            self.rb_mode_api.blockSignals(True)
            self.rb_mode_local.setChecked(True)
            self.rb_mode_api.blockSignals(False)
            self.rb_mode_local.blockSignals(False)
            self.rb_mode_api.setEnabled(False)
            self.rb_mode_api.setVisible(False)
            if hasattr(self, "api_form"):
                self.api_form.setEnabled(False)
                self.api_form.setVisible(False)
        else:
            self.rb_mode_api.setVisible(True)
            self.rb_mode_api.setEnabled(True)
            if hasattr(self, "api_form"):
                self.api_form.setVisible(True)
                self.api_form.setEnabled(self.rb_mode_api.isChecked())

    def _on_ai_mode_toggled(self, checked: bool) -> None:
        """Alterna o formulário de API externa e sincroniza o motor preferencial."""
        is_locked = self.chk_offline_lock.isChecked() if hasattr(self, "chk_offline_lock") else True
        is_api = bool(checked and not is_locked)
        if hasattr(self, "api_form"):
            self.api_form.setEnabled(is_api)
        settings.ai_engine_type = "api" if is_api else "local"
        settings.save()
        self.settings_saved.emit()

    def _on_offline_lock_toggled(self, checked: bool) -> None:
        """Trava ou destrava imediatamente o modo 100% Offline e sincroniza a aplicação."""
        self._apply_offline_lock_ui(checked)
        settings.strict_offline_lock = bool(checked)
        if checked:
            settings.ai_engine_type = "local"
            clear_session_consent()
        settings.save()
        self.settings_saved.emit()

    def _on_provider_changed(self, index: int) -> None:
        """Atualiza URL, modelo e chave ao alternar o provedor de IA externa."""
        provider = self.combo_api_provider.currentData()
        if provider in DEFAULT_ENDPOINTS:
            self.txt_api_url.setText(DEFAULT_ENDPOINTS[provider])
            self._populate_api_model_combo([], DEFAULT_MODELS.get(provider, ""))
            key = get_api_key(f"api_key_{provider}") or ""
            self.txt_api_key.setText(key)

    def _populate_api_model_combo(self, models: list[str], selected_model: str) -> None:
        """Popula o combo editável de modelos sem disparar eventos espúrios."""
        self.combo_api_model.blockSignals(True)
        self.combo_api_model.clear()
        seen = []
        for m in ([selected_model] + list(models or [])):
            clean_m = (m or "").strip()
            if clean_m and clean_m not in seen:
                seen.append(clean_m)
                self.combo_api_model.addItem(clean_m, clean_m)
        if selected_model:
            idx = self.combo_api_model.findText(selected_model)
            if idx >= 0:
                self.combo_api_model.setCurrentIndex(idx)
            self.txt_api_model.setText(selected_model)
        self.combo_api_model.blockSignals(False)

    def _detect_api_models(self) -> None:
        """Consulta a API externa para auto-detectar os modelos disponíveis para a chave."""
        if bool(getattr(settings, "strict_offline_lock", True)) or (
            hasattr(self, "chk_offline_lock") and self.chk_offline_lock.isChecked()
        ):
            QMessageBox.warning(
                self,
                "Modo 100% Offline Ativo",
                "Desative a trava de modo 100% Offline antes de consultar provedores externos.",
            )
            return

        url = self.txt_api_url.text().strip()
        key = self.txt_api_key.text().strip()
        provider = self.combo_api_provider.currentData() or "gemini"
        if not key and provider != "ollama":
            QMessageBox.warning(self, "Aviso", f"Informe a chave de API para detectar modelos de {provider.upper()}.")
            return
        resolved_url = url or DEFAULT_ENDPOINTS.get(provider, "https://generativelanguage.googleapis.com")
        if not ExternalAIConsentModal.request_consent_if_needed(
            self,
            target_url=resolved_url,
            model_name="auto-detect",
            provider_type=provider,
            purpose="connection_test",
        ):
            return
        try:
            from src.core.job_controller import run_in_background_responsive

            def _fetch_models():
                prov_local = ExternalAPIProvider(
                    base_url=url or None,
                    model="auto",
                    api_key=key,
                    provider_type=provider,
                    timeout_seconds=15,
                )
                best_local = prov_local.auto_detect_model(force=True, probe=True)
                detected_local = prov_local.detected_models or prov_local.list_available_models()
                return prov_local, best_local, detected_local

            disable_list = [
                getattr(self, "btn_detect_models", None),
                getattr(self, "btn_test_conn", None),
            ]
            res_tuple = run_in_background_responsive(
                _fetch_models, parent=self, disable_widgets=disable_list
            )
            if not res_tuple:
                return
            prov, best, detected = res_tuple
            if best and detected:
                self._populate_api_model_combo(detected, best)
                settings.api_provider_type = provider
                if url:
                    settings.api_base_url = url
                settings.api_model_name = best
                settings.api_detected_models = detected
                settings.save()
                self.settings_saved.emit()
                skipped_note = ""
                skipped_list = [k for k in prov.skipped_models if k.lower() != best.lower()]
                if skipped_list:
                    skipped_names = ", ".join(skipped_list[:4])
                    skipped_note = (
                        f"\n\n⚠️ Ignorados por quota/alta demanda no momento: {skipped_names}"
                    )
                QMessageBox.information(
                    self,
                    "Modelos Detectados",
                    f"✅ {len(detected)} modelo(s) disponível(is) para esta chave de API.\n\n"
                    f"Melhor modelo operacional selecionado automaticamente: {best}"
                    f"{skipped_note}",
                )
            elif best:
                self._populate_api_model_combo([best], best)
                settings.api_provider_type = provider
                if url:
                    settings.api_base_url = url
                settings.api_model_name = best
                settings.api_detected_models = [best]
                settings.save()
                self.settings_saved.emit()
                QMessageBox.information(
                    self,
                    "Modelo Detectado",
                    f"✅ Melhor modelo operacional selecionado automaticamente: {best}",
                )
            elif detected:
                skipped_lower = {k.lower() for k in prov.skipped_models}
                non_skipped = [m for m in detected if m.lower() not in skipped_lower]
                fallback_model = (
                    (non_skipped[0] if non_skipped else None)
                    or prov._select_best_model(detected)
                    or detected[0]
                )
                self._populate_api_model_combo(detected, fallback_model)
                settings.api_provider_type = provider
                if url:
                    settings.api_base_url = url
                settings.api_model_name = fallback_model
                settings.api_detected_models = detected
                settings.save()
                self.settings_saved.emit()
                skipped_names = ", ".join(list(prov.skipped_models.keys())[:4]) if prov.skipped_models else "nenhum"
                QMessageBox.warning(
                    self,
                    "Modelos com Quota/Demanda Limitada",
                    f"⚠️ {len(detected)} modelo(s) listado(s), porém os modelos testados "
                    f"({skipped_names}) estão temporariamente indisponíveis por quota, alta demanda ou timeout.\n\n"
                    f"Modelo selecionado como fallback: {fallback_model}",
                )
            else:
                QMessageBox.warning(
                    self,
                    "Nenhum Modelo Detectado",
                    "A API respondeu, mas não retornou modelos compatíveis para listagem automática.",
                )
        except InterruptedError:
            return
        except Exception as ex:
            safe_err = sanitize_error_message(str(ex), key)
            QMessageBox.warning(self, "Falha na Detecção", f"Não foi possível consultar os modelos na API:\n{safe_err}")

    def _build_local_models_card(self) -> QWidget:
        card, layout = self._create_bento_box("Parâmetros dos Modelos Locais (VLM / OCR)", "sliders")

        # Seleção de modelo VLM descoberto automaticamente
        model_layout = QVBoxLayout()
        model_layout.setSpacing(6)
        model_layout.addWidget(QLabel("Modelo VLM Padrão:", card))
        self.combo_default_model = QComboBox(card)
        self.combo_default_model.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.combo_default_model.setToolTip(
            "Recomendação de uso: Qwen3.5-4B para OCR Inteligente e NuExtract3 para Transcrição com IA "
            "(especialmente com Thinking Mode). Qualquer modelo pode ser usado em ambas as ferramentas."
        )
        self._populate_default_model_combo(getattr(settings, "selected_model_path", "") or "")
        model_layout.addWidget(self.combo_default_model)

        models_btn_row = QHBoxLayout()
        models_btn_row.setSpacing(6)
        self.btn_reload_models = QPushButton(" Atualizar Pasta models/", card)
        self.btn_reload_models.setCursor(Qt.PointingHandCursor)
        self.btn_reload_models.clicked.connect(self._reload_models_list)
        models_btn_row.addWidget(self.btn_reload_models, 1)

        self.btn_open_models_dir = QPushButton(" Abrir Pasta de Modelos", card)
        self.btn_open_models_dir.setCursor(Qt.PointingHandCursor)
        self.btn_open_models_dir.setToolTip("Abre a pasta local onde os modelos VLM (.gguf) são armazenados")
        self.btn_open_models_dir.clicked.connect(self._open_models_directory)
        models_btn_row.addWidget(self.btn_open_models_dir)
        model_layout.addLayout(models_btn_row)
        layout.addLayout(model_layout)

        # Contexto e Thinking Mode
        param_layout = QVBoxLayout()
        param_layout.setSpacing(6)

        ctx_row = QHBoxLayout()
        ctx_row.addWidget(QLabel("Janela de Contexto:", card))
        self.combo_ctx = QComboBox(card)
        self.combo_ctx.addItem("4.096 tokens", 4096)
        self.combo_ctx.addItem("8.192 tokens (Recomendado)", 8192)
        self.combo_ctx.addItem("16.384 tokens", 16384)
        saved_ctx = int(getattr(settings, "vlm_ctx_size", 8192) or 8192)
        ctx_idx = self.combo_ctx.findData(saved_ctx)
        self.combo_ctx.setCurrentIndex(ctx_idx if ctx_idx >= 0 else 1)
        ctx_row.addWidget(self.combo_ctx)
        ctx_row.addStretch()
        param_layout.addLayout(ctx_row)

        # Aceleração de Hardware (Automático GPU/CPU, Somente CPU, Priorizar GPU)
        accel_row = QHBoxLayout()
        accel_row.addWidget(QLabel("Aceleração de Hardware (VLM):", card))
        self.combo_accel = QComboBox(card)
        self.combo_accel.setObjectName("ComboVlmAcceleration")
        self.combo_accel.addItem("Automático (GPU se disponível, senão CPU)", "auto")
        self.combo_accel.addItem("Somente CPU", "cpu")
        self.combo_accel.addItem("Priorizar GPU (Vulkan / CUDA)", "gpu")
        self.combo_vlm_acceleration = self.combo_accel

        saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        accel_idx = self.combo_accel.findData(saved_accel)
        self.combo_accel.setCurrentIndex(accel_idx if accel_idx >= 0 else 0)
        accel_row.addWidget(self.combo_accel)
        accel_row.addStretch()
        param_layout.addLayout(accel_row)

        self.lbl_accel_status = QLabel("Detectando hardware disponível...", card)
        self.lbl_accel_status.setObjectName("LblAccelStatus")
        self.lbl_accel_status.setProperty("class", "CatalogueSubtitle")
        self.lbl_accel_status.setWordWrap(True)
        param_layout.addWidget(self.lbl_accel_status)
        self._update_accel_status_label()
        self.combo_accel.currentIndexChanged.connect(self._on_accel_changed)
        self.combo_ctx.currentIndexChanged.connect(lambda _idx: self._update_accel_status_label())

        self.chk_thinking_default = QCheckBox(
            "Thinking Mode ativo na Transcrição com IA por padrão (recomendado no NuExtract3)", card
        )
        self.chk_thinking_default.setToolTip(
            "Habilita o Modo de Raciocínio (temp=0.6) por padrão na Transcrição com IA para modelos NuExtract3.\n"
            "Em modelos Qwen3.5, o Thinking Mode permanece desmarcado automaticamente na Transcrição para evitar cortes em páginas longas."
        )
        self.chk_thinking_default.setChecked(bool(getattr(settings, "thinking_mode_default", True)))
        param_layout.addWidget(self.chk_thinking_default)
        layout.addLayout(param_layout)

        # Parâmetros Avançados de Amostragem (Sampling — VLM Local)
        sampling_box = QFrame(card)
        sampling_box.setObjectName("SettingsSamplingBox")
        self.sampling_box = sampling_box
        sampling_layout = QVBoxLayout(sampling_box)
        sampling_layout.setContentsMargins(10, 10, 10, 10)
        sampling_layout.setSpacing(8)

        sampling_header = QHBoxLayout()
        sampling_title = QLabel("Parâmetros Avançados de Amostragem (Sampling — VLM Local)", sampling_box)
        sampling_title.setObjectName("SettingsSamplingTitle")
        sampling_header.addWidget(sampling_title)
        sampling_header.addStretch()

        self.btn_reset_sampling = QPushButton("Restaurar Padrões", sampling_box)
        self.btn_reset_sampling.setObjectName("BtnResetSampling")
        self.btn_reset_sampling.setCursor(Qt.PointingHandCursor)
        self.btn_reset_sampling.setToolTip(
            "Restaura os valores recomendados de amostragem para OCR e transcrição local"
        )
        self.btn_reset_sampling.clicked.connect(self._reset_vlm_sampling_defaults)
        sampling_header.addWidget(self.btn_reset_sampling)
        sampling_layout.addLayout(sampling_header)

        sampling_grid = QGridLayout()
        sampling_grid.setHorizontalSpacing(12)
        sampling_grid.setVerticalSpacing(6)

        def _make_double_spin(
            min_val: float, max_val: float, step: float, attr_name: str, default_val: float, tooltip: str
        ) -> QDoubleSpinBox:
            spin = QDoubleSpinBox(sampling_box)
            spin.setDecimals(2)
            spin.setRange(min_val, max_val)
            spin.setSingleStep(step)
            raw = getattr(settings, attr_name, default_val)
            spin.setValue(float(default_val if raw is None else raw))
            spin.setToolTip(tooltip)
            return spin

        def _make_int_spin(
            min_val: int, max_val: int, step: int, attr_name: str, default_val: int, tooltip: str
        ) -> QSpinBox:
            spin = QSpinBox(sampling_box)
            spin.setRange(min_val, max_val)
            spin.setSingleStep(step)
            raw = getattr(settings, attr_name, default_val)
            spin.setValue(int(default_val if raw is None else raw))
            spin.setToolTip(tooltip)
            return spin

        self.spin_vlm_temperature = _make_double_spin(
            0.0, 2.0, 0.05, "vlm_temperature", VLM_DEFAULT_TEMPERATURE,
            "Temperatura de amostragem (0.00 = mais determinístico; 0.10 = recomendado para OCR).",
        )
        self.spin_vlm_top_p = _make_double_spin(
            0.0, 1.0, 0.05, "vlm_top_p", VLM_DEFAULT_TOP_P,
            "Nucleus sampling (top_p): soma de probabilidade dos tokens candidatos (padrão: 0.90).",
        )
        self.spin_vlm_top_k = _make_int_spin(
            0, 500, 1, "vlm_top_k", VLM_DEFAULT_TOP_K,
            "Limite top_k de tokens candidatos por passo (0 = desativado; padrão: 20).",
        )
        self.spin_vlm_min_p = _make_double_spin(
            0.0, 1.0, 0.01, "vlm_min_p", VLM_DEFAULT_MIN_P,
            "Corte proporcional min_p relativo ao token mais provável (padrão: 0.05).",
        )
        self.spin_vlm_typical_p = _make_double_spin(
            0.0, 1.0, 0.05, "vlm_typical_p", VLM_DEFAULT_TYPICAL_P,
            "Amostragem localmente típica (1.00 = desativada; padrão recomendado).",
        )
        self.spin_vlm_repeat_penalty = _make_double_spin(
            0.5, 2.0, 0.05, "vlm_repeat_penalty", VLM_DEFAULT_REPEAT_PENALTY,
            "Penalidade de repetição (1.00 = desativada; valores > 1.0 podem distorcer ortografia em OCR).",
        )
        self.spin_vlm_presence_penalty = _make_double_spin(
            -2.0, 2.0, 0.05, "vlm_presence_penalty", VLM_DEFAULT_PRESENCE_PENALTY,
            f"Penalidade de presença para reduzir loops sem corromper grafia (padrão: {VLM_DEFAULT_PRESENCE_PENALTY:.2f}).",
        )

        sampling_fields = [
            ("Temperatura:", self.spin_vlm_temperature),
            ("Top-P:", self.spin_vlm_top_p),
            ("Top-K:", self.spin_vlm_top_k),
            ("Min-P:", self.spin_vlm_min_p),
            ("Typical-P:", self.spin_vlm_typical_p),
            ("Repeat Penalty:", self.spin_vlm_repeat_penalty),
            ("Presence Penalty:", self.spin_vlm_presence_penalty),
        ]
        for idx, (label_text, widget) in enumerate(sampling_fields):
            row = idx // 2
            col_pair = (idx % 2) * 2
            lbl = QLabel(label_text, sampling_box)
            lbl.setToolTip(widget.toolTip())
            sampling_grid.addWidget(lbl, row, col_pair)
            sampling_grid.addWidget(widget, row, col_pair + 1)

        sampling_grid.setColumnStretch(1, 1)
        sampling_grid.setColumnStretch(3, 1)
        sampling_layout.addLayout(sampling_grid)

        sampling_note = QLabel(
            f"Aplicado em todas as inferências locais (llama.cpp). "
            f"Com o Thinking Mode ativo, temperaturas <= {VLM_DEFAULT_TEMPERATURE:.2f} "
            f"são elevadas automaticamente para {VLM_DEFAULT_THINKING_TEMPERATURE:.2f}.",
            sampling_box,
        )
        sampling_note.setObjectName("LblSamplingNote")
        sampling_note.setProperty("class", "CatalogueSubtitle")
        sampling_note.setWordWrap(True)
        sampling_layout.addWidget(sampling_note)

        layout.addWidget(sampling_box)

        # Executável do Tesseract
        tess_layout = QVBoxLayout()
        tess_layout.setSpacing(4)
        tess_layout.addWidget(QLabel("Binário Tesseract OCR:", card))

        tess_row = QHBoxLayout()
        saved_tess = (getattr(settings, "tesseract_cmd_path", "") or "").strip()
        current_tess = saved_tess or (resolve_tesseract_cmd() or "")
        self.txt_tesseract = QLineEdit(current_tess, card)
        tess_row.addWidget(self.txt_tesseract)

        btn_browse_tess = QPushButton(" Procurar...", card)
        btn_browse_tess.setCursor(Qt.PointingHandCursor)
        btn_browse_tess.clicked.connect(self._browse_tesseract)
        tess_row.addWidget(btn_browse_tess)
        tess_layout.addLayout(tess_row)
        layout.addLayout(tess_layout)

        return card

    def _build_batch_export_card(self) -> QWidget:
        card, layout = self._create_bento_box("Lotes e Destino de Exportação", "folder-open")

        layout.addWidget(QLabel("Onde salvar os arquivos gerados (OCR, Transcrições e AuditNER):", card))

        self.batch_dest_group = QButtonGroup(card)
        self.rb_dest_same = QRadioButton("Salvar junto do arquivo original (na mesma pasta de cada documento)", card)
        self.rb_dest_custom = QRadioButton("Salvar todas as saídas em uma pasta específica:", card)
        self.batch_dest_group.addButton(self.rb_dest_same)
        self.batch_dest_group.addButton(self.rb_dest_custom)

        dest_mode = getattr(settings, "output_destination_mode", "same_folder") or "same_folder"
        is_custom = (dest_mode == "custom_folder")
        custom_dir = (getattr(settings, "custom_output_dir", "") or "").strip()

        layout.addWidget(self.rb_dest_same)
        layout.addWidget(self.rb_dest_custom)

        custom_row = QHBoxLayout()
        self.txt_custom_out = QLineEdit(custom_dir, card)
        self.txt_custom_out.setPlaceholderText("Selecione a pasta de saída unificada...")
        self.txt_custom_out.setEnabled(is_custom)
        self.rb_dest_custom.toggled.connect(self.txt_custom_out.setEnabled)

        btn_browse_out = QPushButton(" Escolher Pasta...", card)
        btn_browse_out.setCursor(Qt.PointingHandCursor)
        btn_browse_out.clicked.connect(self._browse_output_dir)
        btn_browse_out.setEnabled(is_custom)
        self.rb_dest_custom.toggled.connect(btn_browse_out.setEnabled)

        if is_custom:
            self.rb_dest_custom.setChecked(True)
        else:
            self.rb_dest_same.setChecked(True)

        custom_row.addWidget(self.txt_custom_out)
        custom_row.addWidget(btn_browse_out)
        layout.addLayout(custom_row)

        return card

    def _build_privacy_card(self) -> QWidget:
        card, layout = self._create_bento_box("Privacidade, Trilha de Auditoria e Dados Locais (LGPD)", "shield-check")

        btns_layout = QVBoxLayout()
        btns_layout.setSpacing(8)

        self.btn_clear_temp = QPushButton(" Limpar Arquivos Temporários e Checkpoints", card)
        self.btn_clear_temp.setCursor(Qt.PointingHandCursor)
        self.btn_clear_temp.clicked.connect(self._clear_temporary_files)
        btns_layout.addWidget(self.btn_clear_temp)

        self.btn_clear_recents = QPushButton(" Limpar Histórico de Processos", card)
        self.btn_clear_recents.setCursor(Qt.PointingHandCursor)
        self.btn_clear_recents.clicked.connect(self._clear_recent_files)
        btns_layout.addWidget(self.btn_clear_recents)

        self.btn_view_logs = QPushButton(" Ver Trilha de Auditoria SQLite", card)
        self.btn_view_logs.setCursor(Qt.PointingHandCursor)
        self.btn_view_logs.clicked.connect(self.view_history_requested.emit)
        btns_layout.addWidget(self.btn_view_logs)

        layout.addLayout(btns_layout)
        return card

    def _update_accel_status_label(self) -> None:
        """Atualiza o diagnóstico de hardware (GPU vs CPU) de forma não bloqueante."""
        if not hasattr(self, "lbl_accel_status"):
            return
        from src.engines.local_ai_engine import VLMSession, format_gpu_backend_label
        selected = str(self.combo_accel.currentData() or "auto")
        selected_ctx = int(self.combo_ctx.currentData() or getattr(settings, "vlm_ctx_size", 8192) or 8192)
        seq = int(getattr(self, "_accel_probe_seq", 0)) + 1
        self._accel_probe_seq = seq

        def _render_diag(payload: dict[str, Any]) -> None:
            if getattr(self, "_accel_probe_seq", 0) != seq:
                return
            diag = payload["diag"]
            plan = payload["plan"]
            accel_mode = str(plan["accel_mode"])
            gpu_ok = bool(plan["gpu_supported"])
            plan_layers = int(plan["n_gpu_layers"])
            total_layers = plan.get("total_layers")
            backend_label = format_gpu_backend_label(diag.get("backend"))
            gpu_name = str(diag.get("selected_gpu_name") or diag.get("hardware_gpu_name") or "").strip()
            vram_total = float(diag.get("vram_total_mb", 0.0) or 0.0)
            vram_free = float(diag.get("vram_free_mb", 0.0) or 0.0)
            vram_txt = (
                f" ({vram_free / 1024.0:.1f} / {vram_total / 1024.0:.1f} GB VRAM)"
                if vram_total > 0 and vram_free > 0
                else (f" ({vram_total / 1024.0:.1f} GB VRAM)" if vram_total > 0 else "")
            )

            if gpu_ok:
                hw_detected = (
                    f"{gpu_name}{vram_txt} [{backend_label}]"
                    if gpu_name
                    else f"GPU com offload disponível [{backend_label}]"
                )
            elif diag.get("binary_missing_gpu_support") and gpu_name:
                hw_detected = (
                    f"{gpu_name}{vram_txt} detectada, porém llama-cpp-python está somente CPU "
                    "(reinstale o backend com suporte a GPU)"
                )
            else:
                hw_detected = "Somente CPU (nenhuma GPU compatível detectada)"

            if accel_mode == "cpu":
                effective_txt = "Executará em CPU (forçado)"
            elif not gpu_ok or plan_layers == 0:
                effective_txt = (
                    "GPU indisponível no binário; fallback para CPU"
                    if accel_mode == "gpu"
                    else "Automático selecionou CPU"
                )
            elif plan_layers == -1:
                effective_txt = (
                    f"GPU offload total ({backend_label})"
                    if accel_mode == "gpu"
                    else f"Automático selecionou GPU — offload total ({backend_label})"
                )
            else:
                layers_info = f"{plan_layers}/{total_layers} camadas" if total_layers else f"{plan_layers} camadas"
                effective_txt = f"GPU offload adaptativo ({layers_info} na GPU via {backend_label})"

            try:
                self.lbl_accel_status.setText(f"Hardware detectado: {hw_detected} • Em uso: {effective_txt}")
            except RuntimeError:
                pass

        diag = VLMSession.get_hardware_diagnostics()
        plan = VLMSession.compute_adaptive_gpu_plan(
            n_ctx=selected_ctx,
            acceleration=selected,
            diagnostics=diag,
        )
        _render_diag({"diag": diag, "plan": plan})

    def _reset_vlm_sampling_defaults(self) -> None:
        """Restaura os 7 parâmetros de amostragem do VLM local para os valores recomendados."""
        self.spin_vlm_temperature.setValue(float(VLM_DEFAULT_TEMPERATURE))
        self.spin_vlm_top_p.setValue(float(VLM_DEFAULT_TOP_P))
        self.spin_vlm_top_k.setValue(int(VLM_DEFAULT_TOP_K))
        self.spin_vlm_min_p.setValue(float(VLM_DEFAULT_MIN_P))
        self.spin_vlm_typical_p.setValue(float(VLM_DEFAULT_TYPICAL_P))
        self.spin_vlm_repeat_penalty.setValue(float(VLM_DEFAULT_REPEAT_PENALTY))
        self.spin_vlm_presence_penalty.setValue(float(VLM_DEFAULT_PRESENCE_PENALTY))

    def _on_accel_changed(self, _index: int) -> None:
        """Persiste o modo de aceleração de hardware e atualiza o status exibido."""
        accel_val = str(self.combo_accel.currentData() or "auto")
        settings.vlm_acceleration = accel_val
        settings.save()
        self._update_accel_status_label()
        self.settings_saved.emit()

    def _on_theme_toggled(self, theme_name: str) -> None:
        settings.theme = theme_name
        settings.save()
        apply_theme(theme_name)
        self.theme_changed.emit(theme_name)

    def _browse_tesseract(self) -> None:
        file_filter = (
            "Executável (tesseract.exe);;Todos (*.*)"
            if os.name == "nt"
            else "Executável (tesseract);;Todos (*)"
        )
        exe_path, _ = QFileDialog.getOpenFileName(
            self, "Localizar Executável do Tesseract OCR", "", file_filter
        )
        if exe_path:
            self.txt_tesseract.setText(exe_path)

    def _browse_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Diretório de Saída Unificado")
        if folder:
            self.txt_custom_out.setText(folder)

    def _populate_default_model_combo(self, preferred_path: str = "") -> list:
        """Preenche o seletor de modelo VLM local preservando a seleção indicada."""
        self.combo_default_model.clear()
        discovered = get_available_vlm_models()
        if discovered:
            for lbl, p in discovered:
                self.combo_default_model.addItem(lbl, p)
            self.combo_default_model.setEnabled(True)
        else:
            self.combo_default_model.addItem("Nenhum modelo GGUF encontrado em models/", "")
            self.combo_default_model.setEnabled(False)

        target = (preferred_path or "").strip()
        if target:
            target_name = Path(target).name.lower()
            for idx in range(self.combo_default_model.count()):
                item_p = str(self.combo_default_model.itemData(idx) or "")
                if item_p and (item_p == target or Path(item_p).name.lower() == target_name):
                    self.combo_default_model.setCurrentIndex(idx)
                    break
        return discovered

    def _reload_models_list(self) -> None:
        current_path = str(self.combo_default_model.currentData() or getattr(settings, "selected_model_path", "") or "")
        discovered = self._populate_default_model_combo(current_path)
        QMessageBox.information(
            self, "Modelos Atualizados", f"{len(discovered)} modelo(s) válido(s) localizado(s) na pasta models/."
        )

    def _open_models_directory(self) -> None:
        """Abre no gerenciador de arquivos do sistema o diretório de modelos VLM locais."""
        target_dir = MODELS_DIR
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            if not os.access(str(target_dir), os.W_OK):
                raise PermissionError(f"Diretório somente leitura: {target_dir}")
        except OSError:
            from src.config.constants import USER_MODELS_DIR
            target_dir = USER_MODELS_DIR
            target_dir.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(str(target_dir))
            else:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir)))
        except Exception as exc:
            QMessageBox.warning(self, "Abrir Pasta de Modelos", f"Não foi possível abrir '{target_dir}':\n{exc}")

    def _test_api_connection(self) -> None:
        if bool(getattr(settings, "strict_offline_lock", True)) or (
            hasattr(self, "chk_offline_lock") and self.chk_offline_lock.isChecked()
        ):
            QMessageBox.warning(
                self,
                "Modo 100% Offline Ativo",
                "Desative a trava de modo 100% Offline antes de testar conexões externas.",
            )
            return

        url = self.txt_api_url.text().strip()
        key = self.txt_api_key.text().strip()
        provider = self.combo_api_provider.currentData() or "gemini"
        raw_model = self.txt_api_model.text().strip()
        model = "auto" if not raw_model or raw_model.lower() == "auto" else normalize_model_name(provider, raw_model)

        if not url:
            QMessageBox.warning(self, "Aviso", "Informe a URL da API.")
            return
        if not key and provider != "ollama":
            QMessageBox.warning(self, "Aviso", f"Informe a chave de API para testar a conexão com {provider.upper()}.")
            return

        if not ExternalAIConsentModal.request_consent_if_needed(
            self,
            target_url=url,
            model_name=model,
            provider_type=provider,
            purpose="connection_test",
        ):
            return

        try:
            from src.core.job_controller import run_in_background_responsive

            def _run_test():
                prov_local = ExternalAPIProvider(
                    base_url=url,
                    model=model,
                    api_key=key,
                    provider_type=provider,
                    timeout_seconds=15,
                )
                ok_local, msg_local = prov_local.test_connection()
                return prov_local, ok_local, msg_local

            disable_list = [
                getattr(self, "btn_detect_models", None),
                getattr(self, "btn_test_conn", None),
            ]
            res_tuple = run_in_background_responsive(
                _run_test, parent=self, disable_widgets=disable_list
            )
            if not res_tuple:
                return
            prov, ok, msg = res_tuple
            if ok:
                # Salva imediatamente chave e configurações testadas com sucesso
                rec_model = prov.recommended_model or prov.model
                set_api_key(key, f"api_key_{provider}")
                self._populate_api_model_combo(prov.detected_models, rec_model)
                settings.api_provider_type = provider
                settings.api_base_url = url
                settings.api_model_name = rec_model
                if prov.detected_models:
                    settings.api_detected_models = prov.detected_models
                settings.save()
                self.settings_saved.emit()

                QMessageBox.information(
                    self,
                    "Teste de Conexão Bem-Sucedido",
                    f"✅ Comunicação estabelecida com sucesso!\n\n"
                    f"• Provedor: {provider.upper()}\n"
                    f"• Modelo: {rec_model}\n"
                    f"• Chave salva com segurança no Windows Credential Manager.\n\n"
                    f"Detalhes: {msg}",
                )
            else:
                QMessageBox.warning(
                    self,
                    "Falha na Conexão",
                    f"❌ Não foi possível validar o endpoint:\n\n{msg}\n\n"
                    f"Verifique sua chave de API, conexão de internet ou disponibilidade do serviço.",
                )
        except InterruptedError:
            return
        except Exception as ex:
            safe_err = sanitize_error_message(str(ex), key)
            QMessageBox.critical(self, "Erro de Conexão", f"Ocorreu um erro ao conectar:\n{safe_err}")

    def _clear_temporary_files(self) -> None:
        if JobController.is_running():
            QMessageBox.warning(
                self,
                "Processamento em Andamento",
                "Não é possível limpar temporários e checkpoints enquanto uma tarefa estiver ativa.",
            )
            return
        count = 0
        if JOBS_DIR.exists():
            for entry in list(JOBS_DIR.iterdir()):
                if entry.is_dir():
                    files_in_dir = sum(1 for p in entry.rglob("*") if p.is_file())
                    try:
                        shutil.rmtree(entry)
                        count += files_in_dir
                    except Exception as exc_rm:
                        logger.debug(f"Falha ao remover diretório temporário {entry}: {exc_rm}")
                elif entry.is_file():
                    try:
                        entry.unlink()
                        count += 1
                    except Exception as exc_ul:
                        logger.debug(f"Falha ao remover arquivo temporário {entry}: {exc_ul}")
        QMessageBox.information(
            self, "Limpeza Concluída", f"Foram removidos {count} arquivos temporários e checkpoints locais."
        )

    def _clear_recent_files(self) -> None:
        settings.recent_files.clear()
        settings.save()
        self.recent_files_cleared.emit()
        QMessageBox.information(self, "Histórico Limpo", "O histórico de processos recentes foi esvaziado.")

    def _save_all_settings(self) -> None:
        provider = self.combo_api_provider.currentData() or "gemini"
        is_locked = self.chk_offline_lock.isChecked()
        url_val = self.txt_api_url.text().strip()
        if url_val and not is_locked:
            try:
                validate_external_url(url_val)
            except ValueError as ex_url:
                QMessageBox.warning(self, "URL da API Inválida", str(ex_url))
                return

        dest_mode = "custom_folder" if self.rb_dest_custom.isChecked() else "same_folder"
        custom_dir = self.txt_custom_out.text().strip()
        if dest_mode == "custom_folder":
            if not custom_dir:
                QMessageBox.warning(self, "Diretório de Saída", "Informe uma pasta de destino personalizada válida.")
                return
            try:
                Path(custom_dir).mkdir(parents=True, exist_ok=True)
            except OSError as ex_dir:
                QMessageBox.warning(self, "Diretório de Saída Inválido", f"Não foi possível acessar '{custom_dir}':\n{ex_dir}")
                return

        tess_path = self.txt_tesseract.text().strip()
        if tess_path and not Path(tess_path).is_file():
            QMessageBox.warning(
                self,
                "Executável Tesseract Não Encontrado",
                f"O arquivo informado para o Tesseract não existe:\n{tess_path}",
            )
            return

        # Aparência
        settings.theme = "dark" if self.rb_dark.isChecked() else "light"

        # IA e Provedores
        settings.strict_offline_lock = is_locked
        if is_locked:
            clear_session_consent()
        settings.ai_engine_type = "local" if is_locked else ("api" if self.rb_mode_api.isChecked() else "local")
        settings.api_provider_type = provider
        settings.api_base_url = url_val
        raw_model = self.txt_api_model.text().strip()
        norm_model = "auto" if raw_model.lower() == "auto" else normalize_model_name(provider, raw_model)
        self.txt_api_model.setText(norm_model)
        settings.api_model_name = norm_model

        # Salva ou remove chave com segurança no cofre do sistema (somente quando API externa está destravada)
        if not is_locked:
            key_val = self.txt_api_key.text().strip()
            if key_val:
                set_api_key(key_val, f"api_key_{provider}")
            else:
                delete_api_key(f"api_key_{provider}")

        # Lote e Destino de Exportação
        settings.output_destination_mode = dest_mode
        settings.custom_output_dir = custom_dir

        # Modelo VLM Local e Parâmetros de Execução
        model_path = self.combo_default_model.currentData()
        if model_path:
            settings.selected_model_path = str(model_path)

        ctx_val = self.combo_ctx.currentData()
        if ctx_val is not None:
            settings.vlm_ctx_size = int(ctx_val)

        if hasattr(self, "combo_accel"):
            settings.vlm_acceleration = str(self.combo_accel.currentData() or "auto")

        settings.thinking_mode_default = bool(self.chk_thinking_default.isChecked())

        # Parâmetros de amostragem (sampling) do VLM local
        settings.vlm_temperature = round(float(self.spin_vlm_temperature.value()), 2)
        settings.vlm_top_p = round(float(self.spin_vlm_top_p.value()), 2)
        settings.vlm_top_k = int(self.spin_vlm_top_k.value())
        settings.vlm_min_p = round(float(self.spin_vlm_min_p.value()), 2)
        settings.vlm_typical_p = round(float(self.spin_vlm_typical_p.value()), 2)
        settings.vlm_repeat_penalty = round(float(self.spin_vlm_repeat_penalty.value()), 2)
        settings.vlm_presence_penalty = round(float(self.spin_vlm_presence_penalty.value()), 2)

        settings.tesseract_cmd_path = tess_path
        try:
            from src.config.constants import configure_tesseract_runtime
            configure_tesseract_runtime()
        except Exception as ex_tess:
            logger.debug(f"Falha ao atualizar tesseract_cmd em runtime: {ex_tess}")

        settings.save()
        QMessageBox.information(self, "Configurações Salvas", "As configurações foram aplicadas com sucesso.")
        self.settings_saved.emit()
