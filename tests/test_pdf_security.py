"""
Testes automatizados de validação estrutural de PDFs e segurança de acesso.
Cobre detecção de senhas, permissões, documentos corrompidos e renderização de miniaturas.
"""
import pytest
import fitz
from pathlib import Path
from PySide6.QtGui import QImage

from src.engines.pdf_structural import PDFStructuralEngine, PdfAccessStatus


def test_pdf_access_normal_document(tmp_path):
    pdf_path = tmp_path / "normal.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "Documento de Teste CGM-Rio")
    doc.save(str(pdf_path))
    doc.close()

    status, details = PDFStructuralEngine.validate_pdf_access(str(pdf_path))
    assert status == PdfAccessStatus.OK
    assert details["page_count"] == 1

    info = PDFStructuralEngine.get_document_info(str(pdf_path))
    assert info["page_count"] == 1
    assert not info["is_encrypted"]


def test_pdf_access_password_protected(tmp_path):
    pdf_path = tmp_path / "protegido.pdf"
    doc = fitz.open()
    doc.new_page(width=595, height=842)
    # Salva com criptografia AES-256 e senha
    doc.save(
        str(pdf_path),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        user_pw="cgm123",
        owner_pw="admin123"
    )
    doc.close()

    # 1. Sem senha: deve exigir senha
    status, details = PDFStructuralEngine.validate_pdf_access(str(pdf_path))
    assert status == PdfAccessStatus.PASSWORD_REQUIRED

    with pytest.raises(PermissionError):
        PDFStructuralEngine.get_document_info(str(pdf_path))

    # 2. Com senha errada: deve continuar exigindo senha
    status_err, details_err = PDFStructuralEngine.validate_pdf_access(str(pdf_path), password="errada")
    assert status_err == PdfAccessStatus.PASSWORD_REQUIRED
    assert details_err.get("auth_failed") is True

    # 3. Com senha correta: deve liberar acesso
    status_ok, details_ok = PDFStructuralEngine.validate_pdf_access(str(pdf_path), password="cgm123")
    assert status_ok in (PdfAccessStatus.OK, PdfAccessStatus.RESTRICTED_PERMISSIONS)
    info = PDFStructuralEngine.get_document_info(str(pdf_path), password="cgm123")
    assert info["page_count"] == 1


def test_pdf_access_corrupted_file(tmp_path):
    corrupted_path = tmp_path / "corrompido.pdf"
    # Escreve bytes aleatórios corrompidos
    corrupted_path.write_bytes(b"%PDF-1.7\nCorrupted content without xref table or trailer\x00\xFF")

    status, details = PDFStructuralEngine.validate_pdf_access(str(corrupted_path))
    assert status == PdfAccessStatus.CORRUPTED

    with pytest.raises(ValueError):
        PDFStructuralEngine.get_document_info(str(corrupted_path))


def test_render_thumbnail_from_doc(tmp_path):
    pdf_path = tmp_path / "multi.pdf"
    doc = fitz.open()
    for i in range(3):
        p = doc.new_page()
        p.insert_text((50, 50), f"Pagina {i + 1}")
    doc.save(str(pdf_path))
    doc.close()

    with fitz.open(str(pdf_path)) as open_doc:
        qimg = PDFStructuralEngine.render_thumbnail_from_doc(open_doc, 1, dpi=72)
        assert isinstance(qimg, QImage)
        assert not qimg.isNull()
        assert qimg.width() > 0
        assert qimg.height() > 0
