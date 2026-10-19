"""
Renderizador da Prancha A4 Central com Zoom e Destaques de Entidades / Tabelas.
AuditPDF - CGM-Rio.
"""
from typing import List, Optional, Union
from PySide6.QtWidgets import (
    QWidget, QScrollArea, QLabel, QVBoxLayout
)
from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QPixmap, QImage, QPainter, QColor, QPen, QBrush

from src.engines.audit_ner import NEREntity

class A4DocumentViewer(QScrollArea):
    """Área rolável contendo a prancha A4 central de alta fidelidade."""
    zoom_changed = Signal(float)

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

        self.container_layout.addWidget(self.a4_sheet)
        self.setWidget(self.container)

        self._base_pixmap: Optional[QPixmap] = None
        self._current_zoom: float = 1.0
        self._entities: List[NEREntity] = []

    def set_page_pixmap(
        self,
        pixmap: Union[QPixmap, QImage],
        entities: Optional[List[NEREntity]] = None,
    ) -> None:
        """Define a imagem da folha (QPixmap ou QImage) e redesenha com os eventuais overlays."""
        if isinstance(pixmap, QImage):
            self._base_pixmap = QPixmap.fromImage(pixmap)
        else:
            self._base_pixmap = pixmap
        self._entities = entities or []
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
            self.a4_sheet.clear()
            self.a4_sheet.setText("Nenhum documento carregado.")
            return

        target_w = max(1, int(self._base_pixmap.width() * self._current_zoom))
        target_h = max(1, int(self._base_pixmap.height() * self._current_zoom))

        scaled = self._base_pixmap.scaled(
            target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )

        if self._entities and self._base_pixmap.width() > 0 and self._base_pixmap.height() > 0:
            annotated = scaled.copy()
            painter = QPainter(annotated)
            painter.setRenderHint(QPainter.Antialiasing)

            scale_x = scaled.width() / float(self._base_pixmap.width())
            scale_y = scaled.height() / float(self._base_pixmap.height())

            for ent in self._entities:
                x0, y0, x1, y1 = ent.bbox
                if x1 > x0 and y1 > y0:
                    rx = int(x0 * scale_x)
                    ry = int(y0 * scale_y)
                    rw = int((x1 - x0) * scale_x)
                    rh = int((y1 - y0) * scale_y)
                    rect = QRect(rx, ry, rw, rh)

                    if ent.entity_type == "CPF":
                        pen = QPen(QColor("#1e40af"), 2)
                        brush = QBrush(QColor(219, 234, 254, 120))
                    elif ent.entity_type == "CNPJ":
                        pen = QPen(QColor("#7c2d12"), 2)
                        brush = QBrush(QColor(254, 215, 170, 120))
                    elif ent.entity_type == "VALOR_BRL":
                        pen = QPen(QColor("#166534"), 2)
                        brush = QBrush(QColor(220, 252, 231, 120))
                    else: # DATA
                        pen = QPen(QColor("#92400e"), 2)
                        brush = QBrush(QColor(254, 243, 199, 120))

                    painter.setPen(pen)
                    painter.setBrush(brush)
                    painter.drawRoundedRect(rect, 3, 3)

            painter.end()
            self.a4_sheet.setPixmap(annotated)
            self.a4_sheet.setFixedSize(scaled.width(), scaled.height())
        else:
            self.a4_sheet.setPixmap(scaled)
            self.a4_sheet.setFixedSize(scaled.width(), scaled.height())
