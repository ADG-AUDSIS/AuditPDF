"""
Gerenciador centralizado de QThreadPool com prioridades de execução.
AuditPDF - CGM-Rio.
"""
from PySide6.QtCore import QThreadPool
import psutil

class CentralThreadPool:
    """Singleton do pool de threads assíncrono do Qt."""
    _instance = None

    @classmethod
    def get_instance(cls) -> QThreadPool:
        if cls._instance is None:
            cls._instance = QThreadPool()
            # Aloca número seguro de threads baseado nos núcleos físicos para evitar thrashing de CPU
            cores = psutil.cpu_count(logical=False) or 4
            cls._instance.setMaxThreadCount(max(2, cores))
        return cls._instance
