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
Controlador de memória RAM em tempo real (MemoryGovernor).
Implementa governança adaptativa em dois níveis:
  1. Buffers do pipeline (streaming em lotes + gc.collect() + PyMuPDF store_shrink).
  2. Reserva realista dos pesos VLM e orçamento dinâmico proporcional à RAM do host.
AuditPDF - CGM-Rio.
"""
import gc
import logging
import math
import os
import threading
import time

import psutil

from src.config.constants import (
    RAM_HARD_LIMIT_MB,
    RAM_SOFT_LIMIT_MB,
    SYSTEM_RAM_MAX_USAGE_RATIO,
)

logger = logging.getLogger("AuditPDF.MemoryGovernor")


def _shrink_mupdf_store() -> None:
    """Libera caches internos C de glifos e pixmaps acumulados pelo PyMuPDF."""
    try:
        import pymupdf as fitz
        if hasattr(fitz, "TOOLS") and hasattr(fitz.TOOLS, "store_shrink"):
            fitz.TOOLS.store_shrink(100)
    except Exception:
        pass


class MemoryGovernor:
    """Monitor ativo de uso de memória com coleta seletiva e orçamento adaptativo."""

    _lock: threading.Lock = threading.Lock()
    _reserved_model_mb: float = 0.0
    _process: "psutil.Process" = psutil.Process(os.getpid())
    _last_reclaim_ts: float = 0.0
    _RECLAIM_COOLDOWN_SEC: float = 1.0

    @classmethod
    def reserve_model_mb(cls, mb: float) -> None:
        """Registra a reserva de memória consumida pelos pesos do modelo VLM."""
        try:
            val = float(mb)
        except (TypeError, ValueError):
            val = 0.0
        if not math.isfinite(val):
            val = 0.0
        with cls._lock:
            cls._reserved_model_mb = max(0.0, val)
            reserved = cls._reserved_model_mb
        logger.info(f"Reserva de memória para modelo VLM registrada: {reserved} MB")

    @classmethod
    def release_model(cls) -> None:
        """Libera a reserva de memória do modelo VLM e força coleta de lixo."""
        with cls._lock:
            cls._reserved_model_mb = 0.0
        _shrink_mupdf_store()
        gc.collect()
        logger.info("Reserva de memória do modelo VLM liberada.")

    @classmethod
    def get_reserved_model_mb(cls) -> float:
        """Retorna o total de memória em MB reservado para o modelo VLM."""
        with cls._lock:
            return cls._reserved_model_mb

    @classmethod
    def get_pipeline_rss_mb(cls) -> float:
        """Retorna o consumo RSS líquido do pipeline (descontando o modelo VLM reservado)."""
        with cls._lock:
            reserved = cls._reserved_model_mb
        return max(0.0, round(cls.get_current_rss_mb() - reserved, 1))

    @staticmethod
    def get_system_total_ram_mb() -> float:
        """Retorna a memória RAM física total instalada no sistema em MB."""
        try:
            return round(psutil.virtual_memory().total / (1024 * 1024), 1)
        except Exception as e:
            logger.warning(f"Falha ao consultar RAM total do sistema: {e}")
            return 0.0

    @classmethod
    def get_adaptive_budget_mb(cls) -> float:
        """
        Retorna o orçamento adaptativo de RAM em MB:
        - Sem VLM ativo: teto de buffers do pipeline (RAM_HARD_LIMIT_MB).
        - Com VLM ativo: escala para cobrir os pesos mapeados + buffers do pipeline,
          limitado de forma dinâmica até 80% da RAM física do sistema.
        """
        with cls._lock:
            reserved = cls._reserved_model_mb
        if reserved <= 0.0:
            return float(RAM_HARD_LIMIT_MB)
        total_mb = cls.get_system_total_ram_mb()
        desired = round(float(RAM_HARD_LIMIT_MB) + reserved, 1)
        if total_mb > 0:
            dynamic_cap = round(total_mb * SYSTEM_RAM_MAX_USAGE_RATIO, 1)
            return min(desired, dynamic_cap)
        return desired

    @staticmethod
    def get_available_system_ram_mb() -> float:
        """Retorna a memória RAM disponível no sistema em MB."""
        try:
            return round(psutil.virtual_memory().available / (1024 * 1024), 1)
        except Exception as e:
            logger.warning(f"Falha ao consultar RAM disponível do sistema: {e}")
            return 0.0

    @classmethod
    def get_current_rss_mb(cls) -> float:
        """Retorna o consumo RSS em MB do processo atual (reutilizando handle psutil.Process)."""
        try:
            return round(cls._process.memory_info().rss / (1024 * 1024), 1)
        except Exception:
            return 0.0

    @classmethod
    def check_and_reclaim(cls) -> tuple[float, bool]:
        """
        Verifica o uso atual de RAM do pipeline e dispara coleta de lixo + limpeza
        de cache MuPDF caso ultrapasse o soft limit (com cooldown de 1s contra thrashing).
        Retorna (pipeline_ram_em_mb, foi_necessario_reclaim).
        """
        total_rss = cls.get_current_rss_mb()
        reclaimed = False
        now = time.monotonic()

        with cls._lock:
            reserved = cls._reserved_model_mb
            pipeline_mb = max(0.0, round(total_rss - reserved, 1))
            cooldown_elapsed = (now - cls._last_reclaim_ts) >= cls._RECLAIM_COOLDOWN_SEC
            should_reclaim = pipeline_mb > RAM_SOFT_LIMIT_MB and cooldown_elapsed
            if should_reclaim:
                cls._last_reclaim_ts = now

        if should_reclaim:
            logger.info(
                f"Buffers do pipeline atingiram {pipeline_mb} MB (soft limit: {RAM_SOFT_LIMIT_MB} MB). "
                "Executando limpeza de cache de imagens, store_shrink e gc.collect()..."
            )
            try:
                from src.engines.pdf_structural import PDFStructuralEngine
                PDFStructuralEngine.clear_image_cache()
            except Exception:
                pass
            _shrink_mupdf_store()
            gc.collect()
            total_rss = cls.get_current_rss_mb()
            new_mb = max(0.0, round(total_rss - reserved, 1))
            logger.info(f"Memória líquida após coleta: {new_mb} MB (liberados: {round(pipeline_mb - new_mb, 1)} MB)")
            pipeline_mb = new_mb
            reclaimed = True

        if pipeline_mb > RAM_HARD_LIMIT_MB:
            avail_mb = cls.get_available_system_ram_mb()
            logger.warning(
                f"Consumo líquido de buffers do pipeline ({pipeline_mb} MB) acima do limite de referência "
                f"({RAM_HARD_LIMIT_MB} MB) com {avail_mb} MB livres no sistema."
            )
        elif reserved > 0.0:
            try:
                vm = psutil.virtual_memory()
                total_mb = round(vm.total / (1024 * 1024), 1)
                avail_mb = round(vm.available / (1024 * 1024), 1)
            except Exception:
                total_mb = 0.0
                avail_mb = cls.get_available_system_ram_mb()
            desired = round(float(RAM_HARD_LIMIT_MB) + reserved, 1)
            adaptive_budget = min(desired, round(total_mb * SYSTEM_RAM_MAX_USAGE_RATIO, 1)) if total_mb > 0 else desired
            if total_rss > adaptive_budget and avail_mb < 1024.0:
                logger.warning(
                    f"RSS total ({total_rss} MB) excedeu orçamento adaptativo ({adaptive_budget} MB) "
                    f"com baixa RAM livre ({avail_mb} MB)."
                )

        return pipeline_mb, reclaimed

    @classmethod
    def enforce_clean_cycle(cls) -> float:
        """Força limpeza completa (cache MuPDF + cache de imagens + GC) ao término de cada lote."""
        try:
            from src.engines.pdf_structural import PDFStructuralEngine
            PDFStructuralEngine.clear_image_cache()
        except Exception:
            pass
        _shrink_mupdf_store()
        gc.collect()
        return cls.get_current_rss_mb()
