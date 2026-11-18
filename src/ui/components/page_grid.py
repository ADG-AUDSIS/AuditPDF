"""
Grid interativo e responsivo de miniaturas de páginas (SAD v1.0 / 5.3.2).
AuditPDF - CGM-Rio.
Utiliza ícones vetoriais SVG e reflui colunas dinamicamente conforme a largura da janela.
"""
from typing import Dict, Optional, Union
from PySide6.QtWidgets import (
    QWidget, QScrollArea, QGridLayout, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QFrame
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QPixmap, QImage, QMouseEvent

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider


class PageThumbnailCard(QFrame):
    """Card individual de uma folha no grid com visualização em alta fidelidade e ícones SVG."""
    rotate_clicked = Signal(int)  # Mantido por compatibilidade de interface
    delete_clicked = Signal(int)  # Mantido por compatibilidade de interface
    view_clicked = Signal(int)
    select_toggled = Signal(int, bool)

    def __init__(self, page_number: int, pixmap: Optional[Union[QPixmap, QImage]] = None, parent=None):
        super().__init__(parent)
        self.page_number = page_number
        self.is_selected = False
        self.is_deleted = False
        self._cached_pixmap: Optional[QPixmap] = None

        self.setProperty("class", "ThumbnailCard")
        self.setProperty("deleted", "false")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedSize(162, 222)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(5)

        # 1. Miniatura da página
        self.thumb_label = QLabel("Carregando...")
        self.thumb_label.setProperty("class", "ThumbnailPreview")
        self.thumb_label.setProperty("deleted", "false")
        self.thumb_label.setAlignment(Qt.AlignCenter)
        self.thumb_label.setFixedSize(148, 162)
        if pixmap is not None:
            self.set_pixmap(pixmap)
        layout.addWidget(self.thumb_label)

        # 2. Barra inferior: Rótulo da folha à esquerda e botão de ampliação à direita
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(4, 0, 4, 0)
        actions_layout.setSpacing(4)

        self.page_badge = QLabel(f"Fls. {self.page_number}")
        self.page_badge.setProperty("class", "ThumbPageBadge")
        actions_layout.addWidget(self.page_badge)

        actions_layout.addStretch()

        self.btn_view = QPushButton()
        self.btn_view.setProperty("class", "ThumbActionBtn")
        self.btn_view.setFixedSize(26, 26)
        view_icon_color = "#f1f5f9" if getattr(settings, "theme", "light") == "dark" else "#293241"
        self.btn_view.setIcon(IconProvider.get_icon("maximize-2", color=view_icon_color, size=13))
        self.btn_view.setIconSize(QSize(13, 13))
        self.btn_view.setToolTip("Ampliar folha no visualizador central (duplo clique)")
        self.btn_view.setCursor(Qt.PointingHandCursor)
        self.btn_view.clicked.connect(lambda: self.view_clicked.emit(self.page_number))
        actions_layout.addWidget(self.btn_view)

        layout.addLayout(actions_layout)

    def set_pixmap(self, pixmap: Union[QPixmap, QImage]) -> None:
        """Define o pixmap ou imagem da miniatura."""
        if isinstance(pixmap, QImage):
            qpix = QPixmap.fromImage(pixmap)
        else:
            qpix = pixmap
        if qpix and not qpix.isNull():
            self._cached_pixmap = qpix.scaled(142, 156, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.thumb_label.setText("")
            self.thumb_label.setPixmap(self._cached_pixmap)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Duplo clique no card abre a página no visualizador A4."""
        if event.button() == Qt.LeftButton:
            self.view_clicked.emit(self.page_number)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class PageGridWorkspace(QScrollArea):
    """Grid assíncrono e responsivo de miniaturas de páginas."""
    page_view_requested = Signal(int)
    page_rotate_requested = Signal(int)
    page_delete_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PageGridScrollArea")
        self.setWidgetResizable(True)

        self.container = QWidget()
        self.container.setObjectName("PageGridContainer")
        self.grid_layout = QGridLayout(self.container)
        self.grid_layout.setContentsMargins(18, 18, 18, 18)
        self.grid_layout.setSpacing(14)
        self.grid_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)

        self.setWidget(self.container)
        self.cards: Dict[int, PageThumbnailCard] = {}
        self._current_cols: int = 4

    def clear(self) -> None:
        """Limpa o grid e libera os widgets com segurança."""
        for card in self.cards.values():
            self.grid_layout.removeWidget(card)
            card.deleteLater()
        self.cards.clear()

    def _compute_optimal_columns(self) -> int:
        """Calcula dinamicamente a quantidade de colunas com base na largura útil do viewport."""
        vp_width = self.viewport().width() if self.viewport() else self.width()
        available = max(180, vp_width - 36)
        card_slot = 162 + 14  # largura do card + espaçamento
        return max(1, available // card_slot)

    def _reflow_grid(self, cols: int) -> None:
        """Reposiciona os cards existentes no QGridLayout sem recriá-los."""
        if not self.cards:
            return
        self._current_cols = max(1, cols)
        sorted_pages = sorted(self.cards.keys())
        for idx, page_num in enumerate(sorted_pages):
            card = self.cards[page_num]
            row = idx // self._current_cols
            col = idx % self._current_cols
            self.grid_layout.addWidget(card, row, col)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        new_cols = self._compute_optimal_columns()
        if new_cols != self._current_cols:
            self._reflow_grid(new_cols)

    def populate_pages(
        self,
        total_pages: int,
        thumbnails: Optional[Dict[int, Union[QPixmap, QImage]]] = None,
    ) -> None:
        """Popula o grid com os cards de páginas de forma responsiva."""
        self.clear()
        self._current_cols = self._compute_optimal_columns()

        for i in range(1, total_pages + 1):
            row = (i - 1) // self._current_cols
            col = (i - 1) % self._current_cols

            pix = thumbnails.get(i) if thumbnails else None
            card = PageThumbnailCard(page_number=i, pixmap=pix)
            card.view_clicked.connect(self.page_view_requested.emit)
            card.rotate_clicked.connect(self.page_rotate_requested.emit)
            card.delete_clicked.connect(self.page_delete_requested.emit)

            self.grid_layout.addWidget(card, row, col)
            self.cards[i] = card

    def update_thumbnail(self, page_number: int, pixmap: Union[QPixmap, QImage]) -> None:
        """Atualiza a imagem de miniatura de uma folha específica (aceita QPixmap ou QImage)."""
        if page_number in self.cards:
            self.cards[page_number].set_pixmap(pixmap)
