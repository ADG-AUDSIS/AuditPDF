"""
Painel 2 da Gaveta Direita: Detalhes e Execução da Ferramenta Selecionada (drawer_details).
AuditPDF - CGM-Rio.
"""
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame
)
from PySide6.QtCore import Qt, Signal, QSize

from src.config.constants import TOOLS_CATALOG
from src.ui.drawers.tool_options import create_tool_options_widget, BaseToolOptionsWidget
from src.ui.components.icon_provider import IconProvider

class DrawerDetails(QWidget):
    """Painel de opções e disparo de ação para a ferramenta selecionada."""
    back_clicked = Signal()
    execute_clicked = Signal(str, dict) # tool_id, options_dict

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_tool_id: Optional[str] = None
        self.options_widget: Optional[BaseToolOptionsWidget] = None
        self._default_btn_label: str = "Executar Tarefa"

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # 1. Barra Superior de Ação com Botão Voltar
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton(" ← Todas as Ferramentas")
        self.btn_back.setObjectName("BtnDrawerBack")
        self.btn_back.setToolTip("Voltar para o catálogo de ferramentas (Esc)")
        self.btn_back.setCursor(Qt.PointingHandCursor)
        self.btn_back.clicked.connect(self.back_clicked.emit)
        top_bar.addWidget(self.btn_back)

        top_bar.addStretch()

        self.badge_cat = QLabel("Recomendado")
        self.badge_cat.setProperty("class", "BadgeOrange")
        top_bar.addWidget(self.badge_cat)

        layout.addLayout(top_bar)

        # 2. Cabeçalho da Ferramenta com Ícone SVG
        self.header_frame = QFrame()
        self.header_frame.setObjectName("DrawerHeaderFrame")
        h_layout = QVBoxLayout(self.header_frame)
        h_layout.setContentsMargins(0, 0, 0, 8)
        h_layout.setSpacing(4)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)

        self.tool_icon_lbl = QLabel()
        self.tool_icon_lbl.setProperty("class", "ToolCardIconBox")
        self.tool_icon_lbl.setFixedSize(34, 34)
        self.tool_icon_lbl.setAlignment(Qt.AlignCenter)
        title_row.addWidget(self.tool_icon_lbl)

        self.lbl_title = QLabel("Nome da Ferramenta")
        self.lbl_title.setObjectName("DrawerToolTitle")
        self.lbl_title.setWordWrap(True)
        title_row.addWidget(self.lbl_title, stretch=1)
        h_layout.addLayout(title_row)

        self.lbl_desc = QLabel("Descrição detalhada da operação a ser realizada no processo.")
        self.lbl_desc.setProperty("class", "ToolCardDesc")
        self.lbl_desc.setWordWrap(True)
        h_layout.addWidget(self.lbl_desc)

        layout.addWidget(self.header_frame)

        # 3. Corpo Rolável com Opções Específicas
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("DrawerScrollArea")
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.options_container = QWidget()
        self.options_container.setObjectName("DrawerOptionsContainer")
        self.options_layout = QVBoxLayout(self.options_container)
        self.options_layout.setContentsMargins(0, 0, 4, 0)
        self.options_layout.setSpacing(10)

        self.scroll_area.setWidget(self.options_container)
        layout.addWidget(self.scroll_area, stretch=1)

        # 4. Rodapé Fixo com Botão Executar Primário e Botão Restaurar Padrões
        footer_frame = QFrame()
        footer_frame.setObjectName("DrawerFooterFrame")
        f_layout = QVBoxLayout(footer_frame)
        f_layout.setContentsMargins(0, 8, 0, 0)
        f_layout.setSpacing(6)

        self.btn_execute = QPushButton(" Executar Tarefa")
        self.btn_execute.setObjectName("BtnDrawerExecute")
        self.btn_execute.setIcon(IconProvider.get_icon("play", color="#ffffff", size=14))
        self.btn_execute.setIconSize(QSize(14, 14))
        self.btn_execute.setCursor(Qt.PointingHandCursor)
        self.btn_execute.setMinimumHeight(42)
        self.btn_execute.clicked.connect(self._on_execute_clicked)
        f_layout.addWidget(self.btn_execute)

        self.btn_reset = QPushButton("Restaurar configurações padrão")
        self.btn_reset.setObjectName("BtnDrawerReset")
        self.btn_reset.setCursor(Qt.PointingHandCursor)
        self.btn_reset.clicked.connect(self._on_reset_clicked)
        f_layout.addWidget(self.btn_reset, alignment=Qt.AlignCenter)

        layout.addWidget(footer_frame)

    def load_tool(self, tool_id: str) -> None:
        """Carrega dados e opções da ferramenta selecionada."""
        self.current_tool_id = tool_id
        tool_data = TOOLS_CATALOG.get(tool_id)
        if not tool_data:
            return

        self.lbl_title.setText(tool_data["name"])
        self.lbl_desc.setText(tool_data["desc"])
        self.badge_cat.setText(tool_data["category"])
        self._default_btn_label = f" {tool_data['btn_label']}"
        self.btn_execute.setText(self._default_btn_label)
        self.btn_execute.setEnabled(True)

        icon_name = tool_data.get("icon", "sliders")
        self.tool_icon_lbl.setPixmap(IconProvider.get_pixmap(icon_name, color="#3d5a80", size=22))

        if tool_data["category"] == "Recomendado":
            self.badge_cat.setProperty("class", "BadgeOrange")
        else:
            self.badge_cat.setProperty("class", "BadgeVersion")
        self.badge_cat.style().unpolish(self.badge_cat)
        self.badge_cat.style().polish(self.badge_cat)

        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.options_widget = None

        self.options_widget = create_tool_options_widget(tool_id)
        self.options_layout.addWidget(self.options_widget)
        self.options_layout.addStretch()

    def set_executing_state(self, is_running: bool) -> None:
        """Desabilita temporariamente o botão durante operações para prevenir múltiplos cliques."""
        self.btn_execute.setEnabled(not is_running)
        self.btn_reset.setEnabled(not is_running)
        if is_running:
            self.btn_execute.setText(" Processando...")
        else:
            self.btn_execute.setText(self._default_btn_label)

    def _on_reset_clicked(self) -> None:
        if self.options_widget is not None:
            self.options_widget.reset_options()

    def _on_execute_clicked(self) -> None:
        if not self.current_tool_id or not self.btn_execute.isEnabled():
            return
        options = self.options_widget.get_options() if self.options_widget else {}
        self.execute_clicked.emit(self.current_tool_id, options)
