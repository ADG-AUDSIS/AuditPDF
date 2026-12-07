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
Modal reativo de telemetria em lote, medição de RAM e cancelamento seguro (SAD v1.0 / 5.3.6).
AuditPDF - CGM-Rio.
Utiliza ícones vetoriais SVG e padronização visual da CGM.
"""
import html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout

from src.config.constants import RAM_HARD_LIMIT_MB
from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import get_theme_tokens, get_token


class ProgressModal(QDialog):
    """Diálogo modal de progresso durante tarefas assíncronas em lotes."""
    pause_toggled = Signal()
    cancel_requested = Signal()

    def __init__(self, task_name: str, total_pages: int, parent=None):
        super().__init__(parent)
        self.setObjectName("telemetry-modal")
        self.setWindowTitle(f"AuditPDF — {task_name}")
        self.setMinimumSize(480, 250)
        self.resize(540, 270)
        self.setWindowModality(Qt.ApplicationModal)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowCloseButtonHint)
        self.setWindowIcon(IconProvider.get_diamond_logo_icon(32))

        self.total_pages = max(1, total_pages)
        self.is_paused = False
        self._completed = False
        self._cancel_requested_flag = False

        self._init_ui(task_name)

    def _init_ui(self, task_name: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # 1. Título da Tarefa (escapado contra RichText injection)
        title_lbl = QLabel(f"<b>Executando Tarefa:</b> {html.escape(str(task_name))}")
        title_lbl.setObjectName("ModalTitle")
        title_lbl.setWordWrap(True)
        title_lbl.setProperty("class", "ModalTitle")
        layout.addWidget(title_lbl)

        # 2. Descrição do Lote Atual (PlainText evita interpretação HTML de nomes de arquivos)
        self.lbl_batch_status = QLabel(f"Iniciando processamento de {self.total_pages} folhas...")
        self.lbl_batch_status.setObjectName("ModalSub")
        self.lbl_batch_status.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_batch_status.setWordWrap(True)
        self.lbl_batch_status.setProperty("class", "ModalSub")
        layout.addWidget(self.lbl_batch_status)

        # 3. Barra de Progresso Real
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, self.total_pages)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setMinimumHeight(20)
        self.progress_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout.addWidget(self.progress_bar)

        # Divisor
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setProperty("class", "HorizontalDivider")
        layout.addWidget(div)

        # 4. Painel de Métricas em Tempo Real
        metrics_layout = QVBoxLayout()
        metrics_layout.setSpacing(4)

        self.lbl_speed_eta = QLabel("• Velocidade: -- páginas/min | Tempo Estimado: --:--")
        self.lbl_speed_eta.setObjectName("ModalMetrics")
        self.lbl_speed_eta.setProperty("class", "ModalMetrics")
        metrics_layout.addWidget(self.lbl_speed_eta)

        self.lbl_ram = QLabel(f"• Memória RAM em uso: Calculando... (Teto de {RAM_HARD_LIMIT_MB:,} MB)".replace(",", "."))
        self.lbl_ram.setProperty("class", "ModalRamOk")
        self.lbl_ram.setProperty("ramState", "ok")
        metrics_layout.addWidget(self.lbl_ram)

        layout.addLayout(metrics_layout)
        layout.addStretch()

        # 5. Botões de Controle (Pausar e Parar com Segurança)
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_pause = QPushButton(" Pausar")
        self.btn_pause.setIconSize(QSize(14, 14))
        self.btn_pause.setMinimumHeight(34)
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.clicked.connect(self._on_pause_clicked)
        btn_layout.addWidget(self.btn_pause, 1)

        self.btn_cancel = QPushButton(" Parar")
        self.btn_cancel.setObjectName("btn-telemetry-cancel")
        self.btn_cancel.setProperty("class", "ModalBtnDanger")
        self.btn_cancel.setIconSize(QSize(13, 13))
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        btn_layout.addWidget(self.btn_cancel, 1)

        layout.addLayout(btn_layout)
        self.update_theme_icons(getattr(settings, "theme", "light"))

    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza ícones dos botões de controle conforme o tema ativo."""
        tokens = get_theme_tokens(theme_name)
        fg_color = tokens["@text-primary@"]
        danger_color = tokens["@danger-text@"]
        pause_icon = "play" if self.is_paused else "pause"
        if hasattr(self, "btn_pause"):
            self.btn_pause.setIcon(IconProvider.get_icon(pause_icon, color=fg_color, size=14))
        if hasattr(self, "btn_cancel"):
            self.btn_cancel.setIcon(IconProvider.get_icon("square", color=danger_color, size=13))

    def update_progress(self, current: int, total: int, message: str) -> None:
        safe_total = max(1, int(total))
        safe_current = max(0, min(int(current), safe_total))
        self.progress_bar.setMaximum(safe_total)
        self.progress_bar.setValue(safe_current)
        percent = int((safe_current / safe_total) * 100) if total > 0 else 0
        self.lbl_batch_status.setText(f"{message} ({percent}%)")

    def update_metrics(self, pages_per_min: float, ram_mb: float, eta_str: str) -> None:
        self.lbl_speed_eta.setText(f"• Velocidade: {pages_per_min} pgs/min | Tempo Restante: {eta_str}")
        warn = ram_mb > int(RAM_HARD_LIMIT_MB * 0.8)
        if warn:
            self.lbl_ram.setText(f"• Memória RAM em uso: {ram_mb} MB (Aviso: Próximo ao teto de {RAM_HARD_LIMIT_MB} MB)")
            self.lbl_ram.setProperty("class", "ModalRamWarn")
        else:
            self.lbl_ram.setText(f"• Memória RAM em uso: {ram_mb} MB (Teto de {RAM_HARD_LIMIT_MB} MB)")
            self.lbl_ram.setProperty("class", "ModalRamOk")

        self.lbl_ram.setProperty("ramState", "warn" if warn else "ok")
        self.lbl_ram.style().unpolish(self.lbl_ram)
        self.lbl_ram.style().polish(self.lbl_ram)

    def _on_pause_clicked(self) -> None:
        self.is_paused = not self.is_paused
        fg_color = get_token("@text-primary@")
        if self.is_paused:
            self.btn_pause.setText(" Retomar")
            self.btn_pause.setIcon(IconProvider.get_icon("play", color=fg_color, size=14))
        else:
            self.btn_pause.setText(" Pausar")
            self.btn_pause.setIcon(IconProvider.get_icon("pause", color=fg_color, size=14))
        self.pause_toggled.emit()

    def _on_cancel_clicked(self) -> None:
        if self._cancel_requested_flag:
            return
        self._cancel_requested_flag = True
        self.lbl_batch_status.setText("Solicitando interrupção segura... Finalizando lote atual.")
        self.btn_cancel.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.cancel_requested.emit()

    def accept(self) -> None:
        self._completed = True
        super().accept()

    def reject(self) -> None:
        self._completed = True
        super().reject()

    def keyPressEvent(self, event) -> None:
        """Impede fechamento silencioso via Esc: aciona cancelamento cooperativo seguro."""
        if event.key() == Qt.Key.Key_Escape and not self._completed:
            self._on_cancel_clicked()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        """Impede fechamento da janela enquanto o worker ainda está ativo."""
        if not self._completed:
            self._on_cancel_clicked()
            event.ignore()
            return
        super().closeEvent(event)
