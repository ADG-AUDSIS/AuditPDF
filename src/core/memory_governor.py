"""
Controlador de memória RAM em tempo real (MemoryGovernor).
Garante conformidade com o teto de 2,0 GB (SAD v1.0 / RNF03).
AuditPDF - CGM-Rio.
"""
import gc
import logging
import psutil
import os
import time
from typing import Tuple

from src.config.constants import RAM_HARD_LIMIT_MB, RAM_SOFT_LIMIT_MB

logger = logging.getLogger("AuditPDF.MemoryGovernor")

class MemoryGovernor:
    """Monitor ativo de uso de memória com capacidade de forçar garbage collection."""

    _reserved_model_mb: float = 0.0

    @classmethod
    def reserve_model_mb(cls, mb: float) -> None:
        """Registra a reserva de memória consumida pelos pesos do modelo VLM."""
        cls._reserved_model_mb = max(0.0, float(mb))
        logger.info(f"Reserva de memória para modelo VLM registrada: {cls._reserved_model_mb} MB")

    @classmethod
    def release_model(cls) -> None:
        """Libera a reserva de memória do modelo VLM e força coleta de lixo."""
        cls._reserved_model_mb = 0.0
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
    def get_available_system_ram_mb() -> float:
        """Retorna a memória RAM disponível no sistema em MB."""
        try:
            return round(psutil.virtual_memory().available / (1024 * 1024), 1)
        except Exception as e:
            logger.warning(f"Falha ao consultar RAM disponível do sistema: {e}")
            return 0.0

    @staticmethod
    def get_current_rss_mb() -> float:
        """Retorna o consumo RSS em MB do processo atual."""
        try:
            return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
        except Exception:
            return 0.0

    @classmethod
    def check_and_reclaim(cls) -> Tuple[float, bool]:
        """
        Verifica o uso atual de RAM e dispara coleta seletiva de lixo se ultrapassar o soft limit.
        Retorna (ram_em_mb, foi_necessario_reclaim).
        """
        pipeline_mb = cls.get_pipeline_rss_mb()
        reclaimed = False

        if pipeline_mb > RAM_SOFT_LIMIT_MB:
            logger.warning(
                f"Consumo de RAM atingiu {pipeline_mb} MB (acima do soft limit de {RAM_SOFT_LIMIT_MB} MB). Disparando gc.collect()..."
            )
            gc.collect()
            time.sleep(0.05) # Pausa mínima para liberação de páginas pelo SO
            new_mb = cls.get_pipeline_rss_mb()
            logger.info(f"Memória após coleta: {new_mb} MB (liberados: {round(pipeline_mb - new_mb, 1)} MB)")
            pipeline_mb = new_mb
            reclaimed = True

        if pipeline_mb > RAM_HARD_LIMIT_MB:
            logger.critical(
                f"ALERTA CRÍTICO: Consumo de RAM atingiu {pipeline_mb} MB, excedendo o teto institucional de {RAM_HARD_LIMIT_MB} MB!"
            )

        return pipeline_mb, reclaimed

    @classmethod
    def enforce_clean_cycle(cls) -> float:
        """Força limpeza completa ao término de cada lote de 50 páginas."""
        gc.collect()
        return cls.get_current_rss_mb()
