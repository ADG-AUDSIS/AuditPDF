"""
Controlador mestre de tarefas assíncronas e gerenciamento de sinais Qt (JobController).
AuditPDF - CGM-Rio.
"""
import logging
import threading
import time
import traceback
from typing import Callable, Any, Optional, Set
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
        self._error_emitted = False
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

    def emit_error(self, title: str, details: str) -> None:
        """Emite o sinal de erro registrando estado para evitar toasts enganosos de cancelamento."""
        if not self._error_emitted:
            self._error_emitted = True
            self._error_args = (title, details)
            self.signals.error.emit(title, details)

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
                self.emit_finished(not self.is_cancelled and not self._error_emitted, out_str)
        except Exception as e:
            try:
                from src.engines.providers.api_provider import sanitize_error_message
            except Exception:
                sanitize_error_message = lambda msg, secret="": str(msg or "")
            safe_tb = sanitize_error_message(traceback.format_exc())
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro não interceptado durante execução do worker: %s\n%s", safe_err, safe_tb)
            self.emit_error("Erro de Processamento", safe_err)
            self.emit_finished(False, safe_err)
        finally:
            self.is_running = False

class JobController:
    """Orquestrador mestre para submissão e monitoramento thread-safe de tarefas."""
    _current_worker: Optional[JobWorker] = None
    _active_workers: Set[JobWorker] = set()
    _lock = threading.Lock()

    @classmethod
    def get_pool(cls) -> QThreadPool:
        """Retorna a instância global do QThreadPool."""
        return CentralThreadPool.get_instance()

    @classmethod
    def _track_worker(cls, worker: JobWorker) -> None:
        """Mantém referência forte ao JobWorker até entrega do sinal finished (evita UAF com setAutoDelete(False))."""
        with cls._lock:
            if worker in cls._active_workers:
                return
            cls._active_workers.add(worker)

        def _release(_ok: bool, _msg: str, w: JobWorker = worker) -> None:
            cls._release_worker(w)

        worker.signals.finished.connect(_release)

    @classmethod
    def _release_worker(cls, worker: JobWorker) -> None:
        with cls._lock:
            cls._active_workers.discard(worker)
            if cls._current_worker is worker and not worker.is_running:
                cls._current_worker = None

    @classmethod
    def start_worker(cls, worker: JobWorker) -> None:
        """Inicia um JobWorker previamente criado no QThreadPool global."""
        if not worker._started and not worker._finished_emitted:
            worker._started = True
            cls._track_worker(worker)
            cls._current_worker = worker
            cls.get_pool().start(worker)

    @classmethod
    def submit_task(cls, task_fn: Callable[..., Any], *args, start_immediately: bool = True, **kwargs) -> JobWorker:
        """Cria e submete uma tarefa para o QThreadPool global."""
        worker = JobWorker(task_fn, *args, **kwargs)
        cls._track_worker(worker)
        cls._current_worker = worker
        if start_immediately:
            cls.start_worker(worker)
        return worker

    @classmethod
    def is_running(cls) -> bool:
        """Indica se há um worker ativo em execução."""
        with cls._lock:
            if cls._current_worker is not None and cls._current_worker.is_running:
                return True
            return any(w.is_running for w in cls._active_workers)

    @classmethod
    def cancel_current_task(cls) -> None:
        """Cancela a tarefa atualmente em execução se houver."""
        with cls._lock:
            workers = list(cls._active_workers)
            if cls._current_worker is not None and cls._current_worker not in workers:
                workers.append(cls._current_worker)
        for w in workers:
            if w.is_running:
                w.cancel()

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
        with cls._lock:
            cls._active_workers.clear()
            cls._current_worker = None


def run_in_background_responsive(
    fn: Callable[[], Any],
    parent: Optional[QObject] = None,
    disable_widgets: Optional[list] = None,
) -> Any:
    """
    Executa uma operação bloqueante (ex.: sondagem HTTP/teste de conexão) em thread
    do QThreadPool mantendo o loop de eventos da UI 100% responsivo (sem congelar a janela).
    """
    from PySide6.QtCore import QEventLoop, Qt
    from PySide6.QtWidgets import QApplication

    holder: dict = {"result": None, "error": None, "done": False}
    loop = QEventLoop()

    def _task(_worker: JobWorker):
        try:
            holder["result"] = fn()
        except Exception as exc:
            holder["error"] = exc
        finally:
            holder["done"] = True

    saved_states = []
    for w in (disable_widgets or []):
        if w is not None:
            try:
                saved_states.append((w, w.isEnabled()))
                w.setEnabled(False)
            except RuntimeError:
                pass

    app = QApplication.instance()
    if app is not None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    worker = JobWorker(_task)
    JobController._track_worker(worker)
    worker.signals.finished.connect(lambda _ok, _msg: loop.quit())
    if parent is not None and hasattr(parent, "destroyed"):
        try:
            parent.destroyed.connect(loop.quit)
        except Exception:
            pass

    try:
        worker._started = True
        JobController.get_pool().start(worker)
        if not worker._finished_emitted and not holder["done"]:
            loop.exec()
    finally:
        if app is not None:
            try:
                QApplication.restoreOverrideCursor()
            except Exception:
                pass
        for w, was_enabled in saved_states:
            try:
                w.setEnabled(was_enabled)
            except RuntimeError:
                pass

    if holder["error"] is not None:
        raise holder["error"]
    return holder["result"]
