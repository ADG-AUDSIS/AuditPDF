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
Área Central Modular Bento (CenterWorkspace).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Design System Institucional e Arquitetura Bento (100% Offline).
"""
import html
import logging
from pathlib import Path
from typing import Optional, Union

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.config.settings import settings
from src.engines.audit_ner import NEREntity
from src.ui.components.a4_viewer import A4DocumentViewer
from src.ui.components.icon_provider import IconProvider
from src.ui.components.markdown_viewer import MarkdownDocumentViewer
from src.ui.components.page_grid import PageGridWorkspace
from src.ui.components.section_headline import SectionHeadline
from src.ui.components.settings_workspace import SettingsWorkspace
from src.ui.theme import PALETA, get_theme_tokens, get_token

logger = logging.getLogger("AuditPDF.CenterWorkspace")


class DropzoneBox(QFrame):
    """
    Box tracejado de arrastar e soltar (Dropzone) com feedback visual de hover/dragover
    e botões de ação para seleção individual de arquivos ou pastas inteiras.
    """

    file_selected = Signal(str)
    folder_selected = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropzoneBox")
        self.setProperty("class", "DropzoneBox")
        self.setProperty("dragover", False)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(215)

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        # 1. Ícone circular vetorial
        icon_wrap = QFrame(self)
        icon_wrap.setObjectName("DropzoneIconWrap")
        icon_wrap.setProperty("class", "DropzoneIconWrap")
        icon_wrap.setFixedSize(52, 52)

        icon_layout = QVBoxLayout(icon_wrap)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.setContentsMargins(0, 0, 0, 0)

        self.dropzone_icon_lbl = QLabel(icon_wrap)
        self.dropzone_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_color = get_token("@summary-label@" if getattr(settings, "theme", "light") == "dark" else "@text-secondary@")
        self.dropzone_icon_lbl.setPixmap(IconProvider.get_pixmap("upload-arrow", color=icon_color, size=26))
        icon_layout.addWidget(self.dropzone_icon_lbl)
        layout.addWidget(icon_wrap, 0, Qt.AlignmentFlag.AlignCenter)

        # 2. Título de ação
        self.lbl_title = QLabel("Arraste autos de processo, PDFs ou imagens aqui", self)
        self.lbl_title.setObjectName("DropzoneTitle")
        self.lbl_title.setProperty("class", "DropzoneTitle")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_title)

        # 3. Subtítulo institucional
        self.lbl_subtitle = QLabel(
            "Suporte a PDF (digital ou escaneado), Imagens (PNG, JPEG, TIFF, BMP, WEBP) e Markdown (.md) • Lotes de até 5.000 páginas",
            self,
        )
        self.lbl_subtitle.setObjectName("DropzoneSubtitle")
        self.lbl_subtitle.setProperty("class", "DropzoneSubtitle")
        self.lbl_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_subtitle.setWordWrap(True)
        layout.addWidget(self.lbl_subtitle)

        # 4. Botões de Ação
        actions_box = QWidget(self)
        actions_box.setObjectName("DropzoneActions")
        actions_box.setMinimumHeight(44)
        actions_layout = QHBoxLayout(actions_box)
        actions_layout.setContentsMargins(0, 4, 0, 4)
        actions_layout.setSpacing(12)
        actions_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_select_files = QPushButton(" Selecionar Arquivos", actions_box)
        self.btn_select_files.setObjectName("BtnSelectFiles")
        self.btn_select_files.setProperty("class", "BtnDropzonePrimary")
        self.btn_select_files.setIcon(IconProvider.get_icon("file-up", color=PALETA["grafite"], size=15))
        self.btn_select_files.setIconSize(QSize(15, 15))
        self.btn_select_files.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_select_files.clicked.connect(self._browse_file)
        actions_layout.addWidget(self.btn_select_files)

        self.btn_select_folder = QPushButton(" Processar Pasta Inteira", actions_box)
        self.btn_select_folder.setObjectName("BtnSelectFolder")
        self.btn_select_folder.setProperty("class", "BtnDropzoneSecondary")
        self.btn_select_folder.setIcon(IconProvider.get_icon("folder-plus", color=PALETA["azul"], size=15))
        self.btn_select_folder.setIconSize(QSize(15, 15))
        self.btn_select_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_select_folder.clicked.connect(self._browse_folder)
        actions_layout.addWidget(self.btn_select_folder)

        layout.addWidget(actions_box)

    def _browse_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar Documento PDF, Imagem ou Markdown",
            "",
            "Arquivos Suportados (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.md *.markdown);;Todos os Arquivos (*.*)",
        )
        if file_path:
            self.file_selected.emit(file_path)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Pasta de Processos e Documentos")
        if folder:
            self.folder_selected.emit(folder)

    def mousePressEvent(self, event) -> None:
        # Clique na área do box abre o seletor de arquivos
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.pos())
            if not isinstance(child, QPushButton):
                self._browse_file()
                return
        super().mousePressEvent(event)

    _SUPPORTED_DROP_SUFFIXES = frozenset({".pdf", ".md", ".markdown", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"})

    def _collect_valid_drop_targets(self, mime_data) -> tuple[list[str], list[str]]:
        dirs: list[str] = []
        files: list[str] = []
        if not mime_data or not mime_data.hasUrls():
            return dirs, files
        for url in mime_data.urls():
            if not url.isLocalFile():
                continue
            local_path = url.toLocalFile()
            if not local_path:
                continue
            p = Path(local_path)
            if p.is_dir():
                dirs.append(local_path)
            elif p.is_file() and p.suffix.lower() in self._SUPPORTED_DROP_SUFFIXES:
                files.append(local_path)
        return dirs, files

    def dragEnterEvent(self, event) -> None:
        dirs, files = self._collect_valid_drop_targets(event.mimeData())
        if dirs or files:
            event.acceptProposedAction()
            self.setProperty("dragover", True)
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragover", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event) -> None:
        self.setProperty("dragover", False)
        self.style().unpolish(self)
        self.style().polish(self)
        dirs, files = self._collect_valid_drop_targets(event.mimeData())
        if dirs:
            self.folder_selected.emit(dirs[0])
            event.acceptProposedAction()
        elif files:
            self.file_selected.emit(files[0])
            event.acceptProposedAction()
        else:
            event.ignore()


class DropzoneCard(QFrame):
    """Card Bento de Upload contendo cabeçalho e DropzoneBox."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropzoneCard")
        self.setProperty("class", "BentoCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        self.headline = SectionHeadline("UPLOAD DE PROCESSOS E DOCUMENTOS", self)
        layout.addWidget(self.headline)

        self.dropzone_box = DropzoneBox(self)
        layout.addWidget(self.dropzone_box)


class CenterWorkspace(QWidget):
    """
    Área Central Modular Bento conforme especificação da Etapa 4 e protótipo layout_1_modular_bento.html.
    Gerencia QStackedWidget alternando entre EmptyStage (Dropzone + Histórico Recente)
    e ViewerStage (Toolbar superior, Palco A4, Grade de Miniaturas e Barra de Status inferior).
    """

    file_selected = Signal(str)
    folder_selected = Signal(str)
    close_document_requested = Signal()
    page_changed = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("CenterWorkspace")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.current_file_path: Optional[str] = None
        self.total_pages: int = 0
        self.current_page: int = 1
        self._full_doc_title: str = "Nenhum documento aberto"

        self._init_ui()

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.stack = QStackedWidget(self)
        self.stack.setObjectName("CenterWorkspaceStack")

        # Página 0: EmptyStage (Dropzone + Histórico Recente)
        self.empty_stage = self._create_empty_stage()
        self.stack.addWidget(self.empty_stage)

        # Página 1: ViewerStage (Visualizador Completo)
        self.viewer_stage = self._create_viewer_stage()
        self.stack.addWidget(self.viewer_stage)

        # Página 2: SettingsStage (Central de Configurações Locais)
        self.settings_workspace = SettingsWorkspace(self)
        self.stack.addWidget(self.settings_workspace)

        main_layout.addWidget(self.stack)

    # -------------------------------------------------------------------------
    # Página 0: EmptyStage
    # -------------------------------------------------------------------------
    def _create_empty_stage(self) -> QScrollArea:
        scroll = QScrollArea(self)
        scroll.setObjectName("EmptyStageScrollArea")
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        container.setObjectName("EmptyStageContent")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        # 1. Card de Dropzone centralizado
        self.dropzone_card = DropzoneCard(container)
        self.dropzone_box = self.dropzone_card.dropzone_box
        self.btn_select_files = self.dropzone_box.btn_select_files
        self.btn_select_folder = self.dropzone_box.btn_select_folder

        # Conecta sinais da dropzone aos sinais públicos
        self.dropzone_box.file_selected.connect(self.file_selected.emit)
        self.dropzone_box.folder_selected.connect(self.folder_selected.emit)

        layout.addStretch(1)
        layout.addWidget(self.dropzone_card, alignment=Qt.AlignCenter)
        layout.addStretch(1)

        scroll.setWidget(container)
        return scroll

    # -------------------------------------------------------------------------
    # Página 1: ViewerStage
    # -------------------------------------------------------------------------
    def _create_viewer_stage(self) -> QWidget:
        widget = QWidget(self)
        widget.setObjectName("CenterViewerStage")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Toolbar superior do documento
        self.viewer_toolbar = QWidget(widget)
        self.viewer_toolbar.setObjectName("ViewerToolbar")
        self.viewer_toolbar.setMinimumHeight(46)
        self.viewer_toolbar.setMaximumHeight(52)

        tb_layout = QHBoxLayout(self.viewer_toolbar)
        tb_layout.setContentsMargins(14, 6, 14, 6)
        tb_layout.setSpacing(8)

        # Metadados do documento
        self.lbl_doc_title = QLabel("Nenhum arquivo carregado", self.viewer_toolbar)
        self.lbl_doc_title.setObjectName("DocTitle")
        self.lbl_doc_title.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_doc_title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.lbl_doc_title.setFont(QFont("Barlow Semi Condensed", 11, QFont.Weight.Bold))
        tb_layout.addWidget(self.lbl_doc_title, stretch=1)

        self.lbl_search_matches = QLabel("", self.viewer_toolbar)
        self.lbl_search_matches.setObjectName("ViewerSearchMatches")
        self.lbl_search_matches.setProperty("class", "SearchMatchBadge")
        self.lbl_search_matches.setVisible(False)
        tb_layout.addWidget(self.lbl_search_matches)

        self.badge_status = QLabel("Pronto", self.viewer_toolbar)
        self.badge_status.setProperty("class", "BadgeSuccess")
        tb_layout.addWidget(self.badge_status)

        fg_init = get_token("@text-primary@")
        self.btn_prev_page = QPushButton(self.viewer_toolbar)
        self.btn_prev_page.setProperty("class", "ViewerBtnIcon")
        self.btn_prev_page.setFixedSize(30, 30)
        self.btn_prev_page.setIcon(IconProvider.get_icon("chevron-left", color=fg_init, size=15))
        self.btn_prev_page.setIconSize(QSize(15, 15))
        self.btn_prev_page.setToolTip("Página Anterior")
        self.btn_prev_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev_page.clicked.connect(self._prev_page)
        tb_layout.addWidget(self.btn_prev_page)

        self.lbl_page_counter = QLabel("0 / 0", self.viewer_toolbar)
        self.lbl_page_counter.setProperty("class", "PageBadge")
        self.lbl_page_counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb_layout.addWidget(self.lbl_page_counter)

        self.btn_next_page = QPushButton(self.viewer_toolbar)
        self.btn_next_page.setProperty("class", "ViewerBtnIcon")
        self.btn_next_page.setFixedSize(30, 30)
        self.btn_next_page.setIcon(IconProvider.get_icon("chevron-right", color=fg_init, size=15))
        self.btn_next_page.setIconSize(QSize(15, 15))
        self.btn_next_page.setToolTip("Próxima Página")
        self.btn_next_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next_page.clicked.connect(self._next_page)
        tb_layout.addWidget(self.btn_next_page)

        div1 = QFrame(self.viewer_toolbar)
        div1.setProperty("class", "ViewerDivider")
        tb_layout.addWidget(div1)

        # Zoom (-, 100%, +, reset)
        self.btn_zoom_out = QPushButton(self.viewer_toolbar)
        self.btn_zoom_out.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_out.setFixedSize(30, 30)
        self.btn_zoom_out.setIcon(IconProvider.get_icon("zoom-out", color=fg_init, size=15))
        self.btn_zoom_out.setIconSize(QSize(15, 15))
        self.btn_zoom_out.setToolTip("Diminuir Zoom (-)")
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(self._zoom_out)
        tb_layout.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%", self.viewer_toolbar)
        self.lbl_zoom.setProperty("class", "ZoomBadge")
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb_layout.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton(self.viewer_toolbar)
        self.btn_zoom_in.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_in.setFixedSize(30, 30)
        self.btn_zoom_in.setIcon(IconProvider.get_icon("zoom-in", color=fg_init, size=15))
        self.btn_zoom_in.setIconSize(QSize(15, 15))
        self.btn_zoom_in.setToolTip("Aumentar Zoom (+)")
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(self._zoom_in)
        tb_layout.addWidget(self.btn_zoom_in)

        self.btn_zoom_reset = QPushButton(self.viewer_toolbar)
        self.btn_zoom_reset.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_reset.setFixedSize(30, 30)
        self.btn_zoom_reset.setIcon(IconProvider.get_icon("maximize-2", color=fg_init, size=14))
        self.btn_zoom_reset.setIconSize(QSize(14, 14))
        self.btn_zoom_reset.setToolTip("Restaurar Zoom Padrão (100%)")
        self.btn_zoom_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_reset.clicked.connect(self._zoom_reset)
        tb_layout.addWidget(self.btn_zoom_reset)

        div2 = QFrame(self.viewer_toolbar)
        div2.setProperty("class", "ViewerDivider")
        tb_layout.addWidget(div2)

        # Botão Ver Grid / Ver Folha A4
        self.btn_view_mode = QPushButton(" Ver Grid", self.viewer_toolbar)
        self.btn_view_mode.setObjectName("BtnViewMode")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color=get_token("@text-secondary@"), size=15))
        self.btn_view_mode.setIconSize(QSize(15, 15))
        self.btn_view_mode.setMinimumHeight(32)
        self.btn_view_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_mode.clicked.connect(self._toggle_view_mode)
        tb_layout.addWidget(self.btn_view_mode)

        # Botão Fechar Documento (apenas ícone X vermelho, sem texto, conforme protótipo)
        self.btn_close_doc = QPushButton("", self.viewer_toolbar)
        self.btn_close_doc.setObjectName("BtnCloseDocument")
        self.btn_close_doc.setProperty("class", "ViewerBtnDanger")
        self.btn_close_doc.setIcon(IconProvider.get_icon("x", color=get_token("@danger-icon@"), size=14))
        self.btn_close_doc.setIconSize(QSize(14, 14))
        self.btn_close_doc.setFixedSize(28, 28)
        self.btn_close_doc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_doc.setToolTip("Fechar este documento e voltar à tela inicial")
        self.btn_close_doc.clicked.connect(self._on_close_document_clicked)
        tb_layout.addWidget(self.btn_close_doc)

        layout.addWidget(self.viewer_toolbar)

        # 2. Stack de Visualização: Palco A4 vs Grid de Miniaturas vs Markdown
        self.stage_content_stack = QStackedWidget(widget)
        self.stage_content_stack.setObjectName("StageContentStack")

        self.a4_viewer = A4DocumentViewer(self.stage_content_stack)
        self.a4_viewer.zoom_changed.connect(self._on_a4_zoom_changed)
        self.stage_content_stack.addWidget(self.a4_viewer)

        self.page_grid = PageGridWorkspace(self.stage_content_stack)
        self.page_grid.page_view_requested.connect(self._switch_to_page_in_a4)
        self.stage_content_stack.addWidget(self.page_grid)

        self.md_viewer = MarkdownDocumentViewer(self.stage_content_stack)
        self.md_viewer.zoom_changed.connect(self._on_a4_zoom_changed)
        self.stage_content_stack.addWidget(self.md_viewer)

        layout.addWidget(self.stage_content_stack, stretch=1)

        # 3. Barra de status inferior institucional
        self.viewer_status_bar = QFrame(widget)
        self.viewer_status_bar.setObjectName("ViewerStatusBar")
        self.viewer_status_bar.setProperty("class", "ViewerStatusBar")
        self.viewer_status_bar.setMinimumHeight(28)
        self.viewer_status_bar.setMaximumHeight(32)

        status_layout = QHBoxLayout(self.viewer_status_bar)
        status_layout.setContentsMargins(14, 2, 14, 2)
        status_layout.setSpacing(10)

        self.lbl_status_spec = QLabel("", self.viewer_status_bar)
        self.lbl_status_spec.setFont(QFont("Barlow Semi Condensed", 9))
        status_layout.addWidget(self.lbl_status_spec)

        status_layout.addStretch(1)

        self.lbl_status_zoom = QLabel("Zoom: 100%", self.viewer_status_bar)
        self.lbl_status_zoom.setFont(QFont("Barlow Semi Condensed", 9, QFont.Weight.Bold))
        status_layout.addWidget(self.lbl_status_zoom)

        layout.addWidget(self.viewer_status_bar)

        self.update_theme_icons(getattr(settings, "theme", "light"))
        return widget

    # -------------------------------------------------------------------------
    # Métodos Públicos
    # -------------------------------------------------------------------------
    def show_empty_stage(self) -> None:
        """Exibe o EmptyStage (Dropzone) e redefine estado do visualizador."""
        self.stack.setCurrentIndex(0)
        self.current_file_path = None
        self.total_pages = 0
        self.current_page = 1
        self.set_search_match_status(0, 0, visible=False)
        if hasattr(self, "a4_viewer") and hasattr(self.a4_viewer, "clear"):
            self.a4_viewer.clear()
        if hasattr(self, "md_viewer"):
            self.md_viewer.set_markdown_content("")
        if hasattr(self, "page_grid"):
            self.page_grid.clear()

    def show_settings(self) -> None:
        """Exibe a central de configurações locais no palco central."""
        self.stack.setCurrentIndex(2)

    def show_document(self, file_path: str, page_count: int, initial_page: int = 1) -> None:
        """Carrega e exibe um documento no ViewerStage (A4)."""
        self.current_file_path = file_path
        self.total_pages = max(1, page_count)
        self.current_page = max(1, min(initial_page, self.total_pages))

        p = Path(file_path)
        self._full_doc_title = p.name
        self._update_elided_doc_title()
        self._update_pagination_buttons()

        self.btn_view_mode.setVisible(True)
        self.lbl_status_spec.setText("")
        self.stage_content_stack.setCurrentIndex(0)  # Folha A4
        self.btn_view_mode.setText(" Ver Grid")
        accent_color = get_token("@text-secondary@")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color=accent_color, size=15))
        self._on_a4_zoom_changed(self.a4_viewer.get_zoom())

        self.stack.setCurrentIndex(1)  # ViewerStage
        QTimer.singleShot(0, self._update_elided_doc_title)

    def show_markdown_document(self, file_path: str, content: str) -> None:
        """Carrega e exibe um documento Markdown (.md) no visualizador integrado."""
        self.current_file_path = file_path
        self.total_pages = 1
        self.current_page = 1

        p = Path(file_path)
        self._full_doc_title = p.name
        self._update_elided_doc_title()
        self._update_pagination_buttons()

        self.btn_view_mode.setVisible(False)
        self.badge_status.setText("Markdown")
        self.badge_status.setToolTip("Documento Markdown (.md) aberto para leitura offline.")
        self.lbl_status_spec.setText("Documento Markdown (UTF-8) • Visualização Integrada Offline")
        self.md_viewer.set_markdown_content(content, file_path)
        self.stage_content_stack.setCurrentIndex(2)
        self._on_a4_zoom_changed(self.md_viewer.get_zoom())

        self.stack.setCurrentIndex(1)  # ViewerStage
        QTimer.singleShot(0, self._update_elided_doc_title)

    @staticmethod
    def _format_page_spec(
        page_size_pt: Optional[tuple[float, float]],
        has_text_layer: bool,
    ) -> str:
        """Formata dimensões reais da folha em mm e estado real da camada de texto."""
        parts: list[str] = []
        if page_size_pt is not None and len(page_size_pt) == 2:
            w_pt, h_pt = float(page_size_pt[0]), float(page_size_pt[1])
            if w_pt > 0 and h_pt > 0:
                w_mm = int(round(w_pt * 25.4 / 72.0))
                h_mm = int(round(h_pt * 25.4 / 72.0))
                std_formats = (
                    ("A4", 210, 297),
                    ("A3", 297, 420),
                    ("A5", 148, 210),
                    ("Letter", 216, 279),
                    ("Ofício", 216, 356),
                )
                fmt_suffix = ""
                for name, sw, sh in std_formats:
                    if (abs(w_mm - sw) <= 3 and abs(h_mm - sh) <= 3) or (
                        abs(w_mm - sh) <= 3 and abs(h_mm - sw) <= 3
                    ):
                        fmt_suffix = f" ({name})"
                        break
                parts.append(f"Dimensões: {w_mm} × {h_mm} mm{fmt_suffix}")
        text_status = "Pesquisável" if has_text_layer else "Sem camada de texto"
        parts.append(f"Camada de Texto: {text_status}")
        return " • ".join(parts)

    def set_a4_page(
        self,
        pixmap: Union[QPixmap, QImage],
        entities: Optional[list[NEREntity]] = None,
        words: Optional[list[dict]] = None,
        page_size_pt: Optional[tuple[float, float]] = None,
    ) -> None:
        """Renderiza a folha na prancha A4 e atualiza o badge de texto pesquisável e dimensões reais."""
        try:
            self.a4_viewer.set_page_pixmap(pixmap, entities, words=words, page_size_pt=page_size_pt)
        except TypeError:
            self.a4_viewer.set_page_pixmap(pixmap, entities)

        has_text_layer = words is not None and len(words) > 0
        if has_text_layer:
            self.badge_status.setText("Pesquisável")
            self.badge_status.setToolTip("Documento PDF com camada de texto pesquisável.")
        else:
            self.badge_status.setText("Pronto")
            self.badge_status.setToolTip("Página sem camada de texto selecionável.")

        self.lbl_status_spec.setText(self._format_page_spec(page_size_pt, has_text_layer))

    def set_a4_entities(
        self,
        entities: list[NEREntity],
        selected_entity_id: Optional[str] = None,
    ) -> None:
        """Atualiza os blocos/tarjas exibidos na prancha A4 atual."""
        self.a4_viewer.set_entities(entities, selected_entity_id=selected_entity_id)

    def set_search_match_status(self, current: int, total: int, visible: bool = True) -> None:
        """Atualiza o contador de ocorrências de busca."""
        if visible and total > 0:
            self.lbl_search_matches.setText(f"{current} / {total}")
            self.lbl_search_matches.setVisible(True)
        else:
            self.lbl_search_matches.setText("")
            self.lbl_search_matches.setVisible(False)

    def focus_search_input(self) -> None:
        """Foca no campo de busca se configurado."""
        if hasattr(self, "search_input") and self.search_input is not None:
            self.search_input.setFocus()
            self.search_input.selectAll()

    show_empty_state = show_empty_stage

    def go_to_page(self, page_num: int) -> None:
        """Navega para a página especificada."""
        if 1 <= page_num <= self.total_pages:
            self.current_page = page_num
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    # -------------------------------------------------------------------------
    # Ações e Eventos Internos do Leitor
    # -------------------------------------------------------------------------
    def _update_pagination_buttons(self) -> None:
        self.lbl_page_counter.setText(f"{self.current_page} / {self.total_pages}")
        self.btn_prev_page.setEnabled(self.current_page > 1)
        self.btn_next_page.setEnabled(self.current_page < self.total_pages)

    def _update_elided_doc_title(self) -> None:
        avail = max(100, self.lbl_doc_title.width() - 10)
        fm = QFontMetrics(self.lbl_doc_title.font())
        elided = fm.elidedText(self._full_doc_title, Qt.TextElideMode.ElideMiddle, avail)
        self.lbl_doc_title.setText(elided)
        self.lbl_doc_title.setToolTip(html.escape(self._full_doc_title))

    def _on_a4_zoom_changed(self, zoom: float) -> None:
        pct_text = f"{int(zoom * 100)}%"
        self.lbl_zoom.setText(pct_text)
        self.lbl_status_zoom.setText(f"Zoom: {pct_text}")

    def _prev_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    def _next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    def _zoom_in(self) -> None:
        if self.stage_content_stack.currentIndex() == 2:
            self.md_viewer.set_zoom(self.md_viewer.get_zoom() + 0.15)
            return
        z = self.a4_viewer.get_zoom() + 0.15
        self.a4_viewer.set_zoom(z)

    def _zoom_out(self) -> None:
        if self.stage_content_stack.currentIndex() == 2:
            self.md_viewer.set_zoom(self.md_viewer.get_zoom() - 0.15)
            return
        z = self.a4_viewer.get_zoom() - 0.15
        self.a4_viewer.set_zoom(z)

    def _zoom_reset(self) -> None:
        if self.stage_content_stack.currentIndex() == 2:
            self.md_viewer.reset_zoom()
            return
        self.a4_viewer.reset_zoom()

    def _toggle_view_mode(self) -> None:
        if not self.current_file_path or self.stage_content_stack.currentIndex() == 2:
            return
        accent_color = get_token("@text-secondary@")
        if self.stage_content_stack.currentIndex() == 0:
            self.stage_content_stack.setCurrentIndex(1)  # Grid
            self.btn_view_mode.setText(" Ver Folha A4")
            self.btn_view_mode.setIcon(IconProvider.get_icon("file-text", color=accent_color, size=15))
        else:
            self.stage_content_stack.setCurrentIndex(0)  # Folha A4
            self.btn_view_mode.setText(" Ver Grid")
            self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color=accent_color, size=15))

    def _switch_to_page_in_a4(self, page_num: int) -> None:
        self.current_page = max(1, min(page_num, self.total_pages))
        self._update_pagination_buttons()
        self.stage_content_stack.setCurrentIndex(0)
        self.btn_view_mode.setText(" Ver Grid")
        accent_color = get_token("@text-secondary@")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color=accent_color, size=15))
        self.page_changed.emit(self.current_page)

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza cores dos ícones do visualizador e dropzone para alto contraste no tema ativo."""
        tokens = get_theme_tokens(theme_name)
        fg = tokens["@text-primary@"]
        accent = tokens["@text-secondary@"]
        if hasattr(self, "btn_prev_page"):
            self.btn_prev_page.setIcon(IconProvider.get_icon("chevron-left", color=fg, size=15))
            self.btn_next_page.setIcon(IconProvider.get_icon("chevron-right", color=fg, size=15))
            self.btn_zoom_out.setIcon(IconProvider.get_icon("zoom-out", color=fg, size=15))
            self.btn_zoom_in.setIcon(IconProvider.get_icon("zoom-in", color=fg, size=15))
            self.btn_zoom_reset.setIcon(IconProvider.get_icon("maximize-2", color=fg, size=14))
        if hasattr(self, "btn_view_mode"):
            icon_name = "file-text" if self.stage_content_stack.currentIndex() == 1 else "grid"
            self.btn_view_mode.setIcon(IconProvider.get_icon(icon_name, color=accent, size=15))
        if hasattr(self, "btn_close_doc"):
            self.btn_close_doc.setIcon(IconProvider.get_icon("x", color=tokens["@danger-icon@"], size=14))
        if hasattr(self, "page_grid") and hasattr(self.page_grid, "update_theme_icons"):
            self.page_grid.update_theme_icons(theme_name)
        if hasattr(self, "settings_workspace") and hasattr(self.settings_workspace, "update_theme_icons"):
            self.settings_workspace.update_theme_icons(theme_name)
        if hasattr(self, "dropzone_box"):
            if hasattr(self.dropzone_box, "btn_select_folder"):
                self.dropzone_box.btn_select_folder.setIcon(IconProvider.get_icon("folder-plus", color=accent, size=15))
            if hasattr(self.dropzone_box, "dropzone_icon_lbl"):
                self.dropzone_box.dropzone_icon_lbl.setPixmap(
                    IconProvider.get_pixmap("upload-arrow", color=accent, size=26)
                )

    def _on_close_document_clicked(self) -> None:
        self.close_document_requested.emit()
        self.show_empty_stage()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.stack.currentIndex() == 1:
            self._update_elided_doc_title()
