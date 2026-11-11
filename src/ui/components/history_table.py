"""
Componente de Histórico Recente de Documentos (HistoryTable e HistorySectionCard).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Design System Institucional e Arquitetura Bento (100% Offline).
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.db.repository import get_recent_sessions
from src.ui.components.icon_provider import IconProvider

logger = logging.getLogger("AuditPDF.HistoryTable")


def format_file_size(size_bytes: int) -> str:
    """Formata tamanho de arquivo em bytes para formato legível (KB ou MB)."""
    if size_bytes <= 0:
        return "0 KB"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def format_session_date(iso_str: str) -> str:
    """Formata data ISO para formato amigável (ex: 'Hoje 09:42' ou 'DD/MM/AAAA HH:MM')."""
    if not iso_str:
        return "—"
    try:
        # Trata formato ISO (ex: 2026-11-11T09:42:00Z)
        clean_str = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_str)
        now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
        if dt.date() == now.date():
            return f"Hoje {dt.strftime('%H:%M')}"
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        # Fallback para string truncada
        return iso_str[:16].replace("T", " ")


class SectionHeadline(QWidget):
    """Título com filete laranja institucional de 2.5px conforme protótipo Bento."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setProperty("class", "SectionHeadline")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.label = QLabel(text, self)
        self.label.setProperty("class", "SectionHeadlineText")
        font = QFont("Hepta Slab", 11)
        font.setBold(True)
        self.label.setFont(font)
        layout.addWidget(self.label)

        self.stripe = QFrame(self)
        self.stripe.setProperty("class", "SectionHeadlineStripe")
        self.stripe.setFixedSize(44, 3)
        layout.addWidget(self.stripe)

    def setText(self, text: str) -> None:
        self.label.setText(text)


class HistoryTableWidget(QTableWidget):
    """
    Tabela de exibição de sessões e processos históricos com 7 colunas no padrão Bento.
    """

    view_document_requested = Signal(str)
    export_excel_requested = Signal(str)
    review_alerts_requested = Signal(str)
    download_pdf_requested = Signal(str)

    COL_ID = 0
    COL_DOC = 1
    COL_PAGES = 2
    COL_SIZE = 3
    COL_DATE = 4
    COL_STATUS = 5
    COL_ACTIONS = 6

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(0, 7, parent)
        self.setObjectName("HistoryTableWidget")
        self.setProperty("class", "HistoryTable")

        headers = [
            "ID",
            "Processo / Documento",
            "Páginas",
            "Tamanho",
            "Data",
            "Status",
            "Ações",
        ]
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAlternatingRowColors(False)

        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.resizeSection(self.COL_ID, 50)
        header.setSectionResizeMode(self.COL_DOC, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(self.COL_PAGES, 80)
        header.resizeSection(self.COL_SIZE, 90)
        header.resizeSection(self.COL_DATE, 120)
        header.resizeSection(self.COL_STATUS, 125)
        header.resizeSection(self.COL_ACTIONS, 150)

        self.cellDoubleClicked.connect(self._on_cell_double_clicked)

    def _on_cell_double_clicked(self, row: int, column: int) -> None:
        file_path = self.get_row_file_path(row)
        if file_path:
            self.view_document_requested.emit(file_path)

    def get_row_file_path(self, row: int) -> str:
        item = self.item(row, self.COL_ID)
        if item:
            return item.data(Qt.ItemDataRole.UserRole) or ""
        return ""

    def populate_sessions(self, sessions: List[Dict[str, Any]]) -> None:
        """Preenche a tabela com as sessões fornecidas."""
        self.setRowCount(0)
        self.setRowCount(len(sessions))

        for row_idx, s in enumerate(sessions):
            self.setRowHeight(row_idx, 52)
            session_id = s.get("id", row_idx + 1)
            file_path = s.get("file_path", "")
            p = Path(file_path)
            file_name = p.name or f"Processo_{session_id}.pdf"
            page_count = s.get("page_count", 0)
            file_size = s.get("file_size_bytes", 0)
            date_str = format_session_date(s.get("created_at", ""))
            raw_status = (s.get("status") or "ACTIVE").upper()

            # 1. ID
            item_id = QTableWidgetItem(f"#{session_id:03d}")
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_id.setData(Qt.ItemDataRole.UserRole, file_path)
            mono_font = QFont("JetBrains Mono", 10)
            mono_font.setStyleHint(QFont.StyleHint.Monospace)
            item_id.setFont(mono_font)
            item_id.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.setItem(row_idx, self.COL_ID, item_id)

            # 2. Processo / Documento (Célula Bento com ícone suave e caminho)
            cell_doc = QWidget()
            layout_doc = QHBoxLayout(cell_doc)
            layout_doc.setContentsMargins(8, 4, 8, 4)
            layout_doc.setSpacing(10)

            # Badge/Ícone PDF
            icon_box = QLabel("PDF", cell_doc)
            icon_box.setProperty("class", "FileIconPdf")
            icon_box.setFixedSize(28, 28)
            icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout_doc.addWidget(icon_box)

            # Textos: Título e metadados
            info_layout = QVBoxLayout()
            info_layout.setContentsMargins(0, 0, 0, 0)
            info_layout.setSpacing(1)

            lbl_name = QLabel(file_name, cell_doc)
            lbl_name.setProperty("class", "FileNameTitle")
            lbl_name.setFont(QFont("Barlow Semi Condensed", 10, QFont.Weight.Bold))
            info_layout.addWidget(lbl_name)

            parent_folder = p.parent.name if p.parent.name else "CGM-Rio • Auditoria Geral"
            lbl_sub = QLabel(f"{parent_folder} • Autos de Processo", cell_doc)
            lbl_sub.setProperty("class", "FileNameSubtitle")
            lbl_sub.setFont(QFont("Barlow Semi Condensed", 9))
            info_layout.addWidget(lbl_sub)

            layout_doc.addLayout(info_layout, stretch=1)
            self.setCellWidget(row_idx, self.COL_DOC, cell_doc)

            # 3. Páginas
            item_pages = QTableWidgetItem(f"{page_count} pgs")
            item_pages.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_pages.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.setItem(row_idx, self.COL_PAGES, item_pages)

            # 4. Tamanho
            item_size = QTableWidgetItem(format_file_size(file_size))
            item_size.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_size.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.setItem(row_idx, self.COL_SIZE, item_size)

            # 5. Data
            item_date = QTableWidgetItem(date_str)
            item_date.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_date.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.setItem(row_idx, self.COL_DATE, item_date)

            # 6. Status (Badge)
            status_category, status_label, status_class = self._resolve_status_info(raw_status)
            cell_status = QWidget()
            layout_status = QHBoxLayout(cell_status)
            layout_status.setContentsMargins(4, 4, 4, 4)
            layout_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

            lbl_badge = QLabel(status_label, cell_status)
            lbl_badge.setProperty("class", status_class)
            lbl_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout_status.addWidget(lbl_badge)
            self.setCellWidget(row_idx, self.COL_STATUS, cell_status)

            # 7. Ações
            cell_actions = QWidget()
            layout_actions = QHBoxLayout(cell_actions)
            layout_actions.setContentsMargins(4, 4, 4, 4)
            layout_actions.setSpacing(6)
            layout_actions.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_view = QPushButton("Visualizar", cell_actions)
            btn_view.setProperty("class", "TableActionBtn")
            btn_view.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_view.clicked.connect(lambda chk=False, fp=file_path: self.view_document_requested.emit(fp))
            layout_actions.addWidget(btn_view)

            if status_category == "atencao":
                btn_extra = QPushButton("Revisar", cell_actions)
                btn_extra.setProperty("class", "TableActionBtn")
                btn_extra.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_extra.clicked.connect(lambda chk=False, fp=file_path: self.review_alerts_requested.emit(fp))
                layout_actions.addWidget(btn_extra)
            elif status_category == "em-andamento":
                btn_extra = QPushButton("Fila", cell_actions)
                btn_extra.setProperty("class", "TableActionBtn")
                btn_extra.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_extra.clicked.connect(lambda chk=False, fp=file_path: self.view_document_requested.emit(fp))
                layout_actions.addWidget(btn_extra)
            else:
                btn_extra = QPushButton("Excel", cell_actions)
                btn_extra.setProperty("class", "TableActionBtn")
                btn_extra.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_extra.clicked.connect(lambda chk=False, fp=file_path: self.export_excel_requested.emit(fp))
                layout_actions.addWidget(btn_extra)

            self.setCellWidget(row_idx, self.COL_ACTIONS, cell_actions)

    def _resolve_status_info(self, raw_status: str) -> tuple[str, str, str]:
        """Classifica status em (categoria, rótulo_visual, classe_css)."""
        raw = raw_status.upper()
        if "ALERT" in raw or "WARN" in raw or "ATENCAO" in raw:
            return "atencao", "Alertas OCR", "StatusTagAtencao"
        if "QUEUE" in raw or "RUN" in raw or "ANDAMENTO" in raw or "PENDING" in raw:
            return "em-andamento", "Em Fila", "StatusTagAndamento"
        # Padrão: Concluído / Ativo
        return "concluido", "Concluído", "StatusTagConcluido"

    def filter_by_category(self, category: str) -> None:
        """Filtra as linhas visíveis por categoria ('todos', 'concluido', 'atencao', 'em-andamento')."""
        cat = category.lower()
        for row in range(self.rowCount()):
            if cat == "todos":
                self.setRowHidden(row, False)
                continue

            status_widget = self.cellWidget(row, self.COL_STATUS)
            if not status_widget:
                self.setRowHidden(row, False)
                continue

            badge = status_widget.findChild(QLabel)
            badge_class = badge.property("class") if badge else ""

            match = False
            if cat in ("concluido", "concluidos") and "Concluido" in badge_class:
                match = True
            elif cat in ("atencao", "alertas") and "Atencao" in badge_class:
                match = True
            elif cat in ("em-andamento", "fila") and "Andamento" in badge_class:
                match = True

            self.setRowHidden(row, not match)


class HistorySectionCard(QFrame):
    """
    Card Modular Bento contendo cabeçalho com SectionHeadline, abas de filtro
    e a tabela de histórico com alternância para EmptyState.
    """

    view_document_requested = Signal(str)
    export_excel_requested = Signal(str)
    review_alerts_requested = Signal(str)
    download_pdf_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("CardHistorySection")
        self.setProperty("class", "BentoCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._sessions_data: List[Dict[str, Any]] = []

        self._init_ui()
        self.refresh_history()

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)

        # 1. Cabeçalho com Título e Abas de Filtro
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)

        self.headline = SectionHeadline("HISTÓRICO RECENTE DE DOCUMENTOS", self)
        header_layout.addWidget(self.headline)
        header_layout.addStretch(1)

        # Abas de filtro
        self.filter_container = QFrame(self)
        self.filter_container.setObjectName("FilterTabsContainer")
        self.filter_container.setProperty("class", "FilterTabs")
        filter_layout = QHBoxLayout(self.filter_container)
        filter_layout.setContentsMargins(3, 3, 3, 3)
        filter_layout.setSpacing(4)

        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)

        self.tab_todos = QPushButton("Todos (0)", self.filter_container)
        self.tab_todos.setObjectName("FilterTabTodos")
        self.tab_todos.setProperty("class", "FilterTab")
        self.tab_todos.setCheckable(True)
        self.tab_todos.setChecked(True)
        self.tab_todos.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_group.addButton(self.tab_todos)
        filter_layout.addWidget(self.tab_todos)

        self.tab_concluidos = QPushButton("Concluídos (0)", self.filter_container)
        self.tab_concluidos.setObjectName("FilterTabConcluidos")
        self.tab_concluidos.setProperty("class", "FilterTab")
        self.tab_concluidos.setCheckable(True)
        self.tab_concluidos.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_group.addButton(self.tab_concluidos)
        filter_layout.addWidget(self.tab_concluidos)

        self.tab_alertas = QPushButton("Com Alertas (0)", self.filter_container)
        self.tab_alertas.setObjectName("FilterTabAlertas")
        self.tab_alertas.setProperty("class", "FilterTab")
        self.tab_alertas.setCheckable(True)
        self.tab_alertas.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_group.addButton(self.tab_alertas)
        filter_layout.addWidget(self.tab_alertas)

        self.tab_fila = QPushButton("Em Fila (0)", self.filter_container)
        self.tab_fila.setObjectName("FilterTabFila")
        self.tab_fila.setProperty("class", "FilterTab")
        self.tab_fila.setCheckable(True)
        self.tab_fila.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_group.addButton(self.tab_fila)
        filter_layout.addWidget(self.tab_fila)

        header_layout.addWidget(self.filter_container)
        main_layout.addLayout(header_layout)

        # Conexões dos filtros
        self.tab_todos.clicked.connect(lambda: self.table.filter_by_category("todos"))
        self.tab_concluidos.clicked.connect(lambda: self.table.filter_by_category("concluido"))
        self.tab_alertas.clicked.connect(lambda: self.table.filter_by_category("atencao"))
        self.tab_fila.clicked.connect(lambda: self.table.filter_by_category("em-andamento"))

        # 2. Container Central Stacked (Tabela vs EmptyState)
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("HistoryContentStack")

        # Página 0: Tabela de Histórico
        self.table_container = QFrame(self.stack)
        self.table_container.setProperty("class", "TableContainer")
        tbl_layout = QVBoxLayout(self.table_container)
        tbl_layout.setContentsMargins(0, 0, 0, 0)
        tbl_layout.setSpacing(0)

        self.table = HistoryTableWidget(self.table_container)
        tbl_layout.addWidget(self.table)
        self.stack.addWidget(self.table_container)

        # Página 1: EmptyState
        self.empty_state = self._create_empty_state()
        self.stack.addWidget(self.empty_state)

        main_layout.addWidget(self.stack, stretch=1)

        # Conectar sinais da tabela aos sinais públicos do card
        self.table.view_document_requested.connect(self.view_document_requested.emit)
        self.table.export_excel_requested.connect(self.export_excel_requested.emit)
        self.table.review_alerts_requested.connect(self.review_alerts_requested.emit)
        self.table.download_pdf_requested.connect(self.download_pdf_requested.emit)

    def _create_empty_state(self) -> QFrame:
        """Cria container de estado vazio institucional."""
        frame = QFrame()
        frame.setObjectName("HistoryEmptyState")
        frame.setProperty("class", "HistoryEmptyContainer")

        layout = QVBoxLayout(frame)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(24, 32, 24, 32)
        layout.setSpacing(10)

        icon_lbl = QLabel(frame)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(IconProvider.get_pixmap("file-text", color="#aab9cf", size=40))
        layout.addWidget(icon_lbl)

        lbl_msg = QLabel("Nenhum documento processado ainda.", frame)
        lbl_msg.setObjectName("HistoryEmptyTitle")
        lbl_msg.setProperty("class", "EmptyStateTitle")
        lbl_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_msg.setFont(QFont("Barlow Semi Condensed", 12, QFont.Weight.Bold))
        layout.addWidget(lbl_msg)

        lbl_sub = QLabel(
            "Arraste autos de processo, PDFs ou imagens na área de upload acima para iniciar a auditoria.",
            frame,
        )
        lbl_sub.setObjectName("HistoryEmptySubtitle")
        lbl_sub.setProperty("class", "EmptyStateSubtitle")
        lbl_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_sub.setWordWrap(True)
        lbl_sub.setFont(QFont("Barlow Semi Condensed", 10))
        layout.addWidget(lbl_sub)

        return frame

    def refresh_history(self) -> None:
        """Recarrega os registros de sessões diretamente do repositório SQLite."""
        try:
            sessions = get_recent_sessions(limit=50)
            self.set_sessions(sessions)
        except Exception as e:
            logger.debug(f"Erro ao carregar histórico de sessões do banco: {e}")
            self.set_sessions([])

    def set_sessions(self, sessions: List[Dict[str, Any]]) -> None:
        """Atualiza a lista interna de sessões, contadores de abas e a tabela."""
        self._sessions_data = sessions or []

        if not self._sessions_data:
            self.stack.setCurrentIndex(1)  # Empty State
            self._update_tab_counters(0, 0, 0, 0)
            self.table.populate_sessions([])
            return

        self.stack.setCurrentIndex(0)  # Tabela
        self.table.populate_sessions(self._sessions_data)

        # Calcula contagens para as abas
        total = len(self._sessions_data)
        concluidos = 0
        alertas = 0
        fila = 0

        for s in self._sessions_data:
            status = (s.get("status") or "").upper()
            if "ALERT" in status or "WARN" in status or "ATENCAO" in status:
                alertas += 1
            elif "QUEUE" in status or "RUN" in status or "ANDAMENTO" in status or "PENDING" in status:
                fila += 1
            else:
                concluidos += 1

        self._update_tab_counters(total, concluidos, alertas, fila)

        # Restaura filtro ativo
        if self.tab_concluidos.isChecked():
            self.table.filter_by_category("concluido")
        elif self.tab_alertas.isChecked():
            self.table.filter_by_category("atencao")
        elif self.tab_fila.isChecked():
            self.table.filter_by_category("em-andamento")
        else:
            self.table.filter_by_category("todos")

    def _update_tab_counters(self, total: int, concluidos: int, alertas: int, fila: int) -> None:
        self.tab_todos.setText(f"Todos ({total})")
        self.tab_concluidos.setText(f"Concluídos ({concluidos})")
        self.tab_alertas.setText(f"Com Alertas ({alertas})")
        self.tab_fila.setText(f"Em Fila ({fila})")

    def get_sessions(self) -> List[Dict[str, Any]]:
        return self._sessions_data
