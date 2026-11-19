"""
Barra superior institucional e unificada do AuditPDF (AppTopBar).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Implementa navegação rápida, busca global, telemetria de hardware (100% offline) e ação primária de abertura.
"""
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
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
        self.search_icon_label.setPixmap(IconProvider.get_pixmap("search", color="#5b6678", size=14))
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

        # Conexão de sinais de busca
        self.search_input.textChanged.connect(self.search_changed.emit)
        self.search_input.returnPressed.connect(
            lambda: self.search_submitted.emit(self.search_input.text().strip())
        )

        # Atalho Ctrl+K funcional para focar na busca
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._search_shortcut.activated.connect(self._focus_search)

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

        plus_icon = IconProvider.get_icon("plus", color="#293241", size=15)
        if not plus_icon.isNull():
            self.btn_open.setIcon(plus_icon)

        self.btn_open.clicked.connect(self.open_file_requested.emit)
        right_layout.addWidget(self.btn_open)

        main_layout.addWidget(right_container, 0, Qt.AlignmentFlag.AlignVCenter)

    def update_theme_colors(self, theme_name: str = "light") -> None:
        """Atualiza cores do título e ícones da barra superior conforme o tema ativo."""
        is_dark = (theme_name == "dark")
        audit_color = "#f1f5f9" if is_dark else "#293241"
        search_icon_color = "#94a3b8" if is_dark else "#5b6678"
        self.title_label.setText(
            f'<span style="color: {audit_color}; font-family: \'Barlow Semi Condensed\', \'Segoe UI\', sans-serif; font-weight: 800; font-size: 19px; letter-spacing: -0.3px;">Audit</span>'
            f'<span style="color: #fc814a; font-family: \'Barlow Semi Condensed\', \'Segoe UI\', sans-serif; font-weight: 800; font-size: 19px; letter-spacing: -0.3px;">PDF</span>'
        )
        if hasattr(self, "search_icon_label"):
            self.search_icon_label.setPixmap(IconProvider.get_pixmap("search", color=search_icon_color, size=14))

    def _focus_search(self) -> None:
        """Foca no campo de busca e seleciona todo o texto existente."""
        self.search_input.setFocus()
        self.search_input.selectAll()

    def update_ram(self, ram_mb: int) -> None:
        """
        Atualiza os indicadores visuais de consumo de memória da aplicação.
        Ajusta a barra de progresso e ativa alertas caso exceda os limiares.
        """
        ram_int = max(0, int(ram_mb))
        self.ram_label.setText(f"RAM: {ram_int} MB")
        self.ram_bar.setValue(min(ram_int, 2048))

        if ram_int >= 1800:
            self.ram_bar.setProperty("ramState", "danger")
        elif ram_int >= 1400:
            self.ram_bar.setProperty("ramState", "warn")
        else:
            self.ram_bar.setProperty("ramState", "normal")

        self.ram_bar.style().unpolish(self.ram_bar)
        self.ram_bar.style().polish(self.ram_bar)

    def set_network_mode(self, is_offline: bool, provider_name: str = "") -> None:
        """Atualiza a pílula de telemetria entre 100% Offline e IA Externa Ativa."""
        if is_offline:
            self.offline_label.setText("100% Offline")
            self.pulse_dot.setStyleSheet("background-color: #7dcd85; border-radius: 4px;")
            self.telemetry_pill.setToolTip("Modo seguro: execução 100% offline no hardware local.")
        else:
            txt = f"IA Externa ({provider_name})" if provider_name else "IA Externa Ativa"
            self.offline_label.setText(txt)
            self.pulse_dot.setStyleSheet("background-color: #fc814a; border-radius: 4px;")
            self.telemetry_pill.setToolTip("Atenção: inferência em nuvem ativada. Dados do documento saem desta estação.")

    def set_offline_mode(self, is_offline: bool, provider_name: str = "") -> None:
        """Alias compatível com MainWindow para atualizar a pílula de modo offline/online."""
        self.set_network_mode(is_offline=is_offline, provider_name=provider_name)
