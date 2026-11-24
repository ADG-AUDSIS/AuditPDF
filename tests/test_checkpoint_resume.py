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


def test_hybrid_pipeline_resume_no_duplicate_pages_and_preserves_markdown(tmp_path, monkeypatch):
    """
    Simula interrupção e retomada no HybridOcrPipeline com pages=[2, 3],
    export_only_selected_pages=False e export_markdown=True.
    Garante que páginas não selecionadas não são duplicadas e o .md preserva todas as folhas.
    """
    import pymupdf as fitz
    from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord
    from src.engines.ocr.pipeline import HybridOcrPipeline, PageResult
    from src.utils.hasher import compute_file_sha256

    in_pdf = tmp_path / "proc_3p.pdf"
    out_pdf = tmp_path / "proc_3p_ocr.pdf"
    doc = fitz.open()
    for i in range(1, 4):
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 100), f"Conteudo original folha {i}")
    doc.save(str(in_pdf))
    doc.close()

    doc_hash = compute_file_sha256(str(in_pdf))
    CheckpointManager.clear_job(doc_hash)

    def fake_process_single_page(self, page, page_number, active_vlm, rules_prompt, worker=None):
        w = OcrWord(text=f"Folha{page_number}", bbox=BBox(10, 10, 80, 30), confidence=95.0)
        blk = OcrBlock(block_id=1, lines=[OcrLine(words=[w], bbox=w.bbox)], bbox=w.bbox)
        return PageResult(
            page_number=page_number,
            skipped_existing_text=False,
            is_blank=False,
            blocks=[blk],
            markdown_text=f"Texto transcrito folha {page_number}",
        )

    monkeypatch.setattr(HybridOcrPipeline, "process_single_page", fake_process_single_page)

    class CancelAfterSecondPageWorker:
        def __init__(self):
            self.is_cancelled = False
            self.progress_calls = []

        def check_pause(self):
            pass

        def emit_progress(self, current, total, message):
            self.progress_calls.append((current, total, message))
            # Cancela logo após concluir a primeira página selecionada (folha 2)
            if current >= 1:
                self.is_cancelled = True

        def emit_finished(self, ok, msg):
            pass

    worker1 = CancelAfterSecondPageWorker()
    pipeline1 = HybridOcrPipeline(
        mode="fast",
        pages=[2, 3],
        export_only_selected_pages=False,
        export_markdown=True,
        auto_deskew=False,
    )
    res1 = pipeline1.run(str(in_pdf), str(out_pdf), worker=worker1, checkpoint_frequency=10)
    assert res1 == ""

    resume_state = CheckpointManager.find_resumable_job(str(in_pdf), doc_hash)
    assert resume_state is not None
    assert resume_state["completed_pages"] == [2]
    assert resume_state["inserted_pages"] == [1, 2]
    assert len(resume_state["markdown_pages"]) == 1

    # Retoma a execução até o fim
    pipeline2 = HybridOcrPipeline(
        mode="fast",
        pages=[2, 3],
        export_only_selected_pages=False,
        export_markdown=True,
        auto_deskew=False,
    )
    res2 = pipeline2.run(str(in_pdf), str(out_pdf), resume_state=resume_state)
    assert Path(res2).is_file()

    with fitz.open(str(out_pdf)) as final_doc:
        assert len(final_doc) == 3
        assert "folha 1" in final_doc[0].get_text()
        assert "folha 2" in final_doc[1].get_text()
        assert "folha 3" in final_doc[2].get_text()

    md_path = out_pdf.with_suffix(".md")
    assert md_path.is_file()
    md_text = md_path.read_text(encoding="utf-8")
    assert "# Folha 2" in md_text
    assert "Texto transcrito folha 2" in md_text
    assert "# Folha 3" in md_text
    assert "Texto transcrito folha 3" in md_text
