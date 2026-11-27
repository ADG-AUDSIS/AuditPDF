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
Grid interativo e responsivo de miniaturas de páginas (SAD v1.0 / 5.3.2).
AuditPDF - CGM-Rio.
Utiliza ícones vetoriais SVG e reflui colunas dinamicamente conforme a largura da janela.
"""
import logging
from collections import OrderedDict
from typing import Callable, Dict, Optional, Set, Union
from PySide6.QtWidgets import (
    QWidget, QScrollArea, QGridLayout, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QFrame
)
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QPixmap, QImage, QMouseEvent

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider

logger = logging.getLogger("AuditPDF.PageGrid")


class PageThumbnailCard(QFrame):
    """Card individual de uma folha no grid com visualização em alta fidelidade e ícones SVG."""
    rotate_clicked = Signal(int)  # Mantido por compatibilidade de interface
    delete_clicked = Signal(int)  # Mantido por compatibilidade de interface
    view_clicked = Signal(int)

    def __init__(self, page_number: int, pixmap: Optional[Union[QPixmap, QImage]] = None, parent=None):
        super().__init__(parent)
        self.page_number = page_number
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

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza o ícone de ampliação da miniatura conforme o tema ativo."""
        is_dark = str(theme_name or "").strip().lower() == "dark"
        view_icon_color = "#f1f5f9" if is_dark else "#293241"
        self.btn_view.setIcon(IconProvider.get_icon("maximize-2", color=view_icon_color, size=13))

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

    def evict_pixmap(self) -> None:
        """Libera o QPixmap em RAM quando o card sai da área visível, preservando metadados."""
        if self._cached_pixmap is not None:
            self._cached_pixmap = None
            self.thumb_label.clear()
            self.thumb_label.setText("...")

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Duplo clique no card abre a página no visualizador A4."""
        if event.button() == Qt.LeftButton:
            self.view_clicked.emit(self.page_number)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class PageGridWorkspace(QScrollArea):
    """Grid assíncrono e responsivo de miniaturas de páginas com virtualização de texturas."""
    page_view_requested = Signal(int)
    page_rotate_requested = Signal(int)
    page_delete_requested = Signal(int)
    _MAX_RESIDENT_TEXTURES = 60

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
        self._texture_cache: "OrderedDict[int, QImage]" = OrderedDict()
        self._resident_pages: Set[int] = set()
        self._thumbnail_loader: Optional[Callable[[int], Optional[Union[QPixmap, QImage]]]] = None
        self._scroll_debounce_timer = QTimer(self)
        self._scroll_debounce_timer.setSingleShot(True)
        self._scroll_debounce_timer.setInterval(35)
        self._scroll_debounce_timer.timeout.connect(self._update_visible_textures)
        self.verticalScrollBar().valueChanged.connect(self._schedule_visible_texture_update)

    def _schedule_visible_texture_update(self) -> None:
        """Agrupa eventos rápidos de scroll em janelas de 35 ms evitando trabalho redundante."""
        if len(self.cards) > self._MAX_RESIDENT_TEXTURES:
            self._scroll_debounce_timer.start()

    def set_thumbnail_loader(
        self, loader_fn: Optional[Callable[[int], Optional[Union[QPixmap, QImage]]]]
    ) -> None:
        """Registra carregador sob demanda de miniaturas para virtualização de documentos longos."""
        self._thumbnail_loader = loader_fn

    def clear(self) -> None:
        """Limpa o grid e libera os widgets e texturas em cache com segurança."""
        self._scroll_debounce_timer.stop()
        self._populate_token = getattr(self, "_populate_token", 0) + 1
        for card in self.cards.values():
            card.evict_pixmap()
            self.grid_layout.removeWidget(card)
            card.deleteLater()
        self.cards.clear()
        self._texture_cache.clear()
        self._resident_pages.clear()

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Propaga a atualização de ícones para todos os cards de miniatura."""
        for card in self.cards.values():
            card.update_theme_icons(theme_name)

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
        self._update_visible_textures()

    def _visible_page_window(self) -> Set[int]:
        """Retorna o conjunto de páginas na janela visível do scroll (± 3 linhas de buffer)."""
        total = len(self.cards)
        if total == 0:
            return set()
        cols = max(1, self._current_cols)
        row_step = 222 + 14  # altura do card + espaçamento vertical
        scroll_y = self.verticalScrollBar().value() if self.verticalScrollBar() else 0
        vp_h = self.viewport().height() if self.viewport() and self.viewport().height() > 0 else 600
        first_row = max(0, (scroll_y - 18) // row_step - 3)
        last_row = max(first_row, (scroll_y + vp_h - 18) // row_step + 3)

        start_page = first_row * cols + 1
        end_page = min(total, (last_row + 1) * cols)
        return set(range(start_page, end_page + 1))

    def _cache_texture(self, page_number: int, pixmap: Union[QPixmap, QImage]) -> None:
        """Armazena textura compacta em cache LRU limitado a _MAX_RESIDENT_TEXTURES."""
        if isinstance(pixmap, QImage):
            qimg = pixmap
        elif isinstance(pixmap, QPixmap) and not pixmap.isNull():
            qimg = pixmap.toImage()
        else:
            return
        if qimg.isNull():
            return
        self._texture_cache[page_number] = qimg
        self._texture_cache.move_to_end(page_number)
        while len(self._texture_cache) > self._MAX_RESIDENT_TEXTURES:
            self._texture_cache.popitem(last=False)

    def _update_visible_textures(self) -> None:
        """
        Mantém pixmaps residentes apenas para a janela visível quando total > _MAX_RESIDENT_TEXTURES.
        Opera em O(janela_visível) rastreando `_resident_pages` em vez de varrer todos os N cards.
        """
        if len(self.cards) <= self._MAX_RESIDENT_TEXTURES:
            return
        visible_pages = self._visible_page_window()

        # 1. Libera apenas cards que saíram da janela visível
        to_evict = self._resident_pages - visible_pages
        for page_num in to_evict:
            card = self.cards.get(page_num)
            if card is not None:
                card.evict_pixmap()
        self._resident_pages.difference_update(to_evict)

        # 2. Carrega apenas cards recém-visíveis sem textura residente
        for page_num in visible_pages:
            card = self.cards.get(page_num)
            if card is None:
                continue
            if card._cached_pixmap is not None:
                self._resident_pages.add(page_num)
                continue
            cached = self._texture_cache.get(page_num)
            if cached is not None:
                self._texture_cache.move_to_end(page_num)
                card.set_pixmap(cached)
                self._resident_pages.add(page_num)
            elif self._thumbnail_loader is not None:
                try:
                    loaded = self._thumbnail_loader(page_num)
                    if loaded is not None:
                        self._cache_texture(page_num, loaded)
                        card.set_pixmap(loaded)
                        self._resident_pages.add(page_num)
                except Exception as exc_thumb:
                    logger.debug(f"Falha ao carregar miniatura da folha {page_num}: {exc_thumb}")

    def populate_pages(
        self,
        total_pages: int,
        thumbnails: Optional[Dict[int, Union[QPixmap, QImage]]] = None,
    ) -> None:
        """Popula o grid com os cards de páginas (incremental via QTimer para docs muito longos)."""
        self.clear()
        token = getattr(self, "_populate_token", 0)
        self._current_cols = self._compute_optimal_columns()
        virtualize = total_pages > self._MAX_RESIDENT_TEXTURES

        def _create_batch(start_idx: int, end_idx: int) -> None:
            if getattr(self, "_populate_token", 0) != token:
                return
            for i in range(start_idx, end_idx + 1):
                row = (i - 1) // self._current_cols
                col = (i - 1) % self._current_cols

                pix = thumbnails.get(i) if thumbnails else None
                if pix is not None and virtualize:
                    self._cache_texture(i, pix)
                card = PageThumbnailCard(page_number=i, pixmap=pix)
                card.view_clicked.connect(self.page_view_requested.emit)
                card.rotate_clicked.connect(self.page_rotate_requested.emit)
                card.delete_clicked.connect(self.page_delete_requested.emit)

                self.grid_layout.addWidget(card, row, col)
                self.cards[i] = card
                if card._cached_pixmap is not None:
                    self._resident_pages.add(i)

        if total_pages <= 250:
            _create_batch(1, total_pages)
            if virtualize:
                self._update_visible_textures()
            return

        initial_end = min(total_pages, self._MAX_RESIDENT_TEXTURES)
        _create_batch(1, initial_end)
        if virtualize:
            self._update_visible_textures()

        def _schedule_next(next_start: int) -> None:
            if getattr(self, "_populate_token", 0) != token or next_start > total_pages:
                return
            batch_end = min(total_pages, next_start + self._MAX_RESIDENT_TEXTURES - 1)
            _create_batch(next_start, batch_end)
            if batch_end < total_pages:
                QTimer.singleShot(0, lambda ns=batch_end + 1: _schedule_next(ns))

        if initial_end < total_pages:
            QTimer.singleShot(0, lambda: _schedule_next(initial_end + 1))

    def update_thumbnail(self, page_number: int, pixmap: Union[QPixmap, QImage]) -> None:
        """Atualiza a imagem de miniatura de uma folha específica (aceita QPixmap ou QImage)."""
        if page_number not in self.cards:
            return
        if len(self.cards) > self._MAX_RESIDENT_TEXTURES:
            self._cache_texture(page_number, pixmap)
            if page_number in self._visible_page_window():
                self.cards[page_number].set_pixmap(pixmap)
                self._resident_pages.add(page_number)
            else:
                self.cards[page_number].evict_pixmap()
                self._resident_pages.discard(page_number)
        else:
            self.cards[page_number].set_pixmap(pixmap)
            self._resident_pages.add(page_number)
