"""
Painel 3 da Gaveta Direita: Biblioteca de Processos e Documentos Abertos (DrawerLibrary).
AuditPDF - CGM-Rio.
Exibe histórico de processos abertos em painel retrátil com opções de voltar ao início e fechar.
"""
from pathlib import Path
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QSize

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider


class LibraryItemCard(QFrame):
    """Card individual de documento na biblioteca com nome, caminho e botão abrir."""
    open_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(self, file_path: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.file_path = file_path
        self.setObjectName("LibraryItemCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Linha superior: Ícone + Nome do arquivo + Botão remover
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(IconProvider.get_icon("file-text", color="#4a6fa5", size=16).pixmap(16, 16))
        icon_lbl.setFixedSize(18, 18)
        icon_lbl.setAlignment(Qt.AlignCenter)
        top_row.addWidget(icon_lbl)

        p = Path(file_path)
        file_name = p.name or file_path
        fm = self.fontMetrics()
        elided_name = fm.elidedText(file_name, Qt.ElideMiddle, 240)
        self.lbl_name = QLabel(elided_name, self)
        self.lbl_name.setProperty("class", "LibraryItemTitle")
        self.lbl_name.setToolTip(file_path)
        top_row.addWidget(self.lbl_name, 1)

        self.btn_del = QPushButton(self)
        self.btn_del.setProperty("class", "ViewerBtnIcon")
        self.btn_del.setFixedSize(22, 22)
        self.btn_del.setIcon(IconProvider.get_icon("x", color="#94a3b8", size=12))
        self.btn_del.setIconSize(QSize(12, 12))
        self.btn_del.setToolTip("Remover da biblioteca")
        self.btn_del.setCursor(Qt.PointingHandCursor)
        self.btn_del.clicked.connect(lambda: self.remove_requested.emit(self.file_path))
        top_row.addWidget(self.btn_del)

        layout.addLayout(top_row)

        # Linha inferior: Caminho do diretório + Botão Abrir
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)

        dir_str = str(p.parent) if p.parent else ""
        fm = self.fontMetrics()
        elided_dir = fm.elidedText(dir_str, Qt.ElideMiddle, 210)
        self.lbl_path = QLabel(elided_dir, self)
        self.lbl_path.setProperty("class", "LibraryItemPath")
        self.lbl_path.setToolTip(file_path)
        bottom_row.addWidget(self.lbl_path, 1)

        self.btn_open = QPushButton(" Abrir", self)
        self.btn_open.setProperty("class", "LibraryOpenBtn")
        self.btn_open.setIcon(IconProvider.get_icon("folder-open", color="#4a6fa5", size=12))
        self.btn_open.setIconSize(QSize(12, 12))
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.setFixedHeight(26)
        self.btn_open.clicked.connect(lambda: self.open_requested.emit(self.file_path))
        bottom_row.addWidget(self.btn_open)

        layout.addLayout(bottom_row)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.open_requested.emit(self.file_path)
        super().mousePressEvent(event)


class DrawerLibrary(QWidget):
    """Painel lateral retrátil à direita com a Biblioteca e Documentos Abertos."""
    close_requested = Signal()
    home_requested = Signal()
    document_selected = Signal(str)
    files_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("DrawerLibrary")
        self.setAttribute(Qt.WA_StyledBackground, True)

        self._init_ui()
        self.refresh_files()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 1. Barra de Navegação Superior (Voltar ao Início e Fechar)
        nav_bar = QHBoxLayout()
        nav_bar.setContentsMargins(0, 0, 0, 0)
        nav_bar.setSpacing(6)

        self.btn_home = QPushButton("⌂ Voltar ao Início", self)
        self.btn_home.setObjectName("BtnLibraryHome")
        self.btn_home.setProperty("class", "btn-back-catalogue")
        self.btn_home.setToolTip("Retornar à tela inicial (dropzone)")
        self.btn_home.setCursor(Qt.PointingHandCursor)
        self.btn_home.clicked.connect(self.home_requested.emit)
        nav_bar.addWidget(self.btn_home, 0, Qt.AlignmentFlag.AlignLeft)

        nav_bar.addStretch(1)

        self.btn_close = QPushButton(self)
        self.btn_close.setObjectName("BtnLibraryClose")
        self.btn_close.setProperty("class", "ViewerBtnIcon")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setIcon(IconProvider.get_icon("x", color="#94a3b8", size=14))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setToolTip("Fechar Biblioteca")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self.close_requested.emit)
        nav_bar.addWidget(self.btn_close)

        layout.addLayout(nav_bar)

        # 2. Cabeçalho Institucional do Painel
        self.header_frame = QFrame(self)
        self.header_frame.setObjectName("DrawerLibraryHeader")
        h_layout = QVBoxLayout(self.header_frame)
        h_layout.setContentsMargins(0, 2, 0, 4)
        h_layout.setSpacing(2)

        self.lbl_title = QLabel("Biblioteca", self.header_frame)
        self.lbl_title.setObjectName("DrawerToolTitle")
        h_layout.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel("Documentos abertos e histórico recente de trabalho", self.header_frame)
        self.lbl_subtitle.setObjectName("DrawerLibrarySubtitle")
        h_layout.addWidget(self.lbl_subtitle)

        layout.addWidget(self.header_frame)

        # Divisor
        div = QFrame(self)
        div.setFrameShape(QFrame.HLine)
        div.setProperty("class", "HorizontalDivider")
        layout.addWidget(div)

        # 3. Área de Rolagem para Lista de Documentos
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("DrawerLibraryScroll")
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.NoFrame)

        self.list_container = QWidget()
        self.list_container.setObjectName("DrawerLibraryList")
        self.list_container.setAttribute(Qt.WA_StyledBackground, True)
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 4, 4, 4)
        self.list_layout.setSpacing(8)

        self.scroll_area.setWidget(self.list_container)
        layout.addWidget(self.scroll_area, stretch=1)

    def refresh_files(self) -> None:
        """Recarrega os arquivos de settings.recent_files na lista."""
        while self.list_layout.count() > 0:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        files = getattr(settings, "recent_files", []) or []

        def _is_accessible_without_network_stall(path_str: str) -> bool:
            # Evita stat() síncrono em compartilhamentos SMB/UNC (\\servidor\...) que pode travar a UI por 15-30s
            if path_str.startswith(("\\\\", "//")):
                return True
            try:
                return Path(path_str).is_file()
            except OSError:
                return False

        existing_files = [f for f in files if _is_accessible_without_network_stall(str(f))]

        if not existing_files:
            empty_lbl = QLabel("Nenhum documento recente na biblioteca.\nAbra um arquivo pela tela inicial.", self.list_container)
            empty_lbl.setObjectName("DrawerLibraryEmpty")
            empty_lbl.setAlignment(Qt.AlignCenter)
            empty_lbl.setWordWrap(True)
            self.list_layout.addWidget(empty_lbl)
            self.list_layout.addStretch(1)
            return

        for fp in existing_files:
            card = LibraryItemCard(fp, self.list_container)
            card.open_requested.connect(self.document_selected.emit)
            card.remove_requested.connect(self._on_remove_file)
            self.list_layout.addWidget(card)

        self.list_layout.addStretch(1)

    def _on_remove_file(self, file_path: str) -> None:
        """Remove o arquivo do histórico e atualiza a exibição."""
        settings.remove_recent_file(file_path)
        self.refresh_files()
        self.files_changed.emit()
