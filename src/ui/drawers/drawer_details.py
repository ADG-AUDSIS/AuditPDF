"""
Painel 2 da Gaveta Direita: Detalhes e Execução da Ferramenta Selecionada (drawer_details).
AuditPDF - CGM-Rio.
Design alinhado ao protótipo Bento Modular com botão de voltar, opções, pasta de destino e rodapé com cancelar e executar.
"""
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QLineEdit, QFileDialog
)
from PySide6.QtCore import Qt, Signal, QSize

from src.config.constants import TOOLS_CATALOG
from src.config.settings import settings
from src.ui.drawers.tool_options import create_tool_options_widget, BaseToolOptionsWidget
from src.ui.components.icon_provider import IconProvider


class DrawerDetails(QWidget):
    """Painel de opções e disparo de ação para a ferramenta selecionada."""
    back_clicked = Signal()
    execute_clicked = Signal(str, dict)  # tool_id, options_dict

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.current_tool_id: Optional[str] = None
        self.options_widget: Optional[BaseToolOptionsWidget] = None
        self._default_btn_label: str = " Executar Tarefa"

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 0)
        layout.setSpacing(10)

        # 1. Barra Superior de Ação com Botão Voltar (estilo Image 1)
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(0)

        self.btn_back = QPushButton("← Todas as Ferramentas", self)
        self.btn_back.setObjectName("BtnDrawerBack")
        self.btn_back.setProperty("class", "btn-back-catalogue")
        self.btn_back.setToolTip("Voltar para o catálogo de ferramentas (Esc)")
        self.btn_back.setCursor(Qt.PointingHandCursor)
        self.btn_back.clicked.connect(self.back_clicked.emit)
        top_bar.addWidget(self.btn_back, 0, Qt.AlignmentFlag.AlignLeft)

        top_bar.addStretch(1)

        # Badge mantido para compatibilidade de testes mas oculto conforme Image 1
        self.badge_cat = QLabel("Recomendado", self)
        self.badge_cat.setProperty("class", "BadgeOrange")
        self.badge_cat.setVisible(False)
        top_bar.addWidget(self.badge_cat)

        layout.addLayout(top_bar)

        # 2. Cabeçalho da Ferramenta (Título Hepta Slab e Subtítulo limpos, conforme Image 1)
        self.header_frame = QFrame(self)
        self.header_frame.setObjectName("DrawerHeaderFrame")
        h_layout = QVBoxLayout(self.header_frame)
        h_layout.setContentsMargins(0, 4, 0, 4)
        h_layout.setSpacing(2)

        # Ícone temático mantido para compatibilidade mas oculto conforme Image 1
        self.tool_icon_lbl = QLabel(self.header_frame)
        self.tool_icon_lbl.setProperty("class", "ToolCardIconBox")
        self.tool_icon_lbl.setFixedSize(34, 34)
        self.tool_icon_lbl.setAlignment(Qt.AlignCenter)
        self.tool_icon_lbl.setVisible(False)

        self.lbl_title = QLabel("NOME DA FERRAMENTA", self.header_frame)
        self.lbl_title.setObjectName("DrawerToolTitle")
        self.lbl_title.setWordWrap(True)
        h_layout.addWidget(self.lbl_title)

        self.lbl_desc = QLabel("Descrição detalhada da operação a ser realizada no processo.", self.header_frame)
        self.lbl_desc.setProperty("class", "ToolCardDesc")
        self.lbl_desc.setWordWrap(True)
        h_layout.addWidget(self.lbl_desc)

        layout.addWidget(self.header_frame)

        # 3. Corpo Rolável com Opções Específicas
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("DrawerScrollArea")
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.NoFrame)

        self.options_container = QWidget()
        self.options_container.setObjectName("DrawerOptionsContainer")
        self.options_layout = QVBoxLayout(self.options_container)
        self.options_layout.setContentsMargins(0, 0, 6, 0)
        self.options_layout.setSpacing(10)

        # Seletor de saída fallback (exibido caso a ferramenta não possua seletor próprio)
        self.fallback_output_frame = QFrame(self.options_container)
        self.fallback_output_frame.setObjectName("FallbackOutputFrame")
        fof_layout = QVBoxLayout(self.fallback_output_frame)
        fof_layout.setContentsMargins(0, 8, 0, 0)
        fof_layout.setSpacing(4)

        fof_label = QLabel("<b>Local de Salvamento (Saída):</b>", self.fallback_output_frame)
        fof_layout.addWidget(fof_label)

        fof_row = QHBoxLayout()
        fof_row.setContentsMargins(0, 0, 0, 0)
        fof_row.setSpacing(6)

        self.fallback_output_edit = QLineEdit(self.fallback_output_frame)
        self.fallback_output_edit.setObjectName("FallbackOutputPathEdit")
        self.fallback_output_edit.setPlaceholderText("Mesma pasta do arquivo original (padrão)")
        self.fallback_output_edit.setClearButtonEnabled(True)
        fof_row.addWidget(self.fallback_output_edit, stretch=1)

        self.btn_fallback_browse = QPushButton(self.fallback_output_frame)
        self.btn_fallback_browse.setObjectName("BtnFallbackBrowse")
        self.btn_fallback_browse.setProperty("class", "btn-icon-folder")
        self.btn_fallback_browse.setIcon(IconProvider.get_icon("folder-open", color="#293241", size=16))
        self.btn_fallback_browse.setCursor(Qt.PointingHandCursor)
        self.btn_fallback_browse.setToolTip("Escolher pasta de destino")
        self.btn_fallback_browse.clicked.connect(self._browse_fallback_output)
        fof_row.addWidget(self.btn_fallback_browse)

        fof_layout.addLayout(fof_row)
        self.fallback_output_frame.setVisible(False)

        self.scroll_area.setWidget(self.options_container)
        layout.addWidget(self.scroll_area, stretch=1)

        # 4. Rodapé Fixo com Botão Cancelar e Botão Executar Primário (conforme Image 1)
        footer_frame = QFrame(self)
        footer_frame.setObjectName("DrawerFooterFrame")
        f_layout = QHBoxLayout(footer_frame)
        f_layout.setContentsMargins(10, 12, 10, 12)
        f_layout.setSpacing(10)

        self.btn_cancel = QPushButton("Cancelar", footer_frame)
        self.btn_cancel.setObjectName("BtnDrawerCancel")
        self.btn_cancel.setProperty("class", "btn-cancel-config")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.back_clicked.emit)

        self.btn_execute = QPushButton(" Executar Tarefa", footer_frame)
        self.btn_execute.setObjectName("BtnDrawerExecute")
        self.btn_execute.setProperty("class", "btn-apply-config")
        self.btn_execute.setIcon(IconProvider.get_icon("play", color="#ffffff", size=13))
        self.btn_execute.setIconSize(QSize(13, 13))
        self.btn_execute.setCursor(Qt.PointingHandCursor)
        self.btn_execute.setMinimumHeight(36)
        self.btn_execute.clicked.connect(self._on_execute_clicked)

        # Botão reset mantido para compatibilidade mas oculto conforme Image 1
        self.btn_reset = QPushButton("Restaurar configurações padrão", footer_frame)
        self.btn_reset.setObjectName("BtnDrawerReset")
        self.btn_reset.setVisible(False)
        self.btn_reset.clicked.connect(self._on_reset_clicked)

        f_layout.addStretch(1)
        f_layout.addWidget(self.btn_cancel)
        f_layout.addWidget(self.btn_execute)

        layout.addWidget(footer_frame)

    def load_tool(self, tool_id: str) -> None:
        """Carrega dados e opções da ferramenta selecionada."""
        self.current_tool_id = tool_id
        tool_data = TOOLS_CATALOG.get(tool_id)
        if not tool_data:
            return

        self.lbl_title.setText(tool_data["name"].upper())
        self.lbl_desc.setText(tool_data["desc"])
        self.badge_cat.setText(tool_data["category"])
        self._default_btn_label = " Executar Tarefa"
        self.btn_execute.setText(self._default_btn_label)
        self.btn_execute.setEnabled(True)

        icon_color_map = {
            "ocr": "#fc814a",
            "local-ai": "#3d5a80",
            "tables": "#15803d",
            "auditner": "#d97706",
        }
        icon_color = icon_color_map.get(tool_id, "#3d5a80")
        icon_name = tool_data.get("icon", "sliders")
        self.tool_icon_lbl.setPixmap(IconProvider.get_pixmap(icon_name, color=icon_color, size=20))

        if tool_data["category"] == "Recomendado" or tool_id == "ocr":
            self.badge_cat.setProperty("class", "BadgeOrange")
        else:
            self.badge_cat.setProperty("class", "BadgeVersion")
        self.badge_cat.style().unpolish(self.badge_cat)
        self.badge_cat.style().polish(self.badge_cat)

        # Remove opções anteriores do container sem destruir o fallback_output_frame
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            w = item.widget()
            if w is not None and w is not self.fallback_output_frame:
                w.setParent(None)
                w.hide()
                w.deleteLater()
        self.options_widget = None

        self.options_widget = create_tool_options_widget(tool_id)
        if self.options_widget is not None:
            self.options_layout.addWidget(self.options_widget)

            # Verifica se o widget específico já inclui um seletor de output
            has_output = hasattr(self.options_widget, "output_path_edit")
            if not has_output and self.fallback_output_frame is not None:
                self.fallback_output_frame.setParent(self.options_container)
                self.fallback_output_frame.setVisible(True)
                self.options_layout.addWidget(self.fallback_output_frame)
            elif self.fallback_output_frame is not None:
                self.fallback_output_frame.setVisible(False)

        self.options_layout.addStretch(1)
        self.update_theme_icons(getattr(settings, "theme", "light"))

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza cores dos ícones de pasta da gaveta conforme o tema ativo."""
        folder_color = "#f1f5f9" if theme_name == "dark" else "#293241"
        if hasattr(self, "btn_fallback_browse"):
            self.btn_fallback_browse.setIcon(IconProvider.get_icon("folder-open", color=folder_color, size=16))
        if self.options_widget is not None and hasattr(self.options_widget, "btn_browse_output"):
            self.options_widget.btn_browse_output.setIcon(
                IconProvider.get_icon("folder-open", color=folder_color, size=16)
            )

    def set_executing_state(self, is_running: bool) -> None:
        """Desabilita temporariamente os botões durante operações para prevenir múltiplos cliques."""
        self.btn_execute.setEnabled(not is_running)
        self.btn_cancel.setEnabled(not is_running)
        self.btn_reset.setEnabled(not is_running)
        if is_running:
            self.btn_execute.setText(" Processando...")
        else:
            self.btn_execute.setText(self._default_btn_label)

    def _browse_fallback_output(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Escolher pasta de destino")
        if chosen:
            self.fallback_output_edit.setText(chosen)

    def _on_reset_clicked(self) -> None:
        if self.options_widget is not None:
            self.options_widget.reset_options()
        self.fallback_output_edit.clear()

    def _on_execute_clicked(self) -> None:
        if not self.current_tool_id or not self.btn_execute.isEnabled():
            return
        options = self.options_widget.get_options() if self.options_widget else {}
        if not hasattr(self.options_widget, "output_path_edit"):
            val = self.fallback_output_edit.text().strip()
            if val:
                options["output_path"] = val
        self.execute_clicked.emit(self.current_tool_id, options)
