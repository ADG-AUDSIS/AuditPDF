"""
Testes unitários automatizados para o BatchProcessor e processamento em lote das 4 ferramentas.
Verifica ordenação natural, resolução de destinos e resiliência a erros.
"""
import pytest
import fitz
from pathlib import Path

from src.core.batch_processor import BatchProcessor, scan_pdf_folder, natural_sort_key


def test_natural_sort_key():
    names = ["doc10.pdf", "doc2.pdf", "doc1.pdf", "doc20.pdf"]
    sorted_names = sorted(names, key=natural_sort_key)
    assert sorted_names == ["doc1.pdf", "doc2.pdf", "doc10.pdf", "doc20.pdf"]


def test_scan_pdf_folder_with_subfolders(tmp_path):
    # Cria estrutura com subpastas
    (tmp_path / "sub").mkdir()
    (tmp_path / "doc2.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "doc10.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "sub" / "doc1.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "ignorar.txt").write_text("texto")

    found = scan_pdf_folder(str(tmp_path), include_subfolders=True)
    names = [f.name for f in found]
    assert len(found) == 3
    assert "ignorar.txt" not in names


def test_resolve_output_filepath(tmp_path):
    p = tmp_path / "processo.pdf"
    custom_dir = tmp_path / "saida_lote"

    # 1. Mesma pasta
    out_ocr = BatchProcessor.resolve_output_filepath(p, "ocr", "same_folder")
    assert out_ocr == tmp_path / "processo_pesquisavel.pdf"

    out_tables = BatchProcessor.resolve_output_filepath(p, "tables", "same_folder")
    assert out_tables == tmp_path / "processo_tabelas.xlsx"

    # 2. Pasta customizada
    out_custom = BatchProcessor.resolve_output_filepath(p, "ocr", "custom_folder", str(custom_dir))
    assert out_custom == custom_dir / "processo_pesquisavel.pdf"


def test_batch_process_single_file_password_resilience(tmp_path):
    # Arquivo com senha não deve travar o lote, mas retornar status PASSWORD
    protected_pdf = tmp_path / "protegido.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(protected_pdf), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="123", owner_pw="admin")
    doc.close()

    res = BatchProcessor.process_single_file(
        file_path=protected_pdf,
        tool_id="ocr",
        output_file=tmp_path / "out.pdf",
    )
    assert res["status"] == "PASSWORD"
