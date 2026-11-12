"""
Painel 1 da Gaveta Direita: Catálogo das 4 Ferramentas Especializadas (drawer_catalogue).
AuditPDF - CGM-Rio.
Design alinhado ao protótipo Bento Modular com SectionHeadline, busca instantânea e Resumo da Sessão.
"""
from typing import Dict, Any, List, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QScrollArea, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal

from src.config.constants import TOOLS_CATALOG
from src.ui.components.icon_provider import IconProvider
from src.ui.components.history_table import SectionHeadline


class ToolItemWidget(QFrame):
    """Card individual clicável de ação especializada no catálogo Bento."""
    clicked = Signal(str)  # tool_id

    def __init__(self, tool_data: Dict[str, Any], is_recommended: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.tool_id = tool_data["id"]
        self.setProperty("class", "ToolActionCard")
        self.setObjectName(f"ToolActionCard_{self.tool_id}")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(84)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)

        # 1. Top row: Ícone temático + Título em negrito + Badge de Recomendado
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(7)

        icon_box = QLabel(self)
        icon_box.setProperty("class", "ToolActionIconBox")
        icon_box.setFixedSize(18, 18)
        icon_box.setAlignment(Qt.AlignCenter)

        icon_color_map = {
            "ocr": "#fc814a",       # Laranja CGM
            "local-ai": "#3d5a80",  # Azul CGM
            "tables": "#15803d",    # Verde institucional
            "auditner": "#d97706",  # Amarelo/âmbar institucional
        }
        icon_color = icon_color_map.get(self.tool_id, "#3d5a80")
        icon_name = tool_data.get("icon", "sliders")
        icon_box.setPixmap(IconProvider.get_pixmap(icon_name, color=icon_color, size=16))
        top_row.addWidget(icon_box)

        title = QLabel(tool_data["name"], self)
        title.setProperty("class", "ToolActionTitle")
        top_row.addWidget(title)

        top_row.addStretch(1)

        if is_recommended or tool_data.get("category") == "Recomendado" or self.tool_id == "ocr":
            badge = QLabel("RECOMENDADO", self)
            badge.setObjectName("BadgeRecommended")
            badge.setProperty("class", "BadgeTagRec")
            top_row.addWidget(badge)

        layout.addLayout(top_row)

        # 2. Descrição concisa uniforme de 2 linhas conforme Image 2
        desc_map = {
            "ocr": "Tesseract 5 + NuExtract3 / Qwen3-VL com camada invisível lossless (PDF/A).",
            "local-ai": "Reconhecimento de manuscritos, carimbos e rubricas sob as 8 regras institucionais CGM.",
            "tables": "Detecção morfológica Lattice/Stream com valores em float IEEE-754 e fórmula =SOMA().",
            "auditner": "Validação Módulo 11 (CPF/CNPJ), detecção de valores monetários e tarjamento digital.",
        }
        short_desc = desc_map.get(self.tool_id, tool_data.get("desc", ""))
        desc = QLabel(short_desc, self)
        desc.setProperty("class", "ToolActionDesc")
        desc.setWordWrap(True)
        layout.addWidget(desc)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.tool_id)


class DrawerCatalogue(QWidget):
    """Catálogo das 4 ferramentas oficiais com busca instantânea e resumo da sessão atual."""
    tool_selected = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.tool_widgets: List[ToolItemWidget] = []
        self._init_ui()
        self.refresh_session_metrics()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # 1. Cabeçalho com filete laranja e subtítulo informativo
        self.headline = SectionHeadline("AÇÕES ESPECIALIZADAS", self)
        layout.addWidget(self.headline)

        self.subtitle = QLabel("Clique em uma ferramenta para abrir suas configurações:", self)
        self.subtitle.setObjectName("CatalogueSubtitle")
        self.subtitle.setProperty("class", "CatalogueSubtitle")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        # 2. Campo de busca instantânea (mantido para compatibilidade, oculto conforme Image 2)
        self.search_tools = QLineEdit(self)
        self.search_tools.setObjectName("ToolFilterInput")
        self.search_tools.setPlaceholderText("Filtrar ferramentas (ex: ocr, ia, tabelas, lgpd)...")
        self.search_tools.setMinimumHeight(34)
        self.search_tools.setClearButtonEnabled(True)
        self.search_tools.textChanged.connect(self.filter_tools)
        self.search_tools.setVisible(False)
        layout.addWidget(self.search_tools)

        # 3. Lista vertical com as 4 ferramentas oficiais em ScrollArea
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setObjectName("CatalogueScrollArea")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        container.setObjectName("CatalogueContainer")
        self.container_layout = QVBoxLayout(container)
        self.container_layout.setContentsMargins(0, 0, 2, 0)
        self.container_layout.setSpacing(10)

        official_tools = ["ocr", "local-ai", "tables", "auditner"]
        for tid in official_tools:
            tool_data = TOOLS_CATALOG.get(tid)
            if not tool_data:
                continue
            is_rec = (tid == "ocr")
            widget = ToolItemWidget(tool_data, is_recommended=is_rec, parent=container)
            widget.clicked.connect(self.tool_selected.emit)
            self.container_layout.addWidget(widget)
            self.tool_widgets.append(widget)

        self.lbl_empty_filter = QLabel("Nenhuma ferramenta encontrada com este termo.", container)
        self.lbl_empty_filter.setObjectName("CatalogueEmptyFilter")
        self.lbl_empty_filter.setAlignment(Qt.AlignCenter)
        self.lbl_empty_filter.setWordWrap(True)
        self.lbl_empty_filter.setVisible(False)
        self.container_layout.addWidget(self.lbl_empty_filter)

        self.container_layout.addStretch(1)
        scroll.setWidget(container)
        layout.addWidget(scroll, stretch=1)

        # 4. Card inferior de Resumo da Sessão Atual
        self.summary_box = QFrame(self)
        self.summary_box.setObjectName("AuditSummaryBox")
        self.summary_box.setAttribute(Qt.WA_StyledBackground, True)

        sum_layout = QVBoxLayout(self.summary_box)
        sum_layout.setContentsMargins(12, 10, 12, 10)
        sum_layout.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(5)

        title_icon = QLabel(self.summary_box)
        title_icon.setPixmap(IconProvider.get_pixmap("clock", color="#fc814a", size=13))
        title_row.addWidget(title_icon)

        title_lbl = QLabel("RESUMO DA SESSÃO ATUAL", self.summary_box)
        title_lbl.setObjectName("AuditSummaryTitle")
        title_lbl.setProperty("class", "AuditSummaryTitle")
        title_row.addWidget(title_lbl)
        title_row.addStretch(1)
        sum_layout.addLayout(title_row)

        grid_layout = QHBoxLayout()
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(8)

        # Métrica 1: Documentos Auditados
        box_docs = QFrame(self.summary_box)
        box_docs.setProperty("class", "SummaryMetricBox")
        box_docs.setAttribute(Qt.WA_StyledBackground, True)
        bd_layout = QVBoxLayout(box_docs)
        bd_layout.setContentsMargins(8, 6, 8, 6)
        bd_layout.setSpacing(2)

        self.lbl_docs_value = QLabel("0", box_docs)
        self.lbl_docs_value.setObjectName("MetricDocsValue")
        self.lbl_docs_value.setProperty("class", "MetricValue")
        bd_layout.addWidget(self.lbl_docs_value)

        lbl_docs_name = QLabel("Documentos Auditados", box_docs)
        lbl_docs_name.setProperty("class", "MetricLabel")
        lbl_docs_name.setWordWrap(True)
        bd_layout.addWidget(lbl_docs_name)

        grid_layout.addWidget(box_docs, stretch=1)

        # Métrica 2: Páginas Processadas
        box_pages = QFrame(self.summary_box)
        box_pages.setProperty("class", "SummaryMetricBox")
        box_pages.setAttribute(Qt.WA_StyledBackground, True)
        bp_layout = QVBoxLayout(box_pages)
        bp_layout.setContentsMargins(8, 6, 8, 6)
        bp_layout.setSpacing(2)

        self.lbl_pages_value = QLabel("0", box_pages)
        self.lbl_pages_value.setObjectName("MetricPagesValue")
        self.lbl_pages_value.setProperty("class", "MetricValue")
        bp_layout.addWidget(self.lbl_pages_value)

        lbl_pages_name = QLabel("Páginas Processadas", box_pages)
        lbl_pages_name.setProperty("class", "MetricLabel")
        lbl_pages_name.setWordWrap(True)
        bp_layout.addWidget(lbl_pages_name)

        grid_layout.addWidget(box_pages, stretch=1)
        sum_layout.addLayout(grid_layout)

        layout.addWidget(self.summary_box)

    def refresh_session_metrics(self) -> None:
        """Consulta métricas reais do repositório SQLite e atualiza os contadores na UI."""
        try:
            from src.db.repository import get_session_metrics
            metrics = get_session_metrics()
            docs = metrics.get("documents_count", metrics.get("session_count", metrics.get("count", 0))) or 0
            pages = metrics.get("pages_count", metrics.get("total_pages", metrics.get("pages", 0))) or 0
            self.lbl_docs_value.setText(f"{int(docs):,}".replace(",", "."))
            self.lbl_pages_value.setText(f"{int(pages):,}".replace(",", "."))
        except Exception:
            self.lbl_docs_value.setText("0")
            self.lbl_pages_value.setText("0")

    def refresh_ram(self) -> None:
        """Compatibilidade: sincroniza métricas da sessão."""
        self.refresh_session_metrics()

    def filter_tools(self, query: str) -> None:
        """Filtra ferramentas em tempo real pelo nome, categoria ou descrição."""
        q = query.strip().lower()
        any_visible = False

        for w in self.tool_widgets:
            t_data = TOOLS_CATALOG.get(w.tool_id, {})
            match = (
                not q
                or q in t_data.get("name", "").lower()
                or q in t_data.get("desc", "").lower()
                or q in t_data.get("category", "").lower()
                or q in w.tool_id.lower()
            )
            w.setVisible(match)
            if match:
                any_visible = True

        self.lbl_empty_filter.setVisible(not any_visible)

    def _filter_tools(self, query: str) -> None:
        self.filter_tools(query)
