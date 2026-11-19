"""
Sidebar Esquerda de Navegação e Verificação de Motores (LeftSidebar).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Design System Institucional e Arquitetura Bento (100% Offline).
"""
import logging
from pathlib import Path
from typing import Dict, Optional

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
    Contém seções de navegação exclusiva (Início, Biblioteca, Fila, Configurações, Diretrizes)
    e um cartão informativo de integridade dos motores locais (Tesseract, VLM e RAM).
    """

    view_changed = Signal(str)  # "home", "library", "queue", "settings", "guidelines"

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

        lib_badge_layout = QHBoxLayout(self.btn_library)
        lib_badge_layout.setContentsMargins(0, 0, 8, 0)
        lib_badge_layout.addStretch(1)
        lib_badge_layout.addWidget(self.lbl_lib_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.button_group.addButton(self.btn_library)
        main_layout.addWidget(self.btn_library)
        main_layout.addSpacing(3)

        # Botão Fila de Execução (oculto conforme Opção A - fluxo modal)
        self.btn_queue = QPushButton("  Fila de Execução", self)
        self.btn_queue.setObjectName("BtnNavQueue")
        self.btn_queue.setProperty("class", "NavItem")
        self.btn_queue.setCheckable(True)
        self.btn_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_queue.setIconSize(QSize(17, 17))

        self.lbl_queue_badge = QLabel("0", self.btn_queue)
        self.lbl_queue_badge.setObjectName("NavQueueBadge")
        self.lbl_queue_badge.setProperty("class", "NavBadge")
        self.lbl_queue_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_queue_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)

        queue_badge_layout = QHBoxLayout(self.btn_queue)
        queue_badge_layout.setContentsMargins(0, 0, 8, 0)
        queue_badge_layout.addStretch(1)
        queue_badge_layout.addWidget(self.lbl_queue_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.button_group.addButton(self.btn_queue)
        self.btn_queue.setVisible(False)
        self.btn_queue.hide()
        main_layout.addWidget(self.btn_queue)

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
            "queue": {"btn": self.btn_queue, "icon": "clock"},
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

        # Linha 1: Tesseract 5 OCR
        row_tess = QHBoxLayout()
        row_tess.setContentsMargins(0, 0, 0, 0)
        lbl_tess_desc = QLabel("Tesseract 5 OCR:", self.engine_card)
        lbl_tess_desc.setProperty("class", "EngineHealthLabel")
        self.lbl_tess_status = QLabel("● Ativo", self.engine_card)
        self.lbl_tess_status.setObjectName("EngineTessStatus")
        self.lbl_tess_status.setProperty("class", "EngineStatusOk")
        self.lbl_tess_status.setProperty("status", "ok")
        row_tess.addWidget(lbl_tess_desc)
        row_tess.addStretch(1)
        row_tess.addWidget(self.lbl_tess_status)
        engine_layout.addLayout(row_tess)

        # Linha 2: VLM Local (IA)
        row_vlm = QHBoxLayout()
        row_vlm.setContentsMargins(0, 0, 0, 0)
        lbl_vlm_desc = QLabel("VLM Local (IA):", self.engine_card)
        lbl_vlm_desc.setProperty("class", "EngineHealthLabel")
        self.lbl_vlm_status = QLabel("● Ativo", self.engine_card)
        self.lbl_vlm_status.setObjectName("EngineVlmStatus")
        self.lbl_vlm_status.setProperty("class", "EngineStatusOk")
        self.lbl_vlm_status.setProperty("status", "ok")
        row_vlm.addWidget(lbl_vlm_desc)
        row_vlm.addStretch(1)
        row_vlm.addWidget(self.lbl_vlm_status)
        engine_layout.addLayout(row_vlm)

        # Linha 3: Memória Livre
        row_mem = QHBoxLayout()
        row_mem.setContentsMargins(0, 0, 0, 0)
        lbl_mem_desc = QLabel("Memória Livre:", self.engine_card)
        lbl_mem_desc.setProperty("class", "EngineHealthLabel")
        self.lbl_mem_status = QLabel("0.0 GB RAM", self.engine_card)
        self.lbl_mem_status.setObjectName("EngineMemStatus")
        self.lbl_mem_status.setProperty("class", "EngineMemoryValue")
        row_mem.addWidget(lbl_mem_desc)
        row_mem.addStretch(1)
        row_mem.addWidget(self.lbl_mem_status)
        engine_layout.addLayout(row_mem)

        main_layout.addWidget(self.engine_card)

        # Atualizações iniciais de estado, ícones e motores
        self._update_selection_states("home")
        self.refresh_engine_status()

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

    def set_library_count(self, count: int) -> None:
        """Atualiza a contagem numérica exibida no badge da Biblioteca de Processos."""
        safe_count = max(0, int(count))
        self.lbl_lib_badge.setText(str(safe_count))

    def set_queue_count(self, count: int) -> None:
        """Atualiza a contagem numérica exibida no badge da Fila de Execução."""
        safe_count = max(0, int(count))
        self.lbl_queue_badge.setText(str(safe_count))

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

        # 2. VLM Local (IA) — get_available_vlm_models usa cache por mtime/tamanho sem spam em disco
        vlm_exists = bool(get_available_vlm_models())
        vlm_text = "● Ativo" if vlm_exists else "● Indisponível"
        vlm_status = "ok" if vlm_exists else "warn"
        vlm_class = "EngineStatusOk" if vlm_exists else "EngineStatusWarn"
        vlm_changed = (
            self.lbl_vlm_status.text() != vlm_text
            or self.lbl_vlm_status.property("status") != vlm_status
        )
        if vlm_changed:
            self.lbl_vlm_status.setText(vlm_text)
            self.lbl_vlm_status.setProperty("class", vlm_class)
            self.lbl_vlm_status.setProperty("status", vlm_status)

        # 3. Memória Livre via psutil
        try:
            free_bytes = psutil.virtual_memory().available
            free_gb = free_bytes / (1024 ** 3)
        except Exception as e:
            logger.warning(f"Erro ao ler memória do sistema com psutil: {e}")
            free_gb = 0.0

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
    def _update_selection_states(self, active_view: str) -> None:
        """Atualiza os ícones vetoriais e estilos de badges para refletir a visão ativa."""
        for name, meta in self._view_meta.items():
            btn: QPushButton = meta["btn"]
            icon_name: str = meta["icon"]
            is_active = (name == active_view)

            # Ícone laranja quando selecionado, cor cinza/muted quando inativo
            color = "#fc814a" if is_active else "#5b6678"
            btn_icon = IconProvider.get_icon(icon_name, color=color, size=17)
            if not btn_icon.isNull():
                btn.setIcon(btn_icon)

        # Atualiza badge da biblioteca
        lib_active = (active_view == "library")
        self.lbl_lib_badge.setProperty("badgeActive", "true" if lib_active else "false")
        self.lbl_lib_badge.setProperty("class", "NavBadge NavBadgeActive" if lib_active else "NavBadge")
        self.lbl_lib_badge.style().unpolish(self.lbl_lib_badge)
        self.lbl_lib_badge.style().polish(self.lbl_lib_badge)

        # Atualiza badge da fila de execução
        queue_active = (active_view == "queue")
        self.lbl_queue_badge.setProperty("badgeActive", "true" if queue_active else "false")
        self.lbl_queue_badge.setProperty("class", "NavBadge NavBadgeActive" if queue_active else "NavBadge")
        self.lbl_queue_badge.style().unpolish(self.lbl_queue_badge)
        self.lbl_queue_badge.style().polish(self.lbl_queue_badge)
