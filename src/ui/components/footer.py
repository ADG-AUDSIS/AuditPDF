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
Rodapé institucional do AuditPDF (InstitutionalFooter).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Exibe chancela oficial da CGM-Rio/SUBAC e garantias operacionais de conformidade e teto de memória.
"""
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget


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
            "AuditPDF • Processamento 100% Offline",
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

    def set_connection_mode(self, offline_only: bool, provider_label: str = "") -> None:
        """Sincroniza o texto de conformidade de rede no rodapé com o modo ativo."""
        if offline_only:
            self.right_label.setText("AuditPDF • Processamento 100% Offline")
        else:
            prov = provider_label.strip() or "API Externa"
            self.right_label.setText(f"AuditPDF • IA Externa Habilitada ({prov})")
