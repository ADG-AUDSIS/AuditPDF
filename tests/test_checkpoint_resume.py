"""
Testes unitários automatizados para o CheckpointManager e Retomada Atômica.
Verifica persistência atômica com fsync, recuperação de estado de job e limpeza.
"""
import pytest
from pathlib import Path

from src.core.checkpoint_manager import CheckpointManager
from src.utils.atomic_io import write_json_atomic, write_text_atomic


def test_atomic_io_write(tmp_path):
    target = tmp_path / "atomic_test.json"
    data = {"test": 123, "status": "OK"}
    write_json_atomic(target, data)

    assert target.is_file()
    import json
    with open(target, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    assert loaded["test"] == 123


def test_checkpoint_job_lifecycle(tmp_path):
    doc_hash = "abcdef1234567890abcdef"
    input_doc = tmp_path / "processo.pdf"
    input_doc.write_bytes(b"%PDF-1.4 mock")

    partial_pdf = tmp_path / "partial.pdf"
    partial_pdf.write_bytes(b"%PDF-1.4 partial content with valid bytes")

    # 1. Grava estado do job
    CheckpointManager.save_job_state(
        input_path=str(input_doc),
        input_hash=doc_hash,
        output_path=str(tmp_path / "out.pdf"),
        total_pages=50,
        completed_pages=[1, 2, 3, 4, 5],
        partial_pdf_path=str(partial_pdf),
    )

    # 2. Busca job resumable
    job_state = CheckpointManager.find_resumable_job(str(input_doc), doc_hash)
    assert job_state is not None
    assert job_state["total_pages"] == 50
    assert job_state["completed_pages"] == [1, 2, 3, 4, 5]
    assert job_state["last_completed_page"] == 5

    # 3. Limpa o job após sucesso
    CheckpointManager.clear_job(doc_hash)
    assert CheckpointManager.find_resumable_job(str(input_doc), doc_hash) is None
