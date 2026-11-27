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
Componentes de interface de usuário do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.ui.components.center_workspace import CenterWorkspace, DropzoneBox, DropzoneCard
from src.ui.components.footer import InstitutionalFooter
from src.ui.components.icon_provider import BrandMark, IconProvider
from src.ui.components.left_sidebar import LeftSidebar
from src.ui.components.markdown_viewer import MarkdownDocumentViewer
from src.ui.components.section_headline import SectionHeadline
from src.ui.components.top_bar import AppTopBar

__all__ = [
    "AppTopBar",
    "BrandMark",
    "CenterWorkspace",
    "DropzoneBox",
    "DropzoneCard",
    "IconProvider",
    "InstitutionalFooter",
    "LeftSidebar",
    "MarkdownDocumentViewer",
    "SectionHeadline",
]
