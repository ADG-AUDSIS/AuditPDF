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
Modal de Configuração e Execução de Processamento em Lote (BatchModal).
Suporta execução em lote para as 3 ferramentas do AuditPDF com seletor de pasta de saída.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import html
import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.config.constants import TOOLS_CATALOG
from src.config.secrets import get_api_key
from src.config.settings import settings
from src.core.batch_processor import BatchProcessor, scan_pdf_folder
from src.core.job_controller import JobController, JobWorker, run_in_background_responsive
from src.engines.providers.api_provider import sanitize_error_message
from src.ui.components.external_ai_consent import ExternalAIConsentModal
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import get_theme_tokens, get_token

logger = logging.getLogger("AuditPDF.BatchModal")


class BatchModal(QDialog):
    """Modal institucional para processamento de pastas de processos em lote."""

    def __init__(self, folder_path: str, parent=None):
        super().__init__(parent)
        self.folder_path = folder_path
        self.pdf_files: list[Path] = []
        self.is_running = False
        self._was_cancelled = False
        self._batch_error_msg: Optional[str] = None
        self.current_worker: Optional[JobWorker] = None

        self.setWindowTitle("Processamento de Pasta em Lote — AuditPDF")
        self.setMinimumSize(780, 560)
        self.setModal(True)

        try:
            self.pdf_files = run_in_background_responsive(
                lambda: scan_pdf_folder(folder_path, include_subfolders=True),
                parent=self,
            ) or []
        except InterruptedError:
            self.pdf_files = []
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Cabeçalho Informativo
        top_box = QFrame(self)
        top_box.setObjectName("BatchHeaderBox")
        top_layout = QVBoxLayout(top_box)

        folder_row = QHBoxLayout()
        folder_row.setContentsMargins(0, 0, 0, 0)
        folder_row.setSpacing(6)
        folder_icon = QLabel(top_box)
        folder_icon.setPixmap(IconProvider.get_pixmap("folder-open", color=get_token("@accent-info@"), size=15))
        lbl_folder = QLabel(f"<b>Pasta Selecionada:</b> {html.escape(str(self.folder_path))}", top_box)
        lbl_folder.setObjectName("BatchFolderLabel")
        folder_row.addWidget(folder_icon)
        folder_row.addWidget(lbl_folder, 1)

        lbl_count = QLabel(f"Foram localizados <b>{len(self.pdf_files)} arquivos (PDF e imagens)</b> prontos para processamento.", top_box)
        lbl_count.setObjectName("BatchCountLabel")
        top_layout.addLayout(folder_row)
        top_layout.addWidget(lbl_count)
        layout.addWidget(top_box)

        # Configurações do Lote: Ferramenta e Destino
        cfg_box = QFrame(self)
        cfg_box.setObjectName("BatchConfigBox")
        cfg_layout = QVBoxLayout(cfg_box)

        row_tool = QHBoxLayout()
        row_tool.addWidget(QLabel("<b>Ferramenta a ser executada no lote:</b>", cfg_box))
        self.combo_tool = QComboBox(cfg_box)
        for t_id, t_info in TOOLS_CATALOG.items():
            self.combo_tool.addItem(f"{t_info['name']} ({t_info['category']})", t_id)
        row_tool.addWidget(self.combo_tool)
        row_tool.addStretch()
        cfg_layout.addLayout(row_tool)

        # Motor de IA para ferramentas baseadas em IA (OCR / Local-AI)
        self.ai_engine_box = QWidget(cfg_box)
        ai_row = QHBoxLayout(self.ai_engine_box)
        ai_row.setContentsMargins(0, 2, 0, 2)
        ai_row.addWidget(QLabel("<b>Motor de IA:</b>", self.ai_engine_box))
        self.batch_engine_group = QButtonGroup(self.ai_engine_box)
        self.rb_batch_local = QRadioButton("IA Local (100% Offline)", self.ai_engine_box)
        self.rb_batch_api = QRadioButton("API Externa (Gemini/GPT/Claude)", self.ai_engine_box)
        self.batch_engine_group.addButton(self.rb_batch_local)
        self.batch_engine_group.addButton(self.rb_batch_api)
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        self.rb_batch_api.setVisible(not is_locked)
        self.rb_batch_api.setEnabled(not is_locked)
        if not is_locked and getattr(settings, "ai_engine_type", "local") == "api":
            self.rb_batch_api.setChecked(True)
        else:
            self.rb_batch_local.setChecked(True)
        ai_row.addWidget(self.rb_batch_local)
        ai_row.addWidget(self.rb_batch_api)
        ai_row.addStretch()
        cfg_layout.addWidget(self.ai_engine_box)

        self.combo_tool.currentIndexChanged.connect(self._on_batch_tool_changed)
        self._on_batch_tool_changed()

        # Destino de Saída
        cfg_layout.addWidget(QLabel("<b>Destino dos Arquivos Processados:</b>", cfg_box))
        self.dest_group = QButtonGroup(cfg_box)
        self.rb_dest_same = QRadioButton("Salvar junto dos arquivos de origem (na mesma pasta de cada documento)", cfg_box)
        self.rb_dest_custom = QRadioButton("Salvar todos os resultados nesta pasta específica:", cfg_box)
        self.dest_group.addButton(self.rb_dest_same)
        self.dest_group.addButton(self.rb_dest_custom)

        saved_dest_mode = getattr(settings, "output_destination_mode", "same_folder") or "same_folder"
        saved_custom_dir = (getattr(settings, "custom_output_dir", "") or "").strip()
        is_custom_default = (saved_dest_mode == "custom_folder" and bool(saved_custom_dir))

        cfg_layout.addWidget(self.rb_dest_same)
        cfg_layout.addWidget(self.rb_dest_custom)

        custom_row = QHBoxLayout()
        self.txt_dest_custom = QLineEdit(saved_custom_dir, cfg_box)
        self.txt_dest_custom.setPlaceholderText("Escolha a pasta de destino dos resultados...")
        self.txt_dest_custom.setEnabled(is_custom_default)
        self.rb_dest_custom.toggled.connect(self.txt_dest_custom.setEnabled)

        btn_browse = QPushButton(" Escolher Pasta...", cfg_box)
        btn_browse.setIcon(IconProvider.get_icon("folder-open", color=get_token("@text-primary@"), size=14))
        btn_browse.setCursor(Qt.PointingHandCursor)
        btn_browse.setEnabled(is_custom_default)
        self.btn_browse_dest = btn_browse
        self.rb_dest_custom.toggled.connect(btn_browse.setEnabled)
        btn_browse.clicked.connect(self._browse_custom_dest)

        if is_custom_default:
            self.rb_dest_custom.setChecked(True)
        else:
            self.rb_dest_same.setChecked(True)

        custom_row.addWidget(self.txt_dest_custom)
        custom_row.addWidget(btn_browse)
        cfg_layout.addLayout(custom_row)

        layout.addWidget(cfg_box)

        # Tabela de Arquivos do Lote
        self.table = QTableWidget(len(self.pdf_files), 3, self)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(["Arquivo (PDF / Imagem)", "Status", "Detalhes / Saída"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 260)

        for i, f in enumerate(self.pdf_files):
            self.table.setItem(i, 0, QTableWidgetItem(f.name))
            self.table.setItem(i, 1, QTableWidgetItem("Pendente"))
            self.table.setItem(i, 2, QTableWidgetItem(str(f.parent)))

        layout.addWidget(self.table)

        # Barra de Progresso
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, max(1, len(self.pdf_files)))
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%v de %m arquivos processados (%p%)")
        layout.addWidget(self.progress_bar)

        # Botões Inferiores
        btn_box = QHBoxLayout()
        self.btn_cancel = QPushButton(" Fechar", self)
        self.btn_cancel.setIcon(IconProvider.get_icon("x", color=get_token("@text-primary@"), size=13))
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel_or_close)

        self.btn_start = QPushButton(" Iniciar Processamento em Lote", self)
        self.btn_start.setObjectName("BtnStartBatch")
        self.btn_start.setIcon(IconProvider.get_icon("play", color=get_token("@on-primary@"), size=13))
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.clicked.connect(self._start_batch_processing)

        btn_box.addWidget(self.btn_cancel)
        btn_box.addStretch()
        btn_box.addWidget(self.btn_start)
        layout.addLayout(btn_box)

    def _on_batch_tool_changed(self) -> None:
        tool_id = self.combo_tool.currentData()
        self.ai_engine_box.setVisible(tool_id in ("ocr", "local-ai"))

    def _browse_custom_dest(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Diretório de Destino para Resultados do Lote")
        if folder:
            self.txt_dest_custom.setText(folder)

    def _start_batch_processing(self) -> None:
        if self.is_running or JobController.is_running():
            QMessageBox.warning(self, "Processamento Ativo", "Aguarde a conclusão da tarefa em andamento.")
            return
        if not self.pdf_files:
            QMessageBox.information(self, "Aviso", "Não há arquivos PDF ou imagens na pasta selecionada.")
            return

        tool_id = self.combo_tool.currentData()
        dest_mode = "custom_folder" if self.rb_dest_custom.isChecked() else "same_folder"
        custom_dir = self.txt_dest_custom.text().strip()

        if dest_mode == "custom_folder":
            if not custom_dir:
                QMessageBox.warning(self, "Aviso", "Por favor, selecione a pasta de destino unificada.")
                return
            try:
                Path(custom_dir).mkdir(parents=True, exist_ok=True)
            except OSError as exc_dir:
                QMessageBox.warning(
                    self,
                    "Pasta de Destino Inválida",
                    f"Não foi possível criar ou acessar a pasta de destino '{custom_dir}':\n{exc_dir}",
                )
                return

        batch_options: dict[str, Any] = {}
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        if tool_id in ("ocr", "local-ai"):
            ocr_mode = (getattr(settings, "ocr_mode", "hybrid") or "hybrid").strip().lower()
            common_opts = {
                "mode": ocr_mode,
                "lang": getattr(settings, "ocr_language", "por"),
                "thinking_mode": getattr(settings, "thinking_mode_default", True),
                "auto_deskew": getattr(settings, "auto_deskew_default", True),
                "remove_blank": getattr(settings, "remove_blank_pages_default", False),
                "api_timeout_seconds": getattr(settings, "api_timeout_seconds", 60),
            }
            uses_external_api = (
                (not is_locked)
                and self.rb_batch_api.isChecked()
                and not (tool_id == "ocr" and ocr_mode == "fast")
            )
            if uses_external_api:
                from src.engines.providers.api_provider import DEFAULT_ENDPOINTS
                p_type = (getattr(settings, "api_provider_type", "gemini") or "gemini").lower()
                m_name = getattr(settings, "api_model_name", "gemini-2.5-flash") or "gemini-2.5-flash"
                resolved_url = getattr(settings, "api_base_url", "") or DEFAULT_ENDPOINTS.get(
                    p_type, "https://generativelanguage.googleapis.com"
                )
                api_key = get_api_key(f"api_key_{p_type}") or ""
                if not api_key and p_type != "ollama":
                    QMessageBox.warning(
                        self,
                        "Chave de API Não Localizada",
                        f"Não foi localizada uma chave de API cadastrada para o provedor {p_type.upper()}.\n\n"
                        f"Cadastre sua chave em 'Configurações Locais' antes de executar o lote com API externa.",
                    )
                    return
                if not ExternalAIConsentModal.request_consent_if_needed(
                    self, target_url=resolved_url, model_name=m_name, provider_type=p_type
                ):
                    return
                parent_win = self.parent()
                top_bar = getattr(parent_win, "top_bar", None) if parent_win is not None else None
                if top_bar is not None and hasattr(top_bar, "set_offline_mode"):
                    top_bar.set_offline_mode(False, provider_name=p_type.upper())
                batch_options = {
                    **common_opts,
                    "ai_engine": "api",
                    "api_provider": p_type,
                    "api_model": m_name,
                    "api_base_url": resolved_url,
                    "api_key": api_key,
                }
            else:
                batch_options = {**common_opts, "ai_engine": "local"}

        self.is_running = True
        self._was_cancelled = False
        self._batch_error_msg = None
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.btn_cancel.setText(" Interromper Lote")
        self.combo_tool.setEnabled(False)
        self.ai_engine_box.setEnabled(False)
        self.rb_dest_same.setEnabled(False)
        self.rb_dest_custom.setEnabled(False)
        self.txt_dest_custom.setEnabled(False)
        if hasattr(self, "btn_browse_dest"):
            self.btn_browse_dest.setEnabled(False)

        def batch_task(worker: JobWorker):
            total = len(self.pdf_files)
            root_dir = Path(self.folder_path)
            resolved_outputs = BatchProcessor.resolve_batch_output_filepaths(
                input_files=self.pdf_files,
                tool_id=tool_id,
                destination_mode=dest_mode,
                custom_folder=custom_dir,
                root_folder=root_dir,
            )
            for idx, pdf_file in enumerate(self.pdf_files):
                if worker.is_cancelled:
                    break

                out_file = resolved_outputs[pdf_file]

                worker.signals.progress.emit(idx, total, f"Processando: {pdf_file.name}")

                res = BatchProcessor.process_single_file(
                    file_path=pdf_file,
                    tool_id=tool_id,
                    output_file=out_file,
                    options=batch_options,
                    is_cancelled_fn=lambda: worker.is_cancelled,
                )

                worker.signals.result_ready.emit({"index": idx, "result": res})

        worker = JobWorker(batch_task)
        worker.signals.progress.connect(self._on_file_progress)
        worker.signals.result_ready.connect(self._on_file_result)
        worker.signals.error.connect(self._on_batch_error)
        worker.signals.finished.connect(self._on_batch_finished)

        self.current_worker = worker
        JobController.start_worker(worker)

    def _on_file_progress(self, current: int, total: int, msg: str) -> None:
        self.progress_bar.setValue(current)
        if current < self.table.rowCount():
            item = self.table.item(current, 1)
            if item:
                tokens = get_theme_tokens()
                item.setText("Processando...")
                item.setIcon(IconProvider.get_icon("clock", color=tokens["@status-running-text@"], size=13))
                item.setForeground(QColor(tokens["@status-running-text@"]))

    def _on_file_result(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        idx = payload.get("index", 0)
        res = payload.get("result", {})
        status = res.get("status", "")
        details = res.get("details", "")

        status_item = self.table.item(idx, 1)
        details_item = self.table.item(idx, 2)

        if status_item and details_item:
            tokens = get_theme_tokens()
            if status == "OK":
                color = tokens["@status-ok-text@"]
                status_item.setText("Concluído")
                status_item.setIcon(IconProvider.get_icon("check-circle", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(res.get("output_file", details))
            elif status == "PASSWORD":
                color = tokens["@orange-text@"]
                status_item.setText("Senha")
                status_item.setIcon(IconProvider.get_icon("shield-alert", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)
            elif status == "CORRUPTED":
                color = tokens["@danger-text@"]
                status_item.setText("Corrompido")
                status_item.setIcon(IconProvider.get_icon("x", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)
            elif status == "EMPTY":
                color = tokens["@text-muted@"]
                status_item.setText("Vazio")
                status_item.setIcon(IconProvider.get_icon("file-text", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)
            elif status == "CANCELLED":
                color = tokens["@text-muted@"]
                status_item.setText("Cancelado")
                status_item.setIcon(IconProvider.get_icon("square", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)
            elif status == "SKIPPED":
                color = tokens["@text-muted@"]
                status_item.setText("Ignorado")
                status_item.setIcon(IconProvider.get_icon("file-text", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)
            else:
                color = tokens["@danger-text@"]
                status_item.setText("Erro")
                status_item.setIcon(IconProvider.get_icon("shield-alert", color=color, size=13))
                status_item.setForeground(QColor(color))
                details_item.setText(details)

    def _on_batch_error(self, title: str, details: str) -> None:
        self._batch_error_msg = sanitize_error_message(details or title or "Erro inesperado no lote.")

    def _restore_parent_network_status(self) -> None:
        parent_win = self.parent()
        if parent_win is not None and hasattr(parent_win, "_sync_network_status_ui"):
            try:
                parent_win._sync_network_status_ui()
            except Exception:
                pass

    def _on_batch_finished(self, success: bool, msg: str) -> None:
        self.is_running = False
        self._restore_parent_network_status()
        cancelled = self._was_cancelled or (not success and self.current_worker is not None and self.current_worker.is_cancelled)
        has_error = bool(self._batch_error_msg) or (not success and not cancelled)
        if not cancelled and not has_error:
            self.progress_bar.setValue(len(self.pdf_files))
        self.btn_cancel.setEnabled(True)
        self.btn_cancel.setText(" Fechar")
        self.btn_start.setEnabled(True)
        self.combo_tool.setEnabled(True)
        self.ai_engine_box.setEnabled(True)
        self.rb_dest_same.setEnabled(True)
        self.rb_dest_custom.setEnabled(True)
        is_custom_dest = self.rb_dest_custom.isChecked()
        self.txt_dest_custom.setEnabled(is_custom_dest)
        if hasattr(self, "btn_browse_dest"):
            self.btn_browse_dest.setEnabled(is_custom_dest)
        if has_error:
            err_detail = self._batch_error_msg or sanitize_error_message(msg or "Falha inesperada durante o processamento.")
            QMessageBox.critical(
                self,
                "Erro no Processamento em Lote",
                f"O processamento em lote foi interrompido por um erro:\n{err_detail}",
            )
        elif cancelled:
            QMessageBox.information(
                self,
                "Lote Interrompido",
                "O processamento em lote foi interrompido pelo usuário.\n"
                "Os arquivos já concluídos foram preservados; consulte a tabela de status.",
            )
        else:
            QMessageBox.information(
                self,
                "Lote Concluído",
                f"O processamento em lote foi finalizado para {len(self.pdf_files)} arquivos.\n"
                f"Consulte os detalhes na tabela.",
            )

    def _on_cancel_or_close(self) -> None:
        if self.is_running and self.current_worker:
            self._was_cancelled = True
            self.current_worker.cancel()
            self.btn_cancel.setEnabled(False)
            self.btn_cancel.setText(" Cancelando...")
        else:
            self.accept()

    def keyPressEvent(self, event) -> None:
        """Evita fechamento via Esc durante lote ativo, disparando interrupção segura."""
        if event.key() == Qt.Key.Key_Escape and self.is_running:
            self._on_cancel_or_close()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        """Bloqueia fechamento abrupto enquanto o worker do lote está ativo."""
        if self.is_running:
            self._on_cancel_or_close()
            event.ignore()
            return
        self._restore_parent_network_status()
        super().closeEvent(event)
