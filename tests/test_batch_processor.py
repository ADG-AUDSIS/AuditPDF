"""
Testes unitários automatizados para o BatchProcessor e processamento em lote das 4 ferramentas.
Verifica ordenação natural, resolução de destinos e resiliência a erros.
"""
import pytest
import pymupdf as fitz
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


def test_scan_pdf_folder_includes_images_and_ignores_hidden(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / ".audit_job").mkdir()
    (tmp_path / "doc2.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "foto1.png").write_bytes(b"png")
    (tmp_path / "sub" / "scan3.jpg").write_bytes(b"jpg")
    (tmp_path / "sub" / "doc4.webp").write_bytes(b"webp")
    (tmp_path / ".audit_job" / "partial.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "ignorar.txt").write_text("texto")

    found = scan_pdf_folder(str(tmp_path), include_subfolders=True)
    names = [f.name for f in found]
    assert names == ["doc2.pdf", "doc4.webp", "foto1.png", "scan3.jpg"]
    assert "ignorar.txt" not in names
    assert "partial.pdf" not in names


def test_batch_process_single_image_ocr_and_duration_format(tmp_path, monkeypatch):
    from PIL import Image, ImageDraw
    from src.engines.ocr_engine import OCREngine
    from src.utils.hasher import compute_file_sha256

    img_path = tmp_path / "comprovante.png"
    img = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(img).text((20, 40), "CGM-Rio Lote", fill="black")
    img.save(img_path)
    orig_hash = compute_file_sha256(str(img_path))

    out_pdf = BatchProcessor.resolve_output_filepath(img_path, "ocr", "same_folder")
    assert out_pdf == tmp_path / "comprovante_pesquisavel.pdf"

    monkeypatch.setattr("src.engines.ocr.text_layer.GLYPHLESS_FONT_PATH", Path("nonexistent_font.ttf"))
    monkeypatch.setattr(
        "src.engines.ocr.pipeline.extract_tesseract_layout",
        lambda rgb, lang="por": [],
    )

    res = BatchProcessor.process_single_file(
        file_path=img_path,
        tool_id="ocr",
        output_file=out_pdf,
        options={"mode": "fast", "auto_deskew": False},
    )
    assert res["status"] == "OK"
    assert out_pdf.is_file()
    assert compute_file_sha256(str(img_path)) == orig_hash
    assert "ms" not in res["details"].lower()
    assert " s)" in res["details"] or " min" in res["details"]


def test_batch_process_auditner_exports_xlsx(tmp_path):
    """Valida a execução em lote do AuditNER com CPF e valor monetário gerando .xlsx."""
    import openpyxl

    pdf_path = tmp_path / "contrato_ner.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), "CPF do favorecido: 123.456.789-09")
    page.insert_text((50, 110), "Valor empenhado: R$ 1.250,00")
    doc.save(str(pdf_path))
    doc.close()

    out_xlsx = BatchProcessor.resolve_output_filepath(pdf_path, "auditner", "same_folder")
    assert out_xlsx == tmp_path / "contrato_ner_entidades_lgpd.xlsx"

    res = BatchProcessor.process_single_file(
        file_path=pdf_path,
        tool_id="auditner",
        output_file=out_xlsx,
        options={"ner_types": ["CPF", "VALOR"]},
    )
    assert res["status"] == "OK"
    assert out_xlsx.is_file()

    wb = openpyxl.load_workbook(str(out_xlsx))
    ws = wb.active
    classes = [ws.cell(row=r, column=2).value for r in range(2, ws.max_row + 1)]
    values = [ws.cell(row=r, column=3).value for r in range(2, ws.max_row + 1)]
    wb.close()

    assert "CPF" in classes
    assert "VALOR_BRL" in classes
    # Relatório LGPD mascara PII (CPF) por padrão e preserva valores contábeis
    assert any("123.***.***-09" in str(v) for v in values)
    assert not any("123.456.789-09" in str(v) for v in values)
    assert any("1.250,00" in str(v) for v in values)
