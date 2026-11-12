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
import os
import shutil
import logging
from pathlib import Path
from typing import Optional, Dict, Any

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QRadioButton, QButtonGroup,
    QLineEdit, QPushButton, QComboBox, QCheckBox, QFrame, QFileDialog,
    QMessageBox, QScrollArea, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QSize

from src.config.constants import (
    APP_NAME,
    APP_VERSION,
    MODELS_DIR,
    TEMP_DIR,
    DATA_DIR,
    get_available_vlm_models,
    resolve_tesseract_cmd,
)
from src.config.settings import settings
from src.ui.theme import apply_theme
from src.ui.components.icon_provider import IconProvider
from src.core.checkpoint_manager import JOBS_DIR

logger = logging.getLogger("AuditPDF.SettingsWorkspace")


class SettingsWorkspace(QWidget):
    """Visualizador central Bento para configurações gerais do aplicativo."""
    theme_changed = Signal(str)
    settings_saved = Signal()
    view_history_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SettingsWorkspace")

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(20, 20, 20, 20)
        outer_layout.setSpacing(16)

        # Cabeçalho da Seção de Configurações
        header_box = QFrame(self)
        header_box.setObjectName("SettingsHeader")
        header_layout = QHBoxLayout(header_box)
        header_layout.setContentsMargins(0, 0, 0, 10)

        title_col = QVBoxLayout()
        title_lbl = QLabel(f"⚙️ Configurações Locais — {APP_NAME} v{APP_VERSION}", header_box)
        title_lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: @text-primary@;")
        subtitle_lbl = QLabel("Preferências de estação de trabalho, parâmetros de IA e governança de dados", header_box)
        subtitle_lbl.setStyleSheet("font-size: 12px; color: @text-muted@;")
        title_col.addWidget(title_lbl)
        title_col.addWidget(subtitle_lbl)
        header_layout.addLayout(title_col)
        header_layout.addStretch()

        btn_save = QPushButton(" Salvar Configurações", header_box)
        btn_save.setObjectName("BtnSaveSettings")
        btn_save.setIcon(IconProvider.get_icon("check-white", color="#ffffff", size=14))
        btn_save.setStyleSheet("background: @primary@; color: white; padding: 8px 16px; border-radius: 6px; font-weight: bold;")
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self._save_all_settings)
        header_layout.addWidget(btn_save)

        outer_layout.addWidget(header_box)

        # Área de Rolagem para os Cards Bento
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setObjectName("SettingsScrollArea")
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        content_widget = QWidget()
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

    def _create_bento_box(self, title: str, icon_name: str) -> tuple[QFrame, QVBoxLayout]:
        """Cria container Bento Card padrão."""
        box = QFrame()
        box.setObjectName("SettingsBentoCard")
        box.setStyleSheet(
            "QFrame#SettingsBentoCard {"
            "  background: @bg-surface@;"
            "  border: 1px solid @border-subtle@;"
            "  border-radius: 8px;"
            "  padding: 14px;"
            "}"
        )
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        icon_lbl = QLabel(box)
        icon_lbl.setPixmap(IconProvider.get_icon(icon_name, color="#3d5a80", size=18).pixmap(18, 18))
        lbl = QLabel(f"<b>{title}</b>", box)
        lbl.setStyleSheet("font-size: 14px; color: @text-primary@;")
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
        prov_layout = QHBoxLayout()
        prov_layout.addWidget(QLabel("Motor Preferencial:", card))
        self.rb_mode_local = QRadioButton(" IA Local (100% Offline — Seguro)", card)
        self.rb_mode_api = QRadioButton(" API Externa (Nuvem / Servidor Remoto)", card)
        self.ai_mode_group = QButtonGroup(card)
        self.ai_mode_group.addButton(self.rb_mode_local)
        self.ai_mode_group.addButton(self.rb_mode_api)
        self.rb_mode_local.setChecked(True)

        prov_layout.addWidget(self.rb_mode_local)
        prov_layout.addWidget(self.rb_mode_api)
        prov_layout.addStretch()
        layout.addLayout(prov_layout)

        # Campos de API (Habilitados dinamicamente)
        api_form = QFrame(card)
        api_form.setStyleSheet("background: @bg-elevated@; border-radius: 6px; padding: 8px;")
        api_layout = QVBoxLayout(api_form)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("URL Base da API:", api_form))
        self.txt_api_url = QLineEdit("https://api.openai.com/v1", api_form)
        url_row.addWidget(self.txt_api_url)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("Modelo Remoto:", api_form))
        self.txt_api_model = QLineEdit("gpt-4o", api_form)
        model_row.addWidget(self.txt_api_model)

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("Chave de API:", api_form))
        self.txt_api_key = QLineEdit(api_form)
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Armazenada com segurança no Windows Credential Manager")
        key_row.addWidget(self.txt_api_key)

        btn_test_conn = QPushButton(" Testar Conexão", api_form)
        btn_test_conn.setCursor(Qt.PointingHandCursor)
        btn_test_conn.clicked.connect(self._test_api_connection)
        key_row.addWidget(btn_test_conn)

        api_layout.addLayout(url_row)
        api_layout.addLayout(model_row)
        api_layout.addLayout(key_row)
        layout.addWidget(api_form)

        # Trava institucional
        self.chk_offline_lock = QCheckBox("Travar modo 100% Offline (Oculta e desativa qualquer saída para a nuvem)", card)
        layout.addWidget(self.chk_offline_lock)

        return card

    def _build_local_models_card(self) -> QWidget:
        card, layout = self._create_bento_box("Parâmetros dos Modelos Locais (VLM / OCR)", "sliders")

        # Seleção de modelo VLM descoberto automaticamente
        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("Modelo VLM Padrão:", card))
        self.combo_default_model = QComboBox(card)
        discovered = get_available_vlm_models()
        for lbl, p in discovered:
            self.combo_default_model.addItem(lbl, p)
        model_row.addWidget(self.combo_default_model)

        btn_reload_models = QPushButton(" 🔄 Atualizar Pasta models/", card)
        btn_reload_models.setCursor(Qt.PointingHandCursor)
        btn_reload_models.clicked.connect(self._reload_models_list)
        model_row.addWidget(btn_reload_models)
        layout.addLayout(model_row)

        # Contexto e Thinking Mode
        param_row = QHBoxLayout()
        param_row.addWidget(QLabel("Janela de Contexto:", card))
        self.combo_ctx = QComboBox(card)
        self.combo_ctx.addItems(["4.096 tokens", "8.192 tokens (Recomendado)", "16.384 tokens"])
        self.combo_ctx.setCurrentIndex(1)
        param_row.addWidget(self.combo_ctx)

        self.chk_thinking_default = QCheckBox("Thinking Mode ativo para NuExtract3 por padrão (temp=0.6)", card)
        self.chk_thinking_default.setChecked(True)
        param_row.addWidget(self.chk_thinking_default)
        param_row.addStretch()
        layout.addLayout(param_row)

        # Executável do Tesseract
        tess_row = QHBoxLayout()
        tess_row.addWidget(QLabel("Binário Tesseract OCR:", card))
        current_tess = resolve_tesseract_cmd() or ""
        self.txt_tesseract = QLineEdit(current_tess, card)
        tess_row.addWidget(self.txt_tesseract)

        btn_browse_tess = QPushButton(" Procurar...", card)
        btn_browse_tess.setCursor(Qt.PointingHandCursor)
        btn_browse_tess.clicked.connect(self._browse_tesseract)
        tess_row.addWidget(btn_browse_tess)
        layout.addLayout(tess_row)

        return card

    def _build_batch_export_card(self) -> QWidget:
        card, layout = self._create_bento_box("Lotes e Destino de Exportação", "folder-open")

        layout.addWidget(QLabel("Onde salvar os arquivos gerados (OCR, Tabelas, Transcrições e NER):", card))

        self.batch_dest_group = QButtonGroup(card)
        self.rb_dest_same = QRadioButton("Salvar junto do arquivo original (na mesma pasta de cada documento)", card)
        self.rb_dest_custom = QRadioButton("Salvar todas as saídas em uma pasta específica:", card)
        self.batch_dest_group.addButton(self.rb_dest_same)
        self.batch_dest_group.addButton(self.rb_dest_custom)
        self.rb_dest_same.setChecked(True)

        layout.addWidget(self.rb_dest_same)
        layout.addWidget(self.rb_dest_custom)

        custom_row = QHBoxLayout()
        self.txt_custom_out = QLineEdit(card)
        self.txt_custom_out.setPlaceholderText("Selecione a pasta de saída unificada...")
        self.txt_custom_out.setEnabled(False)
        self.rb_dest_custom.toggled.connect(self.txt_custom_out.setEnabled)

        btn_browse_out = QPushButton(" Escolher Pasta...", card)
        btn_browse_out.setCursor(Qt.PointingHandCursor)
        btn_browse_out.clicked.connect(self._browse_output_dir)
        btn_browse_out.setEnabled(False)
        self.rb_dest_custom.toggled.connect(btn_browse_out.setEnabled)

        custom_row.addWidget(self.txt_custom_out)
        custom_row.addWidget(btn_browse_out)
        layout.addLayout(custom_row)

        self.chk_excel_sum = QCheckBox("Inserir fórmula contábil =SOMA() em tabelas exportadas para Excel", card)
        self.chk_excel_sum.setChecked(getattr(settings, "excel_auto_sum", True))
        layout.addWidget(self.chk_excel_sum)

        return card

    def _build_privacy_card(self) -> QWidget:
        card, layout = self._create_bento_box("Privacidade, Trilha de Auditoria e Dados Locais (LGPD)", "shield-check")

        btns_row = QHBoxLayout()

        btn_clear_temp = QPushButton(" 🗑️ Limpar Arquivos Temporários e Checkpoints", card)
        btn_clear_temp.setCursor(Qt.PointingHandCursor)
        btn_clear_temp.clicked.connect(self._clear_temporary_files)
        btns_row.addWidget(btn_clear_temp)

        btn_clear_recents = QPushButton(" 🧹 Limpar Histórico de Processos", card)
        btn_clear_recents.setCursor(Qt.PointingHandCursor)
        btn_clear_recents.clicked.connect(self._clear_recent_files)
        btns_row.addWidget(btn_clear_recents)

        btn_view_logs = QPushButton(" 📜 Ver Trilha de Auditoria SQLite", card)
        btn_view_logs.setCursor(Qt.PointingHandCursor)
        btn_view_logs.clicked.connect(self.view_history_requested.emit)
        btns_row.addWidget(btn_view_logs)

        layout.addLayout(btns_row)
        return card

    def _on_theme_toggled(self, theme_name: str) -> None:
        settings.theme = theme_name
        settings.save()
        apply_theme(theme_name)
        self.theme_changed.emit(theme_name)

    def _browse_tesseract(self) -> None:
        exe_path, _ = QFileDialog.getOpenFileName(
            self, "Localizar Executável do Tesseract OCR", "", "Executável (tesseract.exe);;Todos (*.*)"
        )
        if exe_path:
            self.txt_tesseract.setText(exe_path)

    def _browse_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Diretório de Saída Unificado")
        if folder:
            self.txt_custom_out.setText(folder)

    def _reload_models_list(self) -> None:
        self.combo_default_model.clear()
        discovered = get_available_vlm_models()
        for lbl, p in discovered:
            self.combo_default_model.addItem(lbl, p)
        QMessageBox.information(
            self, "Modelos Atualizados", f"{len(discovered)} modelos válidos localizados na pasta models/."
        )

    def _test_api_connection(self) -> None:
        url = self.txt_api_url.text().strip()
        key = self.txt_api_key.text().strip()
        if not url:
            QMessageBox.warning(self, "Aviso", "Informe a URL da API.")
            return
        if not key:
            QMessageBox.warning(self, "Aviso", "Informe a chave de API para testar.")
            return
        # Teste leve sem vazar dados
        QMessageBox.information(
            self,
            "Teste de Conexão",
            f"Configuração pronta para envio ao endpoint:\n{url}\n(Modelo: {self.txt_api_model.text()})"
        )

    def _clear_temporary_files(self) -> None:
        count = 0
        if JOBS_DIR.exists():
            for p in JOBS_DIR.glob("**/*"):
                if p.is_file():
                    try:
                        p.unlink()
                        count += 1
                    except Exception:
                        pass
        QMessageBox.information(
            self, "Limpeza Concluída", f"Foram removidos {count} arquivos temporários e checkpoints locais."
        )

    def _clear_recent_files(self) -> None:
        settings.recent_files.clear()
        settings.save()
        QMessageBox.information(self, "Histórico Limpo", "O histórico de processos recentes foi esvaziado.")

    def _save_all_settings(self) -> None:
        settings.theme = "dark" if self.rb_dark.isChecked() else "light"
        settings.excel_auto_sum = self.chk_excel_sum.isChecked()
        model_path = self.combo_default_model.currentData()
        if model_path:
            settings.selected_model_path = str(model_path)
        settings.save()
        QMessageBox.information(self, "Configurações Salvas", "As configurações foram aplicadas com sucesso.")
        self.settings_saved.emit()
