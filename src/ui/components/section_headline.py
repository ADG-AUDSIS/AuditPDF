"""
Cabeçalho institucional de seção com filete laranja (SectionHeadline).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from typing import Optional

from PySide6.QtCore import QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class SectionHeadline(QWidget):
    """Título com filete laranja institucional de 3px conforme design Bento."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setProperty("class", "SectionHeadline")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.label = QLabel(text, self)
        self.label.setProperty("class", "SectionHeadlineText")
        font = QFont("Hepta Slab", 11)
        font.setBold(True)
        self.label.setFont(font)
        layout.addWidget(self.label)

        self.stripe = QFrame(self)
        self.stripe.setProperty("class", "SectionHeadlineStripe")
        self.stripe.setFixedSize(44, 3)
        layout.addWidget(self.stripe)

    def setText(self, text: str) -> None:
        self.label.setText(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(60, 24)
