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
Toast notification flutuante para alertas de sucesso, avisos e ações rápidas.
AuditPDF - CGM-Rio.
"""
import logging
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import DARK_DESIGN_TOKENS, DESIGN_TOKENS

logger = logging.getLogger("AuditPDF.Toast")


class ToastNotification(QFrame):
    """Notificação flutuante temporária centralizada na base da janela."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ToastNotification")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumHeight(44)
        self.setMaximumHeight(160)

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(16, 8, 16, 8)
        self.layout.setSpacing(10)

        self.icon_lbl = QLabel()
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setPixmap(IconProvider.get_pixmap("check-circle", color=DESIGN_TOKENS["@success@"], size=18))
        self.layout.addWidget(self.icon_lbl)

        self.lbl_msg = QLabel("Tarefa concluída!")
        self.lbl_msg.setObjectName("ToastMessageLabel")
        self.lbl_msg.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_msg.setWordWrap(True)
        self.layout.addWidget(self.lbl_msg, stretch=1)

        self._action_fn: Optional[Callable[[], None]] = None
        self.btn_action = QPushButton("Abrir Arquivo")
        self.btn_action.setObjectName("ToastActionBtn")
        self.btn_action.setCursor(Qt.PointingHandCursor)
        self.btn_action.setVisible(False)
        self.btn_action.clicked.connect(self._on_action_clicked)
        self.layout.addWidget(self.btn_action)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

        self.hide()

    def _on_action_clicked(self) -> None:
        self.timer.stop()
        self.hide()
        action_fn = self._action_fn
        self._action_fn = None
        if action_fn is not None:
            try:
                action_fn()
            except Exception as exc:
                logger.warning(f"Falha ao executar ação do ToastNotification: {exc}")

    def reposition(self) -> None:
        """Centraliza o toast horizontalmente na parte inferior da janela pai."""
        parent = self.parentWidget()
        if parent is not None:
            max_w = max(280, min(640, parent.width() - 40))
            self.lbl_msg.setMaximumWidth(max(160, max_w - 140))
            self.adjustSize()
            w = max(280, min(self.sizeHint().width() + 24, max_w))
            h = max(44, min(160, self.sizeHint().height()))
            self.resize(w, h)
            x = max(20, (parent.width() - self.width()) // 2)
            y = max(20, parent.height() - self.height() - 24)
            self.move(x, y)

    def show_message(
        self,
        message: str,
        duration_ms: int = 5000,
        action_label: Optional[str] = None,
        action_fn: Optional[Callable[[], None]] = None,
        severity: str = "success",
    ) -> None:
        """Exibe o toast com auto-dismiss e posicionamento responsivo."""
        self.setProperty("severity", severity)
        self.style().unpolish(self)
        self.style().polish(self)

        is_dark = str(getattr(settings, "theme", "light") or "light").strip().lower() == "dark"
        tokens = DARK_DESIGN_TOKENS if is_dark else DESIGN_TOKENS
        if severity == "error":
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("shield-alert", color=tokens["@danger-text@"], size=18))
        elif severity == "warning":
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("shield-alert", color=tokens["@status-warn-text@"], size=18))
        else:
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("check-circle", color=tokens["@success@"], size=18))

        self.lbl_msg.setText(str(message or ""))
        self._action_fn = action_fn

        if action_label and action_fn:
            self.btn_action.setText(action_label)
            self.btn_action.setVisible(True)
        else:
            self.btn_action.setVisible(False)

        self.reposition()
        self.show()
        self.raise_()
        try:
            safe_duration = max(500, int(duration_ms))
        except (TypeError, ValueError):
            safe_duration = 5000
        self.timer.start(safe_duration)
