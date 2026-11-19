"""
Coluna 1: Trilho lateral de ícones de navegação (Nav Rail - 64px).
AuditPDF - CGM-Rio.
Utiliza ícones vetoriais SVG e branding oficial do losango.

NOTA DE COMPATIBILIDADE (Legado pré-Bento):
Este componente pertence ao layout original pré-Bento e é mantido exclusivamente para
compatibilidade retroativa com a suíte de regressão (tests/test_ui_smoke.py).
A interface gráfica ativa reside em `src/ui/components/left_sidebar.py`.
"""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFrame, QSizePolicy
from PySide6.QtCore import Qt, Signal, QSize

from src.config.constants import APP_VERSION
from src.ui.components.icon_provider import IconProvider, BrandMark

class NavRail(QWidget):
    """Trilho lateral com ícones principais de navegação e branding oficial."""
    view_changed = Signal(str) # "home", "viewer", "history", "help"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(64)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignHCenter)

        # 1. Ícone do Losango CGM no Topo com "AuditPDF" embaixo
        self.brand_btn = QPushButton()
        self.brand_btn.setObjectName("NavBrandBtn")
        self.brand_btn.setFixedSize(52, 62)
        self.brand_btn.setToolTip("AuditPDF — Início / Catálogo de Ferramentas")
        self.brand_btn.setCursor(Qt.PointingHandCursor)

        b_layout = QVBoxLayout(self.brand_btn)
        b_layout.setContentsMargins(2, 4, 2, 4)
        b_layout.setSpacing(2)

        # Losango vetorial dedicado (não sofre corte e repassa eventos de clique)
        self.logo_mark = BrandMark(size=32, parent=self.brand_btn)
        self.logo_mark.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(0, 0, 0, 0)
        logo_row.addStretch(1)
        logo_row.addWidget(self.logo_mark)
        logo_row.addStretch(1)
        b_layout.addLayout(logo_row)

        name_lbl = QLabel("AuditPDF")
        name_lbl.setObjectName("NavBrandLabel")
        name_lbl.setAlignment(Qt.AlignCenter)
        name_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        b_layout.addWidget(name_lbl)

        self.brand_btn.clicked.connect(lambda: self.set_active_view("home"))
        layout.addWidget(self.brand_btn)

        # Divisor horizontal estilizado via QSS
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setProperty("class", "HorizontalDivider")
        layout.addWidget(div)

        # 2. Botões de Navegação com SVG
        self.btn_home = QPushButton()
        self.btn_home.setProperty("class", "NavRailBtn")
        self.btn_home.setMinimumSize(44, 44)
        self.btn_home.setToolTip("Início / Catálogo de Ferramentas")
        self.btn_home.setIcon(IconProvider.get_icon("home", color="#3d5a80", size=22))
        self.btn_home.setIconSize(QSize(22, 22))
        self.btn_home.setCheckable(True)
        self.btn_home.setChecked(True)
        self.btn_home.setCursor(Qt.PointingHandCursor)
        self.btn_home.clicked.connect(lambda: self.set_active_view("home"))
        layout.addWidget(self.btn_home)

        self.btn_doc = QPushButton()
        self.btn_doc.setProperty("class", "NavRailBtn")
        self.btn_doc.setMinimumSize(44, 44)
        self.btn_doc.setToolTip("Visualizador de Processo (A4 / Grid)")
        self.btn_doc.setIcon(IconProvider.get_icon("book-open", color="#64748b", size=22))
        self.btn_doc.setIconSize(QSize(22, 22))
        self.btn_doc.setCheckable(True)
        self.btn_doc.setCursor(Qt.PointingHandCursor)
        self.btn_doc.clicked.connect(lambda: self.set_active_view("viewer"))
        layout.addWidget(self.btn_doc)

        self.btn_history = QPushButton()
        self.btn_history.setProperty("class", "NavRailBtn")
        self.btn_history.setMinimumSize(44, 44)
        self.btn_history.setToolTip("Trilha de Auditoria (Logs Imutáveis)")
        self.btn_history.setIcon(IconProvider.get_icon("clock", color="#64748b", size=22))
        self.btn_history.setIconSize(QSize(22, 22))
        self.btn_history.setCheckable(True)
        self.btn_history.setCursor(Qt.PointingHandCursor)
        self.btn_history.clicked.connect(lambda: self.set_active_view("history"))
        layout.addWidget(self.btn_history)

        layout.addStretch()

        # 3. Base: Ajuda e Versão
        self.btn_help = QPushButton()
        self.btn_help.setObjectName("btn-open-modal")
        self.btn_help.setProperty("class", "NavRailBtn")
        self.btn_help.setMinimumSize(44, 44)
        self.btn_help.setToolTip("Guia Rápido, Atalhos de Teclado e Suporte CGM")
        self.btn_help.setIcon(IconProvider.get_icon("help-circle", color="#64748b", size=22))
        self.btn_help.setIconSize(QSize(22, 22))
        self.btn_help.setCursor(Qt.PointingHandCursor)
        self.btn_help.clicked.connect(lambda: self.view_changed.emit("help"))
        layout.addWidget(self.btn_help)

        self.version_lbl = QLabel(f"v{APP_VERSION[:3]}")
        self.version_lbl.setObjectName("NavVersionLabel")
        self.version_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.version_lbl)

    def set_active_view(self, view_name: str, emit_signal: bool = True) -> None:
        self.btn_home.setChecked(view_name == "home")
        self.btn_doc.setChecked(view_name == "viewer")
        self.btn_history.setChecked(view_name == "history")

        self.btn_home.setIcon(IconProvider.get_icon("home", color="#3d5a80" if view_name == "home" else "#64748b", size=22))
        self.btn_doc.setIcon(IconProvider.get_icon("book-open", color="#3d5a80" if view_name == "viewer" else "#64748b", size=22))
        self.btn_history.setIcon(IconProvider.get_icon("clock", color="#3d5a80" if view_name == "history" else "#64748b", size=22))

        if emit_signal:
            self.view_changed.emit(view_name)

    def _set_active_view(self, view_name: str) -> None:
        self.set_active_view(view_name, emit_signal=True)
