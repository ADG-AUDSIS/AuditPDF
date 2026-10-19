"""
Janela Principal Unificada do AuditPDF (Shell da Aplicação).
Orquestra as 4 colunas desacopladas, eventos de drag-and-drop e execução assíncrona.
AuditPDF - CGM-Rio.
"""
import os
import time
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Set

import fitz
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QFileDialog, QMessageBox, QApplication
)
from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QShortcut, QPixmap, QImage, QKeySequence, QCloseEvent, QResizeEvent
)

from src.config.constants import APP_NAME, APP_SUBTITLE, APP_VERSION
from src.ui.components.nav_rail import NavRail
from src.ui.components.library_sidebar import LibrarySidebar
from src.ui.components.stage_viewport import StageViewport
from src.ui.drawers.drawer_manager import DrawerManager
from src.ui.components.progress_modal import ProgressModal
from src.ui.components.help_modal import HelpModal
from src.ui.components.toast import ToastNotification
from src.ui.components.icon_provider import IconProvider

from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.ocr_engine import OCREngine
from src.engines.table_extractor import TableExtractor
from src.engines.excel_exporter import ExcelExporter
from src.engines.audit_ner import AuditNER
from src.engines.compressor import PDFCompressor
from src.engines.comparator import PDFComparator
from src.engines.local_ai_engine import LocalAIEngine

from src.core.job_controller import JobController, JobWorker
from src.utils.hasher import compute_file_sha256
from src.db.repository import (
    create_session, save_pages_metadata, record_audit_log, get_recent_audit_logs
)
from src.db.connection import close_connection

logger = logging.getLogger("AuditPDF.MainWindow")


class MainWindow(QMainWindow):
    """Janela principal unificada contendo as 4 colunas dos wireframes."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — {APP_SUBTITLE} (v{APP_VERSION})")
        self.setWindowIcon(IconProvider.get_diamond_logo_icon(64))
        self.resize(1340, 840)
        self.setMinimumSize(1024, 680)

        self.current_file_path: Optional[str] = None
        self.current_file_hash: str = ""
        self.current_session_id: Optional[int] = None
        self.current_page_count: int = 0
        self.current_page_num: int = 1
        self.active_ner_types: Optional[Set[str]] = None

        self.active_progress_modal: Optional[ProgressModal] = None
        self._thumb_worker: Optional[JobWorker] = None

        self._init_ui()
        self._setup_shortcuts()

    def _init_ui(self) -> None:
        central_widget = QWidget()
        central_widget.setObjectName("CentralWidget")
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Coluna 1: Trilho de Ícones (60px)
        self.nav_rail = NavRail(self)
        self.nav_rail.view_changed.connect(self._on_nav_view_changed)
        main_layout.addWidget(self.nav_rail)

        # Coluna 2: Biblioteca Lateral (retrátil)
        self.library_sidebar = LibrarySidebar(self)
        self.library_sidebar.file_selected.connect(self.load_pdf_file)
        self.library_sidebar.add_file_requested.connect(self._prompt_open_file)
        main_layout.addWidget(self.library_sidebar)

        # Coluna 3: Palco Central (Stage Viewport)
        self.stage_viewport = StageViewport(self)
        self.stage_viewport.btn_toggle_lib.clicked.connect(self.library_sidebar.toggle_collapse)
        self.stage_viewport.file_dropped.connect(self.load_pdf_file)
        self.stage_viewport.quick_action_clicked.connect(self._on_quick_action)
        self.stage_viewport.page_changed.connect(self._on_page_changed)
        self.stage_viewport.clear_file_requested.connect(self._clear_current_document)
        self.stage_viewport.search_changed.connect(self._on_global_search_changed)
        self.stage_viewport.search_submitted.connect(self._on_global_search_submitted)
        self.stage_viewport.page_grid.page_rotate_requested.connect(self._rotate_single_page)
        self.stage_viewport.page_grid.page_delete_requested.connect(self._on_grid_page_delete_toggled)
        main_layout.addWidget(self.stage_viewport, stretch=1)

        # Coluna 4: Gaveta Lateral Direita (360px - Drawer Pattern)
        self.drawer_manager = DrawerManager(self)
        self.drawer_manager.execute_task_requested.connect(self._execute_tool_task)
        main_layout.addWidget(self.drawer_manager)

        # Toast flutuante de alertas
        self.toast = ToastNotification(self)

    def _setup_shortcuts(self) -> None:
        """Registra os atalhos globais de teclado especificados no SAD e wireframes."""
        QShortcut(QKeySequence("Ctrl+O"), self, self._prompt_open_file)
        QShortcut(QKeySequence("Ctrl+P"), self, lambda: self.drawer_manager.open_tool("ocr"))
        QShortcut(QKeySequence("Ctrl+E"), self, lambda: self.drawer_manager.open_tool("tables"))
        QShortcut(QKeySequence("Ctrl+K"), self, lambda: self.stage_viewport.search_input.setFocus())
        QShortcut(QKeySequence("R"), self, lambda: self._rotate_single_page(self.current_page_num))
        QShortcut(QKeySequence("Delete"), self, lambda: self._delete_single_page(self.current_page_num))
        QShortcut(QKeySequence("Ctrl++"), self, self.stage_viewport._zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, self.stage_viewport._zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, self.stage_viewport._zoom_out)
        QShortcut(QKeySequence("Ctrl+0"), self, self.stage_viewport._zoom_reset)
        QShortcut(QKeySequence("Escape"), self, self.drawer_manager.show_catalogue)

    def _prompt_open_file(self) -> None:
        """Abre diálogo do sistema operacional para seleção de arquivos PDF."""
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self,
                "Selecionar Documento PDF ou Autos do SEI-Rio",
                "",
                "Arquivos PDF (*.pdf);;Todos os Arquivos (*.*)"
            )
            if file_path:
                self.load_pdf_file(file_path)
        except Exception as e:
            logger.exception("Erro ao selecionar arquivo:")
            QMessageBox.critical(self, "Erro", f"Não foi possível selecionar o arquivo:\n{e}")

    def load_pdf_file(self, file_path: str) -> None:
        """Carrega e indexa um arquivo PDF localmente de forma responsiva (RNF01 / RF04)."""
        p = Path(file_path)
        if not p.is_file():
            QMessageBox.warning(self, "Arquivo Não Encontrado", f"O arquivo {file_path} não existe.")
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info = PDFStructuralEngine.get_document_info(file_path)
            self.current_file_path = str(p)
            self.current_page_count = info["page_count"]
            self.current_page_num = 1
            self.current_file_hash = compute_file_sha256(file_path)

            # Registra no banco SQLite local
            self.current_session_id = create_session(
                file_path=str(p),
                original_hash=self.current_file_hash,
                page_count=self.current_page_count,
                file_size_bytes=info["file_size_bytes"]
            )

            # Atualiza a interface imediatamente
            self.library_sidebar.add_active_file(str(p), self.current_page_count)
            self.stage_viewport.show_document(str(p), self.current_page_count, initial_page=1)

            # Renderiza a folha 1 em alta resolução na prancha A4
            self._render_current_page()

            # Inicializa os cartões do grid e carrega miniaturas de forma assíncrona
            self.stage_viewport.page_grid.populate_pages(self.current_page_count, {})
            self._load_grid_thumbnails_async(str(p), self.current_page_count)

            self.toast.show_message(f"Arquivo carregado: {p.name} ({self.current_page_count} folhas)")
            logger.info(f"Documento carregado: {file_path} com {self.current_page_count} páginas.")

        except Exception as e:
            logger.exception("Falha ao abrir PDF:")
            QMessageBox.critical(self, "Erro ao Abrir PDF", f"Não foi possível abrir o documento:\n{e}")
        finally:
            QApplication.restoreOverrideCursor()

    def _render_current_page(self) -> None:
        """Renderiza a folha atual no palco A4 com entidades mapeadas."""
        if not self.current_file_path:
            return

        try:
            qimg = PDFStructuralEngine.render_page_qimage(
                self.current_file_path, self.current_page_num, zoom=1.0
            )
            entities = AuditNER.scan_document(
                self.current_file_path,
                pages=[self.current_page_num],
                allowed_types=self.active_ner_types,
            )
            self.stage_viewport.set_a4_page(qimg, entities)
        except Exception as e:
            logger.error(f"Erro ao renderizar folha {self.current_page_num}: {e}")

    def _load_grid_thumbnails_async(self, file_path: str, page_count: int) -> None:
        """Carrega miniaturas leves em 72 DPI em background via QImage (thread-safe)."""
        if self._thumb_worker is not None:
            self._thumb_worker.cancel()

        limit = min(page_count, 100)

        def thumb_task(worker: JobWorker):
            batch: Dict[int, QImage] = {}
            for i in range(1, limit + 1):
                if worker.is_cancelled:
                    return
                try:
                    qimg = PDFStructuralEngine.render_thumbnail_qimage(file_path, i, dpi=72)
                    batch[i] = qimg
                    if len(batch) >= 8 or i == limit:
                        worker.signals.result_ready.emit({"file_path": file_path, "batch": dict(batch)})
                        batch.clear()
                except Exception as ex:
                    logger.debug(f"Falha ao gerar miniatura da página {i}: {ex}")

        worker = JobWorker(thumb_task)
        worker.signals.result_ready.connect(self._on_thumbnails_batch_ready)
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

    def _on_grid_page_delete_toggled(self, page_num: int) -> None:
        """Exibe feedback visual quando o usuário marca/desmarca uma folha no Grid para exclusão."""
        try:
            card = self.stage_viewport.page_grid.cards.get(page_num)
            if card is not None:
                marked_count = sum(1 for c in self.stage_viewport.page_grid.cards.values() if c.is_deleted)
                if card.is_deleted:
                    self.toast.show_message(
                        f"Folha {page_num} marcada para exclusão ({marked_count} selecionada(s)).",
                        action_label="Remover Agora",
                        action_fn=lambda: self.drawer_manager.open_tool("remove-pages"),
                    )
                else:
                    self.toast.show_message(f"Marcação de exclusão removida da folha {page_num}.")
        except Exception as e:
            logger.error(f"Erro ao alternar marcação de exclusão na folha {page_num}: {e}")

    def _on_quick_action(self, tool_id: str) -> None:
        try:
            self.drawer_manager.open_tool(tool_id)
        except Exception as e:
            logger.error(f"Erro ao abrir ação rápida {tool_id}: {e}")

    def _on_global_search_changed(self, query: str) -> None:
        """Filtra o catálogo de ferramentas em tempo real enquanto o usuário digita."""
        try:
            self.drawer_manager.catalogue.filter_tools(query)
        except Exception as e:
            logger.debug(f"Erro ao filtrar catálogo: {e}")

    def _on_global_search_submitted(self, query: str) -> None:
        """Busca termo textual ou entidade no PDF ativo ao pressionar Enter na busca."""
        try:
            term = query.strip()
            if not term or not self.current_file_path:
                return

            matched_pages: List[int] = []
            with fitz.open(self.current_file_path) as doc:
                for idx, page in enumerate(doc):
                    text = page.get_text("text") or ""
                    if term.lower() in text.lower():
                        matched_pages.append(idx + 1)

            if matched_pages:
                # Escolhe a próxima página a partir da atual, ou a primeira encontrada
                next_pages = [p for p in matched_pages if p > self.current_page_num]
                target_page = next_pages[0] if next_pages else matched_pages[0]
                self.stage_viewport.go_to_page(target_page)
                self.toast.show_message(
                    f"Termo '{term}' localizado em {len(matched_pages)} folha(s). Exibindo fl. {target_page}."
                )
            else:
                self.toast.show_message(
                    f"Nenhuma ocorrência de '{term}' localizada no texto deste PDF.",
                    severity="warning"
                )
        except Exception as e:
            logger.error(f"Erro na busca textual do PDF: {e}")

    def _on_nav_view_changed(self, view_name: str) -> None:
        try:
            if view_name == "home":
                self.drawer_manager.show_catalogue()
            elif view_name == "viewer":
                if self.current_file_path:
                    self.stage_viewport.stack.setCurrentIndex(1)
                else:
                    self.toast.show_message("Abra um documento PDF para acessar o Visualizador.", severity="warning")
                    self.nav_rail.set_active_view("home", emit_signal=False)
            elif view_name == "history":
                self._show_history_dialog()
                self.nav_rail.set_active_view(
                    "viewer" if self.current_file_path else "home", emit_signal=False
                )
            elif view_name == "help":
                modal = HelpModal(self)
                modal.exec()
                self.nav_rail.set_active_view(
                    "viewer" if self.current_file_path else "home", emit_signal=False
                )
        except Exception as e:
            logger.exception("Erro na navegação lateral:")
            QMessageBox.warning(self, "Erro de Navegação", str(e))

    def _show_history_dialog(self) -> None:
        """Exibe os registros imutáveis da trilha de auditoria local."""
        try:
            logs = get_recent_audit_logs(limit=25)
            text_lines = ["<h3>Trilha de Auditoria Imutável (SQLite Local):</h3>"]
            if not logs:
                text_lines.append("<p>Nenhuma operação registrada ainda nesta estação.</p>")
            else:
                text_lines.append("<table border='1' cellpadding='4' style='border-collapse:collapse; width:100%; font-size:11px;'>")
                text_lines.append("<tr style='background:#f1f5f9;'><th>Data/Hora (UTC)</th><th>Ação</th><th>Arquivo</th><th>Páginas</th><th>Duração</th><th>Status</th></tr>")
                for log in logs:
                    text_lines.append(
                        f"<tr><td>{log['timestamp'][:19]}</td><td><b>{log['action']}</b></td><td>{log['file_name']}</td>"
                        f"<td>{log['pages_affected']}</td><td>{log['duration_ms']}ms</td><td>{log['status']}</td></tr>"
                    )
                text_lines.append("</table>")

            msg = QMessageBox(self)
            msg.setWindowTitle("Trilha de Auditoria Local — AuditPDF")
            msg.setTextFormat(Qt.RichText)
            msg.setText("\n".join(text_lines))
            msg.exec()
        except Exception as e:
            logger.exception("Erro ao exibir trilha de auditoria:")
            QMessageBox.warning(self, "Erro ao Carregar Histórico", str(e))

    def _clear_current_document(self) -> None:
        if self._thumb_worker is not None:
            self._thumb_worker.cancel()
        self.current_file_path = None
        self.current_file_hash = ""
        self.current_page_count = 0
        self.active_ner_types = None
        self.stage_viewport.show_empty_state()
        self.toast.show_message("Documento descarregado.")

    def _rotate_single_page(self, page_num: int) -> None:
        if not self.current_file_path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            PDFStructuralEngine.rotate_pages(
                self.current_file_path, {page_num: 90}, self.current_file_path
            )
            self._render_current_page()
            # Atualiza miniatura da página rotacionada
            qimg = PDFStructuralEngine.render_thumbnail_qimage(self.current_file_path, page_num, dpi=72)
            self._on_thumbnails_batch_ready({"file_path": self.current_file_path, "batch": {page_num: qimg}})
            self.toast.show_message(f"Folha {page_num} rotacionada em 90°.")
        except Exception as e:
            logger.exception("Erro ao rotacionar folha:")
            QMessageBox.warning(self, "Erro ao Rotacionar", str(e))
        finally:
            QApplication.restoreOverrideCursor()

    def _delete_single_page(self, page_num: int) -> None:
        if not self.current_file_path:
            return
        if self.current_page_count <= 1:
            self.toast.show_message("Não é possível excluir a única página do documento.", severity="warning")
            return
        confirm = QMessageBox.question(
            self,
            "Confirmar Exclusão",
            f"Deseja excluir permanentemente a folha {page_num} do documento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if confirm == QMessageBox.StandardButton.Yes:
            try:
                PDFStructuralEngine.remove_pages(self.current_file_path, [page_num], self.current_file_path)
                self.load_pdf_file(self.current_file_path)
                self.toast.show_message(f"Folha {page_num} excluída com sucesso.")
            except Exception as e:
                logger.exception("Erro ao excluir folha:")
                QMessageBox.warning(self, "Erro ao Excluir Folha", str(e))

    # --- Execução das 14 Ferramentas no Worker Assíncrono ---

    def _execute_tool_task(self, tool_id: str, options: Dict[str, Any]) -> None:
        if JobController.is_running():
            self.toast.show_message("Aguarde a conclusão da tarefa em andamento.", severity="warning")
            return

        if not self.current_file_path and tool_id not in ("merge",):
            QMessageBox.information(
                self, "Atenção", "Por favor, abra um documento PDF antes de executar esta ferramenta."
            )
            return

        tool_actions = {
            "ocr": self._run_ocr_task,
            "tables": self._run_tables_task,
            "auditner": self._run_ner_task,
            "local-ai": self._run_ai_task,
            "merge": self._run_merge_task,
            "compress": self._run_compress_task,
            "rotate": self._run_rotate_task,
            "split": self._run_split_task,
            "redact": self._run_redact_task,
            "remove-pages": self._run_remove_pages_task,
            "crop": self._run_crop_task,
            "compare": self._run_compare_task,
            "convert": self._run_convert_task,
            "visual-adjust": self._run_visual_adjust_task,
        }

        handler = tool_actions.get(tool_id)
        if not handler:
            QMessageBox.information(self, "Ferramenta", f"A ferramenta {tool_id} não está disponível.")
            return

        self.drawer_manager.set_executing_state(True)
        try:
            handler(options)
        except Exception as e:
            logger.exception(f"Falha ao executar ferramenta {tool_id}:")
            QMessageBox.critical(self, "Erro de Execução", f"Falha ao executar '{tool_id}':\n{e}")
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
        worker.signals.progress.connect(modal.update_progress)
        worker.signals.metrics.connect(modal.update_metrics)
        if on_success_custom is not None:
            worker.signals.finished.connect(
                lambda ok, msg: on_success_custom(modal, ok, msg)
            )
        else:
            worker.signals.finished.connect(
                lambda ok, msg: self._on_task_finished(modal, ok, output_path)
            )
        worker.signals.error.connect(lambda t, d: self._on_task_error(modal, t, d))

        modal.pause_toggled.connect(JobController.toggle_pause_current_task)
        modal.cancel_requested.connect(JobController.cancel_current_task)
        modal.exec()
        self.drawer_manager.set_executing_state(False)

    def _run_ocr_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_file = str(p.parent / f"{p.stem}_pesquisavel.pdf")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count

        modal = ProgressModal("Geração de PDF/A Pesquisável", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            OCREngine.generate_searchable_pdf(
                input_path=input_path,
                output_path=out_file,
                lang=options.get("lang", "por"),
                force_ocr=options.get("force_ocr", False),
                auto_deskew=options.get("auto_deskew", True),
                remove_blank=options.get("remove_blank", False),
                worker=worker,
            )
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="OCR_PDFA_GENERATED",
                file_name=p.name,
                file_hash=file_hash,
                pages_affected=page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Saída: {out_file}",
            )

        worker = JobController.submit_task(task)
        self._bind_modal_worker(modal, worker, out_file)

    def _run_tables_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_xlsx = str(p.parent / f"{p.stem}_tabelas.xlsx")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count
        method = options.get("method", "lattice")
        add_sum = options.get("add_total_sum", True)

        modal = ProgressModal("Extração Tabular Contábil para Excel", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            all_grids = []
            with fitz.open(input_path) as doc:
                total = len(doc)
                for idx, page in enumerate(doc):
                    if worker.is_cancelled:
                        worker.emit_finished(False, "Operação cancelada.")
                        return
                    worker.check_pause()
                    p_num = idx + 1
                    grids = TableExtractor.extract_tables(page, page_number=p_num, method=method)
                    all_grids.extend(grids)
                    worker.emit_progress(p_num, total, f"Analisando folha {p_num} de {total}...")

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
                pages_affected=len(all_grids),
                duration_ms=duration_ms,
                status="SUCCESS" if all_grids else "NO_TABLES_FOUND",
                details=f"Grades extraídas: {len(all_grids)} (modo: {method})",
            )
            worker.signals.result_ready.emit({"count": len(all_grids), "path": out_xlsx})
            worker.emit_finished(True, out_xlsx if all_grids else "")

        worker = JobController.submit_task(task)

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
        if options.get("CPF", True):
            allowed.add("CPF")
        if options.get("CNPJ", True):
            allowed.add("CNPJ")
        if options.get("MONETARY", True):
            allowed.add("MONETARY")
        if options.get("MATRICULA", True):
            allowed.add("MATRICULA")

        if not allowed:
            QMessageBox.warning(self, "AuditNER", "Selecione ao menos uma classe de entidade para rastrear.")
            return

        self.active_ner_types = allowed
        input_path = self.current_file_path
        file_name = Path(input_path).name
        file_hash = self.current_file_hash
        page_count = self.current_page_count
        session_id = self.current_session_id

        modal = ProgressModal("Rastreamento de Entidades (AuditNER)", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            all_entities = []
            page_records = []
            for p_num in range(1, page_count + 1):
                if worker.is_cancelled:
                    worker.emit_finished(False, "Cancelado")
                    return
                worker.check_pause()
                ents = AuditNER.scan_document(input_path, pages=[p_num], allowed_types=allowed)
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

            if session_id is not None and page_records:
                save_pages_metadata(session_id, page_records)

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
            worker.emit_finished(True, str(len(all_entities)))

        worker = JobController.submit_task(task)

        def on_ner_done(m: ProgressModal, ok: bool, count_str: str):
            m.accept()
            if not ok:
                return
            self._render_current_page()
            QMessageBox.information(
                self,
                "AuditNER Concluído",
                f"Mapeamento finalizado em {page_count} folha(s)!\n"
                f"Total de entidades identificadas: {count_str}\n\n"
                f"As marcações visuais com validação Módulo 11 foram destacadas no palco A4.",
            )

        self._bind_modal_worker(modal, worker, input_path, on_success_custom=on_ner_done)

    def _run_ai_task(self, options: Dict[str, Any]) -> None:
        custom_prompt = options.get("custom_prompt", "")
        input_path = self.current_file_path
        page_num = self.current_page_num
        file_name = Path(input_path).name
        file_hash = self.current_file_hash

        modal = ProgressModal(f"Transcrição VLM — Folha {page_num}", 1, self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(0, 1, f"Renderizando folha {page_num} e aplicando regras institucionais...")
            with fitz.open(input_path) as doc:
                pix = doc[page_num - 1].get_pixmap(dpi=150)
                img_bytes = pix.tobytes("png")

            res_text = LocalAIEngine.transcribe_with_rules(img_bytes, custom_prompt)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="LOCAL_AI_TRANSCRIPTION",
                file_name=file_name,
                file_hash=file_hash,
                pages_affected=1,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Folha {page_num} processada.",
            )
            worker.emit_progress(1, 1, "Transcrição concluída.")
            worker.emit_finished(True, res_text)

        worker = JobController.submit_task(task)

        def on_ai_done(m: ProgressModal, ok: bool, res_text: str):
            m.accept()
            if ok and res_text:
                QMessageBox.information(self, "Transcrição com IA Especialista", res_text)

        self._bind_modal_worker(modal, worker, input_path, on_success_custom=on_ai_done)

    def _run_merge_task(self, options: Dict[str, Any]) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Selecionar PDFs para Unir (mínimo 2 arquivos)", "", "Arquivos PDF (*.pdf)"
        )
        if not files:
            return
        if len(files) < 2:
            QMessageBox.warning(self, "Unir PDF", "Selecione pelo menos 2 arquivos PDF para unificar.")
            return

        out_merged = str(Path(files[0]).parent / "processo_unificado.pdf")
        modal = ProgressModal("Unificando Documentos PDF", len(files), self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, len(files), "Mesclando volumes preservando árvores de metadados...")
            PDFStructuralEngine.merge_pdfs(files, out_merged)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_MERGE",
                file_name=Path(out_merged).name,
                file_hash="",
                pages_affected=len(files),
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Unificados {len(files)} arquivos em {out_merged}",
            )
            worker.emit_progress(len(files), len(files), "Unificação concluída.")
            worker.emit_finished(True, out_merged)

        worker = JobController.submit_task(task)
        self._bind_modal_worker(modal, worker, out_merged)

    def _run_compress_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_comp = str(p.parent / f"{p.stem}_otimizado_SEI.pdf")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count
        level = options.get("level", "balanced")

        modal = ProgressModal("Compressão Inteligente para SEI-Rio", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, page_count, f"Otimizando streams e objetos (nível: {level})...")
            reduction = PDFCompressor.compress_pdf(input_path, out_comp, level=level)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_COMPRESS",
                file_name=p.name,
                file_hash=file_hash,
                pages_affected=page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Nível: {level} | Redução: {reduction}%",
            )
            worker.emit_progress(page_count, page_count, f"Redução alcançada: {reduction}%")
            worker.emit_finished(True, f"{reduction}")

        worker = JobController.submit_task(task)

        def on_comp_done(m: ProgressModal, ok: bool, reduction_str: str):
            m.accept()
            if ok:
                self.load_pdf_file(out_comp)
                self.toast.show_message(f"PDF otimizado com {reduction_str}% de redução de tamanho!")

        self._bind_modal_worker(modal, worker, out_comp, on_success_custom=on_comp_done)

    def _run_rotate_task(self, options: Dict[str, Any]) -> None:
        deg = int(options.get("degrees", 90))
        all_pages = bool(options.get("all_pages", False))
        rot_dict = (
            {i: deg for i in range(1, self.current_page_count + 1)}
            if all_pages
            else {self.current_page_num: deg}
        )
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            start_t = time.time()
            PDFStructuralEngine.rotate_pages(self.current_file_path, rot_dict, self.current_file_path)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_ROTATE",
                file_name=Path(self.current_file_path).name,
                file_hash=self.current_file_hash,
                pages_affected=len(rot_dict),
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Graus: {deg}° | Páginas: {len(rot_dict)}",
            )
            self._render_current_page()
            self._load_grid_thumbnails_async(self.current_file_path, self.current_page_count)
            self.toast.show_message(f"Rotação de {deg}° aplicada em {len(rot_dict)} folha(s).")
        finally:
            QApplication.restoreOverrideCursor()

    def _run_split_task(self, options: Dict[str, Any]) -> None:
        per_vol = max(1, int(options.get("pages_per_volume", 50)))
        ranges = []
        for start in range(1, self.current_page_count + 1, per_vol):
            end = min(start + per_vol - 1, self.current_page_count)
            ranges.append((start, end))

        input_path = self.current_file_path
        file_name = Path(input_path).name
        file_hash = self.current_file_hash
        out_dir = str(Path(input_path).parent / "volumes_divididos")

        modal = ProgressModal("Dividindo Processo em Volumes", len(ranges), self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, len(ranges), f"Fracionando em {len(ranges)} volume(s)...")
            files = PDFStructuralEngine.split_pdf(input_path, ranges, out_dir)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_SPLIT",
                file_name=file_name,
                file_hash=file_hash,
                pages_affected=self.current_page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"{len(files)} volumes gerados em {out_dir}",
            )
            worker.emit_progress(len(ranges), len(ranges), "Divisão concluída.")
            worker.emit_finished(True, str(len(files)))

        worker = JobController.submit_task(task)

        def on_split_done(m: ProgressModal, ok: bool, count_str: str):
            m.accept()
            if ok:
                self.toast.show_message(
                    f"{count_str} volumes gerados com sucesso!",
                    action_label="Abrir Pasta",
                    action_fn=lambda: self._safe_open_external(out_dir),
                )

        self._bind_modal_worker(modal, worker, out_dir, on_success_custom=on_split_done)

    def _run_redact_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_redact = str(p.parent / f"{p.stem}_tarjado_LGPD.pdf")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count

        modal = ProgressModal("Tarjamento Definitivo LGPD (CPF/CNPJ)", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, page_count, "Rastreando CPFs e CNPJs para supressão física...")
            entities = AuditNER.scan_document(input_path, allowed_types={"CPF", "CNPJ"})
            cpf_bboxes: Dict[int, List] = {}
            for ent in entities:
                cpf_bboxes.setdefault(ent.page_number, []).append(ent.bbox)

            if cpf_bboxes:
                PDFStructuralEngine.redact_areas(input_path, cpf_bboxes, out_redact)
                duration_ms = int((time.time() - start_t) * 1000)
                record_audit_log(
                    action="LGPD_REDACTION",
                    file_name=p.name,
                    file_hash=file_hash,
                    pages_affected=len(cpf_bboxes),
                    duration_ms=duration_ms,
                    status="SUCCESS",
                    details=f"Entidades tarjadas: {len(entities)}",
                )
                worker.emit_progress(page_count, page_count, "Tarjamento concluído.")
                worker.emit_finished(True, out_redact)
            else:
                worker.emit_finished(True, "")

        worker = JobController.submit_task(task)

        def on_redact_done(m: ProgressModal, ok: bool, out_path: str):
            m.accept()
            if not ok:
                return
            if out_path and Path(out_path).is_file():
                self.load_pdf_file(out_path)
                self.toast.show_message("Tarjamento definitivo LGPD aplicado com sucesso!")
            else:
                QMessageBox.information(
                    self, "Tarjamento LGPD", "Nenhum CPF ou CNPJ válido foi localizado para tarjamento neste PDF."
                )

        self._bind_modal_worker(modal, worker, out_redact, on_success_custom=on_redact_done)

    def _run_remove_pages_task(self, options: Dict[str, Any]) -> None:
        marked = {i for i, c in self.stage_viewport.page_grid.cards.items() if c.is_deleted}
        if options.get("remove_blank", False):
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                blanks = OCREngine.detect_blank_pages(self.current_file_path)
                marked.update(blanks)
            finally:
                QApplication.restoreOverrideCursor()

        pages_to_remove = sorted(marked)
        if not pages_to_remove:
            QMessageBox.information(
                self,
                "Remover Páginas",
                "Nenhuma página marcada para remoção no Grid (e nenhuma página em branco detectada).",
            )
            return

        if len(pages_to_remove) >= self.current_page_count:
            QMessageBox.warning(
                self,
                "Operação Inválida",
                "Não é permitido remover todas as páginas do documento.",
            )
            return

        start_t = time.time()
        PDFStructuralEngine.remove_pages(
            self.current_file_path, pages_to_remove, self.current_file_path
        )
        duration_ms = int((time.time() - start_t) * 1000)
        record_audit_log(
            action="PDF_REMOVE_PAGES",
            file_name=Path(self.current_file_path).name,
            file_hash=self.current_file_hash,
            pages_affected=len(pages_to_remove),
            duration_ms=duration_ms,
            status="SUCCESS",
            details=f"Páginas removidas: {pages_to_remove}",
        )
        self.load_pdf_file(self.current_file_path)
        self.toast.show_message(f"{len(pages_to_remove)} folha(s) removida(s) com sucesso.")

    def _run_crop_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_crop = str(p.parent / f"{p.stem}_recortado.pdf")
        margin_mm = float(options.get("margin_mm", 10.0))

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            start_t = time.time()
            PDFStructuralEngine.crop_uniform_margins_mm(
                self.current_file_path, out_crop, margin_mm=margin_mm
            )
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_CROP_MARGINS",
                file_name=p.name,
                file_hash=self.current_file_hash,
                pages_affected=self.current_page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Margem uniforme recortada: {margin_mm} mm",
            )
            self.load_pdf_file(out_crop)
            self.toast.show_message(f"Margens de {margin_mm:.0f} mm retificadas com sucesso!")
        finally:
            QApplication.restoreOverrideCursor()

    def _run_compare_task(self, options: Dict[str, Any]) -> None:
        file_b, _ = QFileDialog.getOpenFileName(
            self, "Selecionar Segunda Versão do PDF para Comparar", "", "Arquivos PDF (*.pdf)"
        )
        if not file_b:
            return

        input_a = self.current_file_path
        modal = ProgressModal("Comparando Versões do Documento", self.current_page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, self.current_page_count, "Calculando hashes e diferenças por página...")
            res = PDFComparator.compare_documents(input_a, file_b)
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="PDF_COMPARE",
                file_name=Path(input_a).name,
                file_hash=self.current_file_hash,
                pages_affected=res["modified_pages_count"],
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Comparado com {Path(file_b).name}: {res['modified_pages_count']} modificadas",
            )
            worker.signals.result_ready.emit(res)
            worker.emit_progress(self.current_page_count, self.current_page_count, "Comparação concluída.")
            worker.emit_finished(True, "")

        worker = JobController.submit_task(task)
        compare_result: Dict[str, Any] = {}

        def capture_result(data: dict):
            compare_result.update(data)

        worker.signals.result_ready.connect(capture_result)

        def on_compare_done(m: ProgressModal, ok: bool, _msg: str):
            m.accept()
            if ok and compare_result:
                mod_pages = [str(d["page_number"]) for d in compare_result.get("page_diffs", [])]
                mod_summary = ", ".join(mod_pages[:20]) + ("..." if len(mod_pages) > 20 else "")
                QMessageBox.information(
                    self,
                    "Resultado da Comparação de Versões",
                    f"Arquivo Base: {Path(input_a).name} ({compare_result['pages_a']} fls)\n"
                    f"Arquivo Comparado: {Path(file_b).name} ({compare_result['pages_b']} fls)\n\n"
                    f"• Hash SHA-256 idêntico: {'Sim' if compare_result['exact_hash_match'] else 'Não'}\n"
                    f"• Páginas idênticas: {compare_result['identical_pages_count']}\n"
                    f"• Páginas modificadas: {compare_result['modified_pages_count']}"
                    + (f"\n• Folhas com divergência: {mod_summary}" if mod_summary else ""),
                )

        self._bind_modal_worker(modal, worker, input_a, on_success_custom=on_compare_done)

    def _run_convert_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        fmt = options.get("format", "txt")
        out_path = str(p.parent / f"{p.stem}_exportado.{fmt}")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count

        modal = ProgressModal(f"Exportando Documento para {fmt.upper()}", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            worker.emit_progress(1, page_count, f"Extraindo conteúdo para formato {fmt.upper()}...")
            if fmt == "docx":
                PDFStructuralEngine.export_to_docx(input_path, out_path)
            else:
                full_text = PDFStructuralEngine.extract_text(input_path)
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(full_text)

            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action=f"PDF_CONVERT_{fmt.upper()}",
                file_name=p.name,
                file_hash=file_hash,
                pages_affected=page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Exportado para {out_path}",
            )
            worker.emit_progress(page_count, page_count, "Exportação concluída.")
            worker.emit_finished(True, out_path)

        worker = JobController.submit_task(task)
        self._bind_modal_worker(modal, worker, out_path)

    def _run_visual_adjust_task(self, options: Dict[str, Any]) -> None:
        p = Path(self.current_file_path)
        out_adj = str(p.parent / f"{p.stem}_ajuste_visual.pdf")
        input_path = self.current_file_path
        file_hash = self.current_file_hash
        page_count = self.current_page_count
        denoise = options.get("denoise", True)
        auto_deskew = options.get("auto_deskew", True)

        modal = ProgressModal("Ajuste Visual (Contraste e Deskew)", page_count, self)

        def task(worker: JobWorker):
            start_t = time.time()
            OCREngine.visual_adjust_pdf(
                input_path=input_path,
                output_path=out_adj,
                denoise=denoise,
                auto_deskew=auto_deskew,
                worker=worker,
            )
            duration_ms = int((time.time() - start_t) * 1000)
            record_audit_log(
                action="VISUAL_ADJUST_PDF",
                file_name=p.name,
                file_hash=file_hash,
                pages_affected=page_count,
                duration_ms=duration_ms,
                status="SUCCESS",
                details=f"Denoise: {denoise} | Deskew: {auto_deskew}",
            )

        worker = JobController.submit_task(task)
        self._bind_modal_worker(modal, worker, out_adj)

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
        elif not success:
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
        try:
            if self._thumb_worker is not None:
                self._thumb_worker.cancel()
            JobController.shutdown(wait_ms=3000)
            LocalAIEngine.unload_model()
            close_connection()
        except Exception as e:
            logger.error(f"Erro durante encerramento da aplicação: {e}")
        super().closeEvent(event)
