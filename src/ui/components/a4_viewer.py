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
Renderizador da Prancha A4 Central com Zoom e Destaques de Entidades / Tabelas.
AuditPDF - CGM-Rio.
"""
import math
from typing import Optional, Union

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QScrollArea, QVBoxLayout, QWidget

from src.engines.audit_ner import NEREntity
from src.ui.theme import DEFAULT_OVERLAY_STYLE, OVERLAY_PALETTE, PALETA
from src.utils.formatters import PII_ENTITY_TYPES, mask_pii_value


class _A4OverlayCanvas(QLabel):
    """
    Canvas leve para a prancha A4 que desenha overlays (NER, busca e seleção) diretamente
    em paintEvent() sobre o pixmap cacheado — sem realizar scaled.copy() a cada MouseMove.
    """

    def __init__(self, viewer: "A4DocumentViewer", parent=None):
        super().__init__(parent)
        self._viewer = viewer

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        viewer = self._viewer
        scaled = viewer._scaled_pixmap_cache
        if scaled is None or scaled.isNull() or viewer._base_pixmap is None or viewer._base_pixmap.isNull():
            return
        if not (
            viewer._entities
            or viewer._search_rects
            or viewer._selected_word_indices
            or (viewer._is_selecting and viewer._drag_start_pdf_pt and viewer._drag_current_pdf_pt)
            or (viewer._is_drawing_manual and viewer._manual_drag_start_pt and viewer._manual_drag_current_pt)
        ):
            return
        if viewer._base_pixmap.width() <= 0 or viewer._base_pixmap.height() <= 0:
            return

        logical_w, logical_h = viewer._get_logical_page_size()
        if not (
            math.isfinite(logical_w)
            and math.isfinite(logical_h)
            and logical_w > 0.0
            and logical_h > 0.0
        ):
            return
        scale_x = scaled.width() / logical_w
        scale_y = scaled.height() / logical_h
        if not (math.isfinite(scale_x) and math.isfinite(scale_y)):
            return

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing)

            # 1. Destaques de Entidades NER e Tarjas Manuais
            for ent in viewer._entities:
                ent_type_norm = str(getattr(ent, "entity_type", "")).strip().upper()
                ent_id = getattr(ent, "entity_id", "")
                is_selected = bool(viewer._selected_entity_id and ent_id == viewer._selected_entity_id)
                boxes = getattr(ent, "bboxes", ()) or (ent.bbox,)
                fill_rgba, pen_rgba, _tag = OVERLAY_PALETTE.get(ent_type_norm, DEFAULT_OVERLAY_STYLE)
                line_style = (
                    Qt.SolidLine
                    if (ent_type_norm not in ("CPF", "CNPJ") or ent.is_valid_mod11)
                    else Qt.DashLine
                )
                pen_width = 3 if is_selected else 2

                for box in boxes:
                    if not box or len(box) != 4:
                        continue
                    x0, y0, x1, y1 = box
                    if not all(math.isfinite(float(c)) for c in (x0, y0, x1, y1)):
                        continue
                    if x1 > x0 and y1 > y0:
                        rect = QRect(
                            int(x0 * scale_x),
                            int(y0 * scale_y),
                            max(2, int((x1 - x0) * scale_x)),
                            max(2, int((y1 - y0) * scale_y)),
                        )
                        if ent_type_norm == "CPF":
                            # Indica visualmente o tarjamento parcial (3 primeiros e 2 últimos dígitos ocultos)
                            light_fill = QColor(fill_rgba[0], fill_rgba[1], fill_rgba[2], max(25, fill_rgba[3] // 3))
                            painter.setPen(QPen(QColor(*pen_rgba), pen_width, line_style))
                            painter.setBrush(QBrush(light_fill))
                            painter.drawRoundedRect(rect, 3, 3)

                            cap_color = QColor(pen_rgba[0], pen_rgba[1], pen_rgba[2], 145)
                            left_w = max(2, int(rect.width() * 0.22))
                            right_w = max(2, int(rect.width() * 0.16))
                            painter.setPen(Qt.NoPen)
                            painter.setBrush(QBrush(cap_color))
                            painter.drawRect(QRect(rect.left(), rect.top(), left_w, rect.height()))
                            painter.drawRect(QRect(rect.right() - right_w + 1, rect.top(), right_w, rect.height()))
                        else:
                            pen = QPen(QColor(*pen_rgba), pen_width, line_style)
                            brush = QBrush(QColor(*fill_rgba))
                            painter.setPen(pen)
                            painter.setBrush(brush)
                            painter.drawRoundedRect(rect, 3, 3)

                        if is_selected:
                            sel_pen = QPen(QColor(PALETA["amarelo"]), 2, Qt.DashLine)
                            painter.setPen(sel_pen)
                            painter.setBrush(Qt.NoBrush)
                            painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 4, 4)

            # 2. Destaques de Busca
            for idx, (x0, y0, x1, y1) in enumerate(viewer._search_rects):
                rect = QRect(
                    int(x0 * scale_x),
                    int(y0 * scale_y),
                    max(1, int((x1 - x0) * scale_x)),
                    max(1, int((y1 - y0) * scale_y)),
                )
                if idx == viewer._active_search_index:
                    pen = QPen(QColor(PALETA["laranja"]), 2)
                    brush = QBrush(QColor(252, 129, 74, 130))
                else:
                    pen = QPen(QColor(PALETA["amarelo"]), 1)
                    brush = QBrush(QColor(214, 200, 65, 110))
                painter.setPen(pen)
                painter.setBrush(brush)
                painter.drawRoundedRect(rect, 2, 2)

            # 3. Palavras Selecionadas
            if viewer._selected_word_indices:
                painter.setPen(QPen(Qt.NoPen))
                painter.setBrush(QBrush(QColor(61, 90, 128, 85)))
                for i in viewer._selected_word_indices:
                    if 0 <= i < len(viewer._words):
                        bbox = viewer._words[i].get("bbox")
                        if bbox:
                            x0, y0, x1, y1 = bbox
                            painter.drawRect(
                                QRect(
                                    int(x0 * scale_x),
                                    int(y0 * scale_y),
                                    max(1, int((x1 - x0) * scale_x)),
                                    max(1, int((y1 - y0) * scale_y)),
                                )
                            )

            # 4. Retângulo de Seleção durante o arraste
            if viewer._is_selecting and viewer._drag_start_pdf_pt and viewer._drag_current_pdf_pt:
                p1 = viewer._drag_start_pdf_pt
                p2 = viewer._drag_current_pdf_pt
                sel_x0 = min(p1[0], p2[0])
                sel_y0 = min(p1[1], p2[1])
                sel_x1 = max(p1[0], p2[0])
                sel_y1 = max(p1[1], p2[1])
                painter.setPen(QPen(QColor(PALETA["azul"]), 1, Qt.DashLine))
                painter.setBrush(QBrush(QColor(61, 90, 128, 45)))
                painter.drawRect(
                    QRect(
                        int(sel_x0 * scale_x),
                        int(sel_y0 * scale_y),
                        int((sel_x1 - sel_x0) * scale_x),
                        int((sel_y1 - sel_y0) * scale_y),
                    )
                )

            # 5. Prévia ao vivo do desenho de Tarja Manual
            if viewer._is_drawing_manual and viewer._manual_drag_start_pt and viewer._manual_drag_current_pt:
                p1 = viewer._manual_drag_start_pt
                p2 = viewer._manual_drag_current_pt
                mx0 = min(p1[0], p2[0])
                my0 = min(p1[1], p2[1])
                mx1 = max(p1[0], p2[0])
                my1 = max(p1[1], p2[1])
                painter.setPen(QPen(QColor(PALETA["laranja"]), 2, Qt.DashLine))
                painter.setBrush(QBrush(QColor(41, 50, 65, 135)))
                painter.drawRect(
                    QRect(
                        int(mx0 * scale_x),
                        int(my0 * scale_y),
                        max(1, int((mx1 - mx0) * scale_x)),
                        max(1, int((my1 - my0) * scale_y)),
                    )
                )
        finally:
            painter.end()


class A4DocumentViewer(QScrollArea):
    """Área rolável contendo a prancha A4 central de alta fidelidade."""
    zoom_changed = Signal(float)
    text_copied = Signal(str)
    selection_changed = Signal(str)
    entity_selected = Signal(str)
    entity_remove_requested = Signal(str)
    entity_remove_value_requested = Signal(str, str)
    manual_redaction_added = Signal(tuple)
    manual_redaction_from_selection_requested = Signal(list, str)
    undo_redaction_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("A4ScrollArea")
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignCenter)

        self.container = QWidget()
        self.container.setObjectName("A4PageContainer")
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setAlignment(Qt.AlignCenter)
        self.container_layout.setContentsMargins(20, 20, 20, 20)

        # Prancha A4 central com overlays pintados diretamente em paintEvent()
        self.a4_sheet = _A4OverlayCanvas(self)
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
        self._pdf_page_size_pt: Optional[tuple[float, float]] = None
        self._current_zoom: float = 1.0
        self._entities: list[NEREntity] = []

        # Estado de seleção e busca de texto (com índice espacial por faixas verticais de 16 pt)
        self._words: list[dict] = []
        self._word_y_buckets: dict[int, list[int]] = {}
        self._WORD_BUCKET_PT: float = 16.0
        self._selected_word_indices: set[int] = set()
        self._selected_text: str = ""
        self._search_rects: list[tuple[float, float, float, float]] = []
        self._active_search_index: int = -1
        self._drag_start_pdf_pt: Optional[tuple[float, float]] = None
        self._drag_current_pdf_pt: Optional[tuple[float, float]] = None
        self._is_selecting: bool = False

        # Estado de revisão interativa e tarjamento manual
        self._manual_redaction_mode: bool = False
        self._selected_entity_id: Optional[str] = None
        self._is_drawing_manual: bool = False
        self._manual_drag_start_pt: Optional[tuple[float, float]] = None
        self._manual_drag_current_pt: Optional[tuple[float, float]] = None

        # Atalhos de teclado restritos à subárvore do visualizador
        self._copy_shortcut = QShortcut(QKeySequence.Copy, self, self.copy_selected_text)
        self._copy_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._select_all_shortcut = QShortcut(QKeySequence.SelectAll, self, self.select_all_text)
        self._select_all_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._delete_entity_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self, self._request_remove_selected_entity)
        self._delete_entity_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._backspace_entity_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self, self._request_remove_selected_entity)
        self._backspace_entity_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._undo_shortcut = QShortcut(QKeySequence.Undo, self, self.undo_redaction_requested.emit)
        self._undo_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _get_logical_page_size(self) -> tuple[float, float]:
        """Retorna as dimensões lógicas da página em pontos PDF (72 DPI) para escala e coordenadas."""
        if self._pdf_page_size_pt is not None:
            w, h = self._pdf_page_size_pt
            if w > 0 and h > 0:
                return (float(w), float(h))
        if self._base_pixmap is not None and not self._base_pixmap.isNull():
            return (float(self._base_pixmap.width()), float(self._base_pixmap.height()))
        return (1.0, 1.0)

    def _widget_pos_to_pdf_pt(self, x: float, y: float) -> tuple[float, float]:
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

    def _rebuild_word_index(self) -> None:
        """Indexa palavras por faixa vertical (bucket de 16 pt) para hit-test O(1) médio no MouseMove."""
        buckets: dict[int, list[int]] = {}
        b_size = self._WORD_BUCKET_PT
        for idx, w in enumerate(self._words):
            bbox = w.get("bbox")
            if not bbox:
                continue
            b0 = int(bbox[1] // b_size)
            b1 = int(bbox[3] // b_size)
            for b in range(b0, b1 + 1):
                buckets.setdefault(b, []).append(idx)
        self._word_y_buckets = buckets

    def _find_word_at_point(self, px: float, py: float) -> Optional[int]:
        """Localiza a palavra que contém o ponto em pontos do PDF usando o índice por faixa Y."""
        candidates = self._word_y_buckets.get(int(py // self._WORD_BUCKET_PT))
        if not candidates:
            return None
        for idx in candidates:
            bbox = self._words[idx].get("bbox")
            if bbox and bbox[0] <= px <= bbox[2] and bbox[1] <= py <= bbox[3]:
                return idx
        return None

    def _build_selected_text(self) -> str:
        """Reconstrói o texto selecionado agrupando palavras em linhas."""
        if not self._selected_word_indices:
            return ""
        def _word_sort_key(idx: int) -> tuple:
            w = self._words[idx]
            if "block_no" in w and "line_no" in w and "word_no" in w:
                return (0, w["block_no"], w["line_no"], w["word_no"])
            bbox = w.get("bbox") or (0.0, 0.0, 0.0, 0.0)
            return (1, round(float(bbox[1]), 1), float(bbox[0]), 0)

        sorted_indices = sorted(self._selected_word_indices, key=_word_sort_key)
        lines: list[str] = []
        current_line_key = None
        current_line_words: list[str] = []
        for idx in sorted_indices:
            w = self._words[idx]
            if "block_no" in w and "line_no" in w:
                line_key = (0, w["block_no"], w["line_no"])
            else:
                bbox = w.get("bbox") or (0.0, 0.0, 0.0, 0.0)
                line_key = (1, round(float(bbox[1]), 1), 0)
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
        b0 = int(sel_rect[1] // self._WORD_BUCKET_PT)
        b1 = int(sel_rect[3] // self._WORD_BUCKET_PT)
        candidate_indices: set[int] = set()
        for b in range(b0, b1 + 1):
            bucket = self._word_y_buckets.get(b)
            if bucket:
                candidate_indices.update(bucket)

        self._selected_word_indices = {
            i
            for i in candidate_indices
            if (
                self._words[i].get("bbox")
                and self._words[i]["bbox"][2] >= sel_rect[0]
                and self._words[i]["bbox"][0] <= sel_rect[2]
                and self._words[i]["bbox"][3] >= sel_rect[1]
                and self._words[i]["bbox"][1] <= sel_rect[3]
            )
        }
        self._selected_text = self._build_selected_text()

    def _find_entity_at_point(self, px: float, py: float) -> Optional[NEREntity]:
        """Retorna a entidade NER ou tarja manual sob o ponto (em pontos PDF), priorizando as mais recentes."""
        for ent in reversed(self._entities):
            boxes = getattr(ent, "bboxes", ()) or (ent.bbox,)
            for box in boxes:
                if not box or len(box) != 4:
                    continue
                x0, y0, x1, y1 = box
                if x1 > x0 and y1 > y0 and (x0 - 2.0) <= px <= (x1 + 2.0) and (y0 - 2.0) <= py <= (y1 + 2.0):
                    return ent
        return None

    def _get_selected_word_line_bboxes(self) -> list[tuple[float, float, float, float]]:
        """Agrupa as palavras atualmente selecionadas por linha, retornando uma bbox justa por linha."""
        if not self._selected_word_indices:
            return []

        def _word_sort_key(idx: int) -> tuple:
            w = self._words[idx]
            if "block_no" in w and "line_no" in w and "word_no" in w:
                return (0, w["block_no"], w["line_no"], w["word_no"])
            bbox = w.get("bbox") or (0.0, 0.0, 0.0, 0.0)
            return (1, round(float(bbox[1]), 1), float(bbox[0]), 0)

        sorted_indices = sorted(self._selected_word_indices, key=_word_sort_key)
        groups: list[list[tuple[float, float, float, float]]] = []
        current_key = None
        current_boxes: list[tuple[float, float, float, float]] = []
        for idx in sorted_indices:
            w = self._words[idx]
            bbox = w.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            if "block_no" in w and "line_no" in w:
                line_key = (0, w["block_no"], w["line_no"])
            else:
                line_key = (1, round(float(bbox[1]), 1), 0)
            if line_key != current_key:
                if current_boxes:
                    groups.append(current_boxes)
                    current_boxes = []
                current_key = line_key
            current_boxes.append((float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])))
        if current_boxes:
            groups.append(current_boxes)

        return [
            (
                min(b[0] for b in grp),
                min(b[1] for b in grp),
                max(b[2] for b in grp),
                max(b[3] for b in grp),
            )
            for grp in groups
        ]

    def _request_remove_selected_entity(self) -> None:
        """Emite remoção do bloco atualmente selecionado (atalhos Delete / Backspace)."""
        if self._selected_entity_id:
            self.entity_remove_requested.emit(self._selected_entity_id)

    def set_manual_redaction_mode(self, enabled: bool) -> None:
        """Ativa ou desativa o modo de desenho livre de tarja manual sobre a folha."""
        self._manual_redaction_mode = bool(enabled)
        self._is_drawing_manual = False
        self._manual_drag_start_pt = None
        self._manual_drag_current_pt = None
        if self._manual_redaction_mode:
            self._is_selecting = False
            self._drag_start_pdf_pt = None
            self._drag_current_pdf_pt = None
            self.a4_sheet.setCursor(Qt.CrossCursor)
        else:
            self.a4_sheet.setCursor(Qt.ArrowCursor)
        self.a4_sheet.update()

    def is_manual_redaction_mode(self) -> bool:
        return self._manual_redaction_mode

    def set_entities(
        self,
        entities: list[NEREntity],
        selected_entity_id: Optional[str] = None,
    ) -> None:
        """Atualiza os overlays NER e tarjas manuais na folha atual sem reescalar o pixmap."""
        self._entities = list(entities or [])
        if selected_entity_id is not None:
            self._selected_entity_id = selected_entity_id or None
        elif self._selected_entity_id and not any(
            getattr(e, "entity_id", None) == self._selected_entity_id for e in self._entities
        ):
            self._selected_entity_id = None
        self.a4_sheet.update()

    def select_entity(self, entity_id: Optional[str], scroll_into_view: bool = False) -> None:
        """Seleciona visualmente um bloco na folha A4 e opcionalmente rola até ele."""
        self._selected_entity_id = entity_id or None
        self.a4_sheet.update()
        if not scroll_into_view or not self._selected_entity_id:
            return
        target = next(
            (e for e in self._entities if getattr(e, "entity_id", None) == self._selected_entity_id),
            None,
        )
        if target is None or self._base_pixmap is None or self._base_pixmap.isNull():
            return
        logical_w, logical_h = self._get_logical_page_size()
        if logical_w <= 0 or logical_h <= 0:
            return
        scale_x = self.a4_sheet.width() / logical_w
        scale_y = self.a4_sheet.height() / logical_h
        x0, y0, _, _ = target.bbox
        rx = int(x0 * scale_x)
        ry = int(y0 * scale_y)
        if self.widget() is not None:
            pos = self.a4_sheet.mapTo(self.widget(), QPoint(rx, ry))
            self.ensureVisible(pos.x(), pos.y(), 80, 80)
        else:
            self.ensureVisible(rx, ry, 80, 80)

    def eventFilter(self, watched, event) -> bool:
        """Captura eventos do mouse e contexto sobre a folha A4."""
        if watched == self.a4_sheet:
            event_type = event.type()
            if event_type == QEvent.MouseMove:
                pos = event.position() if hasattr(event, "position") else event.pos()
                px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                if self._manual_redaction_mode:
                    self.a4_sheet.setCursor(Qt.CrossCursor)
                    if self._is_drawing_manual:
                        logical_w, logical_h = self._get_logical_page_size()
                        clamped_x = max(0.0, min(px, logical_w))
                        clamped_y = max(0.0, min(py, logical_h))
                        self._manual_drag_current_pt = (clamped_x, clamped_y)
                        self.a4_sheet.update()
                        return True
                    return False
                if self._is_selecting:
                    self._drag_current_pdf_pt = (px, py)
                    self._update_selection_from_drag()
                    self._render_view()
                    return True
                else:
                    if self._find_entity_at_point(px, py) is not None:
                        self.a4_sheet.setCursor(Qt.PointingHandCursor)
                    elif self._find_word_at_point(px, py) is not None:
                        self.a4_sheet.setCursor(Qt.IBeamCursor)
                    else:
                        self.a4_sheet.setCursor(Qt.ArrowCursor)
                    return False

            elif event_type == QEvent.MouseButtonPress:
                if event.button() == Qt.LeftButton:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    if self._manual_redaction_mode:
                        logical_w, logical_h = self._get_logical_page_size()
                        clamped = (max(0.0, min(px, logical_w)), max(0.0, min(py, logical_h)))
                        self._is_drawing_manual = True
                        self._manual_drag_start_pt = clamped
                        self._manual_drag_current_pt = clamped
                        self.a4_sheet.update()
                        return True
                    self._is_selecting = True
                    self._drag_start_pdf_pt = (px, py)
                    self._drag_current_pdf_pt = (px, py)
                    self._selected_word_indices.clear()
                    self._selected_text = ""
                    self._render_view()
                    return True

            elif event_type == QEvent.MouseButtonRelease:
                if event.button() == Qt.LeftButton and self._is_drawing_manual:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    logical_w, logical_h = self._get_logical_page_size()
                    cx = max(0.0, min(px, logical_w))
                    cy = max(0.0, min(py, logical_h))
                    p1 = self._manual_drag_start_pt or (cx, cy)
                    self._is_drawing_manual = False
                    self._manual_drag_start_pt = None
                    self._manual_drag_current_pt = None
                    rect_pt = (
                        round(min(p1[0], cx), 2),
                        round(min(p1[1], cy), 2),
                        round(max(p1[0], cx), 2),
                        round(max(p1[1], cy), 2),
                    )
                    self.a4_sheet.update()
                    if (rect_pt[2] - rect_pt[0]) >= 4.0 and (rect_pt[3] - rect_pt[1]) >= 4.0:
                        self.manual_redaction_added.emit(rect_pt)
                    return True

                if event.button() == Qt.LeftButton and self._is_selecting:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                    self._drag_current_pdf_pt = (px, py)
                    if self._drag_start_pdf_pt:
                        p1 = self._drag_start_pdf_pt
                        dist = math.hypot(px - p1[0], py - p1[1])
                        if dist < 3.0:
                            hit_ent = self._find_entity_at_point(px, py)
                            if hit_ent is not None:
                                self._selected_entity_id = getattr(hit_ent, "entity_id", None)
                                self._selected_word_indices.clear()
                                self._selected_text = ""
                                self.entity_selected.emit(self._selected_entity_id or "")
                            else:
                                if self._selected_entity_id is not None:
                                    self._selected_entity_id = None
                                    self.entity_selected.emit("")
                                idx = self._find_word_at_point(px, py)
                                if idx is not None:
                                    self._selected_word_indices = {idx}
                                    self._selected_text = self._build_selected_text()
                                else:
                                    self._selected_word_indices.clear()
                                    self._selected_text = ""
                        else:
                            if self._selected_entity_id is not None:
                                self._selected_entity_id = None
                                self.entity_selected.emit("")
                            self._update_selection_from_drag()
                    self._is_selecting = False
                    self._drag_start_pdf_pt = None
                    self._drag_current_pdf_pt = None
                    self.selection_changed.emit(self._selected_text)
                    self._render_view()
                    return True

            elif event_type == QEvent.MouseButtonDblClick:
                if event.button() == Qt.LeftButton and not self._manual_redaction_mode:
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
                pos = event.pos() if hasattr(event, "pos") else QPoint(0, 0)
                px, py = self._widget_pos_to_pdf_pt(pos.x(), pos.y())
                hit_ent = self._find_entity_at_point(px, py)

                menu = QMenu(self)
                if hit_ent is not None:
                    hit_id = getattr(hit_ent, "entity_id", "")
                    self._selected_entity_id = hit_id or None
                    self.entity_selected.emit(self._selected_entity_id or "")
                    self.a4_sheet.update()

                    menu.addAction(
                        "Remover este bloco (Del)",
                        lambda eid=hit_id: self.entity_remove_requested.emit(eid),
                    )
                    if not getattr(hit_ent, "is_manual", False) and getattr(hit_ent, "normalized_value", ""):
                        ent_type_norm = str(getattr(hit_ent, "entity_type", "")).strip().upper()
                        raw_norm = str(hit_ent.normalized_value)
                        display_val = (
                            mask_pii_value(ent_type_norm, raw_norm)
                            if ent_type_norm in PII_ENTITY_TYPES
                            else raw_norm
                        )
                        if len(display_val) > 28:
                            display_val = display_val[:25] + "..."
                        menu.addAction(
                            f"Remover todas as ocorrências de '{display_val}' no documento",
                            lambda et=hit_ent.entity_type, nv=raw_norm: self.entity_remove_value_requested.emit(et, nv),
                        )
                    menu.addSeparator()

                if self._selected_word_indices:
                    line_boxes = self._get_selected_word_line_bboxes()
                    if line_boxes:
                        sel_txt = self._selected_text
                        menu.addAction(
                            "Adicionar tarja manual na seleção",
                            lambda boxes=line_boxes, txt=sel_txt: self.manual_redaction_from_selection_requested.emit(boxes, txt),
                        )
                        menu.addSeparator()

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
        entities: Optional[list[NEREntity]] = None,
        words: Optional[list[dict]] = None,
        page_size_pt: Optional[tuple[float, float]] = None,
    ) -> None:
        """Define a imagem da folha (QPixmap ou QImage) e redesenha com os eventuais overlays."""
        if isinstance(pixmap, QImage):
            self._base_pixmap = QPixmap.fromImage(pixmap)
        else:
            self._base_pixmap = pixmap
        self._scaled_pixmap_cache = None
        self._cached_zoom = -1.0
        self._pdf_page_size_pt = page_size_pt
        self._entities = list(entities or [])
        if self._selected_entity_id and not any(
            getattr(e, "entity_id", None) == self._selected_entity_id for e in self._entities
        ):
            self._selected_entity_id = None
        self._search_rects = []
        self._active_search_index = -1
        if words is not None:
            self._words = list(words)
        else:
            self._words = []
        self._rebuild_word_index()
        self._selected_word_indices.clear()
        self._selected_text = ""
        self._render_view()

    def clear(self) -> None:
        """Limpa folha, overlays e cache visual do palco A4."""
        self._base_pixmap = None
        self._scaled_pixmap_cache = None
        self._cached_zoom = -1.0
        self._pdf_page_size_pt = None
        self._entities = []
        self._selected_entity_id = None
        self._is_drawing_manual = False
        self._manual_drag_start_pt = None
        self._manual_drag_current_pt = None
        self._words = []
        self._word_y_buckets = {}
        self._selected_word_indices.clear()
        self._selected_text = ""
        self._search_rects = []
        self._active_search_index = -1
        self.a4_sheet.clear()

    def set_page_words(self, words: list[dict]) -> None:
        """Atualiza a lista de palavras estruturais da página e limpa seleção anterior."""
        self._words = list(words or [])
        self._rebuild_word_index()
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
        rects: list[tuple[float, float, float, float]],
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
        try:
            z_val = float(zoom)
        except (TypeError, ValueError):
            return
        if not math.isfinite(z_val):
            return
        new_zoom = round(max(0.5, min(z_val, 3.0)), 2)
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
                self.set_zoom(self._current_zoom + 0.15)
            elif delta < 0:
                self.set_zoom(self._current_zoom - 0.15)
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
            self.a4_sheet.setPixmap(self._scaled_pixmap_cache)
            self.a4_sheet.setFixedSize(
                self._scaled_pixmap_cache.width(),
                self._scaled_pixmap_cache.height(),
            )
        else:
            # Reutiliza o pixmap escalado sem cópia; overlays são repintados em _A4OverlayCanvas.paintEvent()
            if self.a4_sheet.pixmap() is None or self.a4_sheet.pixmap().isNull():
                self.a4_sheet.setPixmap(self._scaled_pixmap_cache)
                self.a4_sheet.setFixedSize(
                    self._scaled_pixmap_cache.width(),
                    self._scaled_pixmap_cache.height(),
                )
            self.a4_sheet.update()

