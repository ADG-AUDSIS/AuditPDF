"""
Coluna 2: Biblioteca Lateral de Arquivos (220-270px retrátil).
Gerencia processos em análise e histórico recente no padrão visual SaaS profissional.
AuditPDF - CGM-Rio.

NOTA DE COMPATIBILIDADE (Legado pré-Bento):
Este componente pertence ao layout original pré-Bento e é mantido exclusivamente para
compatibilidade retroativa com a suíte de regressão (tests/test_ui_smoke.py).
A interface gráfica ativa reside em `src/ui/drawers/drawer_library.py`.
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


class FileItemRowWidget(QWidget):
    """Widget de linha individual para o item da biblioteca (SaaS style)."""

    def __init__(
        self,
        item: QListWidgetItem,
        sidebar: "LibrarySidebar",
        file_name: str,
        meta_text: str,
        file_path: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.sidebar = sidebar
        self.file_path = file_path
        self.setObjectName("FileItemRowWidget")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent;")

        row_layout = QHBoxLayout(self)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        # Ícone vetorial do documento PDF
        icon_lbl = QLabel()
        icon_lbl.setPixmap(IconProvider.get_icon("file-text", color="#3d5a80", size=16).pixmap(16, 16))
        icon_lbl.setFixedSize(18, 18)
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        icon_lbl.setStyleSheet("background: transparent; border: none;")
        row_layout.addWidget(icon_lbl)

        # Textos: Título do arquivo e metadados (páginas / tamanho)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        fm = self.fontMetrics()
        elided_name = fm.elidedText(file_name, Qt.ElideMiddle, 150)
        name_lbl = QLabel(elided_name)
        name_lbl.setObjectName("FileItemName")
        name_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        name_lbl.setToolTip(file_name)
        name_lbl.setMinimumHeight(16)
        name_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #293241; background: transparent; border: none;")
        text_layout.addWidget(name_lbl)

        meta_lbl = QLabel(meta_text)
        meta_lbl.setObjectName("FileItemMeta")
        meta_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        meta_lbl.setMinimumHeight(14)
        meta_lbl.setStyleSheet("font-size: 11px; color: #64748b; background: transparent; border: none;")
        text_layout.addWidget(meta_lbl)

        row_layout.addLayout(text_layout, stretch=1)

        # Botão de remoção individual com hover/danger do QSS
        self.btn_del = QPushButton()
        self.btn_del.setProperty("class", "FileItemRemoveBtn")
        self.btn_del.setFixedSize(22, 22)
        self.btn_del.setIcon(IconProvider.get_icon("x", color="#64748b", size=13))
        self.btn_del.setIconSize(QSize(13, 13))
        self.btn_del.setCursor(Qt.PointingHandCursor)
        self.btn_del.setToolTip(f"Remover {file_name} da biblioteca")
        self.btn_del.clicked.connect(lambda checked=False, fp=file_path: self.sidebar.remove_file(fp))
        row_layout.addWidget(self.btn_del)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.sidebar.file_list.setCurrentItem(self.item)
            self.sidebar._on_item_clicked(self.item)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.sidebar.file_list.setCurrentItem(self.item)
            self.sidebar._on_item_clicked(self.item)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.sidebar.file_list.setCurrentItem(self.item)
        pos = self.mapTo(self.sidebar.file_list, event.pos())
        self.sidebar._on_context_menu(pos)


class LibrarySidebar(QWidget):
    """Painel lateral retrátil de 220-270px com processos abertos e histórico."""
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
        layout.setContentsMargins(12, 14, 12, 14)
        layout.setSpacing(10)

        # 1. Cabeçalho de Marca e Versão
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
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

        # Divisor horizontal estilizado via QSS
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setProperty("class", "HorizontalDivider")
        layout.addWidget(div)

        # 2. Seção "Processos em Análise"
        sec_layout = QHBoxLayout()
        sec_layout.setContentsMargins(0, 2, 0, 2)
        sec_layout.setSpacing(6)

        sec_title = QLabel("PROCESSOS EM ANÁLISE")
        sec_title.setObjectName("SectionHeader")
        sec_layout.addWidget(sec_title)

        self.count_badge = QLabel("0")
        self.count_badge.setProperty("class", "BadgeVersion")
        self.count_badge.setStyleSheet("padding: 1px 6px; font-size: 10px; border-radius: 8px;")
        sec_layout.addWidget(self.count_badge)

        sec_layout.addStretch()

        self.btn_remove = QPushButton()
        self.btn_remove.setProperty("class", "ViewerBtnIcon")
        self.btn_remove.setFixedSize(28, 28)
        self.btn_remove.setIcon(IconProvider.get_icon("trash-2", color="#b42318", size=15))
        self.btn_remove.setIconSize(QSize(15, 15))
        self.btn_remove.setToolTip("Remover processo selecionado da biblioteca (Delete)")
        self.btn_remove.setCursor(Qt.PointingHandCursor)
        self.btn_remove.clicked.connect(self.remove_selected_file)
        sec_layout.addWidget(self.btn_remove)

        self.btn_add = QPushButton()
        self.btn_add.setProperty("class", "ViewerBtnIcon")
        self.btn_add.setFixedSize(28, 28)
        self.btn_add.setIcon(IconProvider.get_icon("plus", color="#3d5a80", size=16))
        self.btn_add.setIconSize(QSize(16, 16))
        self.btn_add.setToolTip("Abrir outro documento PDF (Ctrl+O)")
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_file_requested.emit)
        sec_layout.addWidget(self.btn_add)

        layout.addLayout(sec_layout)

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
        self.btn_open_bottom.setObjectName("BtnLibraryOpenBottom")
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
        """Atualiza a lista visual a partir do settings com widgets de linha modernos e metadados."""
        self.file_list.clear()
        valid_count = 0

        for f_path in settings.recent_files:
            p = Path(f_path)
            if p.exists():
                valid_count += 1
                resolved_str = str(p.resolve())
                size_mb = round(p.stat().st_size / (1024 * 1024), 2)
                pgs = self._page_counts.get(resolved_str)
                meta = f"{pgs} fls • {size_mb} MB" if pgs else f"{size_mb} MB"

                item = QListWidgetItem()
                item.setText("")
                item.setToolTip(f"{p.name}\nCaminho: {resolved_str}\nTamanho: {size_mb} MB")
                item.setData(Qt.UserRole, resolved_str)
                item.setSizeHint(QSize(200, 50))
                self.file_list.addItem(item)

                row_widget = FileItemRowWidget(
                    item=item,
                    sidebar=self,
                    file_name=p.name,
                    meta_text=meta,
                    file_path=resolved_str,
                )
                self.file_list.setItemWidget(item, row_widget)

        if hasattr(self, "count_badge"):
            self.count_badge.setText(str(valid_count))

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
        if not item:
            return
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
            item = self.file_list.currentItem()
        if not item:
            return
        f_path = item.data(Qt.UserRole)
        if not f_path:
            return
        menu = QMenu(self)
        del_action = menu.addAction(IconProvider.get_icon("trash-2", color="#b42318", size=14), "Remover da biblioteca")
        del_action.triggered.connect(lambda: self.remove_file(f_path))
        menu.exec(self.file_list.mapToGlobal(pos))
