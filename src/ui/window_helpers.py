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
Funções utilitárias puras de suporte à janela principal (MainWindow).
AuditPDF - CGM-Rio.
"""
from pathlib import Path
from typing import Any

from src.config.settings import settings


def resolve_output_path(
    current_file_path: str,
    options: dict[str, Any],
    default_filename: str,
    default_ext: str,
) -> str:
    """Resolve o caminho de saída para arquivos gerados pelas ferramentas."""
    custom_out = (options.get("output_path") or "").strip()
    if custom_out:
        out_p = Path(custom_out)
        if (out_p.exists() and out_p.is_dir()) or custom_out.endswith(("/", "\\")):
            out_p = out_p / default_filename
        elif out_p.suffix.lower() != default_ext.lower():
            out_p = Path(f"{custom_out}{default_ext}")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        return str(out_p)
    if getattr(settings, "output_destination_mode", "same_folder") == "custom_folder":
        custom_dir = (getattr(settings, "custom_output_dir", "") or "").strip()
        if custom_dir:
            dest_dir = Path(custom_dir)
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                return str(dest_dir / default_filename)
            except OSError:
                pass
    p = Path(current_file_path)
    return str(p.parent / default_filename)
