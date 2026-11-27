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
Fracionador de documentos em lotes de 50 páginas (ChunkStreamer).
Garante processamento streaming para processos de 100 a 5.000 páginas (SAD v1.0 / RF06).
AuditPDF - CGM-Rio.
"""
import logging
from typing import Generator, List, Optional
from dataclasses import dataclass

from src.config.constants import BATCH_SIZE
from src.core.memory_governor import MemoryGovernor

logger = logging.getLogger("AuditPDF.ChunkStreamer")

@dataclass
class PageChunk:
    chunk_index: int
    total_chunks: int
    start_page: int         # 1-based (ex: 1)
    end_page: int           # 1-based (ex: 50)
    page_indices: List[int] # 0-based para o motor PyMuPDF

class ChunkStreamer:
    """Divide a lista de páginas de um processo em lotes sequenciais de 50 páginas."""

    @staticmethod
    def get_chunks(
        total_pages: int,
        batch_size: int = BATCH_SIZE,
        selected_pages: Optional[List[int]] = None, # 1-based se fornecido
    ) -> Generator[PageChunk, None, None]:
        """
        Gera lotes sequenciais PageChunk.
        Executa limpeza de memória MemoryGovernor.enforce_clean_cycle() a cada transição de lote.
        """
        if batch_size <= 0:
            raise ValueError(f"batch_size deve ser maior que zero (recebido: {batch_size}).")
        if total_pages <= 0:
            return

        if selected_pages is not None:
            target_pages = sorted({p for p in selected_pages if 1 <= p <= total_pages})
        else:
            target_pages = list(range(1, total_pages + 1))

        total_count = len(target_pages)
        if total_count == 0:
            return

        total_chunks = (total_count + batch_size - 1) // batch_size

        for chunk_idx in range(total_chunks):
            start_i = chunk_idx * batch_size
            end_i = min(start_i + batch_size, total_count)
            chunk_pages_1based = target_pages[start_i:end_i]
            chunk_indices_0based = [p - 1 for p in chunk_pages_1based]

            chunk = PageChunk(
                chunk_index=chunk_idx + 1,
                total_chunks=total_chunks,
                start_page=chunk_pages_1based[0],
                end_page=chunk_pages_1based[-1],
                page_indices=chunk_indices_0based,
            )

            logger.info(
                f"Entregando Lote {chunk.chunk_index}/{chunk.total_chunks} (Folhas {chunk.start_page} a {chunk.end_page})..."
            )
            try:
                yield chunk
            finally:
                # Aciona limpeza de memória e coleta de lixo entre lotes mesmo em break antecipado
                MemoryGovernor.enforce_clean_cycle()
