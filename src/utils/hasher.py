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
Cálculo de hash criptográfico SHA-256 para integridade documental (RNF06).
AuditPDF - CGM-Rio.
"""
import hashlib
from pathlib import Path


def compute_file_sha256(file_path: str, chunk_size: int = 65536) -> str:
    """Calcula o hash SHA-256 de um arquivo em streaming sem carregá-lo todo em RAM."""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size deve ser maior que zero (recebido: {chunk_size}).")
    p = Path(file_path)
    if not p.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()
