"""
Janela Principal Unificada do AuditPDF (Shell da Aplicação).
Orquestra as 4 colunas desacopladas, eventos de drag-and-drop e execução assíncrona.
AuditPDF - CGM-Rio.
"""
import os
import html
import time
import inspect
import logging
import traceback
from pathlib import Path
from typing import Optional, List, Dict, Any, Set

import pymupdf as fitz
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog, QMessageBox, QApplication,
    QInputDialog, QLineEdit
)
from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import (
    QShortcut, QPixmap, QImage, QKeySequence, QCloseEvent, QResizeEvent
)

from src.config.constants import (
    APP_NAME, APP_SUBTITLE, APP_VERSION, BATCH_SIZE, HIGH_RES_VIEW_DPI
)
from src.config.settings import settings
from src.ui.components import (
    AppTopBar,
    LeftSidebar,
    CenterWorkspace,
    InstitutionalFooter,
)
from src.ui.drawers.drawer_manager import DrawerManager
from src.ui.drawers.tool_options import parse_page_selection
from src.ui.components.progress_modal import ProgressModal
from src.ui.components.help_modal import HelpModal
from src.ui.components.toast import ToastNotification
from src.ui.components.icon_provider import IconProvider
from src.ui.components.external_ai_consent import ExternalAIConsentModal
from src.config.secrets import get_api_key
from src.engines.providers.api_provider import ExternalAPIProvider, sanitize_error_message
from src.db.repository import get_all_prompt_rules

from src.engines.pdf_structural import PDFStructuralEngine, PdfAccessStatus
from src.engines.ocr_engine import OCREngine
from src.engines.table_extractor import TableExtractor
from src.engines.excel_exporter import ExcelExporter
from src.engines.audit_ner import AuditNER
from src.engines.local_ai_engine import LocalAIEngine

from src.core.job_controller import JobController, JobWorker
from src.core.checkpoint_manager import CheckpointManager
from src.core.memory_governor import MemoryGovernor
from src.utils.atomic_io import write_text_atomic
from src.utils.formatters import format_duration
from src.utils.hasher import compute_file_sha256
from src.db.repository import (
    create_session, save_pages_metadata, save_ner_entities,
    record_audit_log, get_recent_audit_logs, get_session_metrics
)
from src.db.connection import close_connection

logger = logging.getLogger("AuditPDF.MainWindow")


class MainWindow(QMainWindow):
    """Janela principal unificada contendo as 4 colunas dos wireframes."""

    @staticmethod
    def _call_compatible(fn, *args, **kwargs):
        """Invoca `fn(*args, **kwargs)` filtrando argumentos nomeados não aceitos pela assinatura."""
        sig = inspect.signature(fn)
        has_var_kw = any(
            param.kind == inspect.Parameter.VAR_KEYWORD
            for param in sig.parameters.values()
        )
        filtered = kwargs if has_var_kw else {k: v for k, v in kwargs.items() if k in sig.parameters}
        return fn(*args, **filtered)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — {APP_SUBTITLE} (v{APP_VERSION})")
        self.setWindowIcon(IconProvider.get_diamond_logo_icon(64))
        self.resize(1340, 840)
        self.setMinimumSize(1024, 680)

        self.current_file_path: Optional[str] = None
        self.current_file_hash: str = ""
        self.current_pdf_password: Optional[str] = None
        self.current_session_id: Optional[int] = None
        self.current_page_count: int = 0
        self.current_page_num: int = 1
        self.active_ner_types: Optional[Set[str]] = None
        self.ner_strict_mod11: bool = False
        self._ner_entities_cache: Dict[int, List[Any]] = {}

        self._pdf_search_query: str = ""
        self._pdf_search_matches: List[Dict[str, Any]] = []
        self._pdf_search_idx: int = -1
        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(200)
        self._search_debounce_timer.timeout.connect(self._perform_debounced_pdf_search)

        self.active_progress_modal: Optional[ProgressModal] = None
        self._modal_output_path: str = ""
        self._modal_on_success_custom: Optional[Any] = None
        self._active_worker_had_error: bool = False
        self._thumb_worker: Optional[JobWorker] = None
        self._active_thumb_workers: Set[JobWorker] = set()

        self._init_ui()
        self._setup_shortcuts()

    def _init_ui(self) -> None:
        central_widget = QWidget()
        central_widget.setObjectName("CentralWidget")
        self.setCentralWidget(central_widget)

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(12)

        # Topo: AppTopBar
        self.top_bar = AppTopBar(self)
        self.top_bar.open_file_requested.connect(self._prompt_open_file)
        self.top_bar.search_changed.connect(self._on_global_search_changed)
        self.top_bar.search_submitted.connect(self._on_global_search_submitted)
        root_layout.addWidget(self.top_bar)

        # Workspace Bento (3 Colunas): AppWorkspaceGrid
        self.workspace_grid = QWidget(central_widget)
        self.workspace_grid.setObjectName("AppWorkspaceGrid")
        grid_layout = QHBoxLayout(self.workspace_grid)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(14)

        # 1. Sidebar Esquerda
        self.left_sidebar = LeftSidebar(self.workspace_grid)
        self.left_sidebar.view_changed.connect(self._on_nav_view_changed)
        grid_layout.addWidget(self.left_sidebar)

        # 2. Área Central (CenterWorkspace)
        self.center_workspace = CenterWorkspace(self.workspace_grid)
        self.center_workspace.file_selected.connect(self.load_pdf_file)
        self.center_workspace.folder_selected.connect(self._on_folder_selected)
        self.center_workspace.close_document_requested.connect(self._clear_current_document)
        self.center_workspace.page_changed.connect(self._on_page_changed)

        if hasattr(self.center_workspace, "history_card"):
            self.center_workspace.history_card.view_document_requested.connect(self.load_pdf_file)
            self.center_workspace.history_card.export_excel_requested.connect(
                lambda fp: (self.load_pdf_file(fp), self.drawer_manager.open_tool("tables"))
            )
            self.center_workspace.history_card.review_alerts_requested.connect(
                lambda fp: (self.load_pdf_file(fp), self.drawer_manager.open_tool("ocr"))
            )
            self.center_workspace.history_card.download_pdf_requested.connect(self._on_download_pdf_requested)

        if hasattr(self.center_workspace.a4_viewer, "text_copied"):
            self.center_workspace.a4_viewer.text_copied.connect(
                lambda txt: self.toast.show_message("Texto copiado para a área de transferência.")
            )
        if hasattr(self.center_workspace, "md_viewer") and hasattr(self.center_workspace.md_viewer, "text_copied"):
            self.center_workspace.md_viewer.text_copied.connect(
                lambda txt: self.toast.show_message("Texto copiado para a área de transferência.")
            )

        if hasattr(self.center_workspace, "settings_workspace"):
            self.center_workspace.settings_workspace.view_history_requested.connect(self._show_history_dialog)
            self.center_workspace.settings_workspace.settings_saved.connect(self._on_settings_saved)
            self.center_workspace.settings_workspace.theme_changed.connect(self._on_theme_changed)
            self.center_workspace.settings_workspace.recent_files_cleared.connect(self._on_recent_files_cleared)

        # Para máxima compatibilidade com testes e métodos legados
        self.stage_viewport = self.center_workspace
        self.center_workspace.search_input = self.top_bar.search_input
        self.center_workspace.focus_search_input = self.top_bar._focus_search

        grid_layout.addWidget(self.center_workspace, stretch=1)

        # 3. Gaveta Lateral Direita (DrawerManager)
        self.drawer_manager = DrawerManager(self.workspace_grid)
        self.drawer_manager.execute_task_requested.connect(self._execute_tool_task)
        if hasattr(self.drawer_manager, "drawer_library"):
            self.drawer_manager.drawer_library.close_requested.connect(self.drawer_manager.hide_drawer)
            self.drawer_manager.drawer_library.home_requested.connect(self._on_library_home_requested)
            self.drawer_manager.drawer_library.document_selected.connect(self.open_pdf_document)
            self.drawer_manager.drawer_library.files_changed.connect(self._refresh_library_badge)
        self.drawer_manager.setVisible(True)
        grid_layout.addWidget(self.drawer_manager)

        root_layout.addWidget(self.workspace_grid, stretch=1)

        # Base: InstitutionalFooter
        self.footer = InstitutionalFooter(central_widget)
        root_layout.addWidget(self.footer)

        # Toast flutuante de alertas
        self.toast = ToastNotification(self)

        # Status inicial do sistema e monitoramento de memória RAM
        ram_mb = int(MemoryGovernor.get_pipeline_rss_mb())
        self.top_bar.update_ram(ram_mb)
        self.left_sidebar.refresh_engine_status()
        self._refresh_library_badge()

        self._ram_timer = QTimer(self)
        self._ram_timer.timeout.connect(self._refresh_system_ram_status)
        self._ram_timer.start(5000)

    def _setup_shortcuts(self) -> None:
        """Registra os atalhos globais de teclado especificados no SAD e wireframes."""
        QShortcut(QKeySequence("Ctrl+O"), self, self._prompt_open_file)
        QShortcut(QKeySequence("Ctrl+P"), self, lambda: self.drawer_manager.open_tool("ocr"))
        QShortcut(QKeySequence("Ctrl+I"), self, lambda: self.drawer_manager.open_tool("local-ai"))
        QShortcut(QKeySequence("Ctrl+E"), self, lambda: self.drawer_manager.open_tool("tables"))
        QShortcut(QKeySequence("Ctrl+K"), self, self.top_bar._focus_search)
        QShortcut(QKeySequence("Ctrl+F"), self, self.top_bar._focus_search)
        QShortcut(QKeySequence("F3"), self, self._on_search_next_match)
        QShortcut(QKeySequence("Shift+F3"), self, self._on_search_prev_match)
        QShortcut(QKeySequence("Ctrl++"), self, self.center_workspace._zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, self.center_workspace._zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, self.center_workspace._zoom_out)
        QShortcut(QKeySequence("Ctrl+0"), self, self.center_workspace._zoom_reset)

        def _on_escape():
            if self.drawer_manager.isVisible():
                if self.drawer_manager.stack.currentIndex() in (1, 2):
                    self.drawer_manager.show_catalogue()

        QShortcut(QKeySequence("Escape"), self, _on_escape)

    def _refresh_system_ram_status(self) -> None:
        """Atualização leve em timer (5 s): lê apenas RSS de RAM sem I/O em disco nem SQLite."""
        ram_mb = int(MemoryGovernor.get_pipeline_rss_mb())
        self.top_bar.update_ram(ram_mb)

    def _refresh_catalogue_metrics(self) -> None:
        """Atualiza métricas SQLite da sessão sob demanda (abertura de arquivo, fim de tarefa, configurações)."""
        if hasattr(self.drawer_manager, "catalogue") and hasattr(self.drawer_manager.catalogue, "refresh_session_metrics"):
            self.drawer_manager.catalogue.refresh_session_metrics()

    def _refresh_library_badge(self) -> None:
        try:
            files = getattr(settings, "recent_files", []) or []

            def _is_accessible_local(path_str: str) -> bool:
                # Não executa stat() síncrono em caminhos SMB/UNC (\\servidor\...) na Main Thread
                if path_str.startswith(("\\\\", "//")):
                    return True
                try:
                    return Path(path_str).is_file()
                except OSError:
                    return False

            count = sum(1 for f in files if _is_accessible_local(str(f)))
            self.left_sidebar.set_library_count(count)
        except Exception as e:
            logger.debug(f"Erro ao atualizar badge da biblioteca: {e}")

    def _on_recent_files_cleared(self) -> None:
        self._refresh_library_badge()
        if hasattr(self.drawer_manager, "drawer_library"):
            self.drawer_manager.drawer_library.refresh_files()

    def _on_theme_changed(self, theme_name: str) -> None:
        if hasattr(self, "top_bar") and hasattr(self.top_bar, "update_theme_colors"):
            self.top_bar.update_theme_colors(theme_name)
        if hasattr(self.center_workspace, "update_theme_icons"):
            self.center_workspace.update_theme_icons(theme_name)
        if hasattr(self.drawer_manager, "details") and hasattr(self.drawer_manager.details, "update_theme_icons"):
            self.drawer_manager.details.update_theme_icons(theme_name)

    def _on_folder_selected(self, folder_path: str) -> None:
        """Abre o diálogo modal de processamento em lote para a pasta selecionada."""
        try:
            p = Path(folder_path)
            if not p.is_dir():
                return
            from src.ui.components.batch_modal import BatchModal
            modal = BatchModal(folder_path, parent=self)
            modal.exec()
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro ao abrir processamento de pasta em lote: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            self.toast.show_message(f"Falha ao abrir pasta: {safe_err}", severity="warning")

    def _on_download_pdf_requested(self, file_path: str) -> None:
        """Se o arquivo for PDF pesquisável ou tiver PDF gerado, revela no explorer; senão oferece gerar via OCR."""
        try:
            p = Path(file_path)
            searchable_candidate = p.parent / f"{p.stem}_pesquisavel.pdf"
            target_path = searchable_candidate if searchable_candidate.is_file() else p

            if target_path.is_file():
                try:
                    import subprocess
                    subprocess.Popen(["explorer", f"/select,{target_path.resolve()}"])
                    self.toast.show_message(f"Localizado no Explorer: {target_path.name}")
                except Exception:
                    self._safe_open_external(str(target_path.parent))
            else:
                reply = QMessageBox.question(
                    self,
                    "PDF Pesquisável Não Encontrado",
                    f"O documento '{p.name}' ainda não possui versão OCR pesquisável gerada.\n"
                    f"Deseja abrir a ferramenta de OCR agora para gerá-lo?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    if p.is_file():
                        self.load_pdf_file(str(p))
                    self.drawer_manager.open_tool("ocr")
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro ao processar download do PDF: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            self.toast.show_message(f"Erro ao localizar arquivo: {safe_err}", severity="warning")

    def _prompt_open_file(self) -> None:
        """Abre diálogo do sistema operacional para seleção de documentos PDF, imagens ou Markdown."""
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self,
                "Selecionar Documento PDF, Imagem ou Markdown",
                "",
                "Documentos Suportados (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.md *.markdown);;Arquivos PDF (*.pdf);;Imagens (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp);;Arquivos Markdown (*.md *.markdown);;Todos os Arquivos (*.*)"
            )
            if file_path:
                self.load_pdf_file(file_path)
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro ao selecionar arquivo: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.critical(self, "Erro", f"Não foi possível selecionar o arquivo:\n{safe_err}")

    def open_pdf_document(self, path: str) -> None:
        """Abre o documento (PDF ou Markdown) selecionado na biblioteca ou interface."""
        self.load_pdf_file(path)

    def _is_markdown_active(self) -> bool:
        """Indica se o arquivo atualmente aberto no palco central é Markdown."""
        return bool(
            self.current_file_path
            and Path(self.current_file_path).suffix.lower() in (".md", ".markdown")
        )

    def load_markdown_file(self, file_path: str) -> None:
        """Carrega e exibe um arquivo Markdown (.md) no visualizador integrado."""
        p = Path(file_path)
        if not p.is_file():
            QMessageBox.warning(self, "Arquivo Não Encontrado", f"O arquivo {file_path} não existe.")
            return
        try:
            content = p.read_text(encoding="utf-8", errors="replace")
            if self._thumb_worker is not None:
                self._thumb_worker.cancel()
            self.current_file_path = str(p)
            self.current_page_count = 1
            self.current_page_num = 1
            self.current_file_hash = compute_file_sha256(file_path)
            self.active_ner_types = None
            self._pdf_search_query = ""
            self._pdf_search_matches = []
            self._pdf_search_idx = -1

            settings.add_recent_file(str(p.resolve()))
            self.center_workspace.show_markdown_document(str(p), content)
            self.left_sidebar.set_active_view("home")
            self._refresh_library_badge()
            if hasattr(self.drawer_manager, "drawer_library"):
                self.drawer_manager.drawer_library.refresh_files()
            self.toast.show_message(f"Arquivo Markdown carregado: {p.name}")
            logger.info(f"Documento Markdown carregado: {file_path}")
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Falha ao abrir arquivo Markdown: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.critical(self, "Erro ao Abrir Markdown", f"Não foi possível ler o arquivo:\n{safe_err}")

    def _on_library_home_requested(self) -> None:
        """Retorna à tela inicial (dropzone) e fecha a gaveta da biblioteca."""
        self.center_workspace.stack.setCurrentIndex(0)
        self.drawer_manager.hide_drawer()
        if hasattr(self, "left_sidebar"):
            self.left_sidebar.blockSignals(True)
            self.left_sidebar.set_active_view("home")
            self.left_sidebar.blockSignals(False)

    def load_pdf_file(self, file_path: str, password: Optional[str] = None) -> None:
        """Carrega e indexa um arquivo PDF (ou redireciona .md para o visualizador Markdown)."""
        p = Path(file_path)
        if not p.is_file():
            QMessageBox.warning(self, "Arquivo Não Encontrado", f"O arquivo {file_path} não existe.")
            return

        if p.suffix.lower() in (".md", ".markdown"):
            self.load_markdown_file(file_path)
            return

        # 1. Validação estrutural de integridade e acesso (RNF04 / RF06)
        status, details = PDFStructuralEngine.validate_pdf_access(file_path, password=password)

        if status == PdfAccessStatus.PASSWORD_REQUIRED:
            pwd, ok = QInputDialog.getText(
                self,
                "PDF Protegido por Senha",
                "O documento selecionado exige senha de abertura:\nInforme a senha para continuar:",
                QLineEdit.EchoMode.Password,
            )
            if ok and pwd:
                self.load_pdf_file(file_path, password=pwd)
            else:
                self.toast.show_message(
                    "Abertura cancelada: documento protegido por senha.",
                    severity="warning",
                )
            return

        if status == PdfAccessStatus.CORRUPTED:
            QMessageBox.warning(
                self,
                "Documento Corrompido",
                "Não foi possível ler o arquivo selecionado porque ele está corrompido, truncado ou inválido.\n"
                "Recomendamos reexportar o processo original no SEI-Rio.",
            )
            return

        if status == PdfAccessStatus.EMPTY_DOCUMENT:
            QMessageBox.warning(
                self,
                "Documento Vazio",
                "O arquivo PDF selecionado não contém páginas (documento de tamanho zero).",
            )
            return

        if status == PdfAccessStatus.RESTRICTED_PERMISSIONS:
            self.toast.show_message(
                "Documento com restrições de permissão detectado. O AuditPDF opera em modo de auditoria.",
                severity="info",
            )

        # 2. Carregamento e renderização com cursor de espera
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info = PDFStructuralEngine.get_document_info(file_path, password=password)
            if password:
                PDFStructuralEngine.register_session_password(file_path, password)
            self.current_pdf_password = password
            self.current_file_path = str(p)
            self.current_page_count = info["page_count"]
            self.current_page_num = 1
            self.current_file_hash = compute_file_sha256(file_path)
            self.active_ner_types = None
            self._ner_entities_cache.clear()
            self._pdf_search_matches = []
            self._pdf_search_idx = -1

            # Registra no banco SQLite local
            self.current_session_id = create_session(
                file_path=str(p),
                original_hash=self.current_file_hash,
                page_count=self.current_page_count,
                file_size_bytes=info["file_size_bytes"]
            )
            settings.add_recent_file(str(p.resolve()))

            # Atualiza a interface imediatamente
            self.center_workspace.show_document(str(p), self.current_page_count, initial_page=1)
            self.center_workspace.refresh_history()
            self.drawer_manager.refresh_session_metrics()
            if hasattr(self.drawer_manager, "drawer_library"):
                self.drawer_manager.drawer_library.refresh_files()
            self.left_sidebar.set_active_view("home")
            self._refresh_library_badge()

            # Renderiza a folha 1 em alta resolução na prancha A4
            self._render_current_page()

            # Inicializa os cartões do grid e carrega miniaturas de forma assíncrona / virtualizada
            self.center_workspace.page_grid.set_thumbnail_loader(
                lambda p_num, fp=str(p): PDFStructuralEngine.render_thumbnail_qimage(fp, p_num, dpi=72)
            )
            self.center_workspace.page_grid.populate_pages(self.current_page_count, {})
            self._load_grid_thumbnails_async(str(p), self.current_page_count)

            self.toast.show_message(f"Arquivo carregado: {p.name} ({self.current_page_count} folhas)")
            logger.info(f"Documento carregado: {file_path} com {self.current_page_count} páginas.")

        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Falha ao abrir PDF: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.critical(self, "Erro ao Abrir PDF", f"Não foi possível abrir o documento:\n{safe_err}")
        finally:
            QApplication.restoreOverrideCursor()

    def _render_current_page(self) -> None:
        """Renderiza a folha atual no palco A4 abrindo o documento uma única vez (render + palavras + NER)."""
        if not self.current_file_path:
            return

        try:
            view_zoom = HIGH_RES_VIEW_DPI / 72.0
            entities: List[Any] = []
            words: List[Dict[str, Any]] = []
            with PDFStructuralEngine.open_document_as_pdf(self.current_file_path) as doc:
                qimg = PDFStructuralEngine.render_page_qimage_from_doc(
                    doc, self.current_page_num, zoom=view_zoom
                )
                page_idx = self.current_page_num - 1
                if 0 <= page_idx < len(doc):
                    page_rect = doc[page_idx].rect
                    page_size_pt = (
                        (float(page_rect.width), float(page_rect.height))
                        if page_rect.width > 0 and page_rect.height > 0
                        else None
                    )
                else:
                    page_size_pt = None

                if self.active_ner_types:
                    if self.current_page_num in self._ner_entities_cache:
                        entities = self._ner_entities_cache[self.current_page_num]
                    elif 0 <= page_idx < len(doc):
                        entities = AuditNER.find_entities_in_page(
                            doc[page_idx],
                            page_number=self.current_page_num,
                            allowed_types=self.active_ner_types,
                            strict_mod11=self.ner_strict_mod11,
                            use_ocr_fallback=False,
                        )
                try:
                    words = PDFStructuralEngine.extract_page_words_from_doc(doc, self.current_page_num)
                except Exception as ex_w:
                    logger.debug(f"Falha ao extrair palavras da página: {ex_w}")
                    words = []

            try:
                self.stage_viewport.set_a4_page(qimg, entities, words=words, page_size_pt=page_size_pt)
            except TypeError:
                self.stage_viewport.set_a4_page(qimg, entities, words=words)
            self._update_current_page_search_highlights()
        except Exception as e:
            logger.error(f"Erro ao renderizar folha {self.current_page_num}: {e}")

    def _load_grid_thumbnails_async(self, file_path: str, page_count: int) -> None:
        """Carrega miniaturas leves em 72 DPI em background via QImage com streaming de alta performance."""
        if self._thumb_worker is not None:
            self._thumb_worker.cancel()

        def thumb_task(worker: JobWorker):
            batch: Dict[int, QImage] = {}
            try:
                with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
                    max_resident = getattr(self.stage_viewport.page_grid, "_MAX_RESIDENT_TEXTURES", 60)
                    total = min(len(doc), page_count, max_resident)
                    for i in range(1, total + 1):
                        if worker.is_cancelled:
                            return
                        try:
                            qimg = PDFStructuralEngine.render_thumbnail_from_doc(doc, i, dpi=72)
                            batch[i] = qimg
                            if len(batch) >= 10 or i == total:
                                worker.signals.result_ready.emit({"file_path": file_path, "batch": dict(batch)})
                                batch.clear()
                        except Exception as ex:
                            logger.debug(f"Falha ao gerar miniatura da página {i}: {ex}")
            except Exception as e:
                logger.error(f"Erro no worker de miniaturas para {file_path}: {e}")

        worker = JobWorker(thumb_task)
        worker.signals.result_ready.connect(self._on_thumbnails_batch_ready)
        self._active_thumb_workers.add(worker)

        def _release_thumb(_ok: bool, _msg: str, w: JobWorker = worker) -> None:
            self._active_thumb_workers.discard(w)
            if self._thumb_worker is w:
                self._thumb_worker = None

        worker.signals.finished.connect(_release_thumb)
        self._thumb_worker = worker
        JobController.get_pool().start(worker)

    def _on_thumbnails_batch_ready(self, payload: Any) -> None:
        """Slot executado na Main Thread para atualizar miniaturas do Grid com segurança."""
        try:
            if not isinstance(payload, dict):
                return
            if payload.get("file_path") != self.current_file_path:
                return
            batch: Dict[int, QImage] = payload.get("batch", {})
            for page_num, qimg in batch.items():
                if not qimg.isNull():
                    self.stage_viewport.page_grid.update_thumbnail(page_num, qimg)
        except Exception as e:
            logger.debug(f"Erro ao atualizar lote de miniaturas: {e}")

    def _on_page_changed(self, page_num: int) -> None:
        try:
            self.current_page_num = page_num
            self._render_current_page()
        except Exception as e:
            logger.error(f"Erro ao trocar página: {e}")

    def _on_quick_action(self, tool_id: str) -> None:
        try:
            self.drawer_manager.setVisible(True)
            self.drawer_manager.open_tool(tool_id)
        except Exception as e:
            logger.error(f"Erro ao abrir ação rápida {tool_id}: {e}")

    def _update_current_page_search_highlights(self) -> None:
        """Atualiza os retângulos de destaque da busca na folha A4 atual."""
        if not self.current_file_path or not self._pdf_search_query:
            if hasattr(self.stage_viewport.a4_viewer, "clear_search_highlights"):
                self.stage_viewport.a4_viewer.clear_search_highlights()
            return

        page_rects = []
        active_local_idx = -1

        if self._pdf_search_matches:
            current_page_matches = [
                m for m in self._pdf_search_matches if m.get("page_number") == self.current_page_num
            ]
            page_rects = [m.get("bbox") for m in current_page_matches if m.get("bbox")]

            if 0 <= self._pdf_search_idx < len(self._pdf_search_matches):
                active_match = self._pdf_search_matches[self._pdf_search_idx]
                if active_match.get("page_number") == self.current_page_num:
                    try:
                        active_local_idx = current_page_matches.index(active_match)
                    except ValueError:
                        active_local_idx = 0
        else:
            if hasattr(PDFStructuralEngine, "search_page_text"):
                try:
                    page_rects = PDFStructuralEngine.search_page_text(
                        self.current_file_path, self.current_page_num, self._pdf_search_query
                    )
                    active_local_idx = 0 if page_rects else -1
                except Exception as ex_s:
                    logger.debug(f"Falha em search_page_text: {ex_s}")
                    page_rects = []
            else:
                try:
                    with fitz.open(self.current_file_path) as doc:
                        page = doc[self.current_page_num - 1]
                        rects = page.search_for(self._pdf_search_query)
                        page_rects = [(r.x0, r.y0, r.x1, r.y1) for r in rects]
                    active_local_idx = 0 if page_rects else -1
                except Exception as ex_s:
                    logger.debug(f"Falha na busca da página: {ex_s}")
                    page_rects = []

        if hasattr(self.stage_viewport.a4_viewer, "set_search_highlights"):
            self.stage_viewport.a4_viewer.set_search_highlights(page_rects, active_local_idx)

    def _perform_debounced_pdf_search(self) -> None:
        """Executa a busca textual no PDF após o debounce ou imediatamente em documentos pequenos."""
        if not self.current_file_path or self._is_markdown_active():
            return
        term = (self._pdf_search_query or "").strip()
        if not term:
            self._pdf_search_matches = []
            self._pdf_search_idx = -1
            self.stage_viewport.set_search_match_status(0, 0, visible=False)
            self._update_current_page_search_highlights()
            return

        if self.current_page_count <= 200 and hasattr(PDFStructuralEngine, "search_document_text"):
            try:
                self._pdf_search_matches = PDFStructuralEngine.search_document_text(
                    self.current_file_path, term
                )
                self._pdf_search_idx = next(
                    (i for i, m in enumerate(self._pdf_search_matches) if m.get("page_number") == self.current_page_num),
                    0 if self._pdf_search_matches else -1,
                )
                self.stage_viewport.set_search_match_status(
                    (self._pdf_search_idx + 1) if self._pdf_search_matches else 0,
                    len(self._pdf_search_matches),
                    visible=True,
                )
            except Exception as ex_search:
                logger.debug(f"Falha ao pesquisar documento: {ex_search}")
        else:
            self._pdf_search_matches = []
            self._pdf_search_idx = -1
        self._update_current_page_search_highlights()

    def _on_global_search_changed(self, query: str) -> None:
        """Filtra o catálogo de ferramentas em tempo real e atualiza busca no PDF com debounce."""
        try:
            self.drawer_manager.catalogue.filter_tools(query)
        except Exception as e:
            logger.debug(f"Erro ao filtrar catálogo: {e}")

        if self.current_file_path:
            term = query.strip()
            self._pdf_search_query = term
            if self._is_markdown_active():
                if not term:
                    self.center_workspace.md_viewer.clear_search()
                    self.stage_viewport.set_search_match_status(0, 0, visible=False)
                else:
                    total_md = self.center_workspace.md_viewer.search_text(term)
                    self.stage_viewport.set_search_match_status(1 if total_md > 0 else 0, total_md, visible=True)
                return
            if not term:
                self._search_debounce_timer.stop()
                self._pdf_search_matches = []
                self._pdf_search_idx = -1
                self.stage_viewport.set_search_match_status(0, 0, visible=False)
                self._update_current_page_search_highlights()
            elif self.current_page_count <= 20:
                self._search_debounce_timer.stop()
                self._perform_debounced_pdf_search()
            else:
                self._search_debounce_timer.start(200)

    def _on_global_search_submitted(self, query: str) -> None:
        """Busca termo textual ou navega para a próxima ocorrência no documento aberto."""
        self._search_debounce_timer.stop()
        term = query.strip()
        if not term or not self.current_file_path:
            return

        if self._is_markdown_active():
            self._pdf_search_query = term
            total_md = self.center_workspace.md_viewer.search_text(term)
            if total_md > 0:
                self.stage_viewport.set_search_match_status(1, total_md, visible=True)
                self.toast.show_message(f"Termo '{term}' localizado ({total_md} ocorrência(s)) no Markdown.")
            else:
                self.stage_viewport.set_search_match_status(0, 0, visible=True)
                self.toast.show_message(
                    f"Nenhuma ocorrência de '{term}' localizada neste arquivo Markdown.",
                    severity="warning",
                )
            return

        if term == self._pdf_search_query and self._pdf_search_matches:
            self._on_search_next_match()
            return

        self._pdf_search_query = term
        if hasattr(PDFStructuralEngine, "search_document_text"):
            try:
                self._pdf_search_matches = PDFStructuralEngine.search_document_text(
                    self.current_file_path, term
                )
            except Exception as e:
                logger.error(f"Erro em search_document_text: {e}")
                self._pdf_search_matches = []
        else:
            self._pdf_search_matches = []
            try:
                with fitz.open(self.current_file_path) as doc:
                    for p_idx, page in enumerate(doc):
                        rects = page.search_for(term)
                        for r in rects:
                            self._pdf_search_matches.append({
                                "page_number": p_idx + 1,
                                "bbox": (r.x0, r.y0, r.x1, r.y1),
                            })
            except Exception as e:
                logger.error(f"Erro na busca textual do PDF: {e}")

        if self._pdf_search_matches:
            next_idx = next(
                (i for i, m in enumerate(self._pdf_search_matches) if m.get("page_number") >= self.current_page_num),
                0,
            )
            self._go_to_search_match(next_idx)
            self.toast.show_message(
                f"Termo '{term}' localizado ({len(self._pdf_search_matches)} ocorrência(s)). Exibindo fl. {self._pdf_search_matches[next_idx]['page_number']}."
            )
        else:
            self._pdf_search_idx = -1
            self.stage_viewport.set_search_match_status(0, 0, visible=True)
            self._update_current_page_search_highlights()
            self.toast.show_message(
                f"Nenhuma ocorrência de '{term}' localizada no texto deste PDF.",
                severity="warning",
            )

    def _go_to_search_match(self, match_idx: int) -> None:
        if not self._pdf_search_matches or match_idx < 0 or match_idx >= len(self._pdf_search_matches):
            return
        self._pdf_search_idx = match_idx
        match = self._pdf_search_matches[match_idx]
        self.stage_viewport.set_search_match_status(match_idx + 1, len(self._pdf_search_matches), visible=True)
        if match["page_number"] != self.current_page_num:
            self.stage_viewport.go_to_page(match["page_number"])
        else:
            self._update_current_page_search_highlights()

    def _on_search_next_match(self) -> None:
        if not self.current_file_path:
            return
        if self._is_markdown_active():
            term = self._pdf_search_query or self.top_bar.search_input.text().strip()
            if term:
                self.center_workspace.md_viewer.find_next(term)
            return
        if not self._pdf_search_matches and self.top_bar.search_input.text().strip():
            self._on_global_search_submitted(self.top_bar.search_input.text())
            return
        if not self._pdf_search_matches:
            return
        self._pdf_search_idx = (self._pdf_search_idx + 1) % len(self._pdf_search_matches)
        self._go_to_search_match(self._pdf_search_idx)

    def _on_search_prev_match(self) -> None:
        if not self.current_file_path:
            return
        if self._is_markdown_active():
            term = self._pdf_search_query or self.top_bar.search_input.text().strip()
            if term:
                self.center_workspace.md_viewer.find_prev(term)
            return
        if not self._pdf_search_matches and self.top_bar.search_input.text().strip():
            self._on_global_search_submitted(self.top_bar.search_input.text())
            return
        if not self._pdf_search_matches:
            return
        self._pdf_search_idx = (self._pdf_search_idx - 1) % len(self._pdf_search_matches)
        self._go_to_search_match(self._pdf_search_idx)

    def _on_nav_view_changed(self, view_name: str) -> None:
        try:
            if view_name == "home":
                if self.current_file_path:
                    self.center_workspace.stack.setCurrentIndex(1)
                    self.drawer_manager.show_catalogue()
                else:
                    self.center_workspace.show_empty_stage()
                    self.drawer_manager.show_catalogue()
            elif view_name == "library":
                self.drawer_manager.show_library()
                self.toast.show_message("Biblioteca.")
            elif view_name == "queue":
                if JobController.is_running():
                    self.toast.show_message("Existe uma tarefa em processamento na fila assíncrona.")
                else:
                    self.toast.show_message("Nenhuma tarefa em execução na fila.")
            elif view_name == "settings":
                self.center_workspace.show_settings()
                self.toast.show_message("Central de Configurações Locais.")
            elif view_name == "guidelines":
                modal = HelpModal(self)
                modal.exec()
                self.left_sidebar.set_active_view("home")
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro na navegação lateral: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.warning(self, "Erro de Navegação", safe_err)

    def _on_settings_saved(self) -> None:
        """Sincroniza painéis de opções abertos com as novas credenciais e configurações."""
        try:
            opt_widget = getattr(self.drawer_manager.details, "options_widget", None)
            if opt_widget is not None and hasattr(opt_widget, "sync_from_settings"):
                opt_widget.sync_from_settings()
            if hasattr(self, "left_sidebar") and hasattr(self.left_sidebar, "refresh_engine_status"):
                self.left_sidebar.refresh_engine_status()
            if hasattr(self, "top_bar") and hasattr(self.top_bar, "set_offline_mode"):
                is_offline = bool(getattr(settings, "strict_offline_lock", True)) or getattr(settings, "ai_engine_type", "local") != "api"
                self.top_bar.set_offline_mode(is_offline)
            self._refresh_catalogue_metrics()
        except Exception as e:
            logger.debug(f"Falha ao sincronizar gaveta após salvar configurações: {e}")

    def _show_history_dialog(self) -> None:
        """Exibe os registros imutáveis da trilha de auditoria local."""
        try:
            logs = get_recent_audit_logs(limit=25)
            text_lines = ["<h3>Trilha de Auditoria Imutável (SQLite Local):</h3>"]
            if not logs:
                text_lines.append("<p>Nenhuma operação registrada ainda nesta estação.</p>")
            else:
                is_dark = getattr(settings, "theme", "light") == "dark"
                hdr_bg = "#242936" if is_dark else "#f1f5f9"
                hdr_fg = "#f1f5f9" if is_dark else "#293241"
                text_lines.append("<table border='1' cellpadding='4' style='border-collapse:collapse; width:100%; font-size:11px;'>")
                text_lines.append(f"<tr style='background:{hdr_bg}; color:{hdr_fg};'><th>Data/Hora (UTC)</th><th>Ação</th><th>Arquivo</th><th>Páginas</th><th>Duração</th><th>Status</th></tr>")
                for log in logs:
                    ts = html.escape(str(log['timestamp'][:19]))
                    action = html.escape(str(log['action']))
                    fname = html.escape(str(log['file_name']))
                    pages = html.escape(str(log['pages_affected']))
                    dur = html.escape(str(format_duration(log['duration_ms'])))
                    status = html.escape(str(log['status']))
                    text_lines.append(
                        f"<tr><td>{ts}</td><td><b>{action}</b></td><td>{fname}</td>"
                        f"<td>{pages}</td><td>{dur}</td><td>{status}</td></tr>"
                    )
                text_lines.append("</table>")

            msg = QMessageBox(self)
            msg.setWindowTitle("Trilha de Auditoria Local — AuditPDF")
            msg.setTextFormat(Qt.RichText)
            msg.setText("\n".join(text_lines))
            msg.exec()
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro ao exibir trilha de auditoria: %s\n%s", safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.warning(self, "Erro ao Carregar Histórico", safe_err)

    def _clear_current_document(self) -> None:
        if self._thumb_worker is not None:
            self._thumb_worker.cancel()
        self._search_debounce_timer.stop()
        self.center_workspace.page_grid.set_thumbnail_loader(None)
        self.current_file_path = None
        self.current_file_hash = ""
        self.current_pdf_password = None
        self.current_page_count = 0
        self.active_ner_types = None
        self._pdf_search_query = ""
        self._pdf_search_matches = []
        self._pdf_search_idx = -1
        self.center_workspace.show_empty_stage()
        self.center_workspace.refresh_history()
        self.drawer_manager.refresh_session_metrics()
        self.toast.show_message("Documento fechado. Retornado à tela de dropzone e histórico.")

    def _on_file_removed_from_library(self, removed_path: str) -> None:
        is_current = False
        if self.current_file_path:
            try:
                is_current = (
                    str(Path(self.current_file_path).resolve()) == str(Path(removed_path).resolve())
                    or self.current_file_path == removed_path
                )
            except Exception:
                is_current = (self.current_file_path == removed_path)

        if is_current:
            self._clear_current_document()
            self.toast.show_message("Processo removido da biblioteca e fechado.")
        else:
            self.toast.show_message("Processo removido da biblioteca.")

    def _resolve_output_path(self, options: Dict[str, Any], default_filename: str, default_ext: str) -> str:
        custom_out = (options.get("output_path") or "").strip()
        if custom_out:
            out_p = Path(custom_out)
            if out_p.exists() and out_p.is_dir():
                out_p = out_p / default_filename
            elif out_p.suffix.lower() != default_ext.lower():
                out_p = Path(f"{custom_out}{default_ext}")
            out_p.parent.mkdir(parents=True, exist_ok=True)
            return str(out_p)
        p = Path(self.current_file_path)
        return str(p.parent / default_filename)

    # --- Execução das 4 Ferramentas Oficiais no Worker Assíncrono ---

    def _execute_tool_task(self, tool_id: str, options: Dict[str, Any]) -> None:
        if JobController.is_running():
            self.toast.show_message("Aguarde a conclusão da tarefa em andamento.", severity="warning")
            return

        if not self.current_file_path:
            QMessageBox.information(
                self, "Atenção", "Por favor, abra um documento PDF antes de executar esta ferramenta."
            )
            return

        if self._is_markdown_active():
            QMessageBox.information(
                self,
                "Documento Markdown",
                "As ferramentas de processamento (OCR, Tabelas, AuditNER e Transcrição) operam exclusivamente sobre documentos PDF.\n"
                "Abra um arquivo PDF para executar esta ferramenta.",
            )
            return

        tool_actions = {
            "ocr": self._run_ocr_task,
            "tables": self._run_tables_task,
            "auditner": self._run_ner_task,
            "local-ai": self._run_ai_task,
        }

        handler = tool_actions.get(tool_id)
        if not handler:
            QMessageBox.information(self, "Ferramenta", f"A ferramenta {tool_id} não está disponível.")
            return

        self.drawer_manager.set_executing_state(True)
        try:
            handler(options)
        except Exception as e:
            safe_err = sanitize_error_message(str(e))
            logger.error("Falha ao executar ferramenta %s: %s\n%s", tool_id, safe_err, sanitize_error_message(traceback.format_exc()))
            QMessageBox.critical(self, "Erro de Execução", f"Falha ao executar '{tool_id}':\n{safe_err}")
        finally:
            if not JobController.is_running():
                self.drawer_manager.set_executing_state(False)

    def _bind_modal_worker(
        self,
        modal: ProgressModal,
        worker: JobWorker,
        output_path: str,
        on_success_custom=None,
    ) -> None:
        """Conecta os sinais de progresso, telemetria, conclusão, erro e cancelamento do Modal."""
        self.active_progress_modal = modal
        self._modal_output_path = output_path
        self._modal_on_success_custom = on_success_custom
        self._active_worker_had_error = False

        worker.signals.progress.connect(modal.update_progress)
        worker.signals.metrics.connect(modal.update_metrics)
        worker.signals.finished.connect(self._on_worker_finished_slot)
        worker.signals.error.connect(self._on_worker_error_slot)

        modal.pause_toggled.connect(JobController.toggle_pause_current_task)
        modal.cancel_requested.connect(JobController.cancel_current_task)

        if worker._finished_emitted:
            if worker._error_args is not None:
                self._on_worker_error_slot(*worker._error_args)
            else:
                ok, msg = worker._finished_args or (not worker.is_cancelled, "")
                self._on_worker_finished_slot(ok, msg)
            self.drawer_manager.set_executing_state(False)
            return

        if not worker._started:
            QTimer.singleShot(0, lambda: JobController.start_worker(worker))

        try:
            modal.exec()
        finally:
            self.active_progress_modal = None
            self._modal_on_success_custom = None
            modal.deleteLater()
            self.drawer_manager.set_executing_state(False)

    def _run_ocr_task(self, options: Dict[str, Any]) -> None:
        page_scope = options.get("page_scope", "all")
        page_range = options.get("page_range", "")
        selected_pages = parse_page_selection(
            page_range_str=page_range,
            total_pages=self.current_page_count,
            current_page=self.current_page_num,
            page_scope=page_scope,
        )
        if not selected_pages:
            QMessageBox.warning(
                self,
                "Seleção de Páginas Inválida",
                f"O intervalo de páginas informado é inválido ou está fora do limite do documento (1 a {self.current_page_count}).\n"
                f"Use formatos como: 1-5, 8, 12-15.",
            )
            return

        if len(selected_pages) == self.current_page_count and not options.get("export_only_selected_pages", False):
            pages_arg = None
        else:
            pages_arg = selected_pages

        p = Path(self.current_file_path)
        out_file = self._resolve_output_path(options, f"{p.stem}_pesquisavel.pdf", ".pdf")
        input_path = self.current_file_path
        file_hash = self.current_file_hash

        # Verificação e confirmação de retomada de processamento anterior
        resume_state = None
        resumable = CheckpointManager.find_resumable_job(input_path, file_hash)
        if resumable:
            completed_count = len(resumable.get("completed_pages", []))
            total_saved = resumable.get("total_pages", len(selected_pages))
            reply = QMessageBox.question(
                self,
                "Retomar Processamento Anterior?",
                f"Foi detectado um processamento anterior interrompido para este documento.\n\n"
                f"• Folhas já concluídas: {completed_count} de {total_saved}\n\n"
                f"Deseja continuar de onde parou?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                resume_state = resumable
            else:
                CheckpointManager.clear_job(file_hash)

        modal = ProgressModal("Geração de PDF/A Pesquisável", len(selected_pages), self)

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        is_api = (not is_locked) and (options.get("ai_engine") == "api" and options.get("mode") != "fast")
        external_vlm = None
        if is_api:
            from src.ui.components.external_ai_consent import ExternalAIConsentModal
            from src.config.secrets import get_api_key, set_api_key
            from src.engines.providers.api_provider import DEFAULT_ENDPOINTS, normalize_model_name

            p_type = (options.get("api_provider") or getattr(settings, "api_provider_type", "gemini") or "gemini").lower()
            raw_m_name = (options.get("api_model") or getattr(settings, "api_model_name", "gemini-2.5-flash") or "gemini-2.5-flash").strip()
            m_name = "auto" if raw_m_name.lower() == "auto" else normalize_model_name(p_type, raw_m_name)
            base_url = (
                options.get("base_url")
                or options.get("api_base_url")
                or (getattr(settings, "api_base_url", "") if p_type == getattr(settings, "api_provider_type", "gemini") else None)
            )
            resolved_url = base_url or DEFAULT_ENDPOINTS.get(p_type, "https://generativelanguage.googleapis.com")
            if not ExternalAIConsentModal.request_consent_if_needed(
                self, target_url=resolved_url, model_name=m_name, provider_type=p_type
            ):
                return

            opt_key = (options.get("api_key") or "").strip()
            api_key = opt_key or get_api_key(f"api_key_{p_type}") or ""
            if opt_key:
                set_api_key(opt_key, f"api_key_{p_type}")

            if not api_key and p_type != "ollama":
                reply = QMessageBox.warning(
                    self,
                    "Chave de API Não Localizada",
                    f"Não foi localizada uma chave de API cadastrada para o provedor {p_type.upper()}.\n\n"
                    f"Deseja abrir a Central de Configurações para cadastrar sua chave no cofre seguro?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._on_nav_view_changed("settings")
                return

            from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter
            external_vlm = ExternalAPIOCRAdapter(
                provider_type=p_type,
                model_name=m_name,
                base_url=base_url,
                api_key=api_key,
            )
            if hasattr(self, "top_bar") and hasattr(self.top_bar, "set_offline_mode"):
                self.top_bar.set_offline_mode(False)
        else:
            if hasattr(self, "top_bar") and hasattr(self.top_bar, "set_offline_mode"):
                self.top_bar.set_offline_mode(True)

        def task(worker: JobWorker):
            start_t = time.time()
            ocr_kwargs = {
                "input_path": input_path,
                "output_path": out_file,
                "mode": options.get("mode", "hybrid"),
                "lang": options.get("lang", "por"),
                "force_ocr": options.get("force_ocr", False),
                "auto_deskew": options.get("auto_deskew", True),
                "enable_osd": options.get("enable_osd", True),
                "remove_blank": options.get("remove_blank", False),
                "detect_handwriting": options.get("detect_handwriting", True),
                "pdfa": options.get("pdfa", True),
                "export_markdown": options.get("export_markdown", False),
                "acceleration": options.get("acceleration") or getattr(settings, "vlm_acceleration", "auto"),
                "pages": pages_arg,
                "export_only_selected_pages": bool(options.get("export_only_selected_pages", False)),
                "model_path": options.get("model_path") or settings.selected_model_path,
                "thinking_mode": bool(options.get("thinking_mode", False)),
                "resume_state": resume_state,
                "worker": worker,
            }
            if external_vlm is not None:
                ocr_kwargs["vlm"] = external_vlm
            self._call_compatible(OCREngine.generate_searchable_pdf, **ocr_kwargs)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="OCR_PDFA_GENERATED",
                file_name=p.name,
                file_hash=file_hash,
                pages_affected=len(selected_pages),
                duration_ms=duration_ms,
                status="CANCELLED" if worker.is_cancelled else "SUCCESS",
                details=f"Saída: {out_file} | Modo: {options.get('mode', 'hybrid')}",
            )

        def on_ocr_done(m: ProgressModal, ok: bool, _msg: str):
            if external_vlm is not None and hasattr(external_vlm, "provider"):
                new_model = getattr(external_vlm.provider, "model", None)
                new_models = list(getattr(external_vlm.provider, "detected_models", None) or [])
                if new_model and (new_model != settings.api_model_name or new_models):
                    settings.api_model_name = new_model
                    if new_models:
                        settings.api_detected_models = new_models
                    settings.save()
                    self._on_settings_saved()
            self._on_task_finished(m, ok, out_file)

        worker = JobController.submit_task(task, start_immediately=False)
        self._bind_modal_worker(modal, worker, out_file, on_success_custom=on_ocr_done)

    def _run_tables_task(self, options: Dict[str, Any]) -> None:
        selected_pages = parse_page_selection(
            page_range_str=options.get("page_range", ""),
            total_pages=self.current_page_count,
            current_page=self.current_page_num,
            page_scope=options.get("page_scope", "all"),
        )
        if not selected_pages:
            QMessageBox.warning(
                self,
                "Seleção de Páginas Inválida",
                f"O intervalo de páginas informado é inválido ou está fora do limite do documento (1 a {self.current_page_count}).\n"
                f"Use formatos como: 1-5, 8, 12-15.",
            )
            return

        p = Path(self.current_file_path)
        out_xlsx = self._resolve_output_path(options, f"{p.stem}_tabelas.xlsx", ".xlsx")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        method = options.get("method", "lattice")
        add_sum = options.get("add_total_sum", True)
        merge_spans = bool(options.get("merge_spans", True))
        convert_float = bool(options.get("convert_float", True))

        modal = ProgressModal("Extração Tabular Contábil para Excel", len(selected_pages), self)

        def task(worker: JobWorker):
            start_t = time.time()
            all_grids = []
            try:
                try:
                    with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
                        total_sel = len(selected_pages)
                        for step_idx, p_num in enumerate(selected_pages, start=1):
                            if worker.is_cancelled:
                                worker.emit_finished(False, "Operação cancelada.")
                                return
                            worker.check_pause()
                            page = doc[p_num - 1]
                            grids = self._call_compatible(
                                TableExtractor.extract_tables,
                                page,
                                page_number=p_num,
                                method=method,
                                merge_spans=merge_spans,
                                convert_float=convert_float,
                            )
                            all_grids.extend(grids)
                            worker.emit_progress(step_idx, total_sel, f"Analisando folha {p_num} ({step_idx} de {total_sel})...")
                            if step_idx % BATCH_SIZE == 0:
                                MemoryGovernor.enforce_clean_cycle()
                finally:
                    MemoryGovernor.enforce_clean_cycle()

                if all_grids:
                    ExcelExporter.export_grids_to_excel(
                        all_grids,
                        out_xlsx,
                        add_total_sum_row=add_sum,
                    )

                duration_ms = int((time.time() - start_t) * 1000)
                record_audit_log(
                    action="TABLES_EXPORTED_XLSX",
                    file_name=p.name,
                    file_hash=file_hash,
                    pages_affected=len(selected_pages),
                    duration_ms=duration_ms,
                    status="SUCCESS" if all_grids else "NO_TABLES_FOUND",
                    details=f"Grades extraídas: {len(all_grids)} (modo: {method}, páginas processadas: {len(selected_pages)})",
                )
                worker.signals.result_ready.emit({"count": len(all_grids), "path": out_xlsx})
                worker.emit_finished(True, out_xlsx if all_grids else "")
            except Exception as err:
                duration_ms = int((time.time() - start_t) * 1000)
                safe_err = sanitize_error_message(str(err))
                record_audit_log(
                    action="TABLES_EXPORTED_XLSX",
                    file_name=p.name,
                    file_hash=file_hash,
                    pages_affected=len(selected_pages),
                    duration_ms=duration_ms,
                    status="ERROR",
                    details=f"Falha na extração tabular: {safe_err}",
                )
                raise

        worker = JobController.submit_task(task, start_immediately=False)

        def on_tables_done(m: ProgressModal, ok: bool, msg: str):
            m.accept()
            if not ok:
                self.toast.show_message("Extração de tabelas cancelada.", severity="warning")
                return
            if msg and Path(msg).is_file():
                self.toast.show_message(
                    "Planilha contábil exportada com sucesso!",
                    action_label="Abrir Excel",
                    action_fn=lambda: self._safe_open_external(msg),
                )
            else:
                QMessageBox.information(
                    self,
                    "Extração de Tabelas",
                    "Nenhuma grade tabular contábil foi identificada nas páginas deste documento.",
                )

        self._bind_modal_worker(modal, worker, out_xlsx, on_success_custom=on_tables_done)

    def _run_ner_task(self, options: Dict[str, Any]) -> None:
        allowed: Set[str] = set()
        if options.get("scan_cpf", True):
            allowed.add("CPF")
        if options.get("scan_cnpj", True):
            allowed.add("CNPJ")
        if options.get("scan_valor", True):
            allowed.add("VALOR_BRL")
        if options.get("scan_data", True):
            allowed.add("DATA")
        if options.get("scan_processo", False):
            allowed.add("PROCESSO_SEI")
        if options.get("scan_lgpd_extra", False):
            allowed.update({"EMAIL", "TELEFONE", "PESSOA_LGPD"})

        if not allowed:
            QMessageBox.warning(self, "AuditNER", "Selecione ao menos uma classe de entidade para rastrear.")
            return

        self.active_ner_types = allowed
        strict_mod11 = bool(options.get("strict_mod11", False))
        self.ner_strict_mod11 = strict_mod11
        self._ner_entities_cache.clear()

        export_xlsx = bool(options.get("export_xlsx", False))
        redact_pdf = bool(options.get("redact_pdf", False))
        input_path = self.current_file_path
        p = Path(input_path)
        file_name = p.name
        file_hash = self.current_file_hash
        page_count = self.current_page_count
        session_id = self.current_session_id

        custom_ner_out = (options.get("output_path") or "").strip()
        if custom_ner_out:
            custom_p = Path(custom_ner_out)
            if custom_p.exists() and custom_p.is_dir():
                xlsx_out = self._resolve_output_path(options, f"{p.stem}_entidades_ner.xlsx", ".xlsx")
                redact_out = self._resolve_output_path(options, f"{p.stem}_tarjado_lgpd.pdf", ".pdf")
            elif custom_p.suffix.lower() == ".pdf":
                redact_out = self._resolve_output_path(options, f"{p.stem}_tarjado_lgpd.pdf", ".pdf")
                xlsx_out = str(Path(redact_out).with_suffix(".xlsx"))
            elif custom_p.suffix.lower() == ".xlsx":
                xlsx_out = self._resolve_output_path(options, f"{p.stem}_entidades_ner.xlsx", ".xlsx")
                redact_out = str(Path(xlsx_out).with_suffix(".pdf"))
            else:
                xlsx_out = self._resolve_output_path(options, f"{p.stem}_entidades_ner.xlsx", ".xlsx")
                redact_out = self._resolve_output_path(options, f"{p.stem}_tarjado_lgpd.pdf", ".pdf")
        else:
            xlsx_out = str(p.with_name(f"{p.stem}_entidades_ner.xlsx"))
            redact_out = str(p.with_name(f"{p.stem}_tarjado_lgpd.pdf"))

        modal = ProgressModal("Rastreamento de Entidades (AuditNER)", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            all_entities = []
            page_records = []
            page_cache: Dict[int, List[Any]] = {}
            try:
                with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
                    for p_num in range(1, page_count + 1):
                        if worker.is_cancelled:
                            worker.emit_finished(False, "Cancelado")
                            return
                        worker.check_pause()
                        ents = AuditNER.find_entities_in_page(
                            doc[p_num - 1],
                            page_number=p_num,
                            allowed_types=allowed,
                            strict_mod11=strict_mod11,
                            use_ocr_fallback=True,
                        )
                        page_cache[p_num] = ents
                        all_entities.extend(ents)
                        page_records.append({
                            "page_number": p_num,
                            "has_native_text": True,
                            "ocr_applied": False,
                            "tables_count": 0,
                            "entities_count": len(ents),
                            "rotation": 0,
                        })
                        worker.emit_progress(p_num, page_count, f"Auditando entidades na folha {p_num}...")
                        if p_num % BATCH_SIZE == 0:
                            MemoryGovernor.enforce_clean_cycle()
            finally:
                MemoryGovernor.enforce_clean_cycle()

            generated_files: List[str] = []
            if export_xlsx and all_entities:
                AuditNER.export_entities_to_excel(all_entities, xlsx_out)
                generated_files.append(xlsx_out)

            if redact_pdf and all_entities:
                AuditNER.apply_redactions_to_pdf(
                    input_path,
                    redact_out,
                    all_entities,
                    redact_types=allowed,
                )
                generated_files.append(redact_out)

            if session_id is not None and page_records:
                save_pages_metadata(session_id, page_records)
                if all_entities:
                    save_ner_entities(session_id, all_entities)

            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="AUDIT_NER_SCAN",
                file_name=file_name,
                file_hash=file_hash,
                pages_affected=page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Entidades: {len(all_entities)} ({', '.join(sorted(allowed))})",
            )
            worker.signals.result_ready.emit({"cache": page_cache, "files": generated_files})
            worker.emit_finished(True, str(len(all_entities)))

        worker = JobController.submit_task(task, start_immediately=False)
        generated_holder: Dict[str, Any] = {"files": []}

        def on_ner_result(payload: Any):
            if isinstance(payload, dict):
                self._ner_entities_cache = payload.get("cache", {})
                generated_holder["files"] = payload.get("files", [])

        worker.signals.result_ready.connect(on_ner_result)

        def on_ner_done(m: ProgressModal, ok: bool, count_str: str):
            m.accept()
            if not ok:
                return
            self._render_current_page()
            extra_msg = ""
            if generated_holder["files"]:
                extra_msg = "\n\nArquivos gerados:\n" + "\n".join(generated_holder["files"])
            QMessageBox.information(
                self,
                "AuditNER Concluído",
                f"Mapeamento finalizado em {page_count} folha(s)!\n"
                f"Total de entidades identificadas: {count_str}\n\n"
                f"As marcações visuais foram destacadas no palco A4.{extra_msg}",
            )

        self._bind_modal_worker(modal, worker, input_path, on_success_custom=on_ner_done)

    def _run_ai_task(self, options: Dict[str, Any]) -> None:
        custom_prompt = options.get("custom_prompt", "")
        doc_lang = options.get("lang") or getattr(settings, "ocr_language", "por") or "por"
        page_scope = options.get("page_scope") or options.get("scope", "current")
        page_range = options.get("page_range", "")
        input_path = self.current_file_path
        p = Path(input_path)
        file_name = p.name
        file_hash = self.current_file_hash
        page_count = self.current_page_count

        selected_pages = parse_page_selection(
            page_range_str=page_range,
            total_pages=self.current_page_count,
            current_page=self.current_page_num,
            page_scope=page_scope,
        )
        if not selected_pages:
            QMessageBox.warning(
                self,
                "Seleção de Páginas Inválida",
                f"O intervalo de páginas informado é inválido ou está fora do limite do documento (1 a {self.current_page_count}).\n"
                f"Use formatos como: 1-5, 8, 12-15.",
            )
            return

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        is_api = (not is_locked) and (
            options.get("ai_engine") == "api"
            or (options.get("ai_engine") is None and getattr(settings, "ai_engine_type", "local") == "api")
        )

        # Se o usuário escolheu API Externa: valida consentimento e credenciais
        if is_api:
            from src.config.secrets import get_api_key, set_api_key
            from src.engines.providers.api_provider import DEFAULT_ENDPOINTS, normalize_model_name
            provider_type = (options.get("api_provider") or settings.api_provider_type or "gemini").lower()
            raw_opt_model = (options.get("api_model") or settings.api_model_name or "auto").strip()
            model_name = "auto" if raw_opt_model.lower() == "auto" else normalize_model_name(provider_type, raw_opt_model)
            base_url = (
                options.get("base_url")
                or options.get("api_base_url")
                or (settings.api_base_url if provider_type == getattr(settings, "api_provider_type", "gemini") else None)
            )
            resolved_url = base_url or DEFAULT_ENDPOINTS.get(provider_type, "https://generativelanguage.googleapis.com")

            # 1. Consentimento explícito por destino na sessão (LGPD / Soberania)
            if not ExternalAIConsentModal.request_consent_if_needed(
                self, target_url=resolved_url, model_name=model_name, provider_type=provider_type
            ):
                return
            opt_key = (options.get("api_key") or "").strip()
            api_key = opt_key or get_api_key(f"api_key_{provider_type}") or ""
            if opt_key:
                set_api_key(opt_key, f"api_key_{provider_type}")

            if not api_key and provider_type != "ollama":
                reply = QMessageBox.warning(
                    self,
                    "Chave de API Não Localizada",
                    f"Não foi localizada uma chave de API cadastrada para o provedor {provider_type.upper()}.\n\n"
                    f"Deseja abrir a Central de Configurações para cadastrar sua chave no cofre seguro?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._on_nav_view_changed("settings")
                return

            # Atualiza telemetria superior indicando uso de API externa
            if hasattr(self, "top_bar") and hasattr(self.top_bar, "set_offline_mode"):
                self.top_bar.set_offline_mode(False)

            suffix = "_transcricao_api.md" if len(selected_pages) > 1 else f"_folha_{selected_pages[0]}_api.md"
            out_md = self._resolve_output_path(options, f"{p.stem}{suffix}", ".md")
            modal = ProgressModal(f"Transcrição via {provider_type.upper()} ({model_name})", len(selected_pages), self)

            # Compila regras institucionais ativas
            active_rule_codes = options.get("active_rules", [])
            rules_all = get_all_prompt_rules()
            active_rules_list = [
                r.get("system_prompt") or r.get("description") or r.get("instruction", "")
                for r in rules_all
                if r.get("code") in active_rule_codes
            ]
            rules_prompt_str = "\n".join(active_rules_list)

            detected_info: Dict[str, Any] = {"model": None, "models": []}

            def task(worker: JobWorker):
                start_t = time.time()
                try:
                    provider = ExternalAPIProvider(
                        base_url=base_url,
                        model=model_name,
                        api_key=api_key,
                        provider_type=provider_type,
                        timeout_seconds=settings.api_timeout_seconds,
                    )
                    all_sections = []
                    with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
                        total_p = len(selected_pages)
                        for step_idx, p_num in enumerate(selected_pages, start=1):
                            if worker.is_cancelled:
                                duration_ms = int((time.time() - start_t) * 1000)
                                record_audit_log(
                                    action="EXTERNAL_AI_TRANSCRIPTION",
                                    file_name=file_name,
                                    file_hash=file_hash,
                                    pages_affected=step_idx - 1,
                                    duration_ms=duration_ms,
                                    status="CANCELLED",
                                    details=f"Provedor: {provider_type.upper()} | Modelo: {provider.model} | Cancelado pelo usuário.",
                                )
                                worker.emit_finished(False, "Cancelado pelo usuário.")
                                return
                            worker.check_pause()
                            worker.emit_progress(step_idx - 1, total_p, f"Enviando folha {p_num} para {provider_type.upper()} ({step_idx}/{total_p})...")
                            from src.engines.ocr.preprocess import clamp_safe_dpi

                            pg = doc[p_num - 1]
                            safe_dpi = clamp_safe_dpi(pg.rect, 200)
                            pix = pg.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
                            img_bytes = pix.tobytes("png")
                            pix = None

                            page_text = self._call_compatible(
                                provider.transcribe_page,
                                image_bytes=img_bytes,
                                prompt=custom_prompt,
                                rules_prompt=rules_prompt_str,
                                lang=doc_lang,
                            )
                            all_sections.append(f"## Folha {p_num}\n\n{page_text}\n")
                            worker.emit_progress(step_idx, total_p, f"Folha {p_num} transcrita.")
                            if step_idx % BATCH_SIZE == 0:
                                MemoryGovernor.enforce_clean_cycle()

                    used_model = provider.model
                    detected_info["model"] = used_model
                    detected_info["models"] = list(provider.detected_models or [])

                    final_content = (
                        f"# Transcrição Documental — {file_name}\n"
                        f"*Motor:* {provider_type.upper()} ({used_model}) • *Data/Hora:* {time.strftime('%d/%m/%Y %H:%M:%S')}\n\n"
                        + "\n---\n\n".join(all_sections)
                    )
                    write_text_atomic(Path(out_md), final_content)

                    duration_ms = int((time.time() - start_t) * 1000)
                    record_audit_log(
                        action="EXTERNAL_AI_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=len(selected_pages),
                        duration_ms=duration_ms,
                        status="SUCCESS" if not worker.is_cancelled else "CANCELLED",
                        details=f"Provedor: {provider_type.upper()} | Modelo: {used_model} | Saída: {out_md}",
                    )
                    worker.emit_finished(not worker.is_cancelled, out_md)
                except Exception as err:
                    duration_ms = int((time.time() - start_t) * 1000)
                    safe_err = sanitize_error_message(str(err), api_key)
                    logger.warning(f"Falha na transcrição via API externa ({provider_type}): {safe_err}")
                    record_audit_log(
                        action="EXTERNAL_AI_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=len(selected_pages),
                        duration_ms=duration_ms,
                        status="ERROR",
                        details=f"Falha na API ({provider_type}): {safe_err}",
                    )
                    worker.emit_error(f"Falha na API ({provider_type.upper()})", safe_err)
                    worker.emit_finished(False, safe_err)

            worker = JobController.submit_task(task, start_immediately=False)

            def on_api_done(m: ProgressModal, ok: bool, md_file: str):
                m.accept()
                new_model = detected_info.get("model")
                new_models = detected_info.get("models") or []
                if new_model and (new_model != settings.api_model_name or new_models):
                    settings.api_model_name = new_model
                    if new_models:
                        settings.api_detected_models = new_models
                    settings.save()
                    self._on_settings_saved()
                if ok and md_file and Path(md_file).is_file():
                    self.toast.show_message(
                        f"Transcrição via {provider_type.upper()} concluída com sucesso!",
                        action_label="Abrir Markdown",
                        action_fn=lambda: self.load_markdown_file(md_file),
                    )

            self._bind_modal_worker(modal, worker, out_md, on_success_custom=on_api_done)
            return

        # Modo Local (Offline — NuExtract3 / Qwen3-VL)
        thinking_mode = bool(options.get("thinking_mode", False))
        model_path = options.get("model_path") or settings.selected_model_path
        acceleration = options.get("acceleration") or getattr(settings, "vlm_acceleration", "auto")

        if hasattr(self, "top_bar") and hasattr(self.top_bar, "set_offline_mode"):
            self.top_bar.set_offline_mode(True)

        if page_scope in ("all", "custom") or len(selected_pages) > 1 or bool(page_range.strip()):
            suffix = "_transcricao_completa.md" if (page_scope == "all" and len(selected_pages) == page_count) else "_transcricao_selecao.md"
            out_md = self._resolve_output_path(options, f"{p.stem}{suffix}", ".md")
            modal = ProgressModal("Transcrição com IA Local (VLM)", len(selected_pages), self)

            def task(worker: JobWorker):
                start_t = time.time()
                try:
                    self._call_compatible(
                        LocalAIEngine.transcribe_document,
                        input_path=input_path,
                        output_md_path=out_md,
                        custom_prompt=custom_prompt,
                        pages=selected_pages,
                        worker=worker,
                        model_path=model_path,
                        thinking_mode=thinking_mode,
                        lang=doc_lang,
                        acceleration=acceleration,
                    )
                    duration_ms = int((time.time() - start_t) * 1000)
                    record_audit_log(
                        action="LOCAL_AI_DOCUMENT_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=len(selected_pages),
                        duration_ms=duration_ms,
                        status="CANCELLED" if worker.is_cancelled else "SUCCESS",
                        details=f"Arquivo gerado: {out_md}",
                    )
                    worker.emit_finished(not worker.is_cancelled, out_md)
                except Exception as err:
                    duration_ms = int((time.time() - start_t) * 1000)
                    safe_err = sanitize_error_message(str(err))
                    record_audit_log(
                        action="LOCAL_AI_DOCUMENT_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=len(selected_pages),
                        duration_ms=duration_ms,
                        status="ERROR",
                        details=f"Falha na IA Local: {safe_err}",
                    )
                    raise

            worker = JobController.submit_task(task, start_immediately=False)

            def on_ai_all_done(m: ProgressModal, ok: bool, md_file: str):
                m.accept()
                if ok and md_file and Path(md_file).is_file():
                    self.toast.show_message(
                        "Transcrição com IA concluída com sucesso!",
                        action_label="Abrir Markdown",
                        action_fn=lambda: self.load_markdown_file(md_file),
                    )

            self._bind_modal_worker(modal, worker, out_md, on_success_custom=on_ai_all_done)

        else:
            target_page = selected_pages[0]
            out_md = self._resolve_output_path(options, f"{p.stem}_folha_{target_page}_transcricao.md", ".md")
            modal = ProgressModal(f"Transcrição VLM — Folha {target_page}", 1, self)

            def task(worker: JobWorker):
                start_t = time.time()
                try:
                    worker.emit_progress(0, 1, f"Renderizando folha {target_page} em 200 DPI e aplicando IA...")
                    with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
                        from src.engines.ocr.preprocess import clamp_safe_dpi

                        pg = doc[target_page - 1]
                        safe_dpi = clamp_safe_dpi(pg.rect, 200)
                        pix = pg.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
                        img_bytes = pix.tobytes("png")
                        pix = None

                    if worker.is_cancelled:
                        worker.emit_finished(False, "Operação cancelada.")
                        return

                    res_text = self._call_compatible(
                        LocalAIEngine.transcribe_with_rules,
                        img_bytes,
                        custom_prompt,
                        model_path=model_path,
                        thinking_mode=thinking_mode,
                        lang=doc_lang,
                        acceleration=acceleration,
                    )

                    if worker.is_cancelled:
                        worker.emit_finished(False, "Operação cancelada.")
                        return

                    # Grava transcrição em formato Markdown ao lado do PDF de forma atômica
                    write_text_atomic(Path(out_md), res_text)

                    duration_ms = int((time.time() - start_t) * 1000)
                    record_audit_log(
                        action="LOCAL_AI_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=1,
                        duration_ms=duration_ms,
                        status="SUCCESS",
                        details=f"Folha {target_page} processada. Saída: {out_md}",
                    )
                    worker.emit_progress(1, 1, "Transcrição concluída.")
                    worker.emit_finished(True, res_text)
                except Exception as err:
                    duration_ms = int((time.time() - start_t) * 1000)
                    safe_err = sanitize_error_message(str(err))
                    record_audit_log(
                        action="LOCAL_AI_TRANSCRIPTION",
                        file_name=file_name,
                        file_hash=file_hash,
                        pages_affected=1,
                        duration_ms=duration_ms,
                        status="ERROR",
                        details=f"Falha na IA Local (folha {target_page}): {safe_err}",
                    )
                    raise

            worker = JobController.submit_task(task, start_immediately=False)

            def on_ai_done(m: ProgressModal, ok: bool, res_text: str):
                m.accept()
                if ok and res_text:
                    QMessageBox.information(self, "Transcrição com IA Especialista", res_text)

            self._bind_modal_worker(modal, worker, input_path, on_success_custom=on_ai_done)

    def _safe_open_external(self, path: str) -> None:
        """Abre um arquivo ou diretório no sistema operacional com tratamento de exceções."""
        try:
            if not Path(path).exists():
                QMessageBox.warning(self, "Arquivo Não Encontrado", f"O caminho não existe:\n{path}")
                return
            if hasattr(os, "startfile"):
                os.startfile(path)
        except Exception as e:
            logger.error(f"Erro ao abrir caminho externo {path}: {e}")
            QMessageBox.warning(self, "Erro ao Abrir Arquivo", str(e))

    @Slot(bool, str)
    def _on_worker_finished_slot(self, ok: bool, msg: str) -> None:
        self._refresh_catalogue_metrics()
        modal = self.active_progress_modal
        if modal is None:
            return
        if self._active_worker_had_error and not ok:
            # Erro crítico já foi apresentado por _on_worker_error_slot; não exibir toast de cancelamento
            return
        if self._modal_on_success_custom is not None:
            self._modal_on_success_custom(modal, ok, msg)
        else:
            self._on_task_finished(modal, ok, self._modal_output_path)

    @Slot(str, str)
    def _on_worker_error_slot(self, title: str, details: str) -> None:
        self._active_worker_had_error = True
        modal = self.active_progress_modal
        if modal is None:
            return
        self._on_task_error(modal, title, details)

    def _on_task_finished(self, modal: ProgressModal, success: bool, output_path: str) -> None:
        modal.accept()
        if success and output_path:
            self.toast.show_message(
                "Tarefa concluída com sucesso!",
                action_label="Abrir Arquivo",
                action_fn=lambda: (
                    self.load_pdf_file(output_path)
                    if output_path.lower().endswith(".pdf")
                    else self._safe_open_external(output_path)
                ),
            )
        elif not success and not self._active_worker_had_error:
            self.toast.show_message("Operação cancelada pelo usuário.", severity="warning")

    def _on_task_error(self, modal: ProgressModal, title: str, details: str) -> None:
        modal.reject()
        self.drawer_manager.set_executing_state(False)
        QMessageBox.critical(self, title, f"Ocorreu uma falha durante o processamento:\n{details}")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.reposition()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Garante encerramento limpo de threads, modelos locais e conexões SQLite."""
        if JobController.is_running():
            reply = QMessageBox.question(
                self,
                "Processamento em Andamento",
                "Existe uma tarefa em execução no AuditPDF.\n"
                "Deseja interromper o processamento e fechar a aplicação com segurança?\n"
                "(O progresso realizado será preservado em checkpoint para retomada posterior)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        try:
            for tw in list(self._active_thumb_workers):
                tw.cancel()
            if self._thumb_worker is not None:
                self._thumb_worker.cancel()
            JobController.shutdown(wait_ms=3000)
            self._active_thumb_workers.clear()
            LocalAIEngine.unload_model()
            close_connection()
        except Exception as e:
            logger.error(f"Erro durante encerramento da aplicação: {e}")
        super().closeEvent(event)
