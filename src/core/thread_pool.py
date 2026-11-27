"""
Gerenciador centralizado e thread-safe de QThreadPool.
AuditPDF - CGM-Rio.
"""
import threading
from PySide6.QtCore import QThreadPool
import psutil

class CentralThreadPool:
    """Singleton do pool de threads assíncrono do Qt."""
    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> QThreadPool:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    pool = QThreadPool()
                    # Aloca número seguro de threads baseado nos núcleos físicos para evitar thrashing de CPU
                    cores = psutil.cpu_count(logical=False) or 4
                    pool.setMaxThreadCount(max(2, cores))
                    cls._instance = pool
        return cls._instance
