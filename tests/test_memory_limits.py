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
Testes de estresse e conformidade com limites de memória RAM (< 2,0 GB).
Garante conformidade com SAD v1.0 / RNF03 / RF06.
"""
from src.config.constants import RAM_HARD_LIMIT_MB
from src.core.chunk_streamer import ChunkStreamer
from src.core.memory_governor import MemoryGovernor


class TestMemoryLimits:
    """Verifica fatiamento em streaming e monitoramento de memória."""

    def test_chunk_streamer_50_pages_batch(self):
        # Processo de 342 páginas
        total_pages = 342
        chunks = list(ChunkStreamer.get_chunks(total_pages, batch_size=50))

        # 342 páginas em lotes de 50 -> 7 lotes (6x50 + 1x42)
        assert len(chunks) == 7
        assert chunks[0].start_page == 1
        assert chunks[0].end_page == 50
        assert len(chunks[0].page_indices) == 50

        assert chunks[-1].start_page == 301
        assert chunks[-1].end_page == 342
        assert len(chunks[-1].page_indices) == 42

    def test_chunk_streamer_large_scale(self):
        # Processo de 1.000 páginas
        total_pages = 1000
        chunks = list(ChunkStreamer.get_chunks(total_pages, batch_size=50))
        assert len(chunks) == 20
        assert chunks[-1].end_page == 1000

    def test_memory_governor_rss_below_hard_limit(self):
        current_rss = MemoryGovernor.get_current_rss_mb()
        assert current_rss > 0
        # O consumo atual do processo de teste deve estar muito abaixo de 2048 MB
        assert current_rss < RAM_HARD_LIMIT_MB
        assert current_rss < 1000 # Geralmente < 400 MB

    def test_memory_reclaim_execution(self):
        current_rss, reclaimed = MemoryGovernor.check_and_reclaim()
        assert current_rss > 0
        # Coleta de lixo forçada + store_shrink não deve levantar erros
        after_clean = MemoryGovernor.enforce_clean_cycle()
        assert after_clean > 0

    def test_adaptive_budget_scales_with_vlm_reservation(self, monkeypatch):
        """O orçamento adaptativo acompanha a reserva do modelo VLM e o total de RAM do host."""
        monkeypatch.setattr(MemoryGovernor, "get_system_total_ram_mb", lambda: 16384.0)
        MemoryGovernor.release_model()
        assert MemoryGovernor.get_adaptive_budget_mb() == float(RAM_HARD_LIMIT_MB)

        MemoryGovernor.reserve_model_mb(3800.0)
        budget = MemoryGovernor.get_adaptive_budget_mb()
        assert budget == round(float(RAM_HARD_LIMIT_MB) + 3800.0, 1)
        assert budget <= 16384.0 * 0.80

        # Em host de 8 GB com reserva alta (6 GB), aplica teto estrito de 80% da RAM física
        monkeypatch.setattr(MemoryGovernor, "get_system_total_ram_mb", lambda: 8192.0)
        MemoryGovernor.reserve_model_mb(6000.0)
        budget_8gb = MemoryGovernor.get_adaptive_budget_mb()
        assert budget_8gb == round(8192.0 * 0.80, 1)

        MemoryGovernor.release_model()
        assert MemoryGovernor.get_reserved_model_mb() == 0.0
