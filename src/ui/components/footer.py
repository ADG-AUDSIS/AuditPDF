"""
Rodapé institucional do AuditPDF (InstitutionalFooter).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Exibe chancela oficial da CGM-Rio/SUBAC e garantias operacionais de conformidade e teto de memória.
"""
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from src.config.constants import APP_VERSION


class InstitutionalFooter(QFrame):
    """
    Rodapé institucional para ancoragem inferior da interface.
    Mantém a referência ao órgão de controle interno e as garantias de privacidade local.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("InstitutionalFooter")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(12)

        self.left_label = QLabel(
            "Controladoria Geral do Município (CGM-Rio) • Subcontroladoria de Auditoria e Conformidade (SUBAC)",
            self,
        )
        self.left_label.setObjectName("FooterLeftLabel")

        self.right_label = QLabel(
            f"AuditPDF v{APP_VERSION} • Processamento 100% Offline • Teto Rigoroso de Memória < 2,0 GB",
            self,
        )
        self.right_label.setObjectName("FooterRightLabel")

        layout.addWidget(
            self.left_label,
            0,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        )
        layout.addStretch(1)
        layout.addWidget(
            self.right_label,
            0,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
        )
