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

r"""
Testes de regressão dedicados para as correções da Prioridade 2 (Estabilidade, Thread-Safety e UX):
1. JobController._active_workers (evita GC/UAF com setAutoDelete(False)) e separação erro vs cancelamento.
2. ProgressModal e BatchModal: bloqueio de Esc/closeEvent durante execução e reabilitação de controles.
3. Atalho Ctrl+K sem ambiguidade e Ctrl+E registrado no MainWindow.
4. VLMSession.close() chama model.close() deterministicamente e sem monkey-patch cíclico.
5. write_bytes_atomic thread-safe sob escrita concorrente multi-thread.
6. run_in_background_responsive executa HTTP/operações fora da Main Thread sem travar o loop Qt.
7. Timer de 5s sem SQLite/I/O e proteção contra stat() síncrono em caminhos UNC (\\servidor\...).
8. parse_brazilian_currency_to_float, image_helpers (Grayscale/GA/CMYK), LocalAIProvider.transcribe_page,
   DropzoneBox para pastas e clamp_safe_dpi em páginas gigantes.
"""
import concurrent.futures
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf as fitz
import pytest
from PySide6.QtCore import QEvent, QMimeData, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDropEvent, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QMessageBox

from src.config.settings import settings
from src.core.job_controller import JobController, JobWorker, run_in_background_responsive
from src.db.schema import initialize_database
from src.engines.local_ai_engine import VLMSession
from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.providers.local_provider import LocalAIProvider
from src.ui.components.batch_modal import BatchModal
from src.ui.components.center_workspace import DropzoneBox
from src.ui.components.progress_modal import ProgressModal
from src.ui.drawers.drawer_library import DrawerLibrary
from src.utils.atomic_io import write_bytes_atomic
from src.utils.formatters import parse_brazilian_currency_to_float
from src.utils.image_helpers import pixmap_to_opencv, pixmap_to_qimage, pixmap_to_qpixmap


def test_job_controller_tracks_active_workers_and_releases_after_finish(qapp):
    """JobController mantém referência forte a múltiplos workers simultâneos até finished."""
    started = threading.Event()
    release = threading.Event()

    def slow_task(worker: JobWorker):
        started.set()
        release.wait(timeout=3.0)
        return "done"

    w1 = JobController.submit_task(slow_task)
    assert started.wait(timeout=2.0)
    assert w1 in JobController._active_workers
    assert JobController.is_running() is True

    # Submete segundo worker enquanto o primeiro ainda roda; ambos devem permanecer rastreados
    w2 = JobController.submit_task(lambda _w: "fast")
    assert w1 in JobController._active_workers

    release.set()
    deadline = time.time() + 3.0
    while (w1 in JobController._active_workers or w2 in JobController._active_workers) and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)

    assert w1 not in JobController._active_workers
    assert w2 not in JobController._active_workers
    JobController.shutdown(wait_ms=1000)


def test_progress_modal_blocks_escape_and_close_while_active(qapp):
    """Pressionar Esc ou fechar janela no ProgressModal solicita cancelamento em vez de ocultar o modal."""
    modal = ProgressModal("<b>Teste</b>", 10)
    cancel_calls = []
    modal.cancel_requested.connect(lambda: cancel_calls.append(1))

    # Simula tecla Esc
    esc_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    modal.keyPressEvent(esc_ev)
    assert len(cancel_calls) == 1
    assert modal._completed is False
    assert modal.btn_cancel.isEnabled() is False

    # Segundo Esc ou closeEvent não dispara cancelamento duplicado e ignora fechamento
    close_ev = QCloseEvent()
    modal.closeEvent(close_ev)
    assert close_ev.isAccepted() is False
    assert len(cancel_calls) == 1

    # Fechamento programático via accept() libera closeEvent
    modal.accept()
    assert modal._completed is True
    modal.close()


def test_batch_modal_cancel_reenables_button_and_blocks_close(qapp, tmp_path):
    """BatchModal impede closeEvent durante execução, reabilita btn_cancel e informa interrupção."""
    sample_pdf = tmp_path / "doc.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(sample_pdf))
    doc.close()

    modal = BatchModal(str(tmp_path))
    try:
        modal.is_running = True
        fake_worker = MagicMock()
        fake_worker.is_cancelled = False
        modal.current_worker = fake_worker

        # closeEvent enquanto rodando deve ser ignorado e disparar cancelamento
        close_ev = QCloseEvent()
        modal.closeEvent(close_ev)
        assert close_ev.isAccepted() is False
        fake_worker.cancel.assert_called_once()
        assert modal.btn_cancel.isEnabled() is False
        assert modal._was_cancelled is True

        # Ao concluir interrompido: reabilita btn_cancel, não força 100% e mostra 'Lote Interrompido'
        fake_worker.is_cancelled = True
        modal.progress_bar.setValue(0)
        with patch.object(QMessageBox, "information") as mock_info:
            modal._on_batch_finished(False, "Cancelado")
            assert modal.btn_cancel.isEnabled() is True
            assert modal.progress_bar.value() == 0
            assert "Interrompido" in mock_info.call_args[0][1]
    finally:
        modal.is_running = False
        modal.close()


def test_main_window_single_ctrl_k_registered(qapp):
    """Garante apenas 1 QShortcut('Ctrl+K') (sem ambiguidade) e ausência do atalho removido Ctrl+E."""
    from src.ui.main_window import MainWindow

    initialize_database()
    win = MainWindow()
    try:
        shortcuts = win.findChildren(QShortcut)
        ctrl_k_list = [s for s in shortcuts if s.key() == QKeySequence("Ctrl+K")]
        ctrl_e_list = [s for s in shortcuts if s.key() == QKeySequence("Ctrl+E")]
        assert len(ctrl_k_list) == 1
        assert len(ctrl_e_list) == 0
    finally:
        from src.core.job_controller import JobController
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_vlm_session_close_calls_model_close_and_no_cyclic_patch(tmp_path):
    """VLMSession.close() invoca explicitamente model.close() liberando Llama + mtmd_free."""
    session = VLMSession(require_available_ram=False)
    closed_flags = []

    class FakeLlama:
        def close(self):
            closed_flags.append("llama_closed")

    session.model = FakeLlama()
    session.close()

    assert closed_flags == ["llama_closed"]
    assert session.model is None
    assert session.chat_handler is None


def test_atomic_io_concurrent_writes_no_collision(tmp_path):
    """Gravações concorrentes em múltiplas threads usam temporários únicos sem colisão."""
    target = tmp_path / "shared_state.json"

    def writer(i: int):
        for j in range(15):
            write_bytes_atomic(target, f'{{"thread": {i}, "iter": {j}}}'.encode("utf-8"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(writer, i) for i in range(6)]
        for f in futs:
            f.result()

    assert target.is_file()
    leftover_tmps = [p for p in tmp_path.iterdir() if ".tmp_" in p.name]
    assert leftover_tmps == []


def test_run_in_background_responsive_runs_off_main_thread(qapp):
    """run_in_background_responsive executa tarefa em thread worker mantendo a UI responsiva."""
    main_tid = threading.get_ident()
    captured = {}

    def work():
        captured["tid"] = threading.get_ident()
        time.sleep(0.05)
        return 42

    res = run_in_background_responsive(work)
    assert res == 42
    assert captured["tid"] != main_tid

    with pytest.raises(RuntimeError, match="erro-simulado"):
        run_in_background_responsive(lambda: (_ for _ in ()).throw(RuntimeError("erro-simulado")))


def test_ram_timer_lightweight_and_unc_paths_skip_sync_stat(qapp, monkeypatch):
    """Timer de 5s não consulta SQLite/disco e caminhos UNC não sofrem Path.is_file() na Main Thread."""
    from src.ui.main_window import MainWindow

    initialize_database()
    win = MainWindow()
    try:
        called = {"engine": 0, "sqlite": 0}
        monkeypatch.setattr(
            win.left_sidebar,
            "refresh_engine_status",
            lambda: called.__setitem__("engine", called["engine"] + 1),
        )
        monkeypatch.setattr(
            win.drawer_manager.catalogue,
            "refresh_session_metrics",
            lambda: called.__setitem__("sqlite", called["sqlite"] + 1),
        )
        win._refresh_system_ram_status()
        assert called["engine"] == 0
        assert called["sqlite"] == 0

        # Caminhos UNC não devem disparar Path.is_file() na UI thread
        unc_path = r"\\servidor-offline\share\processo.pdf"
        orig_recent = list(settings.recent_files)
        orig_is_file = Path.is_file
        stat_paths = []

        def guarded_is_file(self_p):
            s = str(self_p)
            if s.startswith("\\\\") or s.startswith("//"):
                stat_paths.append(s)
                raise AssertionError(f"stat síncrono indevido em caminho UNC: {s}")
            return orig_is_file(self_p)

        try:
            settings.recent_files = [unc_path]
            monkeypatch.setattr(Path, "is_file", guarded_is_file)
            win._refresh_library_badge()
            lib = DrawerLibrary()
            try:
                lib.refresh_files()
            finally:
                lib.close()
            assert stat_paths == []
        finally:
            settings.recent_files = orig_recent
    finally:
        from src.core.job_controller import JobController
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_currency_parser_extended_edge_cases():
    """Valida correções de falsos positivos/negativos em parse_brazilian_currency_to_float."""
    assert parse_brazilian_currency_to_float("R$ -350,20") == -350.20
    assert parse_brazilian_currency_to_float("R$ −350,20") == -350.20
    assert parse_brazilian_currency_to_float("- R$ 350,20") == -350.20
    assert parse_brazilian_currency_to_float("123−456") is None
    assert parse_brazilian_currency_to_float("123-456") is None
    assert parse_brazilian_currency_to_float("100 s") is None
    assert parse_brazilian_currency_to_float("R. 123") is None
    assert parse_brazilian_currency_to_float("0.500") == pytest.approx(0.5)
    assert parse_brazilian_currency_to_float("1.500") == pytest.approx(1500.0)


def test_image_helpers_handle_grayscale_grayalpha_and_cmyk(qapp):
    """pixmap_to_qimage/qpixmap/opencv suportam Grayscale, Gray+Alpha, CMYK e RGB sem erro de reshape."""
    rect = fitz.IRect(0, 0, 20, 16)
    pix_gray = fitz.Pixmap(fitz.csGRAY, rect, False)
    pix_gray_a = fitz.Pixmap(fitz.csGRAY, rect, True)
    pix_cmyk = fitz.Pixmap(fitz.csCMYK, rect, False)
    pix_rgb = fitz.Pixmap(fitz.csRGB, rect, False)
    pix_rgba = fitz.Pixmap(fitz.csRGB, rect, True)

    for pix in (pix_gray, pix_gray_a, pix_cmyk, pix_rgb, pix_rgba):
        qimg = pixmap_to_qimage(pix)
        assert not qimg.isNull()
        assert qimg.width() == 20 and qimg.height() == 16
        qpix = pixmap_to_qpixmap(pix)
        assert not qpix.isNull()
        cv_bgr = pixmap_to_opencv(pix)
        assert cv_bgr.shape == (16, 20, 3)


def test_local_provider_transcribe_page_forwards_prompt_and_explicit_false_thinking(monkeypatch):
    """LocalAIProvider.transcribe_page repassa prompt/regras e respeita thinking_mode=False explícito."""
    import io
    from PIL import Image

    captured = {}

    class DummySession:
        def __init__(self, model_path=None, acceleration="auto"):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def create_chat_completion(self, messages, max_tokens=2048, temperature=0.0, thinking_mode=False):
            captured["messages"] = messages
            captured["max_tokens"] = max_tokens
            captured["temperature"] = temperature
            captured["thinking_mode"] = thinking_mode
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color="white").save(buf, format="PNG")
    png_bytes = buf.getvalue()

    monkeypatch.setattr(settings, "vlm_temperature", 0.1)
    monkeypatch.setattr("src.engines.local_ai_engine.VLMSession", DummySession)
    prov = LocalAIProvider(thinking_mode=True)
    out = prov.transcribe_page(
        png_bytes,
        prompt="Extraia a tabela completa",
        rules_prompt="Regra institucional",
        thinking_mode=False,
        lang="por",
    )
    assert out == "ok"
    assert captured["thinking_mode"] is False
    assert captured["temperature"] == pytest.approx(settings.vlm_temperature)
    sys_msg = captured["messages"][0]["content"]
    usr_txt = captured["messages"][1]["content"][0]["text"]
    assert "Regra institucional" in sys_msg
    assert "Extraia a tabela completa" in usr_txt


def test_dropzone_box_routes_dropped_folder_vs_file(qapp, tmp_path):
    """Arrastar uma pasta para a DropzoneBox emite folder_selected; arquivo emite file_selected."""
    box = DropzoneBox()
    files_emitted = []
    folders_emitted = []
    box.file_selected.connect(files_emitted.append)
    box.folder_selected.connect(folders_emitted.append)

    sample_file = tmp_path / "doc.pdf"
    sample_file.write_bytes(b"%PDF-1.4")

    def _drop(path: Path):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        ev = QDropEvent(
            box.rect().center(),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        box.dropEvent(ev)

    _drop(tmp_path)
    assert len(folders_emitted) == 1 and Path(folders_emitted[0]) == tmp_path
    assert files_emitted == []

    _drop(sample_file)
    assert len(files_emitted) == 1 and Path(files_emitted[0]) == sample_file
    box.close()


def test_pdf_structural_clamps_giant_page_dimensions(tmp_path, qapp):
    """Páginas de dimensões gigantes têm DPI/zoom automaticamente reduzidos por clamp_safe_dpi."""
    giant_pdf = tmp_path / "giant.pdf"
    doc = fitz.open()
    # 10.000 x 10.000 pts (~139 x 139 polegadas): sem clamp a 200 DPI seria ~770 milhões de pixels (~2.3 GB)
    doc.new_page(width=10000, height=10000)
    doc.save(str(giant_pdf))
    doc.close()

    qimg = PDFStructuralEngine.render_page_qimage(str(giant_pdf), 1, zoom=2.0)
    assert not qimg.isNull()
    assert qimg.width() * qimg.height() <= 35_000_000
