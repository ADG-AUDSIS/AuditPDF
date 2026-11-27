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
Sidebar Esquerda de Navegação e Verificação de Motores (LeftSidebar).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Design System Institucional e Arquitetura Bento (100% Offline).
"""
import logging
from pathlib import Path
from typing import Optional

import psutil
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.config.constants import resolve_tesseract_cmd, get_available_vlm_models
from src.ui.components.icon_provider import IconProvider

logger = logging.getLogger("AuditPDF.LeftSidebar")


class LeftSidebar(QFrame):
    """
    Sidebar esquerda de navegação e monitoramento de motores locais.
    Contém seções de navegação exclusiva (Início, Biblioteca, Configurações, Ajuda)
    e um cartão informativo de integridade dos motores locais (Tesseract, VLM e RAM).
    """

    view_changed = Signal(str)  # "home", "library", "settings", "guidelines"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LeftSidebar")
        self.setFixedWidth(230)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 16, 14, 16)
        main_layout.setSpacing(0)

        # Grupo exclusivo de botões para navegação de visões
        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)

        # -------------------------------------------------------------
        # Seção 1: Navegação Principal
        # -------------------------------------------------------------
        sec1_title = QLabel("NAVEGAÇÃO PRINCIPAL", self)
        sec1_title.setObjectName("NavSectionTitleMain")
        sec1_title.setProperty("class", "NavSectionTitle")
        sec1_title.setProperty("role", "nav-title")
        main_layout.addWidget(sec1_title)
        main_layout.addSpacing(6)

        # Botão Início (Home)
        self.btn_home = QPushButton("  Início", self)
        self.btn_home.setObjectName("BtnNavHome")
        self.btn_home.setProperty("class", "NavItem")
        self.btn_home.setCheckable(True)
        self.btn_home.setChecked(True)
        self.btn_home.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home.setIconSize(QSize(17, 17))
        self.button_group.addButton(self.btn_home)
        main_layout.addWidget(self.btn_home)
        main_layout.addSpacing(3)

        # Botão Biblioteca (com Badge)
        self.btn_library = QPushButton("  Biblioteca", self)
        self.btn_library.setObjectName("BtnNavLibrary")
        self.btn_library.setProperty("class", "NavItem")
        self.btn_library.setCheckable(True)
        self.btn_library.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_library.setIconSize(QSize(17, 17))

        self.lbl_lib_badge = QLabel("0", self.btn_library)
        self.lbl_lib_badge.setObjectName("NavLibBadge")
        self.lbl_lib_badge.setProperty("class", "NavBadge")
        self.lbl_lib_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_lib_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_library.installEventFilter(self)

        self.button_group.addButton(self.btn_library)
        main_layout.addWidget(self.btn_library)

        # Espaçamento entre Seção 1 e Seção 2
        main_layout.addSpacing(18)

        # -------------------------------------------------------------
        # Seção 2: Administração & Ajuda
        # -------------------------------------------------------------
        sec2_title = QLabel("ADMINISTRAÇÃO & AJUDA", self)
        sec2_title.setObjectName("NavSectionTitleAdmin")
        sec2_title.setProperty("class", "NavSectionTitle")
        sec2_title.setProperty("role", "nav-title")
        main_layout.addWidget(sec2_title)
        main_layout.addSpacing(6)

        # Botão Configurações Locais
        self.btn_settings = QPushButton("  Configurações Locais", self)
        self.btn_settings.setObjectName("BtnNavSettings")
        self.btn_settings.setProperty("class", "NavItem")
        self.btn_settings.setCheckable(True)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.setIconSize(QSize(17, 17))
        self.button_group.addButton(self.btn_settings)
        main_layout.addWidget(self.btn_settings)
        main_layout.addSpacing(3)

        # Botão Ajuda
        self.btn_guidelines = QPushButton("  Ajuda", self)
        self.btn_guidelines.setObjectName("BtnNavGuidelines")
        self.btn_guidelines.setProperty("class", "NavItem")
        self.btn_guidelines.setCheckable(True)
        self.btn_guidelines.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guidelines.setIconSize(QSize(17, 17))
        self.button_group.addButton(self.btn_guidelines)
        main_layout.addWidget(self.btn_guidelines)

        # Mapeamento interno view -> botão e ícone
        self._view_meta = {
            "home": {"btn": self.btn_home, "icon": "home"},
            "library": {"btn": self.btn_library, "icon": "book-open"},
            "settings": {"btn": self.btn_settings, "icon": "sliders"},
            "guidelines": {"btn": self.btn_guidelines, "icon": "help-circle"},
        }
        self._current_view = "home"

        # Conectar cliques dos botões à alternância de visão
        for view_name, meta in self._view_meta.items():
            meta["btn"].clicked.connect(lambda checked=False, name=view_name: self.set_active_view(name))

        # Espaçador vertical para empurrar o card de motores para o rodapé
        main_layout.addStretch(1)

        # -------------------------------------------------------------
        # Seção 3 (Rodapé): Bloco de Saúde do Motor (EngineHealthCard)
        # -------------------------------------------------------------
        self.engine_card = QFrame(self)
        self.engine_card.setObjectName("EngineHealthCard")
        engine_layout = QVBoxLayout(self.engine_card)
        engine_layout.setContentsMargins(12, 10, 12, 10)
        engine_layout.setSpacing(4)

        # Título do Card
        self.lbl_engine_title = QLabel("Verificação dos Motores", self.engine_card)
        self.lbl_engine_title.setObjectName("EngineHealthTitle")
        engine_layout.addWidget(self.lbl_engine_title)

        self.lbl_tess_status = self._add_engine_status_row(
            engine_layout, "Tesseract 5 OCR:", "EngineTessStatus", "● Ativo", "EngineStatusOk", "ok"
        )
        self.lbl_vlm_status = self._add_engine_status_row(
            engine_layout, "VLM Local (IA):", "EngineVlmStatus", "● Ativo", "EngineStatusOk", "ok"
        )
        self.lbl_mem_status = self._add_engine_status_row(
            engine_layout, "Memória Livre:", "EngineMemStatus", "0.0 GB RAM", "EngineMemoryValue"
        )

        main_layout.addWidget(self.engine_card)

        # Atualizações iniciais de estado, ícones e motores
        self._update_selection_states("home")
        self.refresh_engine_status()

    def _add_engine_status_row(
        self,
        parent_layout: QVBoxLayout,
        label_text: str,
        object_name: str,
        initial_text: str,
        css_class: str,
        status_prop: Optional[str] = None,
    ) -> QLabel:
        """Cria uma linha padronizada de status no EngineHealthCard."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        lbl_desc = QLabel(label_text, self.engine_card)
        lbl_desc.setProperty("class", "EngineHealthLabel")
        lbl_val = QLabel(initial_text, self.engine_card)
        lbl_val.setObjectName(object_name)
        lbl_val.setProperty("class", css_class)
        if status_prop is not None:
            lbl_val.setProperty("status", status_prop)
        row.addWidget(lbl_desc)
        row.addStretch(1)
        row.addWidget(lbl_val)
        parent_layout.addLayout(row)
        return lbl_val

    # -----------------------------------------------------------------
    # Métodos Públicos
    # -----------------------------------------------------------------
    def set_active_view(self, view_name: str) -> None:
        """
        Define a visão ativa da aplicação, atualizando a marcação do botão,
        as cores de ícones, os estilos de badges e emitindo o sinal view_changed.
        """
        if view_name not in self._view_meta:
            logger.warning(f"Visão solicitada não reconhecida: {view_name}")
            return

        btn = self._view_meta[view_name]["btn"]
        if not btn.isChecked():
            btn.setChecked(True)

        self._current_view = view_name
        self._update_selection_states(view_name)
        self.view_changed.emit(view_name)

    def _position_badge(self, btn: QPushButton, badge: QLabel) -> None:
        """Posiciona badge numericamente à direita sem instalar QLayout sobre o QPushButton."""
        badge.adjustSize()
        bw = max(20, badge.sizeHint().width() + 8)
        bh = max(18, badge.sizeHint().height())
        badge.setGeometry(max(0, btn.width() - bw - 8), max(0, (btn.height() - bh) // 2), bw, bh)

    def eventFilter(self, watched, event) -> bool:
        from PySide6.QtCore import QEvent
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            if watched is self.btn_library:
                self._position_badge(self.btn_library, self.lbl_lib_badge)
        return super().eventFilter(watched, event)

    def set_library_count(self, count: int) -> None:
        """Atualiza a contagem numérica exibida no badge da Biblioteca de Processos."""
        safe_count = max(0, int(count))
        self.lbl_lib_badge.setText(str(safe_count))
        self._position_badge(self.btn_library, self.lbl_lib_badge)

    def refresh_engine_status(self) -> None:
        """
        Verifica a disponibilidade dos motores locais de OCR e VLM, além da
        memória RAM livre disponível no sistema operacional, atualizando o EngineHealthCard.
        """
        # 1. Tesseract 5 OCR
        tess_cmd = resolve_tesseract_cmd()
        tess_ok = bool(tess_cmd and Path(tess_cmd).is_file())
        tess_text = "● Ativo" if tess_ok else "● Indisponível"
        tess_status = "ok" if tess_ok else "warn"
        tess_class = "EngineStatusOk" if tess_ok else "EngineStatusWarn"
        tess_changed = (
            self.lbl_tess_status.text() != tess_text
            or self.lbl_tess_status.property("status") != tess_status
        )
        if tess_changed:
            self.lbl_tess_status.setText(tess_text)
            self.lbl_tess_status.setProperty("class", tess_class)
            self.lbl_tess_status.setProperty("status", tess_status)

        # 2. Memória Livre via psutil
        try:
            free_bytes = psutil.virtual_memory().available
            free_gb = free_bytes / (1024 ** 3)
            free_mb = free_bytes / (1024 ** 2)
        except Exception as e:
            logger.warning(f"Erro ao ler memória do sistema com psutil: {e}")
            free_gb = 0.0
            free_mb = 0.0

        # 3. VLM Local (IA) — valida modelo GGUF + projetor multimodal mmproj + disponibilidade mínima
        vlm_models = get_available_vlm_models()
        has_mmproj_model = any("(Sem Visão" not in lbl for lbl, _path in vlm_models)
        from src.config.constants import VLM_MIN_FREE_RAM_MB
        if has_mmproj_model and free_mb >= float(VLM_MIN_FREE_RAM_MB):
            vlm_text = "● Ativo"
            vlm_status = "ok"
            vlm_class = "EngineStatusOk"
        elif has_mmproj_model:
            vlm_text = "● RAM Baixa"
            vlm_status = "warn"
            vlm_class = "EngineStatusWarn"
        elif vlm_models:
            vlm_text = "● Sem Visão"
            vlm_status = "warn"
            vlm_class = "EngineStatusWarn"
        else:
            vlm_text = "● Indisponível"
            vlm_status = "warn"
            vlm_class = "EngineStatusWarn"
        vlm_changed = (
            self.lbl_vlm_status.text() != vlm_text
            or self.lbl_vlm_status.property("status") != vlm_status
        )
        if vlm_changed:
            self.lbl_vlm_status.setText(vlm_text)
            self.lbl_vlm_status.setProperty("class", vlm_class)
            self.lbl_vlm_status.setProperty("status", vlm_status)

        mem_text = f"{free_gb:.1f} GB RAM"
        if self.lbl_mem_status.text() != mem_text:
            self.lbl_mem_status.setText(mem_text)
            self.lbl_mem_status.setProperty("class", "EngineMemoryValue")

        # Re-polishing apenas quando houve alteração visual de estado
        if tess_changed:
            self.lbl_tess_status.style().unpolish(self.lbl_tess_status)
            self.lbl_tess_status.style().polish(self.lbl_tess_status)
        if vlm_changed:
            self.lbl_vlm_status.style().unpolish(self.lbl_vlm_status)
            self.lbl_vlm_status.style().polish(self.lbl_vlm_status)

    # -----------------------------------------------------------------
    # Métodos Internos
    # -----------------------------------------------------------------
    def update_theme_icons(self, theme_name: str = "light") -> None:
        """Atualiza os ícones da sidebar de acordo com o tema ativo."""
        self._update_selection_states(self._current_view, theme_name=theme_name)

    def _update_selection_states(self, active_view: str, theme_name: Optional[str] = None) -> None:
        """Atualiza os ícones vetoriais e estilos de badges para refletir a visão ativa."""
        if theme_name is None:
            from src.config.settings import settings
            theme_name = getattr(settings, "theme", "light")
        is_dark = str(theme_name or "").strip().lower() == "dark"
        inactive_color = "#94a3b8" if is_dark else "#5b6678"
        for name, meta in self._view_meta.items():
            btn: QPushButton = meta["btn"]
            icon_name: str = meta["icon"]
            is_active = (name == active_view)

            # Ícone laranja quando selecionado, cor neutra quando inativo
            color = "#fc814a" if is_active else inactive_color
            btn_icon = IconProvider.get_icon(icon_name, color=color, size=17)
            if not btn_icon.isNull():
                btn.setIcon(btn_icon)

        # Atualiza badge da biblioteca
        lib_active = (active_view == "library")
        self.lbl_lib_badge.setProperty("badgeActive", "true" if lib_active else "false")
        self.lbl_lib_badge.setProperty("class", "NavBadge NavBadgeActive" if lib_active else "NavBadge")
        self.lbl_lib_badge.style().unpolish(self.lbl_lib_badge)
        self.lbl_lib_badge.style().polish(self.lbl_lib_badge)
