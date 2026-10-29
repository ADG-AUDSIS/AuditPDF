"""
Coluna 2: Biblioteca Lateral de Arquivos (250px retrátil).
Gerencia processos em análise e histórico recente.
AuditPDF - CGM-Rio.
"""
from pathlib import Path
from typing import Dict, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QFrame, QSizePolicy, QMenu
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QShortcut, QKeySequence

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider

class LibrarySidebar(QWidget):
    """Painel lateral retrátil de 250px com processos abertos e histórico."""
    file_selected = Signal(str)
    file_removed = Signal(str)
    add_file_requested = Signal()
    toggle_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("LibrarySidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumWidth(220)
        self.setMaximumWidth(270)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.is_collapsed = False
        self._page_counts: Dict[str, int] = {}

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 16, 14, 16)
        layout.setSpacing(12)

        # 1. Cabeçalho de Marca e Versão
        header_layout = QHBoxLayout()
        header_layout.setSpacing(6)

        title_lbl = QLabel("<b>Audit</b><span style='color: #fc814a;'>PDF</span>")
        title_lbl.setObjectName("BrandTitle")
        header_layout.addWidget(title_lbl)

        version_badge = QLabel("v1.0")
        version_badge.setProperty("class", "BadgeVersion")
        header_layout.addWidget(version_badge)

        header_layout.addStretch()

        self.btn_toggle = QPushButton()
        self.btn_toggle.setProperty("class", "ViewerBtnIcon")
        self.btn_toggle.setFixedSize(28, 28)
        self.btn_toggle.setIcon(IconProvider.get_icon("chevron-left", color="#64748b", size=16))
        self.btn_toggle.setIconSize(QSize(16, 16))
        self.btn_toggle.setToolTip("Recolher / Expandir Painel")
        self.btn_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_toggle.clicked.connect(self.toggle_collapse)
        header_layout.addWidget(self.btn_toggle)

        layout.addLayout(header_layout)

        # Divisor estilizado via QSS
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setProperty("class", "HorizontalDivider")
        layout.addWidget(div)

        # 2. Ações de Biblioteca
        lib_header = QHBoxLayout()
        sec_title = QLabel("PROCESSOS EM ANÁLISE")
        sec_title.setObjectName("SectionHeader")
        lib_header.addWidget(sec_title)
        lib_header.addStretch()

        self.btn_remove = QPushButton()
        self.btn_remove.setProperty("class", "ViewerBtnIcon")
        self.btn_remove.setFixedSize(28, 28)
        self.btn_remove.setIcon(IconProvider.get_icon("trash-2", color="#b42318", size=15))
        self.btn_remove.setIconSize(QSize(15, 15))
        self.btn_remove.setToolTip("Remover processo selecionado da biblioteca (Delete)")
        self.btn_remove.setCursor(Qt.PointingHandCursor)
        self.btn_remove.clicked.connect(self.remove_selected_file)
        lib_header.addWidget(self.btn_remove)

        self.btn_add = QPushButton()
        self.btn_add.setProperty("class", "ViewerBtnIcon")
        self.btn_add.setFixedSize(28, 28)
        self.btn_add.setIcon(IconProvider.get_icon("plus", color="#3d5a80", size=16))
        self.btn_add.setIconSize(QSize(16, 16))
        self.btn_add.setToolTip("Abrir outro documento PDF (Ctrl+O)")
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_file_requested.emit)
        lib_header.addWidget(self.btn_add)
        layout.addLayout(lib_header)

        # 3. Lista de Arquivos
        self.file_list = QListWidget()
        self.file_list.setObjectName("FileList")
        self.file_list.setIconSize(QSize(16, 16))
        self.file_list.setWordWrap(False)
        self.file_list.setTextElideMode(Qt.ElideMiddle)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.file_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self._on_context_menu)
        QShortcut(QKeySequence(Qt.Key_Delete), self.file_list, self.remove_selected_file, context=Qt.WidgetWithChildrenShortcut)
        self.file_list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.file_list, stretch=1)

        # 4. Rodapé com botão de abertura rápida
        self.btn_open_bottom = QPushButton(" Novo Arquivo PDF")
        self.btn_open_bottom.setIcon(IconProvider.get_icon("file-up", color="#3d5a80", size=15))
        self.btn_open_bottom.setIconSize(QSize(15, 15))
        self.btn_open_bottom.setCursor(Qt.PointingHandCursor)
        self.btn_open_bottom.clicked.connect(self.add_file_requested.emit)
        layout.addWidget(self.btn_open_bottom)

        self.refresh_recent_files()

    def toggle_collapse(self) -> None:
        """Alterna visibilidade do painel lateral retrátil."""
        self.is_collapsed = not self.is_collapsed
        if self.is_collapsed:
            self.setVisible(False)
            self.btn_toggle.setIcon(IconProvider.get_icon("chevron-right", color="#64748b", size=16))
        else:
            self.setVisible(True)
            self.btn_toggle.setIcon(IconProvider.get_icon("chevron-left", color="#64748b", size=16))
        self.toggle_requested.emit()

    def refresh_recent_files(self) -> None:
        """Atualiza a lista visual a partir do settings com ícones SVG e metadados."""
        self.file_list.clear()
        pdf_icon = IconProvider.get_icon("file-text", color="#3d5a80", size=16)
        for f_path in settings.recent_files:
            p = Path(f_path)
            if p.exists():
                resolved_str = str(p.resolve())
                size_mb = round(p.stat().st_size / (1024 * 1024), 2)
                pgs = self._page_counts.get(resolved_str)
                meta = f" ({pgs} fls • {size_mb} MB)" if pgs else f" ({size_mb} MB)"
                item = QListWidgetItem(pdf_icon, f"{p.name}{meta}")
                item.setToolTip(f"{p.name}\nCaminho: {resolved_str}\nTamanho: {size_mb} MB")
                item.setData(Qt.UserRole, resolved_str)
                self.file_list.addItem(item)

                row_widget = QWidget()
                row_widget.setObjectName("FileItemRowWidget")
                row_widget.setAttribute(Qt.WA_TranslucentBackground, True)
                row_layout = QHBoxLayout(row_widget)
                row_layout.setContentsMargins(0, 0, 4, 0)
                row_layout.setSpacing(0)
                row_layout.addStretch(1)

                btn_del = QPushButton()
                btn_del.setProperty("class", "FileItemRemoveBtn")
                btn_del.setFixedSize(22, 22)
                btn_del.setIcon(IconProvider.get_icon("x", color="#64748b", size=13))
                btn_del.setIconSize(QSize(13, 13))
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setToolTip(f"Remover {p.name} da biblioteca")
                btn_del.clicked.connect(lambda checked=False, fp=resolved_str: self.remove_file(fp))
                row_layout.addWidget(btn_del)

                self.file_list.setItemWidget(item, row_widget)

    def add_active_file(self, file_path: str, page_count: Optional[int] = None) -> None:
        """Adiciona e seleciona um arquivo aberto."""
        resolved = str(Path(file_path).resolve())
        if page_count is not None:
            self._page_counts[resolved] = page_count
        settings.add_recent_file(resolved)
        self.refresh_recent_files()
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            if item.data(Qt.UserRole) == resolved:
                self.file_list.setCurrentItem(item)
                break

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        f_path = item.data(Qt.UserRole)
        if f_path:
            self.file_selected.emit(f_path)

    def remove_file(self, file_path: str) -> None:
        try:
            resolved = str(Path(file_path).resolve())
        except Exception:
            resolved = str(file_path)
        self._page_counts.pop(resolved, None)
        self._page_counts.pop(file_path, None)
        settings.remove_recent_file(file_path)
        self.refresh_recent_files()
        self.file_removed.emit(resolved)

    def remove_selected_file(self) -> None:
        item = self.file_list.currentItem()
        if item:
            f_path = item.data(Qt.UserRole)
            if f_path:
                self.remove_file(f_path)

    def _on_context_menu(self, pos) -> None:
        item = self.file_list.itemAt(pos)
        if not item:
            return
        f_path = item.data(Qt.UserRole)
        if not f_path:
            return
        menu = QMenu(self)
        del_action = menu.addAction(IconProvider.get_icon("trash-2", color="#b42318", size=14), "Remover da biblioteca")
        del_action.triggered.connect(lambda: self.remove_file(f_path))
        menu.exec(self.file_list.mapToGlobal(pos))
