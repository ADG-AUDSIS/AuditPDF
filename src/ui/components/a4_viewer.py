"""
Renderizador da Prancha A4 Central com Zoom e Destaques de Entidades / Tabelas.
AuditPDF - CGM-Rio.
"""
import math
from typing import List, Optional, Union, Dict, Set, Tuple
from PySide6.QtWidgets import (
    QWidget, QScrollArea, QLabel, QVBoxLayout, QApplication, QMenu
)
from PySide6.QtCore import Qt, QRect, QPoint, QEvent, Signal
from PySide6.QtGui import (
    QPixmap, QImage, QPainter, QColor, QPen, QBrush, QShortcut, QKeySequence
)

from src.engines.audit_ner import NEREntity

class A4DocumentViewer(QScrollArea):
    """Área rolável contendo a prancha A4 central de alta fidelidade."""
    zoom_changed = Signal(float)
    text_copied = Signal(str)
    selection_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("A4ScrollArea")
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignCenter)

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setAlignment(Qt.AlignCenter)
        self.container_layout.setContentsMargins(20, 20, 20, 20)

        # Prancha A4 central
        self.a4_sheet = QLabel()
        self.a4_sheet.setObjectName("A4DocumentStage")
        self.a4_sheet.setAlignment(Qt.AlignCenter)
        self.a4_sheet.setMinimumSize(420, 594)
        self.a4_sheet.setMouseTracking(True)
        self.a4_sheet.installEventFilter(self)

        self.container_layout.addWidget(self.a4_sheet)
        self.setWidget(self.container)

        self._base_pixmap: Optional[QPixmap] = None
        self._scaled_pixmap_cache: Optional[QPixmap] = None
        self._cached_zoom: float = -1.0
        self._pdf_page_size_pt: Optional[Tuple[float, float]] = None
        self._current_zoom: float = 1.0
        self._entities: List[NEREntity] = []

        # Estado de seleção e busca de texto
        self._words: List[dict] = []
        self._selected_word_indices: Set[int] = set()
        self._selected_text: str = ""
        self._search_rects: List[Tuple[float, float, float, float]] = []
        self._active_search_index: int = -1
        self._drag_start_pdf_pt: Optional[Tuple[float, float]] = None
        self._drag_current_pdf_pt: Optional[Tuple[float, float]] = None
        self._is_selecting: bool = False

        # Atalhos de teclado
        self._copy_shortcut = QShortcut(QKeySequence.Copy, self, self.copy_selected_text)
        self._select_all_shortcut = QShortcut(QKeySequence.SelectAll, self, self.select_all_text)

    def _get_logical_page_size(self) -> Tuple[float, float]:
        """Retorna as dimensões lógicas da página em pontos PDF (72 DPI) para escala e coordenadas."""
        if self._pdf_page_size_pt is not None:
            w, h = self._pdf_page_size_pt
            if w > 0 and h > 0:
                return (float(w), float(h))
        if self._base_pixmap is not None and not self._base_pixmap.isNull():
            return (float(self._base_pixmap.width()), float(self._base_pixmap.height()))
        return (1.0, 1.0)

    def _widget_pos_to_pdf_pt(self, x: float, y: float) -> Tuple[float, float]:
        """Converte coordenadas do widget a4_sheet para coordenadas em pontos do PDF."""
        if (
            self._base_pixmap is None
            or self._base_pixmap.isNull()
            or self.a4_sheet.width() <= 0
            or self.a4_sheet.height() <= 0
        ):
            return (0.0, 0.0)
        logical_w, logical_h = self._get_logical_page_size()
        px = x * (logical_w / float(self.a4_sheet.width()))
        py = y * (logical_h / float(self.a4_sheet.height()))
        return (px, py)

    def _find_word_at_point(self, px: float, py: float) -> Optional[int]:
        """Localiza a palavra que contém o ponto em pontos do PDF."""
        for idx, w in enumerate(self._words):
            bbox = w.get("bbox")
            if bbox and bbox[0] <= px <= bbox[2] and bbox[1] <= py <= bbox[3]:
                return idx
        return None

    def _build_selected_text(self) -> str:
        """Reconstrói o texto selecionado agrupando palavras em linhas."""
        if not self._selected_word_indices:
            return ""
        sorted_indices = sorted(
            self._selected_word_indices,
            key=lambda i: (
                self._words[i].get("block_no", 0),
                self._words[i].get("line_no", 0),
                self._words[i].get("word_no", 0),
            ),
        )
        lines: List[str] = []
        current_line_key = None
        current_line_words: List[str] = []
        for idx in sorted_indices:
            w = self._words[idx]
            line_key = (w.get("block_no", 0), w.get("line_no", 0))
            if line_key != current_line_key:
                if current_line_words:
                    lines.append(" ".join(current_line_words))
                    current_line_words = []
                current_line_key = line_key
            current_line_words.append(w.get("text", ""))
        if current_line_words:
            lines.append(" ".join(current_line_words))
        return "\n".join(lines)

    def _update_selection_from_drag(self) -> None:
        """Calcula palavras sob o retângulo de seleção durante o arraste."""
        if self._drag_start_pdf_pt is None or self._drag_current_pdf_pt is None:
            return
        p1 = self._drag_start_pdf_pt
        p2 = self._drag_current_pdf_pt
        sel_rect = (
            min(p1[0], p2[0]),
            min(p1[1], p2[1]),
            max(p1[0], p2[0]),
            max(p1[1], p2[1]),
        )
        self._selected_word_indices = {
            i
            for i, w in enumerate(self._words)
            if (
                w.get("bbox")
                and w["bbox"][2] >= sel_rect[0]
                and w["bbox"][0] <= sel_rect[2]
                and w["bbox"][3] >= sel_rect[1]
                and w["bbox"][1] <= sel_rect[3]
            )
        }
        self._selected_text = self._build_selected_text()

    def eventFilter(self, watched, event) -> bool:
        """Captura eventos do mouse e contexto sobre a folha A4."""
        if watched == self.a4_sheet:
            event_type = event.type()
            if event_type == QEvent.MouseMove:
                pos = event.position() if hasattr(event, "position") else event.pos()
                px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                if self._is_selecting:
                    self._drag_current_pdf_pt = (px, py)
                    self._update_selection_from_drag()
                    self._render_view()
                    return True
                else:
                    if self._find_word_at_point(px, py) is not None:
                        self.a4_sheet.setCursor(Qt.IBeamCursor)
                    else:
                        self.a4_sheet.setCursor(Qt.ArrowCursor)
                    return False

            elif event_type == QEvent.MouseButtonPress:
                if event.button() == Qt.LeftButton:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    self._is_selecting = True
                    self._drag_start_pdf_pt = (px, py)
                    self._drag_current_pdf_pt = (px, py)
                    self._selected_word_indices.clear()
                    self._selected_text = ""
                    self._render_view()
                    return True

            elif event_type == QEvent.MouseButtonRelease:
                if event.button() == Qt.LeftButton and self._is_selecting:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    self._drag_current_pdf_pt = (px, py)
                    if self._drag_start_pdf_pt:
                        p1 = self._drag_start_pdf_pt
                        dist = math.hypot(px - p1[0], py - p1[1])
                        if dist < 3.0:
                            idx = self._find_word_at_point(px, py)
                            if idx is not None:
                                self._selected_word_indices = {idx}
                                self._selected_text = self._build_selected_text()
                            else:
                                self._selected_word_indices.clear()
                                self._selected_text = ""
                        else:
                            self._update_selection_from_drag()
                    self._is_selecting = False
                    self._drag_start_pdf_pt = None
                    self._drag_current_pdf_pt = None
                    self.selection_changed.emit(self._selected_text)
                    self._render_view()
                    return True

            elif event_type == QEvent.MouseButtonDblClick:
                if event.button() == Qt.LeftButton:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    idx = self._find_word_at_point(px, py)
                    if idx is not None:
                        self._selected_word_indices = {idx}
                        self._selected_text = self._build_selected_text()
                    else:
                        self._selected_word_indices.clear()
                        self._selected_text = ""
                    self.selection_changed.emit(self._selected_text)
                    self._render_view()
                    return True

            elif event_type == QEvent.ContextMenu:
                menu = QMenu(self)
                copy_action = menu.addAction("Copiar texto selecionado (Ctrl+C)", self.copy_selected_text)
                copy_action.setEnabled(bool(self._selected_text))
                select_all_action = menu.addAction("Selecionar todo o texto da página (Ctrl+A)", self.select_all_text)
                select_all_action.setEnabled(bool(self._words))
                clear_action = menu.addAction("Limpar seleção", self.clear_selection)
                clear_action.setEnabled(bool(self._selected_text))
                menu.exec(event.globalPos())
                return True

        return super().eventFilter(watched, event)

    def set_page_pixmap(
        self,
        pixmap: Union[QPixmap, QImage],
        entities: Optional[List[NEREntity]] = None,
        words: Optional[List[dict]] = None,
        page_size_pt: Optional[Tuple[float, float]] = None,
    ) -> None:
        """Define a imagem da folha (QPixmap ou QImage) e redesenha com os eventuais overlays."""
        if isinstance(pixmap, QImage):
            self._base_pixmap = QPixmap.fromImage(pixmap)
        else:
            self._base_pixmap = pixmap
        self._scaled_pixmap_cache = None
        self._cached_zoom = -1.0
        self._pdf_page_size_pt = page_size_pt
        self._entities = entities or []
        if words is not None:
            self._words = list(words)
        else:
            self._words = []
        self._selected_word_indices.clear()
        self._selected_text = ""
        self._render_view()

    def set_page_words(self, words: List[dict]) -> None:
        """Atualiza a lista de palavras estruturais da página e limpa seleção anterior."""
        self._words = list(words or [])
        self._selected_word_indices.clear()
        self._selected_text = ""
        self._render_view()

    def get_selected_text(self) -> str:
        """Retorna o texto atualmente selecionado."""
        return self._selected_text

    def select_all_text(self) -> str:
        """Seleciona todas as palavras da página atual."""
        self._selected_word_indices = set(range(len(self._words)))
        self._selected_text = self._build_selected_text()
        self._render_view()
        self.selection_changed.emit(self._selected_text)
        return self._selected_text

    def clear_selection(self) -> None:
        """Limpa a seleção atual de texto."""
        self._selected_word_indices.clear()
        self._selected_text = ""
        self._render_view()
        self.selection_changed.emit("")

    def copy_selected_text(self) -> str:
        """Copia o texto selecionado para o clipboard do sistema."""
        if self._selected_text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(self._selected_text)
            self.text_copied.emit(self._selected_text)
            return self._selected_text
        return ""

    def set_search_highlights(
        self,
        rects: List[Tuple[float, float, float, float]],
        active_index: int = 0,
    ) -> None:
        """Define e desenha retângulos de destaque de pesquisa na prancha A4."""
        self._search_rects = list(rects or [])
        self._active_search_index = active_index if self._search_rects else -1
        self._render_view()

        if (
            0 <= self._active_search_index < len(self._search_rects)
            and self._base_pixmap is not None
            and not self._base_pixmap.isNull()
            and self._base_pixmap.width() > 0
            and self._base_pixmap.height() > 0
        ):
            logical_w, logical_h = self._get_logical_page_size()
            scale_x = self.a4_sheet.width() / logical_w
            scale_y = self.a4_sheet.height() / logical_h
            x0, y0, _, _ = self._search_rects[self._active_search_index]
            rx = int(x0 * scale_x)
            ry = int(y0 * scale_y)
            if self.widget() is not None:
                pos = self.a4_sheet.mapTo(self.widget(), QPoint(rx, ry))
                self.ensureVisible(pos.x(), pos.y(), 80, 80)
            else:
                self.ensureVisible(rx, ry, 80, 80)

    def clear_search_highlights(self) -> None:
        """Remove os retângulos de destaque de pesquisa."""
        self._search_rects = []
        self._active_search_index = -1
        self._render_view()

    def set_zoom(self, zoom: float) -> None:
        """Ajusta o nível de zoom (entre 0.5x e 3.0x)."""
        new_zoom = round(max(0.5, min(zoom, 3.0)), 2)
        if new_zoom != self._current_zoom:
            self._current_zoom = new_zoom
            self._render_view()
            self.zoom_changed.emit(self._current_zoom)

    def reset_zoom(self) -> None:
        """Restaura o zoom padrão de 100%."""
        self.set_zoom(1.0)

    def get_zoom(self) -> float:
        return self._current_zoom

    def wheelEvent(self, event) -> None:
        """Suporta Ctrl + Scroll do mouse para zoom ergonômico na folha A4."""
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.set_zoom(self._current_zoom + 0.1)
            elif delta < 0:
                self.set_zoom(self._current_zoom - 0.1)
            event.accept()
            return
        super().wheelEvent(event)

    def _render_view(self) -> None:
        if self._base_pixmap is None or self._base_pixmap.isNull():
            self._scaled_pixmap_cache = None
            self._cached_zoom = -1.0
            self.a4_sheet.clear()
            self.a4_sheet.setText("Nenhum documento carregado.")
            return

        logical_w, logical_h = self._get_logical_page_size()
        target_w = max(1, int(round(logical_w * self._current_zoom)))
        target_h = max(1, int(round(logical_h * self._current_zoom)))

        if self._scaled_pixmap_cache is None or self._cached_zoom != self._current_zoom:
            self._scaled_pixmap_cache = self._base_pixmap.scaled(
                target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self._cached_zoom = self._current_zoom

        scaled = self._scaled_pixmap_cache

        has_entities = bool(self._entities)
        has_search = bool(self._search_rects)
        has_selection = bool(self._selected_word_indices)
        has_drag = bool(self._is_selecting and self._drag_start_pdf_pt and self._drag_current_pdf_pt)

        if (
            (has_entities or has_search or has_selection or has_drag)
            and self._base_pixmap.width() > 0
            and self._base_pixmap.height() > 0
        ):
            annotated = scaled.copy()
            painter = QPainter(annotated)
            painter.setRenderHint(QPainter.Antialiasing)

            scale_x = scaled.width() / logical_w
            scale_y = scaled.height() / logical_h

            # 1. Destaques de Entidades NER
            for ent in self._entities:
                x0, y0, x1, y1 = ent.bbox
                if x1 > x0 and y1 > y0:
                    rx = int(x0 * scale_x)
                    ry = int(y0 * scale_y)
                    rw = int((x1 - x0) * scale_x)
                    rh = int((y1 - y0) * scale_y)
                    rect = QRect(rx, ry, rw, rh)

                    if ent.entity_type == "CPF":
                        pen = QPen(QColor("#1e40af"), 2, Qt.SolidLine if ent.is_valid_mod11 else Qt.DashLine)
                        brush = QBrush(QColor(219, 234, 254, 120))
                    elif ent.entity_type == "CNPJ":
                        pen = QPen(QColor("#7c2d12"), 2, Qt.SolidLine if ent.is_valid_mod11 else Qt.DashLine)
                        brush = QBrush(QColor(254, 215, 170, 120))
                    elif ent.entity_type == "VALOR_BRL":
                        pen = QPen(QColor("#166534"), 2)
                        brush = QBrush(QColor(220, 252, 231, 120))
                    elif ent.entity_type == "PROCESSO_SEI":
                        pen = QPen(QColor("#6b21a8"), 2)
                        brush = QBrush(QColor(243, 232, 255, 120))
                    elif ent.entity_type in ("EMAIL", "TELEFONE", "PESSOA_LGPD"):
                        pen = QPen(QColor("#be123c"), 2)
                        brush = QBrush(QColor(255, 228, 230, 120))
                    else:  # DATA
                        pen = QPen(QColor("#92400e"), 2)
                        brush = QBrush(QColor(254, 243, 199, 120))

                    painter.setPen(pen)
                    painter.setBrush(brush)
                    painter.drawRoundedRect(rect, 3, 3)

            # 2. Destaques de Busca (self._search_rects)
            for idx, (x0, y0, x1, y1) in enumerate(self._search_rects):
                rx = int(x0 * scale_x)
                ry = int(y0 * scale_y)
                rw = max(1, int((x1 - x0) * scale_x))
                rh = max(1, int((y1 - y0) * scale_y))
                rect = QRect(rx, ry, rw, rh)

                if idx == self._active_search_index:
                    pen = QPen(QColor("#fc814a"), 2)
                    brush = QBrush(QColor(252, 129, 74, 130))
                else:
                    pen = QPen(QColor("#d6c841"), 1)
                    brush = QBrush(QColor(214, 200, 65, 110))

                painter.setPen(pen)
                painter.setBrush(brush)
                painter.drawRoundedRect(rect, 2, 2)

            # 3. Palavras Selecionadas (self._selected_word_indices)
            pen_sel = QPen(Qt.NoPen)
            brush_sel = QBrush(QColor(61, 90, 128, 85))
            painter.setPen(pen_sel)
            painter.setBrush(brush_sel)
            for i in self._selected_word_indices:
                if 0 <= i < len(self._words):
                    bbox = self._words[i].get("bbox")
                    if bbox:
                        x0, y0, x1, y1 = bbox
                        rx = int(x0 * scale_x)
                        ry = int(y0 * scale_y)
                        rw = max(1, int((x1 - x0) * scale_x))
                        rh = max(1, int((y1 - y0) * scale_y))
                        painter.drawRect(QRect(rx, ry, rw, rh))

            # 4. Retângulo de Seleção durante o arraste (self._is_selecting)
            if self._is_selecting and self._drag_start_pdf_pt and self._drag_current_pdf_pt:
                p1 = self._drag_start_pdf_pt
                p2 = self._drag_current_pdf_pt
                sel_x0 = min(p1[0], p2[0])
                sel_y0 = min(p1[1], p2[1])
                sel_x1 = max(p1[0], p2[0])
                sel_y1 = max(p1[1], p2[1])
                rx = int(sel_x0 * scale_x)
                ry = int(sel_y0 * scale_y)
                rw = int((sel_x1 - sel_x0) * scale_x)
                rh = int((sel_y1 - sel_y0) * scale_y)
                pen_drag = QPen(QColor("#3d5a80"), 1, Qt.DashLine)
                brush_drag = QBrush(QColor(61, 90, 128, 45))
                painter.setPen(pen_drag)
                painter.setBrush(brush_drag)
                painter.drawRect(QRect(rx, ry, rw, rh))

            painter.end()
            self.a4_sheet.setPixmap(annotated)
            self.a4_sheet.setFixedSize(scaled.width(), scaled.height())
        else:
            self.a4_sheet.setPixmap(scaled)
            self.a4_sheet.setFixedSize(scaled.width(), scaled.height())

