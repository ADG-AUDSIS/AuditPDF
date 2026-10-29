"""
Controlador mestre de tarefas assíncronas e gerenciamento de sinais Qt (JobController).
AuditPDF - CGM-Rio.
"""
import logging
import time
from typing import Callable, Any, Optional
from PySide6.QtCore import QObject, Signal, QRunnable, Slot, QThreadPool

from src.core.thread_pool import CentralThreadPool
from src.core.memory_governor import MemoryGovernor

logger = logging.getLogger("AuditPDF.JobController")

class JobSignals(QObject):
    """Sinais fortemente tipados para comunicação thread-safe com a GUI."""
    progress = Signal(int, int, str)        # current_page, total_pages, message
    metrics = Signal(float, float, str)      # pages_per_min, ram_usage_mb, eta_str
    page_completed = Signal(int, str)        # page_number (1-based), status_info
    result_ready = Signal(object)            # arbitrary payload from background worker
    finished = Signal(bool, str)             # success, output_filepath_or_summary
    error = Signal(str, str)                 # error_title, error_details
    paused = Signal(bool)                    # is_paused

class JobWorker(QRunnable):
    """Worker assíncrono que encapsula execução em segundo plano com controle de pausa/cancelamento."""

    def __init__(self, task_fn: Callable[..., Any], *args, **kwargs):
        super().__init__()
        self.setAutoDelete(False)
        self.task_fn = task_fn
        self.args = args
        self.kwargs = kwargs
        self.signals = JobSignals()

        self.is_cancelled = False
        self.is_paused = False
        self.is_running = False
        self._started: bool = False
        self._finished_emitted = False
        self._finished_args: Optional[tuple[bool, str]] = None
        self._error_args: Optional[tuple[str, str]] = None
        self.start_time = time.time()
        self.processed_count = 0

    def cancel(self) -> None:
        """Sinaliza cancelamento cooperativo seguro."""
        self.is_cancelled = True
        self.is_paused = False
        logger.info("Cancelamento solicitado para o worker ativo.")

    def toggle_pause(self) -> bool:
        """Alterna entre pausado e em execução."""
        self.is_paused = not self.is_paused
        self.signals.paused.emit(self.is_paused)
        return self.is_paused

    def check_pause(self) -> None:
        """Bloqueia a thread temporariamente enquanto estiver pausada."""
        while self.is_paused and not self.is_cancelled:
            time.sleep(0.15)

    def emit_progress(self, current: int, total: int, message: str = "") -> None:
        """Calcula telemetria (páginas/min, RAM, ETA) e emite para a interface."""
        self.processed_count = current
        elapsed_sec = max(0.1, time.time() - self.start_time)
        pages_per_min = round((current / elapsed_sec) * 60.0, 1) if current > 0 else 0.0

        # Cálculo de ETA
        remaining_pages = max(0, total - current)
        if pages_per_min > 0:
            remaining_sec = int((remaining_pages / pages_per_min) * 60)
            mins, secs = divmod(remaining_sec, 60)
            eta_str = f"{mins:02d}:{secs:02d}"
        else:
            eta_str = "--:--"

        ram_mb, _ = MemoryGovernor.check_and_reclaim()

        self.signals.progress.emit(current, total, message)
        self.signals.metrics.emit(pages_per_min, ram_mb, eta_str)

    def emit_finished(self, success: bool, output_msg: str = "") -> None:
        """Emite o sinal de conclusão garantindo disparo único."""
        if not self._finished_emitted:
            self._finished_emitted = True
            self._finished_args = (success, output_msg)
            self.signals.finished.emit(success, output_msg)

    @Slot()
    def run(self) -> None:
        self._started = True
        self.is_running = True
        self.start_time = time.time()
        try:
            result = self.task_fn(self, *self.args, **self.kwargs)
            if not self._finished_emitted:
                out_str = str(result) if isinstance(result, str) else ""
                self.emit_finished(not self.is_cancelled, out_str)
        except Exception as e:
            logger.exception("Erro não interceptado durante execução do worker:")
            self._error_args = ("Erro de Processamento", str(e))
            self.signals.error.emit("Erro de Processamento", str(e))
            self.emit_finished(False, str(e))
        finally:
            self.is_running = False

class JobController:
    """Orquestrador mestre para submissão e monitoramento de tarefas."""
    _current_worker: Optional[JobWorker] = None

    @classmethod
    def get_pool(cls) -> QThreadPool:
        """Retorna a instância global do QThreadPool."""
        return CentralThreadPool.get_instance()

    @classmethod
    def start_worker(cls, worker: JobWorker) -> None:
        """Inicia um JobWorker previamente criado no QThreadPool global."""
        if not worker._started and not worker._finished_emitted:
            worker._started = True
            cls._current_worker = worker
            cls.get_pool().start(worker)

    @classmethod
    def submit_task(cls, task_fn: Callable[..., Any], *args, start_immediately: bool = True, **kwargs) -> JobWorker:
        """Cria e submete uma tarefa para o QThreadPool global."""
        worker = JobWorker(task_fn, *args, **kwargs)
        cls._current_worker = worker
        if start_immediately:
            cls.start_worker(worker)
        return worker

    @classmethod
    def is_running(cls) -> bool:
        """Indica se há um worker ativo em execução."""
        return cls._current_worker is not None and cls._current_worker.is_running

    @classmethod
    def cancel_current_task(cls) -> None:
        """Cancela a tarefa atualmente em execução se houver."""
        if cls._current_worker is not None:
            cls._current_worker.cancel()

    @classmethod
    def toggle_pause_current_task(cls) -> bool:
        """Pausa ou retoma a tarefa atual."""
        if cls._current_worker is not None:
            return cls._current_worker.toggle_pause()
        return False

    @classmethod
    def shutdown(cls, wait_ms: int = 3000) -> None:
        """Cancela tarefas em andamento e aguarda encerramento limpo do QThreadPool."""
        cls.cancel_current_task()
        pool = CentralThreadPool.get_instance()
        pool.clear()
        pool.waitForDone(wait_ms)
        cls._current_worker = None
