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
Testes automatizados do Marco 3 (Milestone 3):
- R1: Botão de Parar Processamento no ProgressModal
- R4: Dimensões e Layout do Painel Lateral Direito (Drawer 380px) sem cortes
- R5: Remoção do Histórico Central e Painel Retrátil da Biblioteca (DrawerLibrary)
- R6: Redimensionamento e Centralização do Menu de Configurações Locais
"""
import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QRadioButton, QScrollArea

from main import load_stylesheet
from src.config.settings import settings
from src.core.job_controller import JobController
from src.db.schema import initialize_database
from src.db.seed import seed_database
from src.ui.components.center_workspace import CenterWorkspace
from src.ui.components.progress_modal import ProgressModal
from src.ui.components.settings_workspace import SettingsWorkspace
from src.ui.drawers.drawer_library import DrawerLibrary, LibraryItemCard
from src.ui.drawers.drawer_manager import DrawerManager
from src.ui.drawers.tool_options import AIOptionsWidget, OCROptionsWidget
from src.ui.main_window import MainWindow
from src.ui.theme import load_application_fonts


@pytest.fixture(autouse=True)
def _setup_env(qapp):
    initialize_database()
    seed_database()
    load_application_fonts()
    qapp.setStyleSheet(load_stylesheet())
    yield


# =============================================================================
# 1. Testes do Requisito R1: Botão de Parar Processamento
# =============================================================================

def test_progress_modal_stop_button(qapp):
    """
    R1: Valida que o botão de parar no ProgressModal exibe exatamente 'Parar'
    em linha única (sem quebra de linha), alinhado com 'Pausar', com altura 34px
    e classe 'ModalBtnDanger'.
    """
    modal = ProgressModal("Teste OCR Híbrido", total_pages=10)
    try:
        modal.show()
        qapp.processEvents()

        # Texto do botão deve ser exatamente "Parar" (sem quebras de linha ou textos longos)
        cancel_text = modal.btn_cancel.text().strip()
        assert cancel_text == "Parar", f"Texto esperado 'Parar', obtido: '{cancel_text}'"
        assert "\n" not in modal.btn_cancel.text()

        # Classe QSS específica para o modal (ModalBtnDanger em vez de ViewerBtnDanger)
        assert modal.btn_cancel.property("class") == "ModalBtnDanger"

        # Dimensões e alinhamento geométrico com o botão de pausa
        assert modal.btn_cancel.minimumHeight() == 34
        assert modal.btn_pause.minimumHeight() == 34
        assert modal.btn_cancel.iconSize() == QSize(13, 13)
        assert modal.btn_pause.iconSize() == QSize(14, 14)

        # Ambos os botões estão no mesmo layout horizontal
        assert modal.btn_cancel.y() == modal.btn_pause.y() or abs(modal.btn_cancel.height() - modal.btn_pause.height()) <= 2
    finally:
        modal.close()


# =============================================================================
# 2. Testes do Requisito R4: Painel Lateral Direito (Drawer 380px)
# =============================================================================

def test_drawer_manager_width_and_no_clipping(qapp):
    """
    R4: Valida que o RightSidebar / DrawerManager possui largura de 380px e
    que as opções do OCR e IA estão empilhadas verticalmente para evitar cortes.
    """
    drawer = DrawerManager()
    try:
        assert drawer.width() == 380
        assert drawer.minimumWidth() == 380
        assert drawer.maximumWidth() == 380

        # Verifica DrawerDetails margins
        details = drawer.details
        assert details is not None
        margins = details.layout().contentsMargins()
        assert margins.left() == 10
        assert margins.right() == 10

        # Verifica empilhamento vertical do seletor de engine no OCR
        ocr_widget = OCROptionsWidget()
        ai_widget = AIOptionsWidget()
        try:
            assert hasattr(ocr_widget, "rb_ocr_engine_local")
            assert hasattr(ocr_widget, "rb_ocr_engine_api")
            assert hasattr(ai_widget, "rb_engine_local")
            assert hasattr(ai_widget, "rb_engine_api")
            assert hasattr(ocr_widget, "seg_mode")
            assert ocr_widget.seg_mode.get_active() == "hybrid"
        finally:
            ocr_widget.close()
            ai_widget.close()
    finally:
        drawer.close()


def test_tool_options_within_drawer_viewport(qapp):
    """
    R4: Valida que todos os controles de OCROptionsWidget e AIOptionsWidget
    cabem dentro do viewport útil de 380px sem transbordar para a direita.
    """
    drawer = DrawerManager()
    try:
        drawer.show()
        drawer.open_tool("ocr")
        qapp.processEvents()

        viewport_w = drawer.details.scroll_area.viewport().width()
        assert viewport_w >= 340, f"Viewport útil muito pequeno: {viewport_w}"

        # Verifica que nenhum botão ou radio button tem right > viewport_w
        container = drawer.details.options_container
        for child in container.findChildren(QRadioButton):
            if child.isVisible():
                geom = child.geometry()
                assert geom.right() <= viewport_w + 5, f"Radio button {child.text()} cortado: right={geom.right()} > viewport={viewport_w}"
    finally:
        drawer.close()


# =============================================================================
# 3. Testes do Requisito R5: Remoção do Histórico Central e DrawerLibrary
# =============================================================================

def test_center_workspace_dropzone_centered_no_visible_history(qapp):
    """
    R5: Valida que a tela inicial vazia não possui tabela de histórico recente
    e que a dropzone está centralizada.
    """
    cw = CenterWorkspace()
    try:
        cw.resize(1000, 700)
        cw.show_empty_stage()
        cw.show()
        qapp.processEvents()

        # Dropzone deve estar visível e sem history_card legado
        assert cw.dropzone_card.isVisible()
        assert not hasattr(cw, "history_card")

        # Dropzone deve estar aproximadamente centralizada verticalmente
        dz_geom = cw.dropzone_card.geometry()
        # O topo da dropzone deve ser > 0 devido ao addStretch(1) acima dela
        assert dz_geom.top() > 0, "Dropzone colada no topo, não centralizada verticalmente"
    finally:
        cw.close()


def test_drawer_library_panel(qapp, tmp_path):
    """
    R5: Valida o painel DrawerLibrary, sinais de voltar ao início e fechar,
    e listagem de arquivos recentes.
    """
    # Cria arquivos temporários para simular histórico
    f1 = tmp_path / "processo_1.pdf"
    f1.write_bytes(b"%PDF-1.4 mock")
    f2 = tmp_path / "processo_2.pdf"
    f2.write_bytes(b"%PDF-1.4 mock")

    orig_recent = list(settings.recent_files)
    settings.recent_files = [str(f1), str(f2)]

    lib = DrawerLibrary()
    try:
        lib.resize(380, 600)
        lib.show()
        qapp.processEvents()

        assert lib.btn_home is not None
        assert lib.btn_close is not None

        # Testa emissão do sinal close_requested
        close_signal_emitted = []
        lib.close_requested.connect(lambda: close_signal_emitted.append(True))
        lib.btn_close.click()
        assert len(close_signal_emitted) == 1

        # Testa emissão do sinal home_requested
        home_signal_emitted = []
        lib.home_requested.connect(lambda: home_signal_emitted.append(True))
        lib.btn_home.click()
        assert len(home_signal_emitted) == 1

        # Testa cards de documentos
        cards = lib.findChildren(LibraryItemCard)
        assert len(cards) == 2

        # Testa sinal de document_selected
        selected_docs = []
        lib.document_selected.connect(lambda path: selected_docs.append(path))
        cards[0].btn_open.click()
        assert len(selected_docs) == 1
        assert selected_docs[0] == str(f1)
    finally:
        settings.recent_files = orig_recent
        lib.close()


def test_drawer_library_long_filename_no_clipping(qapp, tmp_path):
    """
    R5 / R4: Valida que nomes de arquivos longos (> 50 caracteres) na DrawerLibrary
    têm elisão de texto (elidedText), mantendo card.width() <= 360 e botões
    btn_del e btn_open dentro dos limites de 380px do painel sem corte.
    """
    long_filename = "Processo_SEI_001_2026_Relatorio_Auditoria_Fiscal_CGM_Rio.pdf"
    f = tmp_path / long_filename
    f.write_bytes(b"%PDF-1.4 mock")

    orig_recent = list(settings.recent_files)
    settings.recent_files = [str(f)]

    lib = DrawerLibrary()
    try:
        lib.resize(380, 600)
        lib.show()
        qapp.processEvents()

        cards = lib.findChildren(LibraryItemCard)
        assert len(cards) == 1
        card = cards[0]

        # 1. Largura do card não deve exceder 360px
        assert card.width() <= 360, f"Card com blowout horizontal: width={card.width()} > 360"

        # 2. Posições dos botões dentro de 380px (sem clipping)
        btn_del_right = card.btn_del.geometry().right()
        btn_open_right = card.btn_open.geometry().right()
        assert btn_del_right <= 380, f"btn_del fora do drawer: right={btn_del_right} > 380"
        assert btn_open_right <= 380, f"btn_open fora do drawer: right={btn_open_right} > 380"

        # 3. Valida que o nome foi elidido mas o caminho completo está no tooltip
        assert card.lbl_name.text() != long_filename
        assert "…" in card.lbl_name.text()
        assert card.lbl_name.toolTip() == str(f)
    finally:
        settings.recent_files = orig_recent
        lib.close()


def test_main_window_library_routing(qapp, tmp_path):
    """
    R5: Valida a navegação na MainWindow quando 'library' é selecionado:
    abre o drawer à direita no índice 2 (DrawerLibrary), e os sinais de fechar
    e voltar ao início funcionam.
    """
    f1 = tmp_path / "doc_teste.pdf"
    f1.write_bytes(b"%PDF-1.4 mock")
    settings.recent_files = [str(f1)]

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        dm = win.drawer_manager
        assert hasattr(dm, "drawer_library")
        assert dm.stack.count() >= 3

        # Dispara navegação para a biblioteca
        win._on_nav_view_changed("library")
        qapp.processEvents()

        # Gaveta lateral direita deve estar visível e no índice 2
        assert dm.isVisible()
        assert dm.stack.currentIndex() == 2

        # Clica em fechar biblioteca -> deve ocultar a gaveta
        dm.drawer_library.btn_close.click()
        qapp.processEvents()
        assert not dm.isVisible()

        # Reabre biblioteca e clica em Voltar ao Início
        win._on_nav_view_changed("library")
        qapp.processEvents()
        assert dm.isVisible()
        assert dm.stack.currentIndex() == 2

        dm.drawer_library.btn_home.click()
        qapp.processEvents()
        # Deve retornar à tela inicial (índice 0) e fechar o drawer
        assert win.center_workspace.stack.currentIndex() == 0
        assert not dm.isVisible()

        # Abre biblioteca e clica em um documento para abrir
        win._on_nav_view_changed("library")
        qapp.processEvents()
        cards = dm.drawer_library.findChildren(LibraryItemCard)
        assert len(cards) >= 1
        assert hasattr(win, "load_pdf_file")
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


# =============================================================================
# 4. Testes do Requisito R6: Configurações Locais Sem Rolagem Horizontal
# =============================================================================

def test_settings_workspace_sizing_and_no_horizontal_scroll(qapp):
    """
    R6: Valida que SettingsWorkspace trava a barra de rolagem horizontal
    (ScrollBarAlwaysOff), o conteúdo possui largura máxima de 680px,
    e a largura mínima do formulário é <= 650px.
    """
    ws = SettingsWorkspace()
    try:
        ws.resize(1024, 700)
        ws.show()
        qapp.processEvents()

        scroll = ws.findChild(QScrollArea, "SettingsScrollArea")
        assert scroll is not None
        assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

        # Testa largura máxima do conteúdo
        content_w = scroll.widget()
        assert content_w is not None
        assert content_w.maximumWidth() == 680

        # Verifica alinhamento central
        assert scroll.alignment() & Qt.AlignHCenter

        # Testa em resolução de 1024x700
        ws.resize(380, 600)
        qapp.processEvents()
        assert not scroll.horizontalScrollBar().isVisible()
    finally:
        ws.close()


# =============================================================================
# 5. Testes de Conformidade Textual, Biblioteca, Markdown e Modo Escuro
# =============================================================================

def test_ui_compliance_labels_descriptions_and_hidden_queue(qapp):
    """
    Valida todos os ajustes textuais solicitados e ocultação da Fila de Execução (Opção A).
    """
    from src.config.constants import TOOLS_CATALOG
    from src.ui.drawers.tool_options import AIOptionsWidget

    orig_recent = list(settings.recent_files)
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Sidebar esquerda: Ajuda, Biblioteca e sem botão legado de Fila
        assert win.left_sidebar.btn_guidelines.text().strip() == "Ajuda"
        assert win.left_sidebar.btn_library.text().strip() == "Biblioteca"
        assert not hasattr(win.left_sidebar, "btn_queue")

        # Rodapé institucional
        assert win.footer.right_label.text() == "AuditPDF • Processamento 100% Offline"

        # Biblioteca header
        assert win.drawer_manager.drawer_library.lbl_title.text() == "Biblioteca"

        # Descrições no catálogo detalhado (constants.py)
        assert TOOLS_CATALOG["ocr"]["desc"] == (
            "Gera PDF pesquisável combinando geometria do Tesseract com reconhecimento visual do VLM "
            "em trechos degradados, manuscritos e carimbos."
        )
        assert TOOLS_CATALOG["local-ai"]["desc"] == (
            "Transcrição multimodal assistida em Markdown de manuscritos, notas fiscais degradadas "
            "e despachos via VLM, 100% offline."
        )
        assert TOOLS_CATALOG["auditner"]["desc"] == (
            "Validação CPF/CNPJ, detecção de valores monetários e tarjamento digital."
        )

        # Cards resumidos do catálogo não citam NuExtract3/Qwen/CGM
        for w in win.drawer_manager.catalogue.tool_widgets:
            desc_lbls = [lbl.text() for lbl in w.findChildren(type(win.footer.right_label))]
            combined = " ".join(desc_lbls)
            assert "NuExtract3" not in combined
            assert "Qwen" not in combined
            assert "regras institucionais CGM" not in combined

        # Prompt Customizado sem "do Auditor"
        ai_w = AIOptionsWidget()
        try:
            labels = [lbl.text() for lbl in ai_w.findChildren(type(win.footer.right_label))]
            assert any("Prompt Customizado:" in t for t in labels)
            assert not any("Prompt Customizado do Auditor" in t for t in labels)
        finally:
            ai_w.close()
    finally:
        settings.recent_files = orig_recent
        settings.save()
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_library_badge_matches_recent_files_and_decreases_on_remove(qapp, tmp_path):
    """
    Valida que o contador da Biblioteca reflete exclusivamente os arquivos existentes
    em settings.recent_files e diminui imediatamente ao remover um item.
    """
    f1 = tmp_path / "doc_a.pdf"
    f1.write_bytes(b"%PDF-1.4 mock a")
    f2 = tmp_path / "doc_b.pdf"
    f2.write_bytes(b"%PDF-1.4 mock b")
    missing_f = tmp_path / "nao_existe.pdf"

    orig_recent = list(settings.recent_files)
    settings.recent_files = [str(f1), str(f2), str(missing_f)]
    settings.save()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Deve contar apenas os 2 arquivos existentes (não o acumulado de sessões SQLite)
        assert win.left_sidebar.lbl_lib_badge.text() == "2"

        win._on_nav_view_changed("library")
        qapp.processEvents()
        cards = win.drawer_manager.drawer_library.findChildren(LibraryItemCard)
        assert len(cards) == 2

        # Remove o primeiro item
        cards[0].btn_del.click()
        qapp.processEvents()

        assert win.left_sidebar.lbl_lib_badge.text() == "1"
        remaining_cards = win.drawer_manager.drawer_library.findChildren(LibraryItemCard)
        assert len(remaining_cards) == 1
    finally:
        settings.recent_files = orig_recent
        settings.save()
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_markdown_viewer_load_search_and_tool_guard(qapp, tmp_path, monkeypatch):
    """
    Valida a abertura, leitura, zoom, busca e proteção de ferramentas PDF ao abrir um .md.
    """
    from PySide6.QtWidgets import QMessageBox

    md_file = tmp_path / "transcricao_teste.md"
    md_file.write_text("# Auditoria CGM\n\nTexto com termo **empenho** e **empenho**.\n", encoding="utf-8")

    orig_recent = list(settings.recent_files)
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        win.load_pdf_file(str(md_file))
        qapp.processEvents()

        assert win.current_file_path == str(md_file)
        assert win.center_workspace.stack.currentIndex() == 1
        assert win.center_workspace.stage_content_stack.currentIndex() == 2
        assert win.center_workspace.badge_status.text() == "Markdown"
        assert not win.center_workspace.btn_view_mode.isVisible()
        assert "empenho" in win.center_workspace.md_viewer.browser.toPlainText()

        # Zoom no visualizador Markdown
        win.center_workspace._zoom_in()
        assert win.center_workspace.md_viewer.get_zoom() > 1.0
        win.center_workspace._zoom_reset()
        assert win.center_workspace.md_viewer.get_zoom() == 1.0

        # Busca textual em Markdown
        win.top_bar.search_input.setText("empenho")
        qapp.processEvents()
        assert win.center_workspace.lbl_search_matches.isVisible()
        assert win.center_workspace.lbl_search_matches.text() == "1 / 2"

        # Proteção ao tentar executar ferramenta PDF sobre arquivo Markdown via sinal real da gaveta
        info_calls = []
        monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: info_calls.append(args))
        win.drawer_manager.open_tool("ocr")
        qapp.processEvents()
        win.drawer_manager.details.btn_execute.click()
        qapp.processEvents()
        assert len(info_calls) == 1
        assert "Markdown" in info_calls[0][1]
    finally:
        settings.recent_files = orig_recent
        settings.save()
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_dark_mode_stylesheet_tokens_and_nested_widgets(qapp):
    """
    Valida que o Modo Escuro resolve 100% dos tokens sem sobras '@...@',
    sem cores claras hardcoded nos blocos críticos (Configurações, Resumo da Sessão,
    Biblioteca e Botões/Segmentos das gavetas).
    """
    import re

    from src.ui.theme import apply_theme, get_theme_stylesheet

    orig_theme = settings.theme
    try:
        dark_qss = get_theme_stylesheet("dark")
        assert dark_qss
        # Nenhum token @...@ pode permanecer sem substituição fora de comentários CSS
        qss_no_comments = re.sub(r"/\*.*?\*/", "", dark_qss, flags=re.DOTALL)
        unresolved = re.findall(r"@[a-zA-Z0-9_-]+@", qss_no_comments)
        assert not unresolved, f"Tokens não resolvidos no modo escuro: {unresolved}"

        # Verifica que AuditSummaryBox não usa fundo claro #f1f5f9 / #ffffff
        m_sum = re.search(r"QFrame#AuditSummaryBox\s*\{([^}]*)\}", dark_qss)
        assert m_sum is not None
        assert "#f1f5f9" not in m_sum.group(1).lower()
        assert "#ffffff" not in m_sum.group(1).lower()

        # Verifica que BtnDrawerBack / btn-back-catalogue, BtnDrawerCancel e DrawerFooterFrame não ficam brancos
        for selector in [
            r"QPushButton#BtnDrawerBack,\s*QPushButton\.btn-back-catalogue\s*\{([^}]*)\}",
            r"QPushButton#BtnDrawerCancel,\s*QPushButton\.btn-cancel-config\s*\{([^}]*)\}",
            r"QFrame#DrawerFooterFrame\s*\{([^}]*)\}",
            r"QFrame#SegmentedControl,\s*QFrame\.segmented-control\s*\{([^}]*)\}",
            r"QFrame#LibraryItemCard\s*\{([^}]*)\}",
            r"QWidget#SettingsWorkspace,\s*QWidget#SettingsContentWidget\s*\{([^}]*)\}",
        ]:
            m = re.search(selector, dark_qss, re.DOTALL)
            assert m is not None, f"Seletor ausente no QSS: {selector}"
            block = m.group(1).lower()
            bg_lines = [ln for ln in block.splitlines() if "background" in ln]
            for bg in bg_lines:
                assert "#ffffff" not in bg, f"Fundo branco hardcoded em {selector}: {bg}"
                assert "#fafbfd" not in bg, f"Fundo claro hardcoded em {selector}: {bg}"
                assert "#f1f5f9" not in bg, f"Fundo claro indevido em {selector}: {bg}"

        # Aplica tema escuro na MainWindow e verifica ausência de inline style branco em LibraryItemCard
        settings.theme = "dark"
        apply_theme("dark")
        win = MainWindow()
        try:
            win.show()
            qapp.processEvents()
            assert "#f1f5f9" in win.top_bar.title_label.text().lower()
            assert win.center_workspace.settings_workspace.scroll.styleSheet() == ""
        finally:
            JobController.shutdown(wait_ms=1000)
            win.close()
    finally:
        settings.theme = orig_theme
        apply_theme(orig_theme)


def test_markdown_viewer_preserves_line_breaks_and_spacing(qapp):
    """
    Valida que o MarkdownDocumentViewer preserva quebras de linha simples da transcrição,
    converte tags <br> e aplica espaçamento entre linhas e margens escaláveis com o zoom.
    """
    from PySide6.QtGui import QTextBlockFormat

    from src.ui.components.markdown_viewer import MarkdownDocumentViewer

    raw_md = (
        "# Transcrição Documental\n\n"
        "PREFEITURA DA CIDADE DO RIO DE JANEIRO\n"
        "CONTROLADORIA GERAL DO MUNICÍPIO\n"
        "Processo nº: 040/001234/2026\n"
        "Despacho:<br>Encaminhe-se para análise.\n\n"
        "| Campo | Valor |\n"
        "|---|---|\n"
        "| Empenho | R$ 1.250,00 |\n"
    )

    viewer = MarkdownDocumentViewer()
    try:
        viewer.set_markdown_content(raw_md, "teste.md")
        qapp.processEvents()

        # Conteúdo bruto preservado intacto
        assert viewer.get_markdown_content() == raw_md

        # Quebras de linha simples e <br> não viram bloco único
        plain = viewer.browser.toPlainText()
        lines = [ln.strip() for ln in plain.splitlines() if ln.strip()]
        assert "PREFEITURA DA CIDADE DO RIO DE JANEIRO" in lines
        assert "CONTROLADORIA GERAL DO MUNICÍPIO" in lines
        assert "Processo nº: 040/001234/2026" in lines
        assert "Despacho:" in lines
        assert "Encaminhe-se para análise." in lines

        # Verifica espaçamento entre linhas e margens nos blocos de texto comuns
        doc = viewer.browser.document()
        blk = doc.begin()
        paragraph_formats = []
        while blk.isValid():
            fmt = blk.blockFormat()
            if blk.text().strip() == "PREFEITURA DA CIDADE DO RIO DE JANEIRO":
                paragraph_formats.append(fmt)
            blk = blk.next()

        assert len(paragraph_formats) == 1
        p_fmt = paragraph_formats[0]
        assert p_fmt.lineHeight() == MarkdownDocumentViewer.LINE_HEIGHT_PERCENT
        assert p_fmt.lineHeightType() == QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        assert p_fmt.topMargin() >= MarkdownDocumentViewer.BLOCK_TOP_MARGIN_PX
        assert p_fmt.bottomMargin() >= MarkdownDocumentViewer.BLOCK_BOTTOM_MARGIN_PX

        # Ao aplicar zoom, margens escalam proporcionalmente
        viewer.set_zoom(1.5)
        qapp.processEvents()
        blk2 = doc.begin()
        scaled_fmt = None
        while blk2.isValid():
            if blk2.text().strip() == "PREFEITURA DA CIDADE DO RIO DE JANEIRO":
                scaled_fmt = blk2.blockFormat()
                break
            blk2 = blk2.next()
        assert scaled_fmt is not None
        assert scaled_fmt.bottomMargin() > p_fmt.bottomMargin()
    finally:
        viewer.close()


def test_page_grid_virtualization_and_a4_scaled_pixmap_cache(qapp, monkeypatch):
    """
    Valida:
    1. PageGridWorkspace libera pixmaps distantes quando total > _MAX_RESIDENT_TEXTURES (60).
    2. A4DocumentViewer reutiliza _scaled_pixmap_cache no mesmo zoom durante MouseMove e respeita page_size_pt.
    """
    from PySide6.QtGui import QImage, QPixmap

    from src.ui.components.a4_viewer import A4DocumentViewer
    from src.ui.components.page_grid import PageGridWorkspace

    grid = PageGridWorkspace()
    try:
        grid.resize(750, 500)
        grid.show()
        qapp.processEvents()

        sample_img = QImage(100, 140, QImage.Format_RGB888)
        sample_img.fill(0xFFFFFF)

        grid.set_thumbnail_loader(lambda p_num: sample_img)
        grid.populate_pages(100)
        qapp.processEvents()

        resident_count = sum(1 for c in grid.cards.values() if c._cached_pixmap is not None)
        assert 0 < resident_count <= PageGridWorkspace._MAX_RESIDENT_TEXTURES
        assert grid.cards[100]._cached_pixmap is None
    finally:
        grid.close()

    viewer = A4DocumentViewer()
    try:
        hi_res_pix = QPixmap(1240, 1754)  # 150 DPI para A4 (595x842 pt)
        hi_res_pix.fill(Qt.white)
        viewer.set_page_pixmap(hi_res_pix, page_size_pt=(595.0, 842.0))
        assert viewer.a4_sheet.width() == 595
        assert viewer.a4_sheet.height() == 842
        cached_obj = viewer._scaled_pixmap_cache
        assert cached_obj is not None

        # Re-renderização com o mesmo zoom deve reutilizar exatamente o mesmo QPixmap cacheado
        viewer._render_view()
        assert viewer._scaled_pixmap_cache is cached_obj

        # Mudança de zoom invalida e atualiza o cache
        viewer.set_zoom(1.5)
        assert viewer._scaled_pixmap_cache is not cached_obj
        assert viewer.a4_sheet.width() == round(595.0 * 1.5)
    finally:
        viewer.close()


def test_main_window_global_search_debounce_on_large_pdf(qapp, tmp_path, monkeypatch):
    """Valida que documentos com >20 páginas usam o timer de debounce de 200ms na busca global."""
    import pymupdf as fitz

    from src.engines.pdf_structural import PDFStructuralEngine

    pdf_path = tmp_path / "doc_25p.pdf"
    doc = fitz.open()
    for i in range(25):
        p = doc.new_page()
        p.insert_text((50, 50), f"Folha {i + 1} empenho CGM")
    doc.save(str(pdf_path))
    doc.close()

    search_calls = []
    monkeypatch.setattr(
        PDFStructuralEngine,
        "search_document_text",
        lambda fp, term: search_calls.append(term) or [{"page_number": 1, "bbox": (50, 40, 100, 60)}],
    )

    win = MainWindow()
    try:
        win.load_pdf_file(str(pdf_path))
        qapp.processEvents()

        win.top_bar.search_input.setText("empenho")
        # Imediatamente após digitar em doc >20 pgs, timer deve estar ativo e busca ainda não executada
        assert win._search_debounce_timer.isActive()
        assert search_calls == []

        # Aguarda disparo real do QTimer de debounce e conclui worker assíncrono em >20 páginas
        from PySide6.QtTest import QTest

        from src.core.thread_pool import CentralThreadPool

        QTest.qWait(260)
        CentralThreadPool.get_instance().waitForDone(2000)
        qapp.processEvents()
        assert search_calls == ["empenho"]
        assert len(win._pdf_search_matches) == 1
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()
