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
Painel 3 da Gaveta Direita: Biblioteca de Processos e Documentos Abertos (DrawerLibrary).
AuditPDF - CGM-Rio.
Exibe histórico de processos abertos em painel retrátil com opções de voltar ao início e fechar.
"""
import html
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import get_theme_tokens, get_token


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

        self.icon_lbl = QLabel(self)
        self.icon_lbl.setFixedSize(18, 18)
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        top_row.addWidget(self.icon_lbl)

        p = Path(file_path)
        self._file_name = p.name or file_path
        fm = self.fontMetrics()
        elided_name = fm.elidedText(self._file_name, Qt.ElideMiddle, 240)
        self.lbl_name = QLabel(elided_name, self)
        self.lbl_name.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_name.setProperty("class", "LibraryItemTitle")
        self.lbl_name.setToolTip(html.escape(file_path))
        top_row.addWidget(self.lbl_name, 1)

        self.btn_del = QPushButton(self)
        self.btn_del.setProperty("class", "ViewerBtnIcon")
        self.btn_del.setFixedSize(22, 22)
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

        self._dir_str = str(p.parent) if p.parent else ""
        fm = self.fontMetrics()
        elided_dir = fm.elidedText(self._dir_str, Qt.ElideMiddle, 210)
        self.lbl_path = QLabel(elided_dir, self)
        self.lbl_path.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_path.setProperty("class", "LibraryItemPath")
        self.lbl_path.setToolTip(html.escape(file_path))
        bottom_row.addWidget(self.lbl_path, 1)

        self.btn_open = QPushButton(" Abrir", self)
        self.btn_open.setProperty("class", "LibraryOpenBtn")
        self.btn_open.setIconSize(QSize(12, 12))
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.setFixedHeight(26)
        self.btn_open.clicked.connect(lambda: self.open_requested.emit(self.file_path))
        bottom_row.addWidget(self.btn_open)

        layout.addLayout(bottom_row)
        self.update_theme_icons(getattr(settings, "theme", "light"))

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza cores dos ícones do card conforme o tema ativo."""
        tokens = get_theme_tokens(theme_name)
        accent = tokens["@accent-info@"]
        muted = tokens["@summary-label@"] if str(theme_name or "").strip().lower() == "dark" else tokens["@text-muted@"]
        self.icon_lbl.setPixmap(IconProvider.get_icon("file-text", color=accent, size=16).pixmap(16, 16))
        self.btn_del.setIcon(IconProvider.get_icon("x", color=muted, size=12))
        self.btn_open.setIcon(IconProvider.get_icon("folder-open", color=accent, size=12))

    def _update_elided_texts(self) -> None:
        if self.width() <= 60:
            return
        fm = self.fontMetrics()
        avail_name = max(140, self.lbl_name.width() if self.lbl_name.width() > 40 else self.width() - 78)
        avail_path = max(120, self.lbl_path.width() if self.lbl_path.width() > 40 else self.width() - 108)
        self.lbl_name.setText(fm.elidedText(self._file_name, Qt.ElideMiddle, avail_name))
        self.lbl_path.setText(fm.elidedText(self._dir_str, Qt.ElideMiddle, avail_path))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_elided_texts()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            child = self.childAt(event.pos())
            if child not in (self.btn_del, self.btn_open):
                self.open_requested.emit(self.file_path)
        super().mouseReleaseEvent(event)


class DrawerLibrary(QWidget):
    """Painel lateral retrátil à direita com a Biblioteca e Documentos Abertos."""
    close_requested = Signal()
    home_requested = Signal()
    document_selected = Signal(str)
    files_changed = Signal()
    file_removed = Signal(str)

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
        self.btn_close.setIcon(IconProvider.get_icon("x", color=get_token("@text-muted@"), size=14))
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

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza ícones da barra e cards da biblioteca para o tema ativo."""
        muted = get_token("@summary-label@" if str(theme_name or "").strip().lower() == "dark" else "@text-muted@", theme_name)
        if hasattr(self, "btn_close"):
            self.btn_close.setIcon(IconProvider.get_icon("x", color=muted, size=14))
        for i in range(self.list_layout.count()):
            w = self.list_layout.itemAt(i).widget()
            if isinstance(w, LibraryItemCard):
                w.update_theme_icons(theme_name)

    def _on_remove_file(self, file_path: str) -> None:
        """Remove o arquivo do histórico e atualiza a exibição."""
        settings.remove_recent_file(file_path)
        self.refresh_files()
        self.files_changed.emit()
        self.file_removed.emit(file_path)
