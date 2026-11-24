"""
Controlador de memória RAM em tempo real (MemoryGovernor).
Implementa governança adaptativa em dois níveis:
  1. Buffers do pipeline (streaming em lotes + gc.collect() + PyMuPDF store_shrink).
  2. Reserva realista dos pesos VLM e orçamento dinâmico proporcional à RAM do host.
AuditPDF - CGM-Rio.
"""
import gc
import logging
import psutil
import os
import time
from typing import Tuple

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

    _reserved_model_mb: float = 0.0
    _process: "psutil.Process" = psutil.Process(os.getpid())
    _last_reclaim_ts: float = 0.0
    _RECLAIM_COOLDOWN_SEC: float = 1.0

    @classmethod
    def reserve_model_mb(cls, mb: float) -> None:
        """Registra a reserva de memória consumida pelos pesos do modelo VLM."""
        cls._reserved_model_mb = max(0.0, float(mb))
        logger.info(f"Reserva de memória para modelo VLM registrada: {cls._reserved_model_mb} MB")

    @classmethod
    def release_model(cls) -> None:
        """Libera a reserva de memória do modelo VLM e força coleta de lixo."""
        cls._reserved_model_mb = 0.0
        _shrink_mupdf_store()
        gc.collect()
        logger.info("Reserva de memória do modelo VLM liberada.")

    @classmethod
    def get_reserved_model_mb(cls) -> float:
        """Retorna o total de memória em MB reservado para o modelo VLM."""
        return cls._reserved_model_mb

    @classmethod
    def get_Reserved_model_mb(cls) -> float:
        """Alias de compatibilidade para get_reserved_model_mb."""
        return cls._reserved_model_mb

    @classmethod
    def get_pipeline_rss_mb(cls) -> float:
        """Retorna o consumo RSS líquido do pipeline (descontando o modelo VLM reservado)."""
        return max(0.0, round(cls.get_current_rss_mb() - cls._reserved_model_mb, 1))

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
        if cls._reserved_model_mb <= 0.0:
            return float(RAM_HARD_LIMIT_MB)
        total_mb = cls.get_system_total_ram_mb()
        dynamic_cap = round(total_mb * SYSTEM_RAM_MAX_USAGE_RATIO, 1) if total_mb > 0 else 0.0
        return max(round(float(RAM_HARD_LIMIT_MB) + cls._reserved_model_mb, 1), dynamic_cap)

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
    def check_and_reclaim(cls) -> Tuple[float, bool]:
        """
        Verifica o uso atual de RAM do pipeline e dispara coleta de lixo + limpeza
        de cache MuPDF caso ultrapasse o soft limit (com cooldown de 1s contra thrashing).
        Retorna (pipeline_ram_em_mb, foi_necessario_reclaim).
        """
        pipeline_mb = cls.get_pipeline_rss_mb()
        reclaimed = False
        now = time.monotonic()

        if pipeline_mb > RAM_SOFT_LIMIT_MB and (now - cls._last_reclaim_ts) >= cls._RECLAIM_COOLDOWN_SEC:
            cls._last_reclaim_ts = now
            logger.info(
                f"Buffers do pipeline atingiram {pipeline_mb} MB (soft limit: {RAM_SOFT_LIMIT_MB} MB). "
                "Executando store_shrink e gc.collect()..."
            )
            _shrink_mupdf_store()
            gc.collect()
            new_mb = cls.get_pipeline_rss_mb()
            logger.info(f"Memória líquida após coleta: {new_mb} MB (liberados: {round(pipeline_mb - new_mb, 1)} MB)")
            pipeline_mb = new_mb
            reclaimed = True

        total_rss = cls.get_current_rss_mb()
        adaptive_budget = cls.get_adaptive_budget_mb()
        avail_mb = cls.get_available_system_ram_mb()

        if pipeline_mb > RAM_HARD_LIMIT_MB and (cls._reserved_model_mb <= 0.0 or avail_mb < 1024.0):
            logger.warning(
                f"Consumo líquido de buffers do pipeline ({pipeline_mb} MB) acima do limite de referência "
                f"({RAM_HARD_LIMIT_MB} MB) com {avail_mb} MB livres no sistema."
            )
        elif cls._reserved_model_mb > 0.0 and total_rss > adaptive_budget and avail_mb < 1024.0:
            logger.warning(
                f"RSS total ({total_rss} MB) excedeu orçamento adaptativo ({adaptive_budget} MB) "
                f"com baixa RAM livre ({avail_mb} MB)."
            )

        return pipeline_mb, reclaimed

    @classmethod
    def enforce_clean_cycle(cls) -> float:
        """Força limpeza completa (cache MuPDF + GC) ao término de cada lote de 50 páginas."""
        _shrink_mupdf_store()
        gc.collect()
        return cls.get_current_rss_mb()
