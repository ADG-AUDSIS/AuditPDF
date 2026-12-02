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
Módulo de Provedores de Inteligência Artificial do AuditPDF.
Arquitetura desacoplada para IA Local (Offline) e Provedores de API Externa.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.engines.providers.base import BaseAIProvider

__all__ = ["BaseAIProvider", "LocalAIProvider", "ExternalAPIProvider"]


def __getattr__(name: str):
    if name == "LocalAIProvider":
        from src.engines.providers.local_provider import LocalAIProvider

        return LocalAIProvider
    if name == "ExternalAPIProvider":
        from src.engines.providers.api_provider import ExternalAPIProvider

        return ExternalAPIProvider
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
