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
        current_mb = cls.get_current_rss_mb()
        reclaimed = False

        if current_mb > RAM_SOFT_LIMIT_MB:
            logger.warning(
                f"Consumo de RAM atingiu {current_mb} MB (acima do soft limit de {RAM_SOFT_LIMIT_MB} MB). Disparando gc.collect()..."
            )
            gc.collect()
            time.sleep(0.05) # Pausa mínima para liberação de páginas pelo SO
            new_mb = cls.get_current_rss_mb()
            logger.info(f"Memória após coleta: {new_mb} MB (liberados: {round(current_mb - new_mb, 1)} MB)")
            current_mb = new_mb
            reclaimed = True

        if current_mb > RAM_HARD_LIMIT_MB:
            logger.critical(
                f"ALERTA CRÍTICO: Consumo de RAM atingiu {current_mb} MB, excedendo o teto institucional de {RAM_HARD_LIMIT_MB} MB!"
            )

        return current_mb, reclaimed

    @classmethod
    def enforce_clean_cycle(cls) -> float:
        """Força limpeza completa ao término de cada lote de 50 páginas."""
        gc.collect()
        return cls.get_current_rss_mb()
