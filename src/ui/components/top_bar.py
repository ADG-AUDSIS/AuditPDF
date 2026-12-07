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
Barra superior institucional e unificada do AuditPDF (AppTopBar).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Implementa navegação rápida, busca global, telemetria de hardware (100% offline) e ação primária de abertura.
"""
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QWidget,
)

from src.config.settings import settings
from src.ui.components.icon_provider import BrandMark, IconProvider
from src.ui.theme import PALETA, get_theme_tokens, get_token


class AppTopBar(QFrame):
    """
    Barra superior horizontal do AuditPDF conforme o design do protótipo bento.
    Contém a identidade visual CGM/AuditPDF, campo de busca com atalho Ctrl+K,
    pílula de telemetria offline/RAM e botão de ação primária "Abrir Processo".
    """

    open_file_requested = Signal()
    search_changed = Signal(str)
    search_submitted = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("AppTopBar")

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(16, 8, 16, 8)
        main_layout.setSpacing(16)

        # -------------------------------------------------------------
        # 1. Esquerda: Logo institucional CGM + Título AuditPDF
        # -------------------------------------------------------------
        left_container = QWidget(self)
        left_container.setObjectName("TopBarLeft")
        left_layout = QHBoxLayout(left_container)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        # Logo SVG oficial da CGM renderizado em 32x32 sem distorção
        self.logo = BrandMark(size=32, parent=left_container)
        left_layout.addWidget(self.logo)

        # Título institucional "Audit" em grafite (adaptativo ao tema) e "PDF" em laranja
        self.title_label = QLabel(left_container)
        self.title_label.setObjectName("TopBarBrandTitle")
        self.title_label.setTextFormat(Qt.TextFormat.RichText)
        self.update_theme_colors(getattr(settings, "theme", "light"))
        left_layout.addWidget(self.title_label)

        main_layout.addWidget(left_container, 0, Qt.AlignmentFlag.AlignVCenter)

        # -------------------------------------------------------------
        # 2. Centro: Campo de busca rápida com atalho visual "Ctrl+K" embutido
        # -------------------------------------------------------------
        center_container = QWidget(self)
        center_container.setObjectName("TopBarCenter")
        center_layout = QHBoxLayout(center_container)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)

        # Container unificado da busca (.search-box do protótipo)
        self.search_box = QFrame(center_container)
        self.search_box.setObjectName("TopBarSearchBox")
        self.search_box.setMinimumWidth(280)
        self.search_box.setMaximumWidth(460)
        search_box_layout = QHBoxLayout(self.search_box)
        search_box_layout.setContentsMargins(10, 0, 8, 0)
        search_box_layout.setSpacing(8)

        # Ícone de busca integrado à esquerda
        self.search_icon_label = QLabel(self.search_box)
        self.search_icon_label.setObjectName("TopBarSearchIcon")
        self.search_icon_label.setPixmap(
            IconProvider.get_pixmap("search", color=get_token("@text-muted@"), size=14)
        )
        search_box_layout.addWidget(self.search_icon_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.search_input = QLineEdit(self.search_box)
        self.search_input.setObjectName("TopBarSearchInput")
        self.search_input.setPlaceholderText(
            "Buscar por número SEI, credor, data ou termo de despesa..."
        )
        self.search_input.setClearButtonEnabled(True)
        search_box_layout.addWidget(self.search_input, 1, Qt.AlignmentFlag.AlignVCenter)

        # Tag visual com o atalho Ctrl+K embutido à direita
        self.shortcut_tag = QLabel("Ctrl+K", self.search_box)
        self.shortcut_tag.setObjectName("TopBarSearchShortcut")
        search_box_layout.addWidget(self.shortcut_tag, 0, Qt.AlignmentFlag.AlignVCenter)

        center_layout.addWidget(self.search_box, 0, Qt.AlignmentFlag.AlignVCenter)

        # Conexão de sinais de busca (atalho global Ctrl+K registrado em MainWindow._setup_shortcuts)
        self.search_input.textChanged.connect(self.search_changed.emit)
        self.search_input.returnPressed.connect(
            lambda: self.search_submitted.emit(self.search_input.text().strip())
        )

        main_layout.addWidget(center_container, 1, Qt.AlignmentFlag.AlignVCenter)

        # -------------------------------------------------------------
        # 3. Direita: Telemetria de Hardware e Ação Primária
        # -------------------------------------------------------------
        right_container = QWidget(self)
        right_container.setObjectName("TopBarRight")
        right_layout = QHBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(14)

        # Pílula de telemetria "100% Offline" e monitor de RAM
        self.telemetry_pill = QFrame(right_container)
        self.telemetry_pill.setObjectName("TopBarTelemetryPill")
        pill_layout = QHBoxLayout(self.telemetry_pill)
        pill_layout.setContentsMargins(10, 4, 10, 4)
        pill_layout.setSpacing(8)

        # Indicador visual verde (ponto verde #7dcd85)
        self.pulse_dot = QFrame(self.telemetry_pill)
        self.pulse_dot.setObjectName("TelemetryPulseDot")
        self.pulse_dot.setFixedSize(8, 8)
        pill_layout.addWidget(self.pulse_dot)

        self.offline_label = QLabel("100% Offline", self.telemetry_pill)
        self.offline_label.setObjectName("TelemetryOfflineText")
        pill_layout.addWidget(self.offline_label)

        # Divisor vertical sutil
        sep = QFrame(self.telemetry_pill)
        sep.setObjectName("TelemetrySeparator")
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedWidth(1)
        pill_layout.addWidget(sep)

        # Indicador de RAM: Texto + Mini barra horizontal + Limite
        self.ram_label = QLabel("RAM: 0 MB", self.telemetry_pill)
        self.ram_label.setObjectName("TelemetryRamText")
        pill_layout.addWidget(self.ram_label)

        self.ram_bar = QProgressBar(self.telemetry_pill)
        self.ram_bar.setObjectName("TopBarRamBar")
        self.ram_bar.setFixedSize(48, 6)
        self.ram_bar.setTextVisible(False)
        self.ram_bar.setRange(0, 2048)
        self.ram_bar.setValue(0)
        pill_layout.addWidget(self.ram_bar)

        self.ram_limit_label = QLabel("/ 2 GB", self.telemetry_pill)
        self.ram_limit_label.setObjectName("TelemetryRamLimitText")
        pill_layout.addWidget(self.ram_limit_label)

        right_layout.addWidget(self.telemetry_pill)

        # Botão primário "Abrir Processo"
        self.btn_open = QPushButton(" Abrir Processo", right_container)
        self.btn_open.setObjectName("BtnTopBarOpenProcess")
        self.btn_open.setProperty("variant", "primary")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)

        plus_icon = IconProvider.get_icon("plus", color=PALETA["grafite"], size=15)
        if not plus_icon.isNull():
            self.btn_open.setIcon(plus_icon)

        self.btn_open.clicked.connect(self.open_file_requested.emit)
        right_layout.addWidget(self.btn_open)

        main_layout.addWidget(right_container, 0, Qt.AlignmentFlag.AlignVCenter)

    def update_theme_colors(self, theme_name: str = "light") -> None:
        """Atualiza cores do título e ícones da barra superior conforme o tema ativo."""
        tokens = get_theme_tokens(theme_name)
        audit_color = tokens["@text-primary@"]
        search_icon_color = tokens["@text-muted@"]
        orange_color = (
            PALETA["laranja"]
            if str(theme_name or "").strip().lower() == "dark"
            else tokens["@orange-text@"]
        )
        self.title_label.setText(
            f'<span style="color: {audit_color}; font-family: \'Barlow Semi Condensed\', \'Segoe UI\', sans-serif; font-weight: 800; font-size: 19px; letter-spacing: -0.3px;">Audit</span>'
            f'<span style="color: {orange_color}; font-family: \'Barlow Semi Condensed\', \'Segoe UI\', sans-serif; font-weight: 800; font-size: 19px; letter-spacing: -0.3px;">PDF</span>'
        )
        if hasattr(self, "search_icon_label"):
            self.search_icon_label.setPixmap(IconProvider.get_pixmap("search", color=search_icon_color, size=14))
        if hasattr(self, "btn_open"):
            plus_icon = IconProvider.get_icon("plus", color=PALETA["grafite"], size=15)
            if not plus_icon.isNull():
                self.btn_open.setIcon(plus_icon)

    def _focus_search(self) -> None:
        """Foca no campo de busca e seleciona todo o texto existente."""
        self.search_input.setFocus()
        self.search_input.selectAll()

    def update_ram(self, ram_mb: int, ram_limit_mb: Optional[int] = None) -> None:
        """
        Atualiza os indicadores visuais de consumo de memória do pipeline.
        Ajusta a barra de progresso e ativa alertas conforme o limite configurado.
        """
        from src.config.constants import RAM_HARD_LIMIT_MB

        limit_mb = max(512, int(ram_limit_mb if ram_limit_mb is not None else RAM_HARD_LIMIT_MB))
        ram_int = max(0, int(ram_mb))
        self.ram_label.setText(f"RAM: {ram_int} MB")
        self.ram_bar.setMaximum(limit_mb)
        self.ram_bar.setValue(min(ram_int, limit_mb))

        if hasattr(self, "ram_limit_label"):
            if limit_mb % 1024 == 0:
                self.ram_limit_label.setText(f"/ {limit_mb // 1024} GB")
            else:
                self.ram_limit_label.setText(f"/ {limit_mb / 1024.0:.1f} GB")

        warn_thresh = int(limit_mb * 0.68)
        danger_thresh = int(limit_mb * 0.88)
        if ram_int >= danger_thresh:
            self.ram_bar.setProperty("ramState", "danger")
        elif ram_int >= warn_thresh:
            self.ram_bar.setProperty("ramState", "warn")
        else:
            self.ram_bar.setProperty("ramState", "normal")

        self.ram_bar.style().unpolish(self.ram_bar)
        self.ram_bar.style().polish(self.ram_bar)

    def set_network_mode(self, is_offline: bool, provider_name: str = "") -> None:
        """Atualiza a pílula de telemetria entre 100% Offline e IA Externa Ativa."""
        if is_offline:
            self.offline_label.setText("100% Offline")
            self.pulse_dot.setProperty("networkMode", "offline")
            self.telemetry_pill.setToolTip("Modo seguro: execução 100% offline no hardware local.")
        else:
            txt = f"IA Externa ({provider_name})" if provider_name else "IA Externa Ativa"
            self.offline_label.setText(txt)
            self.pulse_dot.setProperty("networkMode", "external")
            self.telemetry_pill.setToolTip("Atenção: inferência em nuvem ativada. Dados do documento saem desta estação.")
        self.pulse_dot.style().unpolish(self.pulse_dot)
        self.pulse_dot.style().polish(self.pulse_dot)

    def set_offline_mode(self, is_offline: bool, provider_name: str = "") -> None:
        """Alias compatível com MainWindow para atualizar a pílula de modo offline/online."""
        self.set_network_mode(is_offline=is_offline, provider_name=provider_name)
