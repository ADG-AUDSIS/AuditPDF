"""
Toast notification flutuante para alertas de sucesso, avisos e ações rápidas.
AuditPDF - CGM-Rio.
"""
from typing import Optional, Callable
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt, QTimer

from src.ui.components.icon_provider import IconProvider

class ToastNotification(QFrame):
    """Notificação flutuante temporária centralizada na base da janela."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ToastNotification")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumHeight(44)
        self.setMaximumHeight(56)

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(16, 8, 16, 8)
        self.layout.setSpacing(10)

        self.icon_lbl = QLabel()
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setPixmap(IconProvider.get_pixmap("check-circle", color="#7dcd85", size=18))
        self.layout.addWidget(self.icon_lbl)

        self.lbl_msg = QLabel("Tarefa concluída!")
        self.lbl_msg.setObjectName("ToastMessageLabel")
        self.layout.addWidget(self.lbl_msg)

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
        self.hide()
        if self._action_fn is not None:
            self._action_fn()

    def reposition(self) -> None:
        """Centraliza o toast horizontalmente na parte inferior da janela pai."""
        parent = self.parentWidget()
        if parent is not None:
            self.adjustSize()
            w = max(280, min(self.sizeHint().width() + 24, parent.width() - 40))
            h = self.sizeHint().height()
            self.resize(w, max(44, h))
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

        if severity == "error":
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("shield-alert", color="#ef4444", size=18))
        elif severity == "warning":
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("shield-alert", color="#d6c841", size=18))
        else:
            self.icon_lbl.setPixmap(IconProvider.get_pixmap("check-circle", color="#7dcd85", size=18))

        self.lbl_msg.setText(message)
        self._action_fn = action_fn

        if action_label and action_fn:
            self.btn_action.setText(action_label)
            self.btn_action.setVisible(True)
        else:
            self.btn_action.setVisible(False)

        self.reposition()
        self.show()
        self.raise_()
        self.timer.start(duration_ms)
