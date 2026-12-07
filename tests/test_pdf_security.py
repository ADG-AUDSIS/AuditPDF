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
Testes automatizados de validação estrutural de PDFs e segurança de acesso.
Cobre detecção de senhas, permissões, documentos corrompidos e renderização de miniaturas.
"""
import pymupdf as fitz
import pytest
from PySide6.QtGui import QImage

from src.engines.pdf_structural import PdfAccessStatus, PDFStructuralEngine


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


def test_clamp_safe_dpi_protects_giant_page_against_decompression_bomb():
    """Página gigante (5000x5000 pt) deve ter DPI reduzido proporcionalmente por clamp_safe_dpi."""
    from src.config.constants import MAX_RENDER_PIXELS
    from src.engines.ocr.preprocess import clamp_safe_dpi, prepare_page

    giant_rect = fitz.Rect(0, 0, 5000, 5000)
    safe_dpi = clamp_safe_dpi(giant_rect, requested_dpi=300, max_pixels=MAX_RENDER_PIXELS)
    assert 72 <= safe_dpi < 300
    assert (5000 / 72.0 * safe_dpi) * (5000 / 72.0 * safe_dpi) <= MAX_RENDER_PIXELS

    normal_rect = fitz.Rect(0, 0, 595, 842)
    assert clamp_safe_dpi(normal_rect, requested_dpi=300, max_pixels=MAX_RENDER_PIXELS) == 300

    doc = fitz.open()
    try:
        page = doc.new_page(width=5000, height=5000)
        prep = prepare_page(page, dpi=300, auto_deskew=False, enable_osd=False)
        assert prep.dpi == safe_dpi
        assert prep.width_px * prep.height_px <= MAX_RENDER_PIXELS + 10_000
    finally:
        doc.close()


def test_history_dialog_escapes_html_injection(qapp, monkeypatch):
    """Garante que caracteres <script> em registros de auditoria são exibidos como texto literal seguro na tabela."""
    from src.ui.components.audit_log_dialog import AuditLogDialog
    from src.ui.main_window import MainWindow

    captured_dialogs = []

    def fake_exec(dlg_self):
        captured_dialogs.append(dlg_self)
        return 1

    monkeypatch.setattr(
        "src.ui.main_window.get_recent_audit_logs",
        lambda limit=500: [
            {
                "timestamp": "2026-11-18T11:00:00",
                "action": "<script>alert(1)</script>",
                "file_name": "doc_<img src=x onerror=alert(2)>.pdf",
                "pages_affected": 1,
                "duration_ms": 1200,
                "status": "OK<script>",
                "details": "detalhe <b>cru</b>",
            }
        ],
    )
    monkeypatch.setattr(AuditLogDialog, "exec", fake_exec)

    win = MainWindow()
    try:
        win._show_history_dialog()
        assert len(captured_dialogs) == 1
        dlg = captured_dialogs[0]
        assert dlg.table.rowCount() == 1
        assert dlg.table.item(0, 1).text() == "<script>alert(1)</script>"
        assert dlg.table.item(0, 2).text() == "doc_<img src=x onerror=alert(2)>.pdf"
        assert dlg.table.item(0, 5).text() == "OK<script>"
        assert dlg.table.item(0, 6).text() == "detalhe <b>cru</b>"
    finally:
        win.close()


def test_session_password_propagation_across_engines(tmp_path):
    """
    Valida que registrar a senha de sessão em PDFStructuralEngine permite
    render_page_qimage, extract_text e AuditNER.scan_document sem repassar password.
    """
    from src.engines.audit_ner import AuditNER

    pdf_path = tmp_path / "protegido_sessao.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "Processo sigiloso CPF: 123.456.789-09")
    doc.save(
        str(pdf_path),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        user_pw="segredo_sessao",
        owner_pw="admin_sessao",
    )
    doc.close()

    PDFStructuralEngine.clear_session_passwords()
    try:
        PDFStructuralEngine.register_session_password(str(pdf_path), "segredo_sessao")

        qimg = PDFStructuralEngine.render_page_qimage(str(pdf_path), 1, zoom=1.0)
        assert isinstance(qimg, QImage)
        assert not qimg.isNull()

        txt = PDFStructuralEngine.extract_text(str(pdf_path), page_number=1)
        assert "123.456.789-09" in txt

        entities = AuditNER.scan_document(str(pdf_path), allowed_types={"CPF"})
        assert len(entities) == 1
        assert entities[0].normalized_value == "123.456.789-09"
    finally:
        PDFStructuralEngine.clear_session_passwords()
