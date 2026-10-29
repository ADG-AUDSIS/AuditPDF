"""
Painel 1 da Gaveta Direita: Catálogo das 4 Ferramentas Essenciais (IA & Auditoria) com Busca (drawer_catalogue).
AuditPDF - CGM-Rio.
Utiliza ícones vetoriais SVG e padronização visual da CGM.
"""
from typing import Dict, Any, List, Tuple
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QScrollArea, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal

from src.config.constants import TOOLS_CATALOG, TOOL_GROUPS
from src.core.memory_governor import MemoryGovernor
from src.ui.components.icon_provider import IconProvider

class ToolItemWidget(QFrame):
    """Item clicável individual de uma ferramenta no catálogo com ícone vetorial SVG."""
    clicked = Signal(str) # tool_id

    def __init__(self, tool_data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.tool_id = tool_data["id"]
        self.setProperty("class", "ToolCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(12)

        # 1. Ícone vetorial SVG em container suave
        icon_box = QLabel()
        icon_box.setProperty("class", "ToolCardIconBox")
        icon_box.setFixedSize(34, 34)
        icon_box.setAlignment(Qt.AlignCenter)
        icon_name = tool_data.get("icon", "sliders")
        icon_box.setPixmap(IconProvider.get_pixmap(icon_name, color="#3d5a80", size=20))
        layout.addWidget(icon_box)

        # 2. Informações da ferramenta
        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)

        title = QLabel(tool_data["name"])
        title.setProperty("class", "ToolCardTitle")
        info_layout.addWidget(title)

        desc = QLabel(tool_data["desc"])
        desc.setProperty("class", "ToolCardDesc")
        desc.setWordWrap(True)
        info_layout.addWidget(desc)

        layout.addLayout(info_layout, stretch=1)

        # 3. Seta discreta SVG
        arrow_lbl = QLabel()
        arrow_lbl.setPixmap(IconProvider.get_pixmap("chevron-right", color="#94a3b8", size=14))
        layout.addWidget(arrow_lbl)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.tool_id)

class DrawerCatalogue(QWidget):
    """Catálogo completo agrupado das 14 ferramentas com filtro instantâneo e telemetria de RAM."""
    tool_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tool_widgets: List[ToolItemWidget] = []
        self.group_sections: List[Tuple[QLabel, List[ToolItemWidget]]] = []
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # 1. Cabeçalho de Status da Estação (100% Offline / Teto de RAM) estilizado via theme.qss
        status_box = QFrame()
        status_box.setObjectName("StatusHeader")
        status_box.setAttribute(Qt.WA_StyledBackground, True)
        sb_layout = QVBoxLayout(status_box)
        sb_layout.setContentsMargins(10, 8, 10, 8)
        sb_layout.setSpacing(3)

        status_row = QHBoxLayout()
        status_row.setSpacing(6)

        shield_icon = QLabel()
        shield_icon.setPixmap(IconProvider.get_pixmap("shield-check", color="#15803d", size=16))
        status_row.addWidget(shield_icon)

        status_title = QLabel("Sistema 100% Offline (Pronto)")
        status_title.setObjectName("StatusHeaderTitle")
        status_row.addWidget(status_title)
        status_row.addStretch()

        sb_layout.addLayout(status_row)

        ram_mb = int(MemoryGovernor.get_pipeline_rss_mb())
        self.lbl_ram_status = QLabel(f"Memória RAM em uso: {ram_mb} MB / 2.000 MB")
        self.lbl_ram_status.setObjectName("StatusHeaderSub")
        sb_layout.addWidget(self.lbl_ram_status)

        layout.addWidget(status_box)

        # 2. Campo de Busca Instantânea de Ferramentas
        self.search_tools = QLineEdit()
        self.search_tools.setObjectName("ToolFilterInput")
        self.search_tools.setPlaceholderText("Filtrar ferramentas (ex: ocr, ia, manuscritos, pdf/a)...")
        self.search_tools.setMinimumHeight(34)
        self.search_tools.setClearButtonEnabled(True)
        self.search_tools.textChanged.connect(self.filter_tools)
        layout.addWidget(self.search_tools)

        # 3. Lista Rolável Agrupada das 4 Ferramentas Essenciais (IA & Auditoria)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("CatalogueScrollArea")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        container.setObjectName("CatalogueContainer")
        self.container_layout = QVBoxLayout(container)
        self.container_layout.setContentsMargins(0, 0, 2, 0)
        self.container_layout.setSpacing(10)

        for group_name, tool_ids in TOOL_GROUPS:
            group_lbl = QLabel(group_name.upper())
            group_lbl.setProperty("class", "ToolCardCategory")
            self.container_layout.addWidget(group_lbl)

            group_items: List[ToolItemWidget] = []
            for tid in tool_ids:
                tool_data = TOOLS_CATALOG[tid]
                widget = ToolItemWidget(tool_data)
                widget.clicked.connect(self.tool_selected.emit)
                self.container_layout.addWidget(widget)
                self.tool_widgets.append(widget)
                group_items.append(widget)
            self.group_sections.append((group_lbl, group_items))

        self.lbl_empty_filter = QLabel("Nenhuma ferramenta encontrada com este termo.")
        self.lbl_empty_filter.setObjectName("CatalogueEmptyFilter")
        self.lbl_empty_filter.setAlignment(Qt.AlignCenter)
        self.lbl_empty_filter.setWordWrap(True)
        self.lbl_empty_filter.setVisible(False)
        self.container_layout.addWidget(self.lbl_empty_filter)

        self.container_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll, stretch=1)

    def refresh_ram(self) -> None:
        """Atualiza o contador de RAM no cabeçalho."""
        ram_mb = int(MemoryGovernor.get_pipeline_rss_mb())
        self.lbl_ram_status.setText(f"Memória RAM em uso: {ram_mb} MB / 2.000 MB")

    def filter_tools(self, query: str) -> None:
        """Filtra ferramentas em tempo real pelo nome, categoria ou descrição."""
        q = query.strip().lower()
        any_visible = False

        for group_lbl, items in self.group_sections:
            group_has_visible = False
            for w in items:
                t_data = TOOLS_CATALOG[w.tool_id]
                match = (
                    not q
                    or q in t_data["name"].lower()
                    or q in t_data["desc"].lower()
                    or q in t_data["category"].lower()
                    or q in t_data["id"].lower()
                )
                w.setVisible(match)
                if match:
                    group_has_visible = True
                    any_visible = True
            group_lbl.setVisible(group_has_visible)

        self.lbl_empty_filter.setVisible(not any_visible)

    def _filter_tools(self, query: str) -> None:
        self.filter_tools(query)
