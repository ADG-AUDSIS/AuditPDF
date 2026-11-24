"""
Testes automatizados de UI e UX da Fase 5C do AuditPDF.
Valida o novo catálogo enxuto de 4 ferramentas, integridade visual de BrandMark e NavRail,
ausência de stylesheets truncadores nas gavetas e renderização estrutural com PyMuPDF.
"""
from pathlib import Path
import pymupdf as fitz
import pytest

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QScrollArea, QPushButton, QComboBox, QLabel, QLineEdit, QFileDialog, QMessageBox, QFrame
)

from main import load_cgm_fonts, load_stylesheet
from src.config.constants import TOOLS_CATALOG
from src.config.settings import settings
from src.core.job_controller import JobController
from src.db.schema import initialize_database
from src.db.seed import seed_database
from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.table_extractor import TableExtractor
from src.engines.ocr.models import PageResult
from src.engines.ocr.pipeline import HybridOcrPipeline
from src.engines.ocr_engine import OCREngine
from src.engines.local_ai_engine import LocalAIEngine
from src.ui.components.icon_provider import BrandMark
from src.ui.components.nav_rail import NavRail
from src.ui.components.library_sidebar import LibrarySidebar
from src.ui.components.stage_viewport import StageViewport
from src.ui.drawers.tool_options import (
    OCROptionsWidget,
    TablesOptionsWidget,
    AIOptionsWidget,
    parse_page_selection,
)
from src.ui.main_window import MainWindow
from src.ui.components.progress_modal import ProgressModal


def test_catalogue_has_exactly_4_tools(qapp):
    """
    1. Valida que o catálogo oficial possui as 4 ferramentas oficiais (ocr, local-ai, tables e auditner),
    que o DrawerCatalogue instancia as 4 ferramentas e que o EmptyStage possui os botões de ação
    de upload sem estilos truncadores.
    """
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Verifica catálogo de ferramentas no constants
        expected_tools = {"ocr", "local-ai", "tables", "auditner"}
        assert set(TOOLS_CATALOG.keys()) == expected_tools

        # Verifica ferramentas instanciadas no DrawerCatalogue
        tool_widgets = win.drawer_manager.catalogue.tool_widgets
        assert len(tool_widgets) == 4
        assert {w.tool_id for w in tool_widgets} == expected_tools

        # Verifica os botões de ação na área central (CenterWorkspace)
        upload_buttons = [
            win.center_workspace.btn_select_files,
            win.center_workspace.btn_select_folder,
        ]
        assert len(upload_buttons) == 2

        for btn in upload_buttons:
            assert btn.isVisible()
            # Verifica que não possui estilos truncadores inline
            inline_style = btn.styleSheet().lower()
            assert "max-height" not in inline_style, f"Botão com max-height truncador: {inline_style}"
            assert "overflow: hidden" not in inline_style
            assert "text-overflow: clip" not in inline_style
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_brand_mark_geometry_and_nav_rail_no_clipping(qapp):
    """
    2. Valida a geometria vetorial do BrandMark (proporção 1:1, sem distorção),
    sua renderização via grab() e que cabe folgadamente no top_bar da MainWindow e no NavRail.
    """
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Validação do widget vetorial independente BrandMark
        mark = BrandMark(size=76)
        assert mark.width() == 76
        assert mark.height() == 76
        assert mark.sizeHint().width() == 76
        assert mark.sizeHint().height() == 76

        pix = mark.grab()
        assert isinstance(pix, QPixmap)
        assert not pix.isNull(), "Grab do BrandMark retornou QPixmap nulo"
        assert pix.width() > 0
        assert pix.height() > 0

        # Validação da geometria no top_bar da janela principal
        assert hasattr(win, "top_bar"), "MainWindow não possui top_bar"
        logo_mark = win.top_bar.logo
        assert logo_mark.width() == 32
        assert logo_mark.height() == 32

        # Validação do NavRail isolado
        rail = NavRail()
        try:
            assert rail.brand_btn.height() >= 54
            assert rail.logo_mark.height() == 32
            assert rail.logo_mark.height() < rail.brand_btn.height()
        finally:
            rail.close()
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_drawers_no_unscoped_stylesheet_and_combobox_visible(qapp):
    """
    3. Valida que os containers e áreas de rolagem das gavetas não possuem regras de
    stylesheet genéricas/não-escopadas que quebrem os filhos (como QComboBox),
    e verifica os seletores e comportamento interativo do OCROptionsWidget.
    """
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Abre a gaveta de OCR
        win.drawer_manager.open_tool("ocr")
        qapp.processEvents()

        # Validação de ausência de stylesheet não escopado ("background: transparent; border: none;")
        assert win.drawer_manager.details.scroll_area.styleSheet() == "", (
            "scroll_area de details possui stylesheet inline não escopado"
        )
        assert win.drawer_manager.details.options_container.styleSheet() == "", (
            "options_container de details possui stylesheet inline não escopado"
        )

        catalogue_scroll = win.drawer_manager.catalogue.findChild(QScrollArea, "CatalogueScrollArea")
        assert catalogue_scroll is not None, "CatalogueScrollArea não encontrado"
        assert catalogue_scroll.styleSheet() == "", (
            "CatalogueScrollArea possui stylesheet inline não escopado"
        )

        # Obtenção do OCROptionsWidget
        ocr_widget = win.drawer_manager.details.options_widget
        assert isinstance(ocr_widget, OCROptionsWidget), "options_widget não é OCROptionsWidget"

        # Verificação dos componentes e controles de seleção
        assert hasattr(ocr_widget, "combo_mode")
        assert hasattr(ocr_widget, "combo_lang")
        assert hasattr(ocr_widget, "combo_existing_text")
        assert hasattr(ocr_widget, "combo_accel")
        assert hasattr(ocr_widget, "seg_mode")

        assert isinstance(ocr_widget.combo_lang, QComboBox)
        assert not ocr_widget.combo_lang.isHidden(), "combo_lang está oculto"
        assert ocr_widget.combo_lang.isVisible(), "combo_lang não está visível"

        assert not ocr_widget.seg_mode.isHidden(), "seg_mode está oculto"
        assert ocr_widget.seg_mode.isVisible(), "seg_mode não está visível"

        assert ocr_widget.combo_mode.count() == 3
        assert ocr_widget.combo_lang.count() == 2

        # Verificação da interatividade: alternância entre Rápido e Híbrido IA
        # Padrão: Híbrido IA (índice 0)
        assert ocr_widget.chk_handwriting.isEnabled()
        assert ocr_widget.combo_accel.isEnabled()

        # Seleciona modo Rápido (índice 1)
        ocr_widget.combo_mode.setCurrentIndex(1)
        qapp.processEvents()
        assert not ocr_widget.chk_handwriting.isEnabled(), (
            "chk_handwriting deveria estar desabilitado no modo Rápido"
        )
        assert not ocr_widget.combo_accel.isEnabled(), (
            "combo_accel deveria estar desabilitado no modo Rápido"
        )

        # Retorna para Híbrido IA (índice 0)
        ocr_widget.combo_mode.setCurrentIndex(0)
        qapp.processEvents()
        assert ocr_widget.chk_handwriting.isEnabled(), (
            "chk_handwriting deveria estar habilitado no modo Híbrido IA"
        )
        assert ocr_widget.combo_accel.isEnabled(), (
            "combo_accel deveria estar habilitado no modo Híbrido IA"
        )
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_pdf_structural_rendering_and_info(tmp_path, qapp):
    """
    4. Valida a criação de um PDF simples de 1 página e a extração estrutural
    e renderização em QImage via PDFStructuralEngine.
    """
    test_pdf_file = tmp_path / "teste_estrutural.pdf"

    # Criação do PDF de teste com 1 página A4
    doc = fitz.open()
    page = doc.new_page(width=595.0, height=842.0)
    page.insert_text((72, 72), "AuditPDF - Teste de Renderização Estrutural", fontsize=14)
    doc.save(str(test_pdf_file))
    doc.close()

    assert test_pdf_file.exists()

    # Validação do get_document_info
    info = PDFStructuralEngine.get_document_info(str(test_pdf_file))
    assert info["page_count"] == 1
    assert info["file_name"] == "teste_estrutural.pdf"
    assert info["file_size_bytes"] > 0
    assert not info["is_encrypted"]

    # Validação da renderização de miniatura QImage (72 DPI)
    thumb_img = PDFStructuralEngine.render_thumbnail_qimage(str(test_pdf_file), 1)
    assert isinstance(thumb_img, QImage)
    assert not thumb_img.isNull(), "Miniatura QImage retornou nula"
    assert thumb_img.width() > 0
    assert thumb_img.height() > 0

    # Validação da renderização de página inteira QImage (zoom=1.0)
    page_img = PDFStructuralEngine.render_page_qimage(str(test_pdf_file), 1, zoom=1.0)
    assert isinstance(page_img, QImage)
    assert not page_img.isNull(), "Página QImage retornou nula"
    assert page_img.width() > 0
    assert page_img.height() > 0

    # Proporções e dimensões coerentes
    assert page_img.width() >= thumb_img.width()
    assert page_img.height() >= thumb_img.height()


def test_empty_stage_no_logo_overlap_and_no_inst_label(qapp):
    """
    5. Valida a geometria do EmptyStage na arquitetura modular Bento:
    nenhum QLabel com 'EmptyStageInst' ou texto institucional CGM indevido no palco,
    e presença do DropzoneCard e HistorySectionCard.
    """
    initialize_database()
    seed_database()
    load_cgm_fonts()
    qapp.setStyleSheet(load_stylesheet())

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Verifica que nenhum QLabel dentro de empty_stage possui EmptyStageInst
        empty_labels = win.center_workspace.empty_stage.findChildren(QLabel)
        for lbl in empty_labels:
            assert lbl.objectName() != "EmptyStageInst", f"Label EmptyStageInst encontrado indevidamente: {lbl}"

        dropzone = win.center_workspace.dropzone_card
        history = win.center_workspace.history_card
        assert dropzone.isVisible()
        assert not history.isVisible()
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_tool_output_path_selector_and_resolution(tmp_path, monkeypatch, qapp):
    """
    6. Valida o seletor de local de salvamento nas gavetas de ferramentas (OCR, Tabelas, IA)
    com auto-extensão em QFileDialog e a resolução de caminhos em MainWindow._resolve_output_path.
    """
    initialize_database()
    seed_database()

    orig_ws = settings.workspace_dir
    win = MainWindow()
    try:
        tool_cases = [
            (OCROptionsWidget, ".pdf"),
            (TablesOptionsWidget, ".xlsx"),
            (AIOptionsWidget, ".md"),
        ]

        for widget_cls, ext in tool_cases:
            widget = widget_cls()

            # Presença dos componentes de seleção de saída
            assert hasattr(widget, "output_path_edit"), f"{widget_cls.__name__} não possui output_path_edit"
            assert hasattr(widget, "btn_browse_output"), f"{widget_cls.__name__} não possui btn_browse_output"
            assert isinstance(widget.output_path_edit, QLineEdit)
            assert isinstance(widget.btn_browse_output, QPushButton)

            # Preenchimento manual reflete em get_options()
            test_target = str(tmp_path / f"saida_manual{ext}")
            widget.output_path_edit.setText(test_target)
            opts = widget.get_options()
            assert opts.get("output_path") == test_target, (
                f"get_options() não refletiu output_path em {widget_cls.__name__}"
            )

            # reset_options() limpa o campo
            widget.reset_options()
            assert widget.output_path_edit.text() == ""
            assert widget.get_options().get("output_path") == ""

            # Simulação de QFileDialog retornando caminho sem extensão
            raw_path_no_ext = str(tmp_path / "meu_relatorio")
            monkeypatch.setattr(
                QFileDialog,
                "getSaveFileName",
                lambda *args, **kwargs: (raw_path_no_ext, "Filtro (*.*)")
            )
            widget.btn_browse_output.click()
            qapp.processEvents()

            expected_path = f"{raw_path_no_ext}{ext}"
            assert widget.output_path_edit.text() == expected_path, (
                f"Extensão automática {ext} não foi adicionada em {widget_cls.__name__}"
            )

        # Validação do método MainWindow._resolve_output_path
        # Caso 1: Caminho de arquivo explícito
        custom_out = str(tmp_path / "saida_custom.pdf")
        res1 = win._resolve_output_path({"output_path": custom_out}, "padrao.pdf", ".pdf")
        assert res1 == custom_out

        # Caso 2: Diretório de destino
        res2 = win._resolve_output_path({"output_path": str(tmp_path)}, "padrao.pdf", ".pdf")
        assert res2 == str(tmp_path / "padrao.pdf")

        # Caso 3: Arquivo informado sem a extensão necessária
        no_ext_out = str(tmp_path / "saida_sem_extensao")
        res3 = win._resolve_output_path({"output_path": no_ext_out}, "padrao.pdf", ".pdf")
        assert res3 == f"{no_ext_out}.pdf"

        # Caso 4: Padrão quando output_path vazio (usa pasta do current_file_path)
        win.current_file_path = str(tmp_path / "processo_base.pdf")
        res4 = win._resolve_output_path({}, "padrao.pdf", ".pdf")
        assert res4 == str(tmp_path / "padrao.pdf")

    finally:
        settings.workspace_dir = orig_ws
        settings.save()
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_library_sidebar_remove_file(tmp_path, qapp):
    """
    7. Valida a remoção de processos da biblioteca lateral com botão individual,
    remoção de settings.recent_files e retorno automático ao EmptyStage se o arquivo
    removido for o documento ativo.
    """
    initialize_database()
    seed_database()

    # Criação de 2 PDFs sintéticos para os testes
    f1 = tmp_path / "proc1.pdf"
    doc1 = fitz.open()
    p1 = doc1.new_page(width=595, height=842)
    p1.insert_text((50, 50), "Conteúdo Processo 1")
    doc1.save(str(f1))
    doc1.close()

    f2 = tmp_path / "proc2.pdf"
    doc2 = fitz.open()
    p2 = doc2.new_page(width=595, height=842)
    p2.insert_text((50, 50), "Conteúdo Processo 2")
    doc2.save(str(f2))
    doc2.close()

    orig_recent = list(settings.recent_files)
    settings.recent_files = []
    settings.save()

    # Validação do componente isolado LibrarySidebar
    sidebar = LibrarySidebar()
    try:
        sidebar.add_active_file(str(f1), 1)
        sidebar.add_active_file(str(f2), 1)
        assert sidebar.file_list.count() == 2

        resolved_f1 = str(f1.resolve())
        resolved_f2 = str(f2.resolve())

        items_paths = [
            sidebar.file_list.item(i).data(Qt.UserRole)
            for i in range(sidebar.file_list.count())
        ]
        assert resolved_f1 in items_paths
        assert resolved_f2 in items_paths

        # Cada item possui o botão .FileItemRemoveBtn
        for i in range(sidebar.file_list.count()):
            item = sidebar.file_list.item(i)
            item_widget = sidebar.file_list.itemWidget(item)
            assert item_widget is not None
            btn_del = item_widget.findChild(QPushButton)
            assert btn_del is not None
            assert btn_del.property("class") == "FileItemRemoveBtn"

        sidebar.remove_selected_file()
        assert sidebar.file_list.count() == 1
    finally:
        sidebar.close()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # Carrega os dois processos na MainWindow
        win.load_pdf_file(str(f1))
        qapp.processEvents()
        win.load_pdf_file(str(f2))
        qapp.processEvents()

        # proc2 é o documento ativo atual
        assert win.current_file_path == str(f2)
        assert win.center_workspace.stack.currentIndex() == 1

        # Limpa o documento ativo atual via _clear_current_document
        win._clear_current_document()
        qapp.processEvents()

        # Como proc2 foi fechado, current_file_path deve ser None e voltar ao EmptyStage
        assert win.current_file_path is None
        assert win.center_workspace.stack.currentIndex() == 0

    finally:
        settings.recent_files = orig_recent
        settings.save()
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_tables_page_selection_options_and_execution(tmp_path, qapp, monkeypatch):
    """
    8. Valida o parser e opções de seleção de páginas da ferramenta de extração de tabelas,
    bem como a execução filtrada em MainWindow._run_tables_task processando somente as páginas indicadas.
    """
    initialize_database()
    seed_database()

    # Validações da função parse_page_selection
    assert parse_page_selection("", total_pages=10, current_page=3, page_scope="all") == list(range(1, 11))
    assert parse_page_selection("", total_pages=10, current_page=3, page_scope="current") == [3]
    assert parse_page_selection("1-3, 5, 8-9", total_pages=10, current_page=1, page_scope="custom") == [1, 2, 3, 5, 8, 9]
    assert parse_page_selection("5-3", total_pages=10, current_page=1, page_scope="custom") == [3, 4, 5]
    assert parse_page_selection("abc", total_pages=10, current_page=1, page_scope="custom") == []
    assert parse_page_selection("20-25", total_pages=10, current_page=1, page_scope="custom") == []

    # Validação do widget TablesOptionsWidget
    widget = TablesOptionsWidget()
    assert hasattr(widget, "combo_page_scope")
    assert hasattr(widget, "pages_input")
    assert isinstance(widget.combo_page_scope, QComboBox)
    assert isinstance(widget.pages_input, QLineEdit)

    widget.pages_input.setText("1, 3")
    qapp.processEvents()
    assert widget.combo_page_scope.currentData() == "custom"
    opts = widget.get_options()
    assert opts.get("page_scope") == "custom"
    assert opts.get("page_range") == "1, 3"

    widget.reset_options()
    qapp.processEvents()
    assert widget.combo_page_scope.currentData() == "all"
    assert widget.pages_input.text() == ""

    # Criação do PDF sintético de 3 páginas
    pdf_path = tmp_path / "proc_tabelas_3p.pdf"
    doc = fitz.open()
    for i in range(3):
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 50), f"Relatório Folha {i + 1}")
    doc.save(str(pdf_path))
    doc.close()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()
        win.load_pdf_file(str(pdf_path))
        qapp.processEvents()

        extracted_pages = []

        def mock_extract(page, page_number=1, method="lattice"):
            extracted_pages.append(page_number)
            return []

        monkeypatch.setattr(TableExtractor, "extract_tables", mock_extract)

        info_calls = []
        warning_calls = []
        monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: info_calls.append(args))
        monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warning_calls.append(args))

        # Timer de segurança para evitar modal preso caso ocorra qualquer anormalidade
        orig_exec = ProgressModal.exec
        def safe_exec(modal_self):
            timer = QTimer(modal_self)
            timer.setSingleShot(True)
            timer.timeout.connect(modal_self.reject)
            timer.start(4000)
            try:
                return orig_exec(modal_self)
            finally:
                timer.stop()
        monkeypatch.setattr(ProgressModal, "exec", safe_exec)

        # Executa tarefa com páginas customizadas 1 e 3
        win._run_tables_task({"page_scope": "custom", "page_range": "1, 3", "method": "lattice"})
        qapp.processEvents()
        assert extracted_pages == [1, 3], f"Páginas esperadas [1, 3], executadas: {extracted_pages}"

        # Executa tarefa com página inválida 99 fora do limite de 3 páginas
        warning_calls.clear()
        win._run_tables_task({"page_scope": "custom", "page_range": "99", "method": "lattice"})
        qapp.processEvents()
        assert len(warning_calls) >= 1, "QMessageBox.warning deveria ter sido disparado para página inválida"

    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_searchable_pdf_viewer_selection_copy_and_ctrl_f(tmp_path, qapp):
    """
    9. Valida a criação de PDF pesquisável de 2 páginas, extração estrutural de palavras e busca,
    status 'Pesquisável' no palco central, seleção/cópia de texto na folha A4 e navegação
    bidirecional de ocorrências de pesquisa textual (Ctrl+F).
    """
    initialize_database()
    seed_database()

    # Criação do PDF pesquisável sintético com 2 páginas
    pdf_path = tmp_path / "pesquisavel_2p.pdf"
    doc = fitz.open()

    p1 = doc.new_page(width=595.0, height=842.0)
    p1.insert_text((72, 100), "Auditoria Geral CGM-Rio Processo 2026", fontsize=14)

    p2 = doc.new_page(width=595.0, height=842.0)
    p2.insert_text((72, 100), "Demonstrativo Contabil Liquidação CGM-Rio", fontsize=14)

    doc.save(str(pdf_path))
    doc.close()

    # Validação dos métodos do PDFStructuralEngine
    words_p1 = PDFStructuralEngine.extract_page_words(str(pdf_path), 1)
    assert len(words_p1) >= 4
    p1_texts = [w["text"] for w in words_p1]
    assert any("Auditoria" in t for t in p1_texts)
    assert any("CGM-Rio" in t for t in p1_texts)

    rects_p1 = PDFStructuralEngine.search_page_text(str(pdf_path), 1, "CGM-Rio")
    assert len(rects_p1) >= 1

    doc_matches = PDFStructuralEngine.search_document_text(str(pdf_path), "CGM-Rio")
    assert len(doc_matches) == 2
    assert doc_matches[0]["page_number"] == 1
    assert doc_matches[1]["page_number"] == 2

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()
        win.load_pdf_file(str(pdf_path))
        qapp.processEvents()

        # Status 'Pesquisável' na barra do visualizador
        assert win.stage_viewport.badge_status.text() == "Pesquisável"

        # Validação de seleção e cópia de texto na prancha A4
        selected = win.stage_viewport.a4_viewer.select_all_text()
        assert "Auditoria" in selected
        assert "CGM-Rio" in selected

        copied = win.stage_viewport.a4_viewer.copy_selected_text()
        assert copied == selected
        assert qapp.clipboard().text() == copied

        win.stage_viewport.a4_viewer.clear_selection()
        assert win.stage_viewport.a4_viewer.get_selected_text() == ""

        # Validação da pesquisa interativa (Ctrl+F)
        win.stage_viewport.focus_search_input()
        win.stage_viewport.search_input.setText("CGM-Rio")
        qapp.processEvents()

        assert len(win._pdf_search_matches) == 2
        assert win.stage_viewport.lbl_search_matches.text() == "1 / 2"
        assert len(win.stage_viewport.a4_viewer._search_rects) >= 1

        # Avança para a próxima ocorrência (vai para folha 2)
        win._on_search_next_match()
        qapp.processEvents()
        assert win.current_page_num == 2
        assert win.stage_viewport.lbl_search_matches.text() == "2 / 2"

        # Retorna para a ocorrência anterior (volta para folha 1)
        win._on_search_prev_match()
        qapp.processEvents()
        assert win.current_page_num == 1
        assert win.stage_viewport.lbl_search_matches.text() == "1 / 2"

    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_ocr_and_ai_page_selection_and_partial_export(tmp_path, qapp, monkeypatch):
    """
    10. Valida a seleção de páginas em OCROptionsWidget e AIOptionsWidget,
    a execução parcial/completa do HybridOcrPipeline (export_only_selected_pages=False vs True),
    e a integração das tarefas assíncronas em MainWindow._run_ocr_task e MainWindow._run_ai_task.
    """
    initialize_database()
    seed_database()

    # 1. Validação de OCROptionsWidget
    ocr_widget = OCROptionsWidget()
    assert hasattr(ocr_widget, "combo_page_scope")
    assert hasattr(ocr_widget, "pages_input")
    assert hasattr(ocr_widget, "chk_export_only_selected")

    # Escopo inicial "all" -> pages_input e chk_export desabilitados
    assert ocr_widget.combo_page_scope.currentData() == "all"
    assert not ocr_widget.pages_input.isEnabled()
    assert not ocr_widget.chk_export_only_selected.isEnabled()
    assert not ocr_widget.chk_export_only_selected.isChecked()

    # Mudança para "current" -> chk_export habilitado, pages_input desabilitado
    ocr_widget.combo_page_scope.setCurrentIndex(1)
    qapp.processEvents()
    assert ocr_widget.combo_page_scope.currentData() == "current"
    assert not ocr_widget.pages_input.isEnabled()
    assert ocr_widget.chk_export_only_selected.isEnabled()

    # Mudança para "custom" -> ambos habilitados
    ocr_widget.combo_page_scope.setCurrentIndex(2)
    qapp.processEvents()
    assert ocr_widget.combo_page_scope.currentData() == "custom"
    assert ocr_widget.pages_input.isEnabled()
    assert ocr_widget.chk_export_only_selected.isEnabled()

    # Preenchimento e verificação de get_options()
    ocr_widget.pages_input.setText("1, 3")
    ocr_widget.chk_export_only_selected.setChecked(True)
    opts_ocr = ocr_widget.get_options()
    assert opts_ocr.get("page_scope") == "custom"
    assert opts_ocr.get("page_range") == "1, 3"
    assert opts_ocr.get("export_only_selected_pages") is True

    # Reset restaura o padrão
    ocr_widget.reset_options()
    qapp.processEvents()
    assert ocr_widget.combo_page_scope.currentData() == "all"
    assert ocr_widget.pages_input.text() == ""
    assert not ocr_widget.chk_export_only_selected.isEnabled()
    assert not ocr_widget.chk_export_only_selected.isChecked()

    # 2. Validação de AIOptionsWidget
    ai_widget = AIOptionsWidget()
    assert hasattr(ai_widget, "combo_page_scope")
    assert hasattr(ai_widget, "pages_input")

    assert ai_widget.combo_page_scope.currentData() == "all"
    assert not ai_widget.pages_input.isEnabled()

    # Digitar texto aciona automaticamente scope "custom"
    ai_widget.pages_input.setText("2")
    qapp.processEvents()
    assert ai_widget.combo_page_scope.currentData() == "custom"
    opts_ai = ai_widget.get_options()
    assert opts_ai.get("page_scope") == "custom"
    assert opts_ai.get("page_range") == "2"

    ai_widget.reset_options()
    qapp.processEvents()
    assert ai_widget.combo_page_scope.currentData() == "all"
    assert ai_widget.pages_input.text() == ""

    # 3. Validação do HybridOcrPipeline (processamento seletivo e export_only_selected_pages)
    pdf_3p = tmp_path / "proc_teste_3p.pdf"
    doc_synth = fitz.open()
    for i in range(3):
        p = doc_synth.new_page(width=595, height=842)
        p.insert_text((50, 50), f"Processo Teste Folha {i + 1}")
    doc_synth.save(str(pdf_3p))
    doc_synth.close()

    ocr_processed_pages = []

    def mock_process_single(self, page, page_number, active_vlm, rules_prompt="", worker=None):
        ocr_processed_pages.append(page_number)
        return PageResult(
            page_number=page_number,
            skipped_existing_text=False,
            is_blank=False,
        )

    monkeypatch.setattr(HybridOcrPipeline, "process_single_page", mock_process_single)

    # 3.1 Modo padrão (export_only_selected_pages=False):
    # Em PDF de 3 páginas com pages=[2], gera PDF com 3 páginas e processa apenas a folha 2
    out_pdf1 = tmp_path / "saida_completa_3p.pdf"
    pipeline1 = HybridOcrPipeline(mode="fast", pages=[2], export_only_selected_pages=False)
    res_path1 = pipeline1.run(str(pdf_3p), str(out_pdf1))
    assert Path(res_path1).exists()
    assert ocr_processed_pages == [2], f"Esperado processamento apenas da folha [2], processado: {ocr_processed_pages}"
    with fitz.open(str(out_pdf1)) as doc_res1:
        assert len(doc_res1) == 3, f"Esperado PDF final com 3 páginas, obtido: {len(doc_res1)}"

    # 3.2 Modo somente selecionadas (export_only_selected_pages=True):
    # Em PDF de 3 páginas com pages=[1, 3], gera PDF com 2 páginas e processa apenas as folhas 1 e 3
    ocr_processed_pages.clear()
    out_pdf2 = tmp_path / "saida_filtrada_2p.pdf"
    pipeline2 = HybridOcrPipeline(mode="fast", pages=[1, 3], export_only_selected_pages=True)
    res_path2 = pipeline2.run(str(pdf_3p), str(out_pdf2))
    assert Path(res_path2).exists()
    assert ocr_processed_pages == [1, 3], f"Esperado processamento das folhas [1, 3], processado: {ocr_processed_pages}"
    with fitz.open(str(out_pdf2)) as doc_res2:
        assert len(doc_res2) == 2, f"Esperado PDF final com 2 páginas, obtido: {len(doc_res2)}"

    # 4. Integração com MainWindow._run_ocr_task e MainWindow._run_ai_task
    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()
        win.load_pdf_file(str(pdf_3p))
        qapp.processEvents()

        captured_ocr_kwargs = []

        def mock_generate_searchable_pdf(**kwargs):
            captured_ocr_kwargs.append(kwargs)
            worker = kwargs.get("worker")
            if worker:
                worker.emit_finished(True, kwargs["output_path"])
            return kwargs["output_path"]

        monkeypatch.setattr(OCREngine, "generate_searchable_pdf", mock_generate_searchable_pdf)

        captured_ai_kwargs = []

        def mock_transcribe_document(**kwargs):
            captured_ai_kwargs.append(kwargs)
            out_md_path = Path(kwargs["output_md_path"])
            out_md_path.parent.mkdir(parents=True, exist_ok=True)
            out_md_path.write_text("# Transcricao Mock", encoding="utf-8")
            worker = kwargs.get("worker")
            if worker:
                worker.emit_finished(True, str(out_md_path))

        monkeypatch.setattr(LocalAIEngine, "transcribe_document", mock_transcribe_document)

        # Evita caixas de diálogo modais bloqueantes
        monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
        monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)

        orig_exec = ProgressModal.exec
        def safe_exec(modal_self):
            timer = QTimer(modal_self)
            timer.setSingleShot(True)
            timer.timeout.connect(modal_self.reject)
            timer.start(3000)
            try:
                return orig_exec(modal_self)
            finally:
                timer.stop()
        monkeypatch.setattr(ProgressModal, "exec", safe_exec)

        # 4.1 Execução de _run_ocr_task com page_scope="custom", page_range="1, 3" e export_only_selected_pages=True
        win._run_ocr_task({
            "page_scope": "custom",
            "page_range": "1, 3",
            "export_only_selected_pages": True,
            "mode": "fast",
        })
        qapp.processEvents()
        assert len(captured_ocr_kwargs) == 1
        assert captured_ocr_kwargs[0]["pages"] == [1, 3]
        assert captured_ocr_kwargs[0]["export_only_selected_pages"] is True

        # 4.2 Execução de _run_ai_task com page_scope="custom", page_range="1, 3"
        win._run_ai_task({
            "page_scope": "custom",
            "page_range": "1, 3",
            "custom_prompt": "Extrair dados de teste",
        })
        qapp.processEvents()
        assert len(captured_ai_kwargs) == 1
        assert captured_ai_kwargs[0]["pages"] == [1, 3]
        assert captured_ai_kwargs[0]["custom_prompt"] == "Extrair dados de teste"

    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_nuextract3_ui_controls_settings_migration_and_e2e_wiring(tmp_path, qapp, monkeypatch):
    """
    11. Valida descoberta dinâmica de quaisquer modelos GGUF, seleção sem nomes hardcoded e wiring E2E:
    - TOOLS_CATALOG, EmptyStage e HelpModal exibem VLM local (sem obrigar nomes fixos de modelo);
    - UserSettings.load() resolve automaticamente modelo inexistente para o primeiro modelo descoberto em models/;
    - OCROptionsWidget e AIOptionsWidget possuem AiStatusBox dinâmico, combo_model com nome real e chk_thinking;
    - model_path e thinking_mode são propagados de ponta a ponta para OCR e Transcrição IA.
    """
    import json
    from src.config.settings import UserSettings
    from src.ui.components.help_modal import HelpModal

    initialize_database()
    seed_database()

    # Cria diretório models/ isolado com dois modelos arbitrários válidos (GGUF)
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    m1 = models_dir / "AlphaVLM-Q5_K_M.gguf"
    p1 = models_dir / "AlphaVLM-Q5_K_M-mmproj.gguf"
    m2 = models_dir / "BetaVision-Q8_0.gguf"
    p2 = models_dir / "BetaVision-Q8_0-mmproj.gguf"
    for f in (m1, p1, m2, p2):
        f.write_bytes(b"GGUF\x00\x00\x00\x00")

    monkeypatch.setattr("src.config.constants.BASE_DIR", tmp_path)
    monkeypatch.setattr("src.config.constants.MODELS_DIR", models_dir)

    # 1. Migração automática de settings.json com modelo ausente para o primeiro descoberto
    fake_settings_file = tmp_path / "legacy_settings.json"
    fake_settings_file.write_text(
        json.dumps({
            "selected_model_path": "models/modelo_inexistente.gguf",
            "vlm_model_variant": "Antigo",
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr("src.config.settings.SETTINGS_PATH", fake_settings_file)
    migrated = UserSettings.load()
    assert migrated.selected_model_path == "models/AlphaVLM-Q5_K_M.gguf"
    assert migrated.vlm_model_variant == "AlphaVLM-Q5_K_M"
    saved_disk = json.loads(fake_settings_file.read_text(encoding="utf-8"))
    assert saved_disk["selected_model_path"] == "models/AlphaVLM-Q5_K_M.gguf"

    # 2. Catálogo utiliza termo genérico VLM e HelpModal menciona VLM local
    assert "VLM" in TOOLS_CATALOG["ocr"]["desc"]
    assert "VLM" in TOOLS_CATALOG["local-ai"]["desc"]

    help_dlg = HelpModal()
    try:
        sub_labels = [lbl.text() for lbl in help_dlg.findChildren(QLabel)]
        assert any("VLM" in t for t in sub_labels)
    finally:
        help_dlg.close()

    # 3. Verificação visual e funcional em OCROptionsWidget e AIOptionsWidget
    orig_model = settings.selected_model_path
    orig_variant = settings.vlm_model_variant
    settings.selected_model_path = "models/AlphaVLM-Q5_K_M.gguf"
    settings.vlm_model_variant = "AlphaVLM-Q5_K_M"

    pdf_test = tmp_path / "doc_e2e_vlm.pdf"
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((50, 50), "Processo CGM-Rio Teste E2E VLM")
    doc.save(str(pdf_test))
    doc.close()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()
        win.load_pdf_file(str(pdf_test))
        qapp.processEvents()

        # Abre OCR Inteligente
        win.drawer_manager.open_tool("ocr")
        qapp.processEvents()
        ocr_w = win.drawer_manager.details.options_widget
        assert isinstance(ocr_w, OCROptionsWidget)
        assert hasattr(ocr_w, "lbl_status")
        assert hasattr(ocr_w, "combo_model")
        assert hasattr(ocr_w, "chk_thinking")
        assert "AlphaVLM-Q5_K_M" in ocr_w.lbl_status.text()
        assert ocr_w.combo_model.currentData() == "models/AlphaVLM-Q5_K_M.gguf"
        assert ocr_w.chk_thinking.isVisible()

        captured_ocr_calls = []

        def mock_gen_pdf(**kwargs):
            captured_ocr_calls.append(kwargs)
            w = kwargs.get("worker")
            if w:
                w.emit_finished(True, kwargs["output_path"])
            return kwargs["output_path"]

        monkeypatch.setattr(OCREngine, "generate_searchable_pdf", mock_gen_pdf)
        monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
        monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)

        orig_exec = ProgressModal.exec
        def safe_exec(modal_self):
            timer = QTimer(modal_self)
            timer.setSingleShot(True)
            timer.timeout.connect(modal_self.reject)
            timer.start(3000)
            try:
                return orig_exec(modal_self)
            finally:
                timer.stop()
        monkeypatch.setattr(ProgressModal, "exec", safe_exec)

        # Submete OCR Híbrido com AlphaVLM (thinking_mode=True)
        ocr_w.chk_thinking.setChecked(True)
        qapp.processEvents()
        win._run_ocr_task(ocr_w.get_options())
        qapp.processEvents()
        assert len(captured_ocr_calls) == 1
        assert captured_ocr_calls[0]["model_path"] == "models/AlphaVLM-Q5_K_M.gguf"
        assert captured_ocr_calls[0]["thinking_mode"] is True

        # Troca ao vivo para BetaVision-Q8_0 (thinking_mode=False) e submete novamente
        ocr_w.combo_model.setCurrentIndex(1)
        ocr_w.chk_thinking.setChecked(False)
        qapp.processEvents()
        assert "BetaVision-Q8_0" in ocr_w.lbl_status.text()
        opts_ocr = ocr_w.get_options()
        assert opts_ocr["model_path"] == "models/BetaVision-Q8_0.gguf"
        assert opts_ocr["thinking_mode"] is False

        win._run_ocr_task(opts_ocr)
        qapp.processEvents()
        assert len(captured_ocr_calls) == 2
        assert captured_ocr_calls[1]["model_path"] == "models/BetaVision-Q8_0.gguf"
        assert captured_ocr_calls[1]["thinking_mode"] is False

        # Abre Transcrição com IA
        win.drawer_manager.open_tool("local-ai")
        qapp.processEvents()
        ai_w = win.drawer_manager.details.options_widget
        assert isinstance(ai_w, AIOptionsWidget)
        assert hasattr(ai_w, "lbl_status")
        assert hasattr(ai_w, "combo_model")
        assert hasattr(ai_w, "chk_thinking")
        assert ai_w.chk_thinking.isVisible()

        # chk_thinking deve estar no topo (acima do editor de prompt customizado)
        chk_y = ai_w.chk_thinking.mapTo(ai_w, ai_w.chk_thinking.rect().topLeft()).y()
        prompt_y = ai_w.prompt_edit.mapTo(ai_w, ai_w.prompt_edit.rect().topLeft()).y()
        assert chk_y < prompt_y, f"chk_thinking ({chk_y}) deveria estar acima de prompt_edit ({prompt_y})"

        ai_w.reset_options()
        qapp.processEvents()
        assert "AlphaVLM-Q5_K_M" in ai_w.lbl_status.text()
        opts_ai = ai_w.get_options()
        assert opts_ai["model_path"] == "models/AlphaVLM-Q5_K_M.gguf"
        assert opts_ai["thinking_mode"] is False
    finally:
        settings.selected_model_path = orig_model
        settings.vlm_model_variant = orig_variant
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_stage_viewport_top_bar_and_dropzone_layout(qapp):
    """
    12. Valida o palco central e barra superior da MainWindow no Layout Bento:
    - AppTopBar possui input de busca com atalho Ctrl+K e pílula de telemetria;
    - EmptyStage possui DropzoneBox responsivo com botões de ação e altura mínima >= 180px;
    - StageViewport isolado mantém compatibilidade funcional.
    """
    initialize_database()
    seed_database()
    load_cgm_fonts()
    qapp.setStyleSheet(load_stylesheet())

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # 1. TopBar na MainWindow
        top_bar = win.top_bar
        assert top_bar.objectName() == "AppTopBar"
        search_input = top_bar.search_input
        assert search_input.objectName() == "TopBarSearchInput"
        assert search_input.isClearButtonEnabled()

        # 2. EmptyStage e Dropzone na MainWindow
        dropzone = win.center_workspace.dropzone_box
        assert dropzone is not None
        assert dropzone.minimumHeight() >= 180

        btn_files = win.center_workspace.btn_select_files
        btn_folder = win.center_workspace.btn_select_folder
        assert "Selecionar Arquivos" in btn_files.text()
        assert "Processar Pasta Inteira" in btn_folder.text()

        # 3. StageViewport isolado
        stage = StageViewport()
        try:
            assert stage.top_bar.objectName() == "TopSearchBar"
            assert stage.top_bar.minimumHeight() >= 50
        finally:
            stage.close()
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_topbar_and_institutional_footer(qapp):
    """
    Valida a instanciação, hierarquia de widgets, sinais e atualização de RAM
    da AppTopBar e do InstitutionalFooter (Etapa 2 - Layout Bento).
    """
    from src.ui.components.top_bar import AppTopBar
    from src.ui.components.footer import InstitutionalFooter
    from src.config.constants import APP_VERSION

    # 1. Teste do InstitutionalFooter
    footer = InstitutionalFooter()
    assert footer.objectName() == "InstitutionalFooter"
    assert "CGM-Rio" in footer.left_label.text()
    assert "SUBAC" in footer.left_label.text()
    assert footer.right_label.text() == "AuditPDF • Processamento 100% Offline"

    # 2. Teste da AppTopBar
    topbar = AppTopBar()
    assert topbar.objectName() == "AppTopBar"
    assert topbar.search_input.objectName() == "TopBarSearchInput"
    assert topbar.telemetry_pill.objectName() == "TopBarTelemetryPill"
    assert topbar.btn_open.objectName() == "BtnTopBarOpenProcess"
    assert topbar.btn_open.property("variant") == "primary"

    # Teste de sinais
    opened = []
    topbar.open_file_requested.connect(lambda: opened.append(True))
    topbar.btn_open.click()
    assert len(opened) == 1

    changed = []
    topbar.search_changed.connect(changed.append)
    topbar.search_input.setText("SEI-040001/2026")
    assert "SEI-040001/2026" in changed

    submitted = []
    topbar.search_submitted.connect(submitted.append)
    topbar.search_input.returnPressed.emit()
    assert "SEI-040001/2026" in submitted

    # Teste do método update_ram
    topbar.update_ram(450)
    assert topbar.ram_label.text() == "RAM: 450 MB"
    assert topbar.ram_bar.value() == 450
    assert topbar.ram_bar.property("ramState") == "normal"

    topbar.update_ram(1600)
    assert topbar.ram_label.text() == "RAM: 1600 MB"
    assert topbar.ram_bar.value() == 1600
    assert topbar.ram_bar.property("ramState") == "warn"

    topbar.update_ram(1950)
    assert topbar.ram_label.text() == "RAM: 1950 MB"
    assert topbar.ram_bar.value() == 1950
    assert topbar.ram_bar.property("ramState") == "danger"

    footer.close()
    topbar.close()


def test_left_sidebar_navigation_and_engine_health(qapp):
    """
    Valida a nova Sidebar Esquerda (LeftSidebar) da Etapa 3:
    1. Instanciação e largura fixa (220px-240px).
    2. Alternância exclusiva de botões via QButtonGroup e emissão de view_changed.
    3. Badges numéricos para biblioteca e fila de execução.
    4. Card de saúde dos motores (EngineHealthCard) e método refresh_engine_status.
    """
    from unittest.mock import patch
    from src.ui.components.left_sidebar import LeftSidebar

    sidebar = LeftSidebar()
    try:
        assert sidebar.objectName() == "LeftSidebar"
        assert 220 <= sidebar.width() <= 240

        # 1. Validação dos botões e exclusividade inicial
        assert sidebar.btn_home.isChecked()
        assert not sidebar.btn_library.isChecked()
        assert not sidebar.btn_queue.isChecked()
        assert not sidebar.btn_settings.isChecked()
        assert not sidebar.btn_guidelines.isChecked()

        # 2. Emissão de sinais e alternância de visualizações
        views_emitted = []
        sidebar.view_changed.connect(views_emitted.append)

        # Clique no botão da biblioteca
        sidebar.btn_library.click()
        assert sidebar.btn_library.isChecked()
        assert not sidebar.btn_home.isChecked()
        assert views_emitted == ["library"]

        # Clique no botão da fila
        sidebar.btn_queue.click()
        assert sidebar.btn_queue.isChecked()
        assert not sidebar.btn_library.isChecked()
        assert views_emitted == ["library", "queue"]

        # Alternância via set_active_view
        sidebar.set_active_view("settings")
        assert sidebar.btn_settings.isChecked()
        assert not sidebar.btn_queue.isChecked()
        assert views_emitted == ["library", "queue", "settings"]

        sidebar.set_active_view("guidelines")
        assert sidebar.btn_guidelines.isChecked()
        assert views_emitted[-1] == "guidelines"

        sidebar.set_active_view("home")
        assert sidebar.btn_home.isChecked()
        assert views_emitted[-1] == "home"

        # 3. Badges numéricos
        sidebar.set_library_count(142)
        assert sidebar.lbl_lib_badge.text() == "142"

        sidebar.set_queue_count(3)
        assert sidebar.lbl_queue_badge.text() == "3"

        # 4. EngineHealthCard e refresh_engine_status
        assert sidebar.engine_card.objectName() == "EngineHealthCard"
        assert sidebar.lbl_engine_title.text() == "Verificação dos Motores"

        sidebar.refresh_engine_status()
        assert "●" in sidebar.lbl_tess_status.text()
        assert "●" in sidebar.lbl_vlm_status.text()
        assert "GB RAM" in sidebar.lbl_mem_status.text()

        # Validação com motores mockados para garantir branch warn/ok
        with patch("src.ui.components.left_sidebar.resolve_tesseract_cmd", return_value=None), \
             patch("src.ui.components.left_sidebar.get_available_vlm_models", return_value=[]):
            sidebar.refresh_engine_status()
            assert sidebar.lbl_tess_status.text() == "● Indisponível"
            assert sidebar.lbl_tess_status.property("status") == "warn"
            assert sidebar.lbl_vlm_status.text() == "● Indisponível"
            assert sidebar.lbl_vlm_status.property("status") == "warn"

    finally:
        sidebar.close()


def test_center_workspace_and_history_table(qapp):
    """
    Valida a nova Área Central Modular Bento (Etapa 4):
    1. Instanciação do CenterWorkspace, DropzoneCard, DropzoneBox e HistorySectionCard.
    2. Sinais de seleção e drag-and-drop da DropzoneBox.
    3. Carregamento do histórico a partir do SQLite, filtragem por abas e EmptyState.
    4. Alternância entre EmptyStage e ViewerStage, paginação, zoom e fechar documento.
    5. Métodos do repositório get_recent_sessions e get_session_metrics.
    """
    from src.db.repository import create_session, get_recent_sessions, get_session_metrics
    from src.ui.components.center_workspace import CenterWorkspace
    from src.ui.components.history_table import HistorySectionCard, HistoryTableWidget

    initialize_database()

    # 1. Teste dos métodos de leitura de sessões no repositório
    sid = create_session(
        file_path="SEI-050012/2026_Contrato_Merenda.pdf",
        original_hash="sha256_mock_hash_123",
        page_count=142,
        file_size_bytes=19293798,  # ~18.4 MB
    )
    assert sid > 0

    recent = get_recent_sessions(limit=10)
    assert len(recent) >= 1
    assert any(s["id"] == sid for s in recent)

    metrics = get_session_metrics()
    assert metrics["session_count"] >= 1
    assert metrics["total_pages"] >= 142

    # 2. Instanciação e hierarquia visual do CenterWorkspace
    workspace = CenterWorkspace()
    try:
        workspace.show()
        qapp.processEvents()

        assert workspace.objectName() == "CenterWorkspace"
        assert workspace.stack.count() == 3  # EmptyStage, ViewerStage, SettingsWorkspace
        assert workspace.stack.currentIndex() == 0  # Inicia no EmptyStage

        # DropzoneCard e DropzoneBox
        assert workspace.dropzone_card.objectName() == "DropzoneCard"
        assert workspace.dropzone_box.objectName() == "DropzoneBox"
        assert "Arraste autos" in workspace.dropzone_box.lbl_title.text()
        assert "Selecionar Arquivos" in workspace.btn_select_files.text()
        assert "Processar Pasta Inteira" in workspace.btn_select_folder.text()

        # 3. Sinais da DropzoneBox
        captured_files = []
        captured_folders = []
        workspace.file_selected.connect(captured_files.append)
        workspace.folder_selected.connect(captured_folders.append)

        # Emissão direta do sinal de arquivo
        workspace.dropzone_box.file_selected.emit("teste_processo.pdf")
        assert "teste_processo.pdf" in captured_files

        # Emissão do sinal de pasta
        workspace.dropzone_box.folder_selected.emit("C:/Processos/Lote_2026")
        assert "C:/Processos/Lote_2026" in captured_folders

        # 4. HistorySectionCard e Tabela de Histórico
        history = workspace.history_card
        assert isinstance(history, HistorySectionCard)
        assert history.objectName() == "CardHistorySection"
        assert isinstance(history.table, HistoryTableWidget)

        # Atualiza histórico e verifica preenchimento
        history.refresh_history()
        qapp.processEvents()

        assert history.stack.currentIndex() == 0  # Tabela visível
        assert history.table.rowCount() >= 1

        # Verifica dados da linha correspondente ao sid
        row_idx = 0
        file_path_in_row = history.table.get_row_file_path(row_idx)
        assert "SEI-050012/2026_Contrato_Merenda.pdf" in file_path_in_row
        assert "142 pgs" in history.table.item(row_idx, HistoryTableWidget.COL_PAGES).text()
        assert "MB" in history.table.item(row_idx, HistoryTableWidget.COL_SIZE).text()

        # Testa clique em "Visualizar" da tabela
        viewed_docs = []
        history.view_document_requested.connect(viewed_docs.append)
        actions_cell = history.table.cellWidget(row_idx, HistoryTableWidget.COL_ACTIONS)
        assert actions_cell is not None
        btn_view = actions_cell.findChildren(QPushButton)[0]
        btn_view.click()
        assert len(viewed_docs) == 1
        assert "SEI-050012/2026_Contrato_Merenda.pdf" in viewed_docs[0]

        # Testa abas de filtro
        assert "Todos" in history.tab_todos.text()
        assert "Concluídos" in history.tab_concluidos.text()

        history.tab_alertas.click()
        qapp.processEvents()
        # Não há alertas cadastrados, linha deve ficar oculta
        assert history.table.isRowHidden(row_idx)

        history.tab_todos.click()
        qapp.processEvents()
        assert not history.table.isRowHidden(row_idx)

        # Testa EmptyState ao esvaziar sessões
        history.set_sessions([])
        qapp.processEvents()
        assert history.stack.currentIndex() == 1  # EmptyState
        assert "Nenhum documento processado ainda." in history.empty_state.findChild(QLabel, "HistoryEmptyTitle").text()

        # 5. Alternância para ViewerStage
        pages_emitted = []
        workspace.page_changed.connect(pages_emitted.append)

        workspace.show_document("SEI-050012/2026_Contrato_Merenda.pdf", 142, initial_page=1)
        qapp.processEvents()

        assert workspace.stack.currentIndex() == 1  # ViewerStage
        assert workspace.current_file_path == "SEI-050012/2026_Contrato_Merenda.pdf"
        assert workspace.total_pages == 142
        assert workspace.current_page == 1
        assert workspace.lbl_page_counter.text() == "1 / 142"

        # Paginação
        workspace.btn_next_page.click()
        qapp.processEvents()
        assert workspace.current_page == 2
        assert workspace.lbl_page_counter.text() == "2 / 142"
        assert 2 in pages_emitted

        workspace.btn_prev_page.click()
        qapp.processEvents()
        assert workspace.current_page == 1
        assert workspace.lbl_page_counter.text() == "1 / 142"

        # Zoom
        initial_zoom = workspace.lbl_zoom.text()
        workspace.btn_zoom_in.click()
        qapp.processEvents()
        assert workspace.lbl_zoom.text() != initial_zoom
        assert "Zoom:" in workspace.lbl_status_zoom.text()

        workspace.btn_zoom_reset.click()
        qapp.processEvents()
        assert workspace.lbl_zoom.text() == "100%"

        # Alternância entre Folha A4 e Grid
        assert workspace.stage_content_stack.currentIndex() == 0  # A4
        workspace.btn_view_mode.click()
        qapp.processEvents()
        assert workspace.stage_content_stack.currentIndex() == 1  # Grid
        assert "Ver Folha A4" in workspace.btn_view_mode.text()

        workspace.btn_view_mode.click()
        qapp.processEvents()
        assert workspace.stage_content_stack.currentIndex() == 0  # A4
        assert "Ver Grid" in workspace.btn_view_mode.text()

        # Barra de status inferior
        assert workspace.viewer_status_bar.objectName() == "ViewerStatusBar"
        assert "300 DPI" in workspace.lbl_status_spec.text()
        assert "GlyphLessFont" in workspace.lbl_status_spec.text()

        # Fechar documento e retornar ao EmptyStage
        closed = []
        workspace.close_document_requested.connect(lambda: closed.append(True))
        workspace.btn_close_doc.click()
        qapp.processEvents()

        assert len(closed) == 1
        assert workspace.stack.currentIndex() == 0  # Voltou ao EmptyStage
        assert workspace.current_file_path is None

    finally:
        workspace.close()


def test_bento_right_drawer_and_session_metrics(qapp):
    """
    Valida a integração da Sidebar Direita (DrawerManager):
    1. Presença das 4 ferramentas oficiais no catálogo com ToolItemWidget.
    2. refresh_session_metrics() atualizando os labels numéricos a partir do repositório SQLite.
    3. Abertura de ferramenta com troca suave para a página 1 (details) e retorno à página 0 (catalogue)
       tanto pelo botão Voltar quanto pelo botão Cancelar do rodapé.
    4. Estado de bloqueio durante processamento (set_executing_state).
    """
    from src.db.repository import create_session, get_session_metrics
    from src.ui.drawers.drawer_manager import DrawerManager

    initialize_database()

    # Cria sessão para garantir métricas reais no banco
    sid = create_session(
        file_path="SEI-050012/2026_Contrato_Merenda_Audit.pdf",
        original_hash="sha256_drawer_metric_hash_456",
        page_count=88,
        file_size_bytes=4500000,
    )
    assert sid > 0

    drawer = DrawerManager()
    try:
        drawer.show()
        qapp.processEvents()

        # 1. As 4 ferramentas no catálogo
        tool_widgets = drawer.catalogue.tool_widgets
        assert len(tool_widgets) == 4
        expected_ids = ["ocr", "local-ai", "tables", "auditner"]
        assert [w.tool_id for w in tool_widgets] == expected_ids

        # Verifica SectionHeadline e card inferior de Resumo
        assert drawer.catalogue.headline is not None
        assert drawer.catalogue.summary_box is not None
        assert drawer.catalogue.summary_box.objectName() == "AuditSummaryBox"

        # 2. refresh_session_metrics() atualizando os contadores
        metrics = get_session_metrics()
        drawer.refresh_session_metrics()
        qapp.processEvents()

        expected_docs_str = f"{metrics['documents_count']:,}".replace(",", ".")
        expected_pages_str = f"{metrics['pages_count']:,}".replace(",", ".")
        assert drawer.catalogue.lbl_docs_value.text() == expected_docs_str
        assert drawer.catalogue.lbl_pages_value.text() == expected_pages_str

        # 3. Abertura de ferramenta e navegação entre páginas 0 e 1
        assert drawer.stack.currentIndex() == 0

        # Clica no primeiro card (OCR)
        tool_widgets[0].clicked.emit("ocr")
        qapp.processEvents()

        assert drawer.stack.currentIndex() == 1
        assert drawer.details.current_tool_id == "ocr"
        assert drawer.details.btn_execute.objectName() == "BtnDrawerExecute"
        assert drawer.details.btn_cancel.objectName() == "BtnDrawerCancel"
        assert drawer.details.btn_back.objectName() == "BtnDrawerBack"

        # Retorna via botão Voltar do topo
        drawer.details.btn_back.click()
        qapp.processEvents()
        assert drawer.stack.currentIndex() == 0

        # Abre outra ferramenta (local-ai) e retorna via botão Cancelar do rodapé
        drawer.open_tool("local-ai")
        qapp.processEvents()
        assert drawer.stack.currentIndex() == 1
        assert drawer.details.current_tool_id == "local-ai"

        drawer.details.btn_cancel.click()
        qapp.processEvents()
        assert drawer.stack.currentIndex() == 0

        # 4. Validação de set_executing_state
        drawer.open_tool("tables")
        qapp.processEvents()
        drawer.set_executing_state(True)
        assert not drawer.details.btn_execute.isEnabled()
        assert not drawer.details.btn_cancel.isEnabled()
        assert not drawer.details.btn_reset.isEnabled()

        drawer.set_executing_state(False)
        assert drawer.details.btn_execute.isEnabled()
        assert drawer.details.btn_cancel.isEnabled()
        assert drawer.details.btn_reset.isEnabled()

    finally:
        drawer.close()


def test_bento_main_window_integration(tmp_path, qapp):
    """
    17. Valida a integração completa da nova MainWindow (Etapa 6 - Layout Bento):
    - Instanciação e presença de top_bar, left_sidebar, center_workspace, drawer_manager, footer;
    - Transição de estado ao carregar e fechar arquivo PDF;
    - Integração de busca global e atalhos de teclado.
    """
    initialize_database()
    seed_database()

    # Criação de PDF de teste com 2 páginas
    test_pdf = tmp_path / "bento_integration_test.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((50, 50), "Tribunal de Contas e Controladoria CGM-Rio 2026")
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((50, 50), "Despesa Liquidada e Nota de Empenho CGM-Rio")
    doc.save(str(test_pdf))
    doc.close()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # 1. Presença e configuração dos 5 componentes modulares
        assert hasattr(win, "top_bar") and win.top_bar.objectName() == "AppTopBar"
        assert hasattr(win, "left_sidebar") and win.left_sidebar.objectName() == "LeftSidebar"
        assert hasattr(win, "center_workspace") and win.center_workspace.objectName() == "CenterWorkspace"
        assert hasattr(win, "drawer_manager") and win.drawer_manager.objectName() == "RightSidebar"
        assert hasattr(win, "footer") and win.footer.objectName() == "InstitutionalFooter"
        assert hasattr(win, "workspace_grid") and win.workspace_grid.objectName() == "AppWorkspaceGrid"
        assert win.drawer_manager.isVisible()

        # Estado inicial: EmptyStage visível
        assert win.center_workspace.stack.currentIndex() == 0
        assert win.current_file_path is None

        # 2. Carregamento de PDF
        win.load_pdf_file(str(test_pdf))
        qapp.processEvents()

        assert win.current_file_path == str(test_pdf)
        assert win.current_page_count == 2
        assert win.center_workspace.stack.currentIndex() == 1  # ViewerStage ativo
        assert win.center_workspace.lbl_page_counter.text() == "1 / 2"
        assert win.left_sidebar.btn_home.isChecked()

        # 3. Integração de Busca Global via TopBar
        win.top_bar.search_input.setText("CGM-Rio")
        qapp.processEvents()

        assert len(win._pdf_search_matches) == 2
        assert win.center_workspace.lbl_search_matches.text() == "1 / 2"
        assert win.center_workspace.lbl_search_matches.isVisible()

        # Navegação de busca F3 avança para a folha 2 (2 / 2)
        win._on_search_next_match()
        qapp.processEvents()
        assert win.current_page_num == 2
        assert win.center_workspace.lbl_search_matches.text() == "2 / 2"

        # Próxima ocorrência faz wrap-around de volta para a folha 1 (1 / 2)
        win._on_search_next_match()
        qapp.processEvents()
        assert win.current_page_num == 1
        assert win.center_workspace.lbl_search_matches.text() == "1 / 2"

        # 4. Fechamento de documento
        win._clear_current_document()
        qapp.processEvents()

        assert win.current_file_path is None
        assert win.center_workspace.stack.currentIndex() == 0  # Retornou ao EmptyStage

        # 5. Navegação lateral
        win.left_sidebar.set_active_view("library")
        qapp.processEvents()
        assert win.center_workspace.stack.currentIndex() == 0
        assert win.left_sidebar.btn_library.isChecked()

    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_ui_ux_refinements(qapp):
    """
    18. Valida os 6 refinamentos específicos de UI/UX solicitados:
    - DropzoneBox com altura mínima e clearance para botões;
    - EmptyStageScrollArea sem barras de rolagem no meio da aplicação;
    - Histórico de documentos com coluna AÇÕES alargada (160px);
    - DrawerManager com largura expandida (365px);
    - Diretrizes em Transcrição com IA sem código de variável (somente texto descritivo);
    - Método de detecção de Tabelas com SegmentedButtonGroup (Grade / Aberta).
    """
    initialize_database()
    seed_database()

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # 1. Dropzone e EmptyStage
        cw = win.center_workspace
        dz = cw.dropzone_box
        assert dz.minimumHeight() >= 215
        assert cw.empty_stage.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert cw.empty_stage.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        # Valida que o conteúdo não transborda para a direita da área visível
        assert cw.empty_stage.widget().width() <= cw.empty_stage.viewport().width()
        assert cw.dropzone_card.width() <= cw.empty_stage.viewport().width()

        # 2. Histórico de Sessões - Largura da coluna Ações
        tbl = cw.history_card.table
        assert tbl.columnWidth(tbl.COL_ACTIONS) >= 150

        # 3. DrawerManager largura
        assert win.drawer_manager.width() == 380

        # 4. Transcrição com IA - Diretrizes sem código de variável
        ai_w = AIOptionsWidget()
        for code, chk in ai_w.rule_checkboxes.items():
            assert not chk.text().startswith(f"{code} —"), f"Checkbox exibe código: {chk.text()}"
            assert len(chk.text()) > 0

        # 5. Tabelas - SegmentedButtonGroup de detecção
        tbl_w = TablesOptionsWidget()
        assert hasattr(tbl_w, "seg_method")
        assert tbl_w.seg_method.get_active() == "lattice"
        tbl_w.seg_method.set_active("stream")
        assert tbl_w.get_options()["method"] == "stream"
        tbl_w.reset_options()
        assert tbl_w.get_options()["method"] == "lattice"

    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_image_open_ocr_workflow_and_auditlog_time_unit(tmp_path, qapp, monkeypatch):
    """
    19. Valida:
    - Formatação de duração sem 'ms' (segundos e minutos) na Trilha de Auditoria (AuditLog);
    - Abertura de imagem avulsa (.png) na MainWindow e execução de OCR gerando *_pesquisavel.pdf
      sem sobrescrever a imagem original.
    """
    from PIL import Image, ImageDraw
    from src.db.repository import record_audit_log
    from src.utils.formatters import format_duration
    from src.utils.hasher import compute_file_sha256

    initialize_database()
    seed_database()

    # 1. Valida format_duration (segundos e minutos, nunca ms)
    assert format_duration(0) == "0.00 s"
    assert format_duration(150) == "0.15 s"
    assert format_duration(12500) == "12.5 s"
    assert format_duration(60000) == "1 min"
    assert format_duration(85000) == "1 min 25 s"
    for sample in (0, 150, 4500, 12500, 85000, 3665000):
        assert "ms" not in format_duration(sample).lower()

    # 2. Cria imagem avulsa e valida abertura + OCR transparente via UI
    img_path = tmp_path / "recibo_avulso.png"
    img = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(img).text((20, 40), "Recibo CGM-Rio", fill="black")
    img.save(img_path)
    orig_hash = compute_file_sha256(str(img_path))

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        win.load_pdf_file(str(img_path))
        qapp.processEvents()
        assert win.current_file_path == str(img_path)
        assert win.current_page_count == 1

        monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))
        monkeypatch.setattr("src.engines.ocr.pipeline.extract_tesseract_layout", lambda rgb, lang="por": [])
        monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
        monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)

        orig_exec = ProgressModal.exec

        def auto_exec(modal_self):
            w = JobController._current_worker
            t0 = QTimer(modal_self)
            t0.setSingleShot(True)
            t0.timeout.connect(modal_self.reject)
            t0.start(4000)
            try:
                return orig_exec(modal_self)
            finally:
                t0.stop()

        monkeypatch.setattr(ProgressModal, "exec", auto_exec)

        win._run_ocr_task({"mode": "fast", "lang": "por", "auto_deskew": False, "page_scope": "all"})
        qapp.processEvents()

        expected_pdf = tmp_path / "recibo_avulso_pesquisavel.pdf"
        assert expected_pdf.is_file()
        assert compute_file_sha256(str(img_path)) == orig_hash
        with fitz.open(str(expected_pdf)) as out_doc:
            assert out_doc.is_pdf
            assert len(out_doc) == 1

        # 3. Valida exibição da Trilha de Auditoria sem 'ms'
        record_audit_log(
            action="TEST_AUDIT_DURATION",
            file_name="recibo_avulso.png",
            file_hash=orig_hash,
            pages_affected=1,
            duration_ms=2350,
            status="SUCCESS",
        )

        captured_html = []

        def fake_msg_exec(msg_self):
            captured_html.append(msg_self.text())
            return 0

        monkeypatch.setattr(QMessageBox, "exec", fake_msg_exec)
        win._show_history_dialog()
        assert captured_html
        html = captured_html[0]
        assert "2.35 s" in html
        assert "2350ms" not in html
        assert "<td>" in html and "ms</td>" not in html
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()












