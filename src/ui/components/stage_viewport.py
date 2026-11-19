"""
Coluna 3: Palco Central (Stage Viewport).
Alterna entre Empty Stage com branding oficial, Visualizador A4 e Grid de Páginas.
AuditPDF - CGM-Rio.

NOTA DE COMPATIBILIDADE (Legado pré-Bento):
Este componente pertence ao layout original pré-Bento e é mantido exclusivamente para
compatibilidade retroativa com a suíte de regressão (tests/test_ui_smoke.py).
A interface gráfica ativa reside em `src/ui/components/center_workspace.py`.
"""
from typing import Optional, List, Union
from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QStackedWidget, QFrame, QFileDialog, QScrollArea, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QPixmap, QImage, QFontMetrics

from src.ui.components.a4_viewer import A4DocumentViewer
from src.ui.components.page_grid import PageGridWorkspace
from src.ui.components.icon_provider import IconProvider, BrandMark
from src.engines.audit_ner import NEREntity

class StageViewport(QWidget):
    """Palco central responsivo de exibição de documentos e branding institucional."""
    file_dropped = Signal(str)
    quick_action_clicked = Signal(str)
    page_changed = Signal(int)
    clear_file_requested = Signal()
    search_changed = Signal(str)
    search_submitted = Signal(str)
    search_next_requested = Signal()
    search_prev_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StageViewport")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.current_page = 1
        self.total_pages = 0
        self.current_file_path: Optional[str] = None
        self._full_doc_title: str = "Nenhum arquivo carregado"

        self._init_ui()

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Barra Superior de Busca Global e Controles de Visão
        self.top_bar = QWidget()
        self.top_bar.setObjectName("TopSearchBar")
        self.top_bar.setAttribute(Qt.WA_StyledBackground, True)
        self.top_bar.setMinimumHeight(50)
        self.top_bar.setMaximumHeight(54)

        top_layout = QHBoxLayout(self.top_bar)
        top_layout.setContentsMargins(12, 6, 12, 6)
        top_layout.setSpacing(10)

        self.btn_toggle_lib = QPushButton(" Biblioteca")
        self.btn_toggle_lib.setObjectName("btn-toggle-lib")
        self.btn_toggle_lib.setIcon(IconProvider.get_icon("book-open", color="#3d5a80", size=16))
        self.btn_toggle_lib.setIconSize(QSize(16, 16))
        self.btn_toggle_lib.setMinimumHeight(34)
        self.btn_toggle_lib.setToolTip("Ocultar / Exibir Biblioteca Lateral")
        self.btn_toggle_lib.setCursor(Qt.PointingHandCursor)
        top_layout.addWidget(self.btn_toggle_lib)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("GlobalSearchInput")
        self.search_input.setPlaceholderText("Pesquisar no PDF (Ctrl+F) ou filtrar ferramentas (Ctrl+K)...")
        self.search_input.setMinimumHeight(34)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.search_changed.emit)
        self.search_input.returnPressed.connect(lambda: self.search_submitted.emit(self.search_input.text()))
        top_layout.addWidget(self.search_input, stretch=1)

        self.lbl_search_matches = QLabel("")
        self.lbl_search_matches.setProperty("class", "PageBadge")
        self.lbl_search_matches.setVisible(False)
        top_layout.addWidget(self.lbl_search_matches)

        self.btn_search_prev = QPushButton()
        self.btn_search_prev.setProperty("class", "ViewerBtnIcon")
        self.btn_search_prev.setFixedSize(30, 30)
        self.btn_search_prev.setIcon(IconProvider.get_icon("chevron-left", color="#293241", size=15))
        self.btn_search_prev.setIconSize(QSize(15, 15))
        self.btn_search_prev.setToolTip("Ocorrência anterior no documento (Shift+F3)")
        self.btn_search_prev.setCursor(Qt.PointingHandCursor)
        self.btn_search_prev.setVisible(False)
        self.btn_search_prev.clicked.connect(self.search_prev_requested.emit)
        top_layout.addWidget(self.btn_search_prev)

        self.btn_search_next = QPushButton()
        self.btn_search_next.setProperty("class", "ViewerBtnIcon")
        self.btn_search_next.setFixedSize(30, 30)
        self.btn_search_next.setIcon(IconProvider.get_icon("chevron-right", color="#293241", size=15))
        self.btn_search_next.setIconSize(QSize(15, 15))
        self.btn_search_next.setToolTip("Próxima ocorrência no documento (Enter / F3)")
        self.btn_search_next.setCursor(Qt.PointingHandCursor)
        self.btn_search_next.setVisible(False)
        self.btn_search_next.clicked.connect(self.search_next_requested.emit)
        top_layout.addWidget(self.btn_search_next)

        # Botão para alternar entre Visão Folha Única A4 e Visão Grid
        self.btn_view_mode = QPushButton(" Ver Grid")
        self.btn_view_mode.setObjectName("BtnViewMode")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color="#3d5a80", size=16))
        self.btn_view_mode.setIconSize(QSize(16, 16))
        self.btn_view_mode.setMinimumHeight(34)
        self.btn_view_mode.setToolTip("Alternar entre Visualizador A4 e Grade de Miniaturas")
        self.btn_view_mode.setCursor(Qt.PointingHandCursor)
        self.btn_view_mode.clicked.connect(self._toggle_view_mode)
        top_layout.addWidget(self.btn_view_mode)

        # Divisor vertical entre controles de visualização e status/ferramentas
        top_div = QFrame()
        top_div.setProperty("class", "ViewerDivider")
        top_layout.addWidget(top_div)

        # Pílula de Status do Sistema (100% Offline e Memória RAM)
        self.status_pill = QLabel("🟢 100% Offline • 260 MB RAM")
        self.status_pill.setObjectName("SystemStatusPill")
        self.status_pill.setProperty("class", "StatusPill")
        self.status_pill.setAlignment(Qt.AlignCenter)
        self.status_pill.setToolTip("Sistema 100% offline em execução local e governança de memória ativa.")
        top_layout.addWidget(self.status_pill)

        # Botão para alternar Painel Lateral de Ferramentas
        self.btn_toggle_tools = QPushButton(" Ferramentas")
        self.btn_toggle_tools.setObjectName("BtnToggleTools")
        self.btn_toggle_tools.setIcon(IconProvider.get_icon("sliders", color="#3d5a80", size=15))
        self.btn_toggle_tools.setIconSize(QSize(15, 15))
        self.btn_toggle_tools.setMinimumHeight(34)
        self.btn_toggle_tools.setToolTip("Abrir / fechar painel lateral de ferramentas (Ctrl+P / Ctrl+I)")
        self.btn_toggle_tools.setCursor(Qt.PointingHandCursor)
        top_layout.addWidget(self.btn_toggle_tools)

        main_layout.addWidget(self.top_bar)

        # 2. Toolbar do Leitor PDF (Exibida somente quando há documento aberto)
        self.viewer_toolbar = QWidget()
        self.viewer_toolbar.setObjectName("PDFViewerToolbar")
        self.viewer_toolbar.setAttribute(Qt.WA_StyledBackground, True)
        self.viewer_toolbar.setMinimumHeight(46)
        self.viewer_toolbar.setMaximumHeight(52)
        self.viewer_toolbar.setVisible(False)

        tb_layout = QHBoxLayout(self.viewer_toolbar)
        tb_layout.setContentsMargins(14, 6, 14, 6)
        tb_layout.setSpacing(6)

        # Metadados do arquivo com elisão automática
        self.lbl_doc_title = QLabel("Nenhum arquivo carregado")
        self.lbl_doc_title.setObjectName("DocTitle")
        self.lbl_doc_title.setMinimumWidth(80)
        self.lbl_doc_title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb_layout.addWidget(self.lbl_doc_title, stretch=1)

        self.badge_status = QLabel("Pronto")
        self.badge_status.setProperty("class", "BadgeSuccess")
        tb_layout.addWidget(self.badge_status)

        # Controles de Paginação com SVG
        self.btn_prev_page = QPushButton()
        self.btn_prev_page.setProperty("class", "ViewerBtnIcon")
        self.btn_prev_page.setFixedSize(32, 32)
        self.btn_prev_page.setIcon(IconProvider.get_icon("chevron-left", color="#293241", size=16))
        self.btn_prev_page.setIconSize(QSize(16, 16))
        self.btn_prev_page.setToolTip("Página Anterior")
        self.btn_prev_page.setCursor(Qt.PointingHandCursor)
        self.btn_prev_page.clicked.connect(self._prev_page)
        tb_layout.addWidget(self.btn_prev_page)

        self.lbl_page_counter = QLabel("0 / 0")
        self.lbl_page_counter.setProperty("class", "PageBadge")
        self.lbl_page_counter.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.lbl_page_counter)

        self.btn_next_page = QPushButton()
        self.btn_next_page.setProperty("class", "ViewerBtnIcon")
        self.btn_next_page.setFixedSize(32, 32)
        self.btn_next_page.setIcon(IconProvider.get_icon("chevron-right", color="#293241", size=16))
        self.btn_next_page.setIconSize(QSize(16, 16))
        self.btn_next_page.setToolTip("Próxima Página")
        self.btn_next_page.setCursor(Qt.PointingHandCursor)
        self.btn_next_page.clicked.connect(self._next_page)
        tb_layout.addWidget(self.btn_next_page)

        # Divisor vertical
        div1 = QFrame()
        div1.setProperty("class", "ViewerDivider")
        tb_layout.addWidget(div1)

        # Controles de Zoom com SVG
        self.btn_zoom_out = QPushButton()
        self.btn_zoom_out.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_out.setFixedSize(32, 32)
        self.btn_zoom_out.setIcon(IconProvider.get_icon("zoom-out", color="#293241", size=16))
        self.btn_zoom_out.setIconSize(QSize(16, 16))
        self.btn_zoom_out.setToolTip("Diminuir Zoom (-)")
        self.btn_zoom_out.setCursor(Qt.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(self._zoom_out)
        tb_layout.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setProperty("class", "ZoomBadge")
        self.lbl_zoom.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton()
        self.btn_zoom_in.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_in.setFixedSize(32, 32)
        self.btn_zoom_in.setIcon(IconProvider.get_icon("zoom-in", color="#293241", size=16))
        self.btn_zoom_in.setIconSize(QSize(16, 16))
        self.btn_zoom_in.setToolTip("Aumentar Zoom (+)")
        self.btn_zoom_in.setCursor(Qt.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(self._zoom_in)
        tb_layout.addWidget(self.btn_zoom_in)

        self.btn_zoom_reset = QPushButton()
        self.btn_zoom_reset.setProperty("class", "ViewerBtnIcon")
        self.btn_zoom_reset.setFixedSize(32, 32)
        self.btn_zoom_reset.setIcon(IconProvider.get_icon("maximize-2", color="#293241", size=15))
        self.btn_zoom_reset.setIconSize(QSize(15, 15))
        self.btn_zoom_reset.setToolTip("Restaurar Zoom Padrão (100%)")
        self.btn_zoom_reset.setCursor(Qt.PointingHandCursor)
        self.btn_zoom_reset.clicked.connect(self._zoom_reset)
        tb_layout.addWidget(self.btn_zoom_reset)

        # Divisor vertical
        div2 = QFrame()
        div2.setProperty("class", "ViewerDivider")
        tb_layout.addWidget(div2)

        # Botão de Descarte Seguro com SVG
        self.btn_clear = QPushButton(" Descartar")
        self.btn_clear.setProperty("class", "ViewerBtnDanger")
        self.btn_clear.setIcon(IconProvider.get_icon("trash-2", color="#b91c1c", size=14))
        self.btn_clear.setIconSize(QSize(14, 14))
        self.btn_clear.setMinimumHeight(32)
        self.btn_clear.setToolTip("Fechar documento atual da área de trabalho")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.clear_file_requested.emit)
        tb_layout.addWidget(self.btn_clear)

        main_layout.addWidget(self.viewer_toolbar)

        # 3. Stack Central de Telas
        self.stack = QStackedWidget()

        # Tela 0: Empty Stage View (Sem documento, com scroll elástico)
        self.empty_stage = self._create_empty_stage()
        self.stack.addWidget(self.empty_stage)

        # Tela 1: Visualizador Prancha A4
        self.a4_viewer = A4DocumentViewer()
        self.a4_viewer.zoom_changed.connect(lambda z: self.lbl_zoom.setText(f"{int(z * 100)}%"))
        self.stack.addWidget(self.a4_viewer)

        # Tela 2: Grid Workspace
        self.page_grid = PageGridWorkspace()
        self.page_grid.page_view_requested.connect(self._switch_to_page_in_a4)
        self.stack.addWidget(self.page_grid)

        main_layout.addWidget(self.stack, stretch=1)

    def _create_empty_stage(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setObjectName("EmptyStageScroll")
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignCenter)

        widget = QWidget()
        widget.setObjectName("EmptyStageContainer")
        outer_layout = QVBoxLayout(widget)
        outer_layout.setContentsMargins(24, 20, 24, 24)
        outer_layout.setSpacing(0)
        outer_layout.addStretch(1)

        row_layout = QHBoxLayout()
        row_layout.addStretch(1)

        center_box = QWidget()
        center_box.setMaximumWidth(760)
        center_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QVBoxLayout(center_box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        # 1. Branding Oficial CGM: Losango Vetorial e AuditPDF embaixo
        title_widget = QWidget()
        title_box = QVBoxLayout(title_widget)
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(6)

        # Losango institucional vetorial proporcional sem achatamento (HiDPI)
        self.empty_logo_mark = BrandMark(size=72)
        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(0, 0, 0, 0)
        logo_row.addStretch(1)
        logo_row.addWidget(self.empty_logo_mark)
        logo_row.addStretch(1)
        title_box.addLayout(logo_row)

        self.empty_title_lbl = QLabel("AuditPDF")
        self.empty_title_lbl.setObjectName("EmptyStageTitle")
        self.empty_title_lbl.setAlignment(Qt.AlignCenter)
        self.empty_title_lbl.setMinimumHeight(38)
        title_box.addWidget(self.empty_title_lbl)

        self.empty_subtitle_lbl = QLabel("OCR Inteligente e Análise Documental com IA Local")
        self.empty_subtitle_lbl.setObjectName("EmptyStageSubtitle")
        self.empty_subtitle_lbl.setAlignment(Qt.AlignCenter)
        self.empty_subtitle_lbl.setWordWrap(True)
        self.empty_subtitle_lbl.setMinimumHeight(24)
        title_box.addWidget(self.empty_subtitle_lbl)

        layout.addWidget(title_widget)

        # 2. Área de Dropzone tracejada responsiva (sem setFixedSize rígido)
        # Política Preferred e altura mínima de 195px evitam corte vertical do DropzoneTitle e botões internos
        dropzone = QFrame()
        dropzone.setObjectName("DropzoneFrame")
        dropzone.setAttribute(Qt.WA_StyledBackground, True)
        dropzone.setMinimumSize(280, 195)
        dropzone.setMaximumWidth(760)
        dropzone.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        dz_layout = QVBoxLayout(dropzone)
        dz_layout.setAlignment(Qt.AlignCenter)
        dz_layout.setContentsMargins(24, 20, 24, 20)
        dz_layout.setSpacing(10)

        dz_icon = QLabel()
        dz_icon.setAlignment(Qt.AlignCenter)
        dz_icon.setPixmap(IconProvider.get_pixmap("upload-cloud", color="#3d5a80", size=38))
        dz_layout.addWidget(dz_icon)

        dz_text = QLabel("Arraste e solte seus autos do processo ou arquivos PDF aqui")
        dz_text.setObjectName("DropzoneTitle")
        dz_text.setAlignment(Qt.AlignCenter)
        dz_text.setWordWrap(True)
        dz_layout.addWidget(dz_text)

        dz_hint = QLabel("Suporta PDF, TIFF, PNG, JPEG • Processos de até 5.000 páginas • 100% Offline")
        dz_hint.setObjectName("DropzoneHint")
        dz_hint.setAlignment(Qt.AlignCenter)
        dz_hint.setWordWrap(True)
        dz_layout.addWidget(dz_hint)

        # Botões de Ação na Dropzone
        dz_btns = QHBoxLayout()
        dz_btns.setSpacing(12)
        dz_btns.setAlignment(Qt.AlignCenter)

        btn_open_file = QPushButton(" Selecionar Arquivo...")
        btn_open_file.setObjectName("BtnDropzonePrimary")
        btn_open_file.setIcon(IconProvider.get_icon("file-up", color="#ffffff", size=14))
        btn_open_file.setIconSize(QSize(14, 14))
        btn_open_file.setCursor(Qt.PointingHandCursor)
        btn_open_file.clicked.connect(self._browse_file)
        dz_btns.addWidget(btn_open_file)

        btn_open_folder = QPushButton(" Processar uma Pasta")
        btn_open_folder.setObjectName("BtnDropzoneSecondary")
        btn_open_folder.setIcon(IconProvider.get_icon("folder-plus", color="#293241", size=14))
        btn_open_folder.setIconSize(QSize(14, 14))
        btn_open_folder.setCursor(Qt.PointingHandCursor)
        btn_open_folder.clicked.connect(self._browse_folder)
        dz_btns.addWidget(btn_open_folder)

        dz_layout.addLayout(dz_btns)
        layout.addWidget(dropzone)

        # 3. Cartões de Atalhos Rápidos em QGridLayout Responsivo
        cards_container = QWidget()
        cards_container.setMaximumWidth(760)
        cards_container.setMinimumHeight(80)
        cards_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        cards_grid = QGridLayout(cards_container)
        cards_grid.setContentsMargins(0, 0, 0, 0)
        cards_grid.setSpacing(12)
        cards_grid.setColumnStretch(0, 1)
        cards_grid.setColumnStretch(1, 1)

        quick_tools = [
            ("ocr", "scan-text", "OCR Inteligente (IA)", "PDF pesquisável (Tesseract + VLM Local)"),
            ("local-ai", "bot", "Transcrição com IA", "Transcrição multimodal em .md"),
        ]

        for idx, (tid, ticon, tname, tdesc) in enumerate(quick_tools):
            card_btn = QPushButton()
            card_btn.setProperty("class", "QuickActionCard")
            card_btn.setMinimumSize(220, 72)
            card_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
            card_btn.setCursor(Qt.PointingHandCursor)
            card_btn.setToolTip(f"{tname} — {tdesc}")

            c_layout = QHBoxLayout(card_btn)
            c_layout.setContentsMargins(14, 10, 14, 10)
            c_layout.setSpacing(12)

            icon_lbl = QLabel()
            icon_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            icon_lbl.setProperty("class", "ToolCardIconBox")
            icon_lbl.setFixedSize(36, 36)
            icon_lbl.setAlignment(Qt.AlignCenter)
            icon_lbl.setPixmap(IconProvider.get_pixmap(ticon, color="#3d5a80", size=20))
            c_layout.addWidget(icon_lbl)

            info_layout = QVBoxLayout()
            info_layout.setSpacing(2)
            info_layout.setAlignment(Qt.AlignVCenter)

            title_l = QLabel(tname)
            title_l.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            title_l.setProperty("class", "QuickCardTitle")
            title_l.setWordWrap(True)
            info_layout.addWidget(title_l)

            desc_l = QLabel(tdesc)
            desc_l.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            desc_l.setProperty("class", "QuickCardDesc")
            desc_l.setWordWrap(True)
            info_layout.addWidget(desc_l)

            c_layout.addLayout(info_layout, stretch=1)

            card_btn.clicked.connect(lambda checked=False, t=tid: self.quick_action_clicked.emit(t))
            cards_grid.addWidget(card_btn, idx // 2, idx % 2)

        layout.addWidget(cards_container)

        row_layout.addWidget(center_box)
        row_layout.addStretch(1)

        outer_layout.addLayout(row_layout)
        outer_layout.addStretch(1)

        scroll.setWidget(widget)
        return scroll

    def _update_elided_doc_title(self) -> None:
        """Aplica elisão no título do documento quando o espaço horizontal é reduzido."""
        avail = max(80, self.lbl_doc_title.width() - 10)
        fm = QFontMetrics(self.lbl_doc_title.font())
        elided = fm.elidedText(self._full_doc_title, Qt.ElideMiddle, avail)
        self.lbl_doc_title.setText(elided)
        self.lbl_doc_title.setToolTip(self._full_doc_title)

    def _update_pagination_buttons(self) -> None:
        self.lbl_page_counter.setText(f"{self.current_page} / {self.total_pages}")
        self.btn_prev_page.setEnabled(self.current_page > 1)
        self.btn_next_page.setEnabled(self.current_page < self.total_pages)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.viewer_toolbar.isVisible():
            self._update_elided_doc_title()

    def _browse_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar Documento PDF ou Imagem",
            "",
            "Arquivos Suportados (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp);;Todos os Arquivos (*.*)"
        )
        if file_path:
            self.file_dropped.emit(file_path)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Pasta de Documentos")
        if folder:
            p = Path(folder)
            pdfs = sorted(p.glob("*.pdf"))
            if pdfs:
                self.file_dropped.emit(str(pdfs[0]))

    def update_system_status(self, ram_mb: int) -> None:
        """Atualiza o consumo de memória RAM exibido na pílula de status do sistema."""
        self.status_pill.setText(f"🟢 100% Offline • {ram_mb} MB RAM")

    def set_search_match_status(self, current_idx: int, total_matches: int, visible: bool = True) -> None:
        """Atualiza a contagem e visibilidade dos botões de navegação da busca no PDF."""
        if not visible:
            self.lbl_search_matches.setVisible(False)
            self.btn_search_prev.setVisible(False)
            self.btn_search_next.setVisible(False)
            return

        self.lbl_search_matches.setVisible(True)
        self.btn_search_prev.setVisible(True)
        self.btn_search_next.setVisible(True)

        if total_matches > 0:
            self.lbl_search_matches.setText(f"{current_idx} / {total_matches}")
            self.btn_search_prev.setEnabled(True)
            self.btn_search_next.setEnabled(True)
        else:
            self.lbl_search_matches.setText("0 / 0")
            self.btn_search_prev.setEnabled(False)
            self.btn_search_next.setEnabled(False)

    def focus_search_input(self) -> None:
        """Foca no campo de busca, alternando do grid para a prancha A4 se necessário."""
        if self.current_file_path and self.stack.currentIndex() == 2:
            self._toggle_view_mode()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def show_empty_state(self) -> None:
        self.stack.setCurrentIndex(0)
        self.viewer_toolbar.setVisible(False)
        self.current_file_path = None
        self.total_pages = 0
        self.current_page = 1
        self.set_search_match_status(0, 0, visible=False)

    def show_document(self, file_path: str, total_pages: int, initial_page: int = 1) -> None:
        self.current_file_path = file_path
        self.total_pages = max(1, total_pages)
        self.current_page = max(1, min(initial_page, self.total_pages))

        p = Path(file_path)
        self._full_doc_title = p.name
        self._update_elided_doc_title()
        self._update_pagination_buttons()

        self.viewer_toolbar.setVisible(True)
        self.stack.setCurrentIndex(1)
        self.btn_view_mode.setText(" Ver Grid")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color="#3d5a80", size=16))

    def set_a4_page(
        self,
        pixmap: Union[QPixmap, QImage],
        entities: Optional[List[NEREntity]] = None,
        words: Optional[List[dict]] = None,
        page_size_pt: Optional[tuple] = None,
    ) -> None:
        try:
            self.a4_viewer.set_page_pixmap(pixmap, entities, words=words, page_size_pt=page_size_pt)
        except TypeError:
            self.a4_viewer.set_page_pixmap(pixmap, entities)

        if words is not None and len(words) > 0:
            self.badge_status.setText("Pesquisável")
            self.badge_status.setToolTip("Documento PDF pesquisável (selecione texto com o mouse ou pesquise com Ctrl+F)")
        else:
            self.badge_status.setText("Pronto")
            self.badge_status.setToolTip("Página sem camada de texto selecionável (execute o OCR Híbrido para torná-lo pesquisável)")

    def set_document_loaded(self, file_path: str, total_pages: int, initial_page: int = 1) -> None:
        """Compatibilidade: carrega e exibe o documento no palco."""
        self.show_document(file_path, total_pages, initial_page)

    def set_page(
        self,
        pixmap: Union[QPixmap, QImage],
        entities: Optional[List[NEREntity]] = None,
        words: Optional[List[dict]] = None,
    ) -> None:
        """Compatibilidade: atualiza a prancha A4."""
        self.set_a4_page(pixmap, entities=entities, words=words)

    def set_zoom_label(self, text: str) -> None:
        """Compatibilidade: atualiza o rótulo textual de zoom."""
        self.lbl_zoom.setText(text)

    def update_search_matches_counter(self, current_idx: int, total_matches: int, visible: bool = True) -> None:
        """Compatibilidade: atualiza a contagem e navegação da busca."""
        self.set_search_match_status(current_idx, total_matches, visible=visible)

    def load_pdf_words(self, words: Optional[List[dict]]) -> None:
        """Compatibilidade: carrega lista de palavras do PDF no visualizador A4."""
        if hasattr(self.a4_viewer, "set_page_words"):
            self.a4_viewer.set_page_words(words or [])

    def _toggle_view_mode(self) -> None:
        if not self.current_file_path:
            return
        if self.stack.currentIndex() == 1:
            self.stack.setCurrentIndex(2)
            self.btn_view_mode.setText(" Ver Folha A4")
            self.btn_view_mode.setIcon(IconProvider.get_icon("file-text", color="#3d5a80", size=16))
        elif self.stack.currentIndex() == 2:
            self.stack.setCurrentIndex(1)
            self.btn_view_mode.setText(" Ver Grid")
            self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color="#3d5a80", size=16))

    def _switch_to_page_in_a4(self, page_num: int) -> None:
        self.current_page = max(1, min(page_num, self.total_pages))
        self._update_pagination_buttons()
        self.stack.setCurrentIndex(1)
        self.btn_view_mode.setText(" Ver Grid")
        self.btn_view_mode.setIcon(IconProvider.get_icon("grid", color="#3d5a80", size=16))
        self.page_changed.emit(self.current_page)

    def go_to_page(self, page_num: int) -> None:
        """Navega programaticamente para uma folha específica."""
        if 1 <= page_num <= self.total_pages:
            self.current_page = page_num
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    def _prev_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    def _next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self._update_pagination_buttons()
            self.page_changed.emit(self.current_page)

    def _zoom_in(self) -> None:
        z = self.a4_viewer.get_zoom() + 0.15
        self.a4_viewer.set_zoom(z)
        self.lbl_zoom.setText(f"{int(self.a4_viewer.get_zoom() * 100)}%")

    def _zoom_out(self) -> None:
        z = self.a4_viewer.get_zoom() - 0.15
        self.a4_viewer.set_zoom(z)
        self.lbl_zoom.setText(f"{int(self.a4_viewer.get_zoom() * 100)}%")

    def _zoom_reset(self) -> None:
        self.a4_viewer.reset_zoom()
        self.lbl_zoom.setText("100%")

    # Drag and Drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            f_path = urls[0].toLocalFile()
            if f_path:
                self.file_dropped.emit(f_path)
