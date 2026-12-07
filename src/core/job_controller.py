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
Controlador mestre de tarefas assíncronas e gerenciamento de sinais Qt (JobController).
AuditPDF - CGM-Rio.
"""
import logging
import threading
import time
import traceback
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from src.core.memory_governor import MemoryGovernor
from src.core.thread_pool import CentralThreadPool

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
        self.is_background_probe = False
        self._started: bool = False
        self._finished_emitted = False
        self._error_emitted = False
        self._finished_args: Optional[tuple[bool, str]] = None
        self._error_args: Optional[tuple[str, str]] = None
        self._pause_cond = threading.Condition()
        self._paused_total_sec: float = 0.0
        self._pause_started_at: Optional[float] = None
        self.start_time = time.monotonic()
        self.processed_count = 0

    def cancel(self) -> None:
        """Sinaliza cancelamento cooperativo seguro."""
        with self._pause_cond:
            self.is_cancelled = True
            if self.is_paused and self._pause_started_at is not None:
                self._paused_total_sec += max(0.0, time.monotonic() - self._pause_started_at)
                self._pause_started_at = None
            self.is_paused = False
            self._pause_cond.notify_all()
        logger.info("Cancelamento solicitado para o worker ativo.")

    def toggle_pause(self) -> bool:
        """Alterna entre pausado e em execução apenas quando ativo."""
        with self._pause_cond:
            if not self.is_running or self.is_cancelled:
                return self.is_paused
            new_state = not self.is_paused
            if new_state:
                self._pause_started_at = time.monotonic()
            else:
                if self._pause_started_at is not None:
                    self._paused_total_sec += max(0.0, time.monotonic() - self._pause_started_at)
                    self._pause_started_at = None
            self.is_paused = new_state
            self._pause_cond.notify_all()
        self.signals.paused.emit(new_state)
        return new_state

    def check_pause(self) -> None:
        """Bloqueia a thread temporariamente enquanto estiver pausada."""
        with self._pause_cond:
            while self.is_paused and not self.is_cancelled:
                self._pause_cond.wait(timeout=0.5)

    def emit_progress(self, current: int, total: int, message: str = "") -> None:
        """Calcula telemetria (páginas/min, RAM, ETA) descontando o tempo pausado."""
        self.processed_count = current
        now = time.monotonic()
        with self._pause_cond:
            paused_sec = self._paused_total_sec
            if self.is_paused and self._pause_started_at is not None:
                paused_sec += max(0.0, now - self._pause_started_at)
        elapsed_sec = max(0.1, (now - self.start_time) - paused_sec)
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
            self.is_running = False
            self._finished_emitted = True
            self._finished_args = (success, output_msg)
            self.signals.finished.emit(success, output_msg)

    def run(self) -> None:
        self._started = True
        self.is_running = True
        self._paused_total_sec = 0.0
        self._pause_started_at = None
        self.start_time = time.monotonic()
        pending_finish: Optional[tuple[bool, str]] = None
        pending_error: Optional[tuple[str, str]] = None
        try:
            if self.is_cancelled:
                pending_finish = (False, "Operação cancelada pelo usuário.")
            else:
                result = self.task_fn(self, *self.args, **self.kwargs)
                if not self._finished_emitted:
                    out_str = str(result) if isinstance(result, str) else ""
                    pending_finish = (not self.is_cancelled and not self._error_emitted, out_str)
        except Exception as e:
            try:
                from src.engines.providers.api_provider import sanitize_error_message
            except Exception:
                def sanitize_error_message(msg, secret=""):
                    return str(msg or "")
            safe_tb = sanitize_error_message(traceback.format_exc())
            safe_err = sanitize_error_message(str(e))
            logger.error("Erro não interceptado durante execução do worker: %s\n%s", safe_err, safe_tb)
            pending_error = ("Erro de Processamento", safe_err)
            pending_finish = (False, safe_err)
        finally:
            try:
                from src.db.connection import close_connection
                close_connection()
            except Exception:
                pass
            self.is_running = False
            if pending_error is not None:
                self.emit_error(*pending_error)
            if pending_finish is not None and not self._finished_emitted:
                self.emit_finished(*pending_finish)
            from PySide6.QtCore import QCoreApplication
            if QCoreApplication.instance() is None:
                JobController._release_worker(self)

class JobController:
    """Orquestrador mestre para submissão e monitoramento thread-safe de tarefas."""
    _current_worker: Optional[JobWorker] = None
    _active_workers: set[JobWorker] = set()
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

        from PySide6.QtCore import Qt
        worker.signals.finished.connect(_release, Qt.ConnectionType.QueuedConnection)

    @classmethod
    def _release_worker(cls, worker: JobWorker) -> None:
        with cls._lock:
            cls._active_workers.discard(worker)
            if cls._current_worker is worker and not worker.is_running:
                cls._current_worker = None

    @classmethod
    def start_worker(cls, worker: JobWorker) -> None:
        """Inicia um JobWorker previamente criado no QThreadPool global."""
        should_start = False
        with cls._lock:
            if not worker._started and not worker._finished_emitted:
                worker._started = True
                already_tracked = worker in cls._active_workers
                if not already_tracked:
                    cls._active_workers.add(worker)
                if not worker.is_background_probe:
                    cls._current_worker = worker
                should_start = True
            else:
                already_tracked = True
        if should_start:
            if not already_tracked:
                def _release(_ok: bool, _msg: str, w: JobWorker = worker) -> None:
                    cls._release_worker(w)
                from PySide6.QtCore import Qt
                worker.signals.finished.connect(_release, Qt.ConnectionType.QueuedConnection)
            cls.get_pool().start(worker)

    @classmethod
    def submit_task(cls, task_fn: Callable[..., Any], *args, start_immediately: bool = True, **kwargs) -> JobWorker:
        """Cria e submete uma tarefa para o QThreadPool global."""
        worker = JobWorker(task_fn, *args, **kwargs)
        if start_immediately:
            cls.start_worker(worker)
        return worker

    @classmethod
    def is_running(cls) -> bool:
        """Indica se há um worker ativo em execução."""
        with cls._lock:
            if (
                cls._current_worker is not None
                and cls._current_worker.is_running
                and not cls._current_worker._finished_emitted
                and not cls._current_worker.is_background_probe
            ):
                return True
            return any(
                w.is_running and not w._finished_emitted and not w.is_background_probe
                for w in cls._active_workers
            )

    @classmethod
    def cancel_current_task(cls) -> None:
        """Cancela a tarefa atualmente em execução ou enfileirada se houver."""
        with cls._lock:
            workers = list(cls._active_workers)
            if cls._current_worker is not None and cls._current_worker not in workers:
                workers.append(cls._current_worker)
        for w in workers:
            if not w._finished_emitted:
                w.cancel()

    @classmethod
    def toggle_pause_current_task(cls) -> bool:
        """Pausa ou retoma a tarefa atual."""
        with cls._lock:
            worker = cls._current_worker
        if worker is not None:
            return worker.toggle_pause()
        return False

    @classmethod
    def shutdown(cls, wait_ms: int = 3000) -> None:
        """Cancela tarefas em andamento e aguarda encerramento limpo do QThreadPool."""
        cls.cancel_current_task()
        pool = CentralThreadPool.get_instance()
        pool.clear()
        done = pool.waitForDone(wait_ms)
        with cls._lock:
            if done:
                cls._active_workers.clear()
                cls._current_worker = None
            else:
                logger.error(
                    "Timeout (%d ms) ao aguardar workers no shutdown; mantendo referências ativas.",
                    wait_ms,
                )
                cls._active_workers = {w for w in cls._active_workers if w.is_running}
                if cls._current_worker is not None and not cls._current_worker.is_running:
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
    from PySide6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer
    from PySide6.QtWidgets import QApplication

    if QCoreApplication.instance() is None:
        return fn()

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
    app = QApplication.instance()
    cursor_set = False
    parent_destroyed = False
    worker = JobWorker(_task)
    worker.is_background_probe = True

    def _on_parent_destroyed() -> None:
        nonlocal parent_destroyed
        parent_destroyed = True
        worker.cancel()
        loop.quit()

    try:
        for w in (disable_widgets or []):
            if w is not None:
                try:
                    saved_states.append((w, w.isEnabled()))
                    w.setEnabled(False)
                except RuntimeError:
                    pass

        if app is not None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            cursor_set = True

        JobController._track_worker(worker)
        # Conecta diretamente ao slot C++ QEventLoop.quit com QueuedConnection (evita race antes de loop.exec)
        worker.signals.finished.connect(loop.quit, Qt.ConnectionType.QueuedConnection)
        if parent is not None and hasattr(parent, "destroyed"):
            try:
                parent.destroyed.connect(_on_parent_destroyed)
            except Exception:
                pass

        with JobController._lock:
            worker._started = True
        JobController.get_pool().start(worker)
        if not worker._finished_emitted and not holder["done"]:
            QTimer.singleShot(0, loop, lambda: loop.quit() if (holder["done"] or worker._finished_emitted) else None)
            loop.exec()
    finally:
        if parent is not None and hasattr(parent, "destroyed"):
            try:
                parent.destroyed.disconnect(_on_parent_destroyed)
            except Exception:
                pass
        if cursor_set and app is not None:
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
    if not holder["done"] or parent_destroyed:
        worker.cancel()
        raise InterruptedError("Operação interrompida antes da conclusão.")
    return holder["result"]
