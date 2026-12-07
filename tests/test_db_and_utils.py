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
Suíte unitária dedicada à camada SQLite (`src/db/`), `system_info.py`,
`formatters.py` e bordas de `ChunkStreamer`.
"""
import sqlite3

import pytest

from src.core.chunk_streamer import ChunkStreamer
from src.db import connection as db_conn
from src.db.repository import (
    create_job,
    create_session,
    get_recent_audit_logs,
    get_recent_sessions,
    get_session,
    get_session_pages,
    record_audit_log,
    save_pages_metadata,
)
from src.db.schema import SCHEMA_VERSION, initialize_database
from src.db.seed import BUILTIN_PROMPT_RULES, seed_database
from src.utils.formatters import sanitize_excel_text, unwrap_markdown_fences
from src.utils.system_info import _classify_gpu_adapter, _probe_nvidia_smi, detect_gpu_hardware


def test_db_schema_version_seed_idempotent_and_immutability_triggers():
    initialize_database()
    seed_database()
    seed_database()

    with db_conn.get_db_cursor() as cur:
        ver = cur.execute("PRAGMA user_version").fetchone()[0]
        assert int(ver) == SCHEMA_VERSION
        rule_count = cur.execute("SELECT COUNT(*) FROM prompt_rules").fetchone()[0]
        assert rule_count >= len(BUILTIN_PROMPT_RULES)

    sess_id = create_session("C:/tmp/doc.pdf", "a" * 64, 2, 1024)
    job_id = create_job(sess_id, "OCR", 2)
    record_audit_log(
        action="UNIT_AUDIT",
        file_name="doc.pdf",
        file_hash="a" * 64,
        pages_affected=-5,
        duration_ms=-10,
        status="SUCCESS",
        details="Erro em https://api.exemplo.com?key=segredo123",
        job_id=job_id,
    )
    logs = get_recent_audit_logs(limit=99999)
    assert logs
    latest = logs[0]
    assert latest["pages_affected"] == 0
    assert latest["duration_ms"] == 0
    assert "segredo123" not in latest["details"]

    # Triggers impedem UPDATE/DELETE em audit_logs
    with pytest.raises(sqlite3.DatabaseError), db_conn.get_db_cursor() as cur:
        cur.execute("UPDATE audit_logs SET action='TAMPER' WHERE id = ?", (latest["id"],))
    with pytest.raises(sqlite3.DatabaseError), db_conn.get_db_cursor() as cur:
        cur.execute("DELETE FROM audit_logs WHERE id = ?", (latest["id"],))


def test_db_savepoint_nesting_and_unique_page_constraint():
    initialize_database()
    sess_id = create_session("C:/tmp/tx.pdf", "b" * 64, 2, 2048)

    # Savepoint interno falha e reverte sem desfazer inserção externa
    with db_conn.get_db_cursor():
        save_pages_metadata(sess_id, [{"page_number": 1, "has_native_text": True}])
        try:
            with db_conn.get_db_cursor():
                save_pages_metadata(sess_id, [{"page_number": 2, "has_native_text": False}])
                raise RuntimeError("Falha simulada no savepoint")
        except RuntimeError:
            pass

    pages = get_session_pages(sess_id)
    assert [p["page_number"] for p in pages] == [1]

    # Clamping de limit em get_recent_sessions e get_session existente
    assert len(get_recent_sessions(limit=-10)) >= 1
    assert get_session(sess_id) is not None


def test_system_info_gpu_classification_and_nvidia_smi_guard(monkeypatch):
    assert _classify_gpu_adapter("NVIDIA GeForce RTX 4060") == ("nvidia", True)
    assert _classify_gpu_adapter("AMD Radeon RX 7800 XT") == ("amd", True)
    # Falso positivo de "ati" em palavra ou APU AMD integrada
    assert _classify_gpu_adapter("Microsoft Basic Render Driver Compatible") is None
    assert _classify_gpu_adapter("AMD Radeon(TM) Graphics") == ("amd", False)

    class DummyProc:
        returncode = 0
        stdout = "NVIDIA Tesla T4, [N/A], 15109, 14900\n"

    monkeypatch.setattr("src.utils.system_info.shutil.which", lambda _: "nvidia-smi")
    monkeypatch.setattr("src.utils.system_info.subprocess.run", lambda *a, **kw: DummyProc())
    gpus = _probe_nvidia_smi()
    assert len(gpus) == 1
    assert gpus[0]["compute_cap"] == ""

    # Cache com force_refresh=True retorna estrutura bem-formada
    info = detect_gpu_hardware(force_refresh=True)
    assert info["vendor"] == "nvidia" and info["has_gpu"] is True


def test_formatters_excel_sanitization_and_markdown_fences():
    assert sanitize_excel_text("\u00a0=SUM(A1:A2)") == "'\u00a0=SUM(A1:A2)"
    assert sanitize_excel_text("\n+1+1") == "'\n+1+1"

    nested = "```markdown\nTitulo\n```python\nprint('ok')\n```\nFim\n```"
    unwrapped = unwrap_markdown_fences(nested)
    assert "```python\nprint('ok')\n```" in unwrapped
    assert not unwrapped.startswith("```markdown")
    assert not unwrapped.endswith("\n```")

    inline_lang = "```json\n{\"ok\": true}\n```"
    assert unwrap_markdown_fences(inline_lang) == "{\"ok\": true}"


def test_chunk_streamer_boundaries():
    assert list(ChunkStreamer.get_chunks(total_pages=0)) == []
    assert list(ChunkStreamer.get_chunks(total_pages=-3)) == []
    assert list(ChunkStreamer.get_chunks(total_pages=10, selected_pages=[])) == []
    chunks = list(ChunkStreamer.get_chunks(total_pages=5, selected_pages=[0, -1, 2, 4, 99], batch_size=1))
    assert [(c.start_page, c.end_page, c.page_indices) for c in chunks] == [
        (2, 2, [1]),
        (4, 4, [3]),
    ]
    with pytest.raises(ValueError):
        list(ChunkStreamer.get_chunks(total_pages=5, batch_size=0))


def test_prompt_rules_builtin_filter_toggle_persistence_and_local_ai_forwarding(qapp, tmp_path, monkeypatch):
    """
    Garante que:
    1. AIOptionsWidget exibe apenas as 8 diretrizes oficiais (is_builtin=1) mesmo se houver regras extras no DB;
    2. Alternar checkboxes em AIOptionsWidget persiste no SQLite via toggle_prompt_rule;
    3. LocalAIEngine._build_rules_system_prompt e MainWindow._run_ai_task aplicam active_rules no modo Local.
    """
    import pymupdf as fitz
    from PySide6.QtWidgets import QMessageBox

    from src.core.job_controller import JobController
    from src.db.repository import (
        compile_prompt_rules_text,
        get_active_prompt_rules,
        get_all_prompt_rules,
    )
    from src.engines.local_ai_engine import LocalAIEngine
    from src.ui.components.progress_modal import ProgressModal
    from src.ui.drawers.tool_options import AIOptionsWidget
    from src.ui.main_window import MainWindow

    initialize_database()
    seed_database()

    # Insere linha não-builtin simulando resíduo externo no banco
    with db_conn.get_db_cursor() as cur:
        cur.execute(
            """
            INSERT OR REPLACE INTO prompt_rules (code, title, description, system_prompt, is_builtin, is_active)
            VALUES (?, ?, ?, ?, 0, 1)
            """,
            ("TMP_TEST_LEAK", "Regra Teste Vazada", "Desc", "Texto vazado"),
        )

    assert len(get_all_prompt_rules(builtin_only=True)) == len(BUILTIN_PROMPT_RULES)
    assert any(r["code"] == "TMP_TEST_LEAK" for r in get_all_prompt_rules(builtin_only=False))

    # compile_prompt_rules_text respeita lista explícita (inclusive [] vazio)
    assert compile_prompt_rules_text(["ASCII_DIAGRAMS"]) != ""
    assert compile_prompt_rules_text([]) == ""

    prompt_only_ascii = LocalAIEngine._build_rules_system_prompt(active_rules=["ASCII_DIAGRAMS"])
    assert "Converter Fluxos em ASCII" in prompt_only_ascii
    assert "Preservar Layout de Tabelas" not in prompt_only_ascii

    prompt_none = LocalAIEngine._build_rules_system_prompt(active_rules=[])
    assert "Siga rigorosamente estas diretrizes oficiais de transcrição" not in prompt_none
    assert "NUNCA misture palavras em inglês" in prompt_none

    consolidate_rule = next(r for r in BUILTIN_PROMPT_RULES if r["code"] == "CONSOLIDATE_MD")
    assert "# Termo" not in consolidate_rule["system_prompt"]
    assert "sem inventar cabeçalhos ausentes" in consolidate_rule["system_prompt"]

    ai_w = AIOptionsWidget()
    try:
        assert "TMP_TEST_LEAK" not in ai_w.rule_checkboxes
        assert set(ai_w.rule_checkboxes.keys()) == {r["code"] for r in BUILTIN_PROMPT_RULES}

        # Ativar regra desativada por padrão persiste no SQLite
        assert not ai_w.rule_checkboxes["ASCII_DIAGRAMS"].isChecked()
        ai_w.rule_checkboxes["ASCII_DIAGRAMS"].setChecked(True)
        qapp.processEvents()
        active_codes_db = {r["code"] for r in get_active_prompt_rules(builtin_only=True)}
        assert "ASCII_DIAGRAMS" in active_codes_db
        assert "ASCII_DIAGRAMS" in ai_w.get_options()["active_rules"]

        # Restaurar para não afetar outros testes
        ai_w.reset_options()
        qapp.processEvents()
        assert "ASCII_DIAGRAMS" not in {r["code"] for r in get_active_prompt_rules(builtin_only=True)}
    finally:
        with db_conn.get_db_cursor() as cur:
            cur.execute("DELETE FROM prompt_rules WHERE code = 'TMP_TEST_LEAK'")
        ai_w.close()

    # Valida encaminhamento de active_rules da MainWindow para rotas locais (1 página e multi-página)
    pdf_path = tmp_path / "rules_local_test.pdf"
    doc = fitz.open()
    for idx in range(2):
        pg = doc.new_page()
        pg.insert_text((50, 50), f"Folha {idx + 1}")
    doc.save(str(pdf_path))
    doc.close()

    win = MainWindow()
    try:
        win.load_pdf_file(str(pdf_path))
        qapp.processEvents()

        captured_doc = []
        captured_page = []

        def fake_transcribe_document(**kwargs):
            captured_doc.append(kwargs)
            out_md = tmp_path / "out_multi.md"
            out_md.write_text("# OK", encoding="utf-8")
            return "# OK"

        def fake_transcribe_with_rules(image_bytes, custom_prompt="", **kwargs):
            captured_page.append(kwargs)
            return "# OK pagina"

        monkeypatch.setattr(LocalAIEngine, "transcribe_document", fake_transcribe_document)
        monkeypatch.setattr(LocalAIEngine, "transcribe_with_rules", fake_transcribe_with_rules)
        monkeypatch.setattr(QMessageBox, "information", lambda *a, **kw: None)
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: None)

        def fake_modal_exec(modal_self):
            import time
            w = JobController._current_worker
            t0 = time.time()
            while w and not w._finished_emitted and (time.time() - t0 < 5.0):
                qapp.processEvents()
                time.sleep(0.01)
            qapp.processEvents()
            return 1

        monkeypatch.setattr(ProgressModal, "exec", fake_modal_exec)

        win._run_ai_task({
            "ai_engine": "local",
            "page_scope": "all",
            "active_rules": ["ASCII_DIAGRAMS", "HIGHLIGHT_SIGNS"],
            "output_path": str(tmp_path / "out_multi.md"),
        })
        assert len(captured_doc) == 1
        assert captured_doc[0]["active_rules"] == ["ASCII_DIAGRAMS", "HIGHLIGHT_SIGNS"]

        win._run_ai_task({
            "ai_engine": "local",
            "page_scope": "current",
            "active_rules": ["KEEP_LAYOUT"],
            "output_path": str(tmp_path / "out_single.md"),
        })
        assert len(captured_page) == 1
        assert captured_page[0]["active_rules"] == ["KEEP_LAYOUT"]
    finally:
        JobController.shutdown(wait_ms=1000)
        win.close()


def test_background_probe_does_not_block_job_controller_and_lazy_inits(qapp):
    """run_in_background_responsive marca is_background_probe=True e __init__.py expõe símbolos lazy."""
    import time

    import src.engines.ocr as ocr_pkg
    import src.engines.providers as prov_pkg
    from src.core.job_controller import JobController, run_in_background_responsive

    saw_is_running = []

    def probe_fn():
        time.sleep(0.05)
        saw_is_running.append(JobController.is_running())
        return "ok-probe"

    res = run_in_background_responsive(probe_fn)
    assert res == "ok-probe"
    assert saw_is_running == [False]
    assert hasattr(ocr_pkg, "HybridOcrPipeline")
    assert hasattr(prov_pkg, "LocalAIProvider")
    assert hasattr(prov_pkg, "ExternalAPIProvider")


def test_close_all_connections_skips_foreign_thread_without_crashing(tmp_path):
    """close_all_connections não tenta fechar conexão pertencente a outra thread diretamente."""
    import threading

    from src.config import constants as const_mod

    orig_db = const_mod.DB_PATH
    orig_conn_db = db_conn.DB_PATH
    test_db = tmp_path / "thread_test.db"
    const_mod.DB_PATH = test_db
    db_conn.DB_PATH = test_db
    ready = threading.Event()
    release = threading.Event()
    errors = []

    def worker_fn():
        try:
            db_conn.get_connection()
            ready.set()
            release.wait(timeout=3.0)
        except Exception as exc:
            errors.append(exc)
        finally:
            db_conn.close_connection()

    t = threading.Thread(target=worker_fn)
    t.start()
    try:
        assert ready.wait(timeout=3.0)
        # Na thread principal não deve lançar nem fechar conexão da outra thread
        db_conn.close_all_connections()
    finally:
        release.set()
        t.join(timeout=3.0)
        const_mod.DB_PATH = orig_db
        db_conn.DB_PATH = orig_conn_db
    assert not errors
