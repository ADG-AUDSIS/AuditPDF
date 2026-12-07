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
Diálogo dedicado e rolável para visualização da Trilha de Auditoria Imutável (AuditLog).
AuditPDF - CGM-Rio.
"""
import html
import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from src.db.repository import get_recent_audit_logs
from src.engines.providers.api_provider import sanitize_error_message
from src.utils.formatters import format_duration

logger = logging.getLogger("AuditPDF.AuditLogDialog")


class AuditLogDialog(QDialog):
    """Modal redimensionável e rolável da Trilha de Auditoria Local (SQLite)."""

    _COLUMNS = [
        "Data/Hora (UTC)",
        "Ação",
        "Arquivo",
        "Páginas",
        "Duração",
        "Status",
        "Detalhes",
    ]

    def __init__(
        self,
        parent=None,
        logs_loader: Optional[Callable[[int], list[dict[str, Any]]]] = None,
        limit: int = 500,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AuditLogDialog")
        self.setWindowTitle("Trilha de Auditoria Local — AuditPDF")
        self.setSizeGripEnabled(True)

        self._logs_loader = logs_loader or get_recent_audit_logs
        self._limit = max(1, int(limit))
        self._all_logs: list[dict[str, Any]] = []

        self._apply_screen_bounds(parent)
        self._init_ui()
        self.load_logs()

    def _apply_screen_bounds(self, parent=None) -> None:
        """Garante que o diálogo nunca ultrapasse os limites úteis da tela ativa."""
        screen = None
        if parent is not None and hasattr(parent, "screen"):
            screen = parent.screen()
        if screen is None:
            screen = QApplication.primaryScreen()

        if screen is not None:
            avail = screen.availableGeometry()
            init_w = max(480, min(1040, int(avail.width() * 0.85)))
            init_h = max(320, min(640, int(avail.height() * 0.80)))
            min_w = min(680, max(360, int(avail.width() * 0.65)))
            min_h = min(380, max(240, int(avail.height() * 0.50)))
            max_w = max(init_w, int(avail.width() * 0.95))
            max_h = max(init_h, int(avail.height() * 0.90))
        else:
            init_w, init_h = 980, 600
            min_w, min_h = 640, 360
            max_w, max_h = 1400, 900

        self.setMinimumSize(min_w, min_h)
        self.setMaximumSize(max_w, max_h)
        self.resize(init_w, init_h)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Cabeçalho
        hdr_row = QHBoxLayout()
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)

        lbl_title = QLabel("Trilha de Auditoria Imutável (SQLite Local)", self)
        lbl_title.setObjectName("AuditLogTitle")
        lbl_title.setFont(QFont("Barlow Semi Condensed", 14, QFont.Weight.Bold))
        hdr_col.addWidget(lbl_title)

        self.lbl_count = QLabel("Carregando registros...", self)
        self.lbl_count.setObjectName("AuditLogCount")
        hdr_col.addWidget(self.lbl_count)
        hdr_row.addLayout(hdr_col, stretch=1)

        self.btn_refresh = QPushButton("Atualizar", self)
        self.btn_refresh.setObjectName("BtnAuditLogRefresh")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.load_logs)
        hdr_row.addWidget(self.btn_refresh)
        layout.addLayout(hdr_row)

        # Barra de filtro
        self.filter_input = QLineEdit(self)
        self.filter_input.setObjectName("AuditLogFilterInput")
        self.filter_input.setPlaceholderText("Filtrar por ação, arquivo, status ou detalhes...")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(self._apply_filter)
        layout.addWidget(self.filter_input)

        # Tabela rolável com cabeçalho fixo
        self.table = QTableWidget(0, len(self._COLUMNS), self)
        self.table.setObjectName("AuditLogTable")
        self.table.setHorizontalHeaderLabels(self._COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)

        header = self.table.horizontalHeader()
        header.setVisible(True)
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 220)
        layout.addWidget(self.table, stretch=1)

        # Estado vazio
        self.lbl_empty = QLabel("Nenhuma operação registrada ainda nesta estação.", self)
        self.lbl_empty.setObjectName("AuditLogEmptyLabel")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setVisible(False)
        layout.addWidget(self.lbl_empty)

        # Rodapé
        footer_row = QHBoxLayout()
        footer_row.addStretch(1)
        self.btn_close = QPushButton("Fechar", self)
        self.btn_close.setObjectName("BtnAuditLogClose")
        self.btn_close.setProperty("class", "btn-apply-config")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setMinimumHeight(32)
        self.btn_close.clicked.connect(self.accept)
        footer_row.addWidget(self.btn_close)
        layout.addLayout(footer_row)

    def load_logs(self) -> None:
        """Recarrega os registros do banco local e aplica o filtro ativo."""
        try:
            self._all_logs = list(self._logs_loader(self._limit) or [])
        except Exception as exc:
            safe_err = sanitize_error_message(str(exc))
            logger.error("Falha ao carregar trilha de auditoria: %s", safe_err)
            self._all_logs = []
            self.table.setRowCount(0)
            self.table.setVisible(False)
            self.lbl_count.setText("Erro ao carregar registros")
            self.lbl_empty.setText(f"Não foi possível consultar a trilha de auditoria:\n{safe_err}")
            self.lbl_empty.setVisible(True)
            return
        self._apply_filter(self.filter_input.text())

    def _apply_filter(self, query: str) -> None:
        needle = (query or "").strip().lower()
        if not needle:
            filtered = self._all_logs
        else:
            filtered = [
                log for log in self._all_logs
                if needle in " ".join([
                    str(log.get("timestamp", "")),
                    str(log.get("action", "")),
                    str(log.get("file_name", "")),
                    str(log.get("status", "")),
                    str(log.get("details", "")),
                ]).lower()
            ]
        self._populate_table(filtered)

    def _populate_table(self, rows: list[dict[str, Any]]) -> None:
        total = len(self._all_logs)
        shown = len(rows)
        self.lbl_count.setText(f"Exibindo {shown} de {total} registro(s)")

        self.table.setRowCount(shown)
        for r_idx, log in enumerate(rows):
            ts_raw = str(log.get("timestamp", "") or "")
            ts_txt = ts_raw[:19].replace("T", " ")
            action_txt = str(log.get("action", "") or "")
            fname_txt = str(log.get("file_name", "") or "")
            pages_txt = str(log.get("pages_affected", "") or "0")
            dur_txt = str(format_duration(log.get("duration_ms", 0)))
            status_txt = str(log.get("status", "") or "")
            details_txt = sanitize_error_message(str(log.get("details", "") or ""))

            values = [ts_txt, action_txt, fname_txt, pages_txt, dur_txt, status_txt, details_txt]
            for c_idx, val in enumerate(values):
                item = QTableWidgetItem(val)
                if c_idx in (3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c_idx in (2, 6) and val:
                    item.setToolTip(html.escape(val))
                self.table.setItem(r_idx, c_idx, item)

        has_rows = shown > 0
        self.table.setVisible(has_rows)
        self.lbl_empty.setVisible(not has_rows)
        if not has_rows:
            if total > 0 and self.filter_input.text().strip():
                self.lbl_empty.setText("Nenhum registro corresponde ao filtro informado.")
            else:
                self.lbl_empty.setText("Nenhuma operação registrada ainda nesta estação.")
