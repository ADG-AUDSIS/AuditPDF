"""
Gerenciador da Gaveta Lateral Direita (DrawerManager - 360px).
Coordena a transição suave entre o Catálogo de Ferramentas e o Painel de Detalhes (Drawer Pattern).
AuditPDF - CGM-Rio.
"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QStackedWidget, QSizePolicy, QGraphicsOpacityEffect
)
from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve

from src.ui.drawers.drawer_catalogue import DrawerCatalogue
from src.ui.drawers.drawer_details import DrawerDetails

class DrawerManager(QWidget):
    """Container da gaveta lateral de 360px com padrão de substituição de painéis e animação suave."""
    execute_task_requested = Signal(str, dict) # tool_id, options

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RightSidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumWidth(330)
        self.setMaximumWidth(380)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget()

        # Painel 0: Catálogo das 14 Ferramentas
        self.catalogue = DrawerCatalogue()
        self.catalogue.tool_selected.connect(self.open_tool)
        self.stack.addWidget(self.catalogue)

        # Painel 1: Detalhes e Opções da Ferramenta
        self.details = DrawerDetails()
        self.details.back_clicked.connect(self.show_catalogue)
        self.details.execute_clicked.connect(self.execute_task_requested.emit)
        self.stack.addWidget(self.details)

        layout.addWidget(self.stack)

        self._anim: QPropertyAnimation | None = None

    def _animate_panel(self, target_widget: QWidget) -> None:
        """Executa transição visual suave de opacidade ao alternar painéis da gaveta."""
        if self._anim is not None:
            try:
                self._anim.stop()
            except Exception:
                pass
            self._anim = None
        effect = QGraphicsOpacityEffect(target_widget)
        target_widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(160)
        anim.setStartValue(0.25)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: target_widget.setGraphicsEffect(None))
        self._anim = anim
        anim.start()

    def show_catalogue(self) -> None:
        """Retorna ao catálogo de ferramentas."""
        self.setVisible(True)
        self.catalogue.refresh_ram()
        self.stack.setCurrentIndex(0)
        self._animate_panel(self.catalogue)

    def open_tool(self, tool_id: str) -> None:
        """Abre os detalhes e parâmetros da ferramenta selecionada."""
        self.setVisible(True)
        self.details.load_tool(tool_id)
        self.stack.setCurrentIndex(1)
        self._animate_panel(self.details)

    def toggle_visibility(self) -> None:
        """Alterna a visibilidade da gaveta lateral."""
        self.setVisible(not self.isVisible())
        if self.isVisible() and self.stack.currentIndex() == 0:
            self.catalogue.refresh_ram()

    def set_executing_state(self, is_running: bool) -> None:
        """Atualiza o estado de bloqueio do botão de execução."""
        self.details.set_executing_state(is_running)
