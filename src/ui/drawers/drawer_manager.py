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
Gerenciador da Gaveta Lateral Direita (DrawerManager - 380px).
Coordena a transição suave entre o Catálogo de Ferramentas e o Painel de Detalhes (Drawer Pattern).
AuditPDF - CGM-Rio.
"""
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import QGraphicsOpacityEffect, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from src.ui.drawers.drawer_catalogue import DrawerCatalogue
from src.ui.drawers.drawer_details import DrawerDetails
from src.ui.drawers.drawer_library import DrawerLibrary


class DrawerManager(QWidget):
    """Container da gaveta lateral de 380px com padrão de substituição de painéis e animação suave."""
    execute_task_requested = Signal(str, dict)  # tool_id, options
    tool_loaded = Signal(str, object)  # tool_id, options_widget
    tool_closed = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("RightSidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(380)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget(self)

        # Painel 0: Catálogo das 3 Ferramentas Especializadas
        self.catalogue = DrawerCatalogue(self)
        self.catalogue.tool_selected.connect(self.open_tool)
        self.stack.addWidget(self.catalogue)

        # Painel 1: Detalhes e Opções da Ferramenta
        self.details = DrawerDetails(self)
        self.details.back_clicked.connect(self.show_catalogue)
        self.details.execute_clicked.connect(self.execute_task_requested.emit)
        self.details.tool_loaded.connect(self.tool_loaded.emit)
        self.stack.addWidget(self.details)

        # Painel 2: Biblioteca de Processos e Documentos Abertos
        self.drawer_library = DrawerLibrary(self)
        self.stack.addWidget(self.drawer_library)

        layout.addWidget(self.stack)

        self._anim: Optional[QPropertyAnimation] = None
        self.refresh_session_metrics()

    def _animate_panel(self, target_widget: QWidget) -> None:
        """Executa transição visual suave de opacidade ao alternar painéis da gaveta."""
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except Exception:
                pass
            self._anim = None
        for panel in (self.catalogue, self.details, self.drawer_library):
            if panel is not target_widget and panel.graphicsEffect() is not None:
                panel.setGraphicsEffect(None)
        effect = target_widget.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(target_widget)
            target_widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(160)
        anim.setStartValue(0.25)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def _cleanup_effect():
            if target_widget.graphicsEffect() is effect:
                target_widget.setGraphicsEffect(None)

        anim.finished.connect(_cleanup_effect)
        self._anim = anim
        anim.start()

    def show_catalogue(self) -> None:
        """Retorna ao catálogo de ferramentas."""
        self.setVisible(True)
        self.refresh_session_metrics()
        self.stack.setCurrentIndex(0)
        self._animate_panel(self.catalogue)
        self.tool_closed.emit()

    def open_tool(self, tool_id: str) -> None:
        """Abre os detalhes e parâmetros da ferramenta selecionada."""
        if not self.details.load_tool(tool_id):
            return
        self.setVisible(True)
        self.stack.setCurrentIndex(1)
        self._animate_panel(self.details)

    def refresh_session_metrics(self) -> None:
        """Propaga a atualização das métricas reais para o catálogo."""
        if hasattr(self, "catalogue") and hasattr(self.catalogue, "refresh_session_metrics"):
            self.catalogue.refresh_session_metrics()

    def set_executing_state(self, is_running: bool) -> None:
        """Atualiza o estado de bloqueio dos botões de execução."""
        self.details.set_executing_state(is_running)

    def show_library(self) -> None:
        """Exibe o painel retrátil da biblioteca de processos na gaveta direita."""
        self.setVisible(True)
        if hasattr(self, "drawer_library") and hasattr(self.drawer_library, "refresh_files"):
            self.drawer_library.refresh_files()
        self.stack.setCurrentIndex(2)
        self._animate_panel(self.drawer_library)

    def hide_drawer(self) -> None:
        """Oculta a gaveta lateral direita."""
        self.setVisible(False)
