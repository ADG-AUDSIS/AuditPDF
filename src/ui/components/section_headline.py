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
