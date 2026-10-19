"""
Testes de manipulação estrutural de PDF sem recompressão com perdas (PyMuPDF).
Garante conformidade com SAD v1.0 / RF04.
"""
import fitz
import pytest
from pathlib import Path

from src.engines.pdf_structural import PDFStructuralEngine

class TestPDFStructural:
    """Verifica operações de fusão, desmembramento e rotação."""

    @pytest.fixture
    def sample_pdfs(self, tmp_path):
        """Gera 2 PDFs sintéticos para teste."""
        pdf1_path = str(tmp_path / "doc1.pdf")
        pdf2_path = str(tmp_path / "doc2.pdf")

        doc1 = fitz.open()
        p1 = doc1.new_page(width=595, height=842)
        p1.insert_text((50, 50), "Documento 1 - Folha 1")
        p2 = doc1.new_page(width=595, height=842)
        p2.insert_text((50, 50), "Documento 1 - Folha 2")
        doc1.save(pdf1_path)
        doc1.close()

        doc2 = fitz.open()
        p3 = doc2.new_page(width=595, height=842)
        p3.insert_text((50, 50), "Documento 2 - Folha 1")
        doc2.save(pdf2_path)
        doc2.close()

        return [pdf1_path, pdf2_path]

    def test_merge_pdfs(self, sample_pdfs, tmp_path):
        out_merged = str(tmp_path / "merged.pdf")
        PDFStructuralEngine.merge_pdfs(sample_pdfs, out_merged)

        with fitz.open(out_merged) as merged:
            assert len(merged) == 3
            assert "Documento 1 - Folha 1" in merged[0].get_text()
            assert "Documento 1 - Folha 2" in merged[1].get_text()
            assert "Documento 2 - Folha 1" in merged[2].get_text()

    def test_split_pdf(self, sample_pdfs, tmp_path):
        pdf1 = sample_pdfs[0]
        out_dir = str(tmp_path / "splits")
        files = PDFStructuralEngine.split_pdf(pdf1, [(1, 1), (2, 2)], out_dir)

        assert len(files) == 2
        with fitz.open(files[0]) as d1:
            assert len(d1) == 1
            assert "Folha 1" in d1[0].get_text()

    def test_rotate_pages(self, sample_pdfs, tmp_path):
        pdf1 = sample_pdfs[0]
        out_rot = str(tmp_path / "rotated.pdf")
        PDFStructuralEngine.rotate_pages(pdf1, {1: 90}, out_rot)

        with fitz.open(out_rot) as r_doc:
            assert r_doc[0].rotation == 90
            assert r_doc[1].rotation == 0

    def test_remove_pages(self, sample_pdfs, tmp_path):
        pdf1 = sample_pdfs[0]
        out_rem = str(tmp_path / "removed.pdf")
        PDFStructuralEngine.remove_pages(pdf1, [1], out_rem)

        with fitz.open(out_rem) as rem_doc:
            assert len(rem_doc) == 1
            assert "Folha 2" in rem_doc[0].get_text()

    def test_rotate_pages_in_place(self, sample_pdfs):
        """Garante que sobrescrever o próprio arquivo de entrada não dispara erro no Windows/MuPDF."""
        pdf1 = sample_pdfs[0]
        PDFStructuralEngine.rotate_pages(pdf1, {1: 90}, pdf1)
        with fitz.open(pdf1) as doc:
            assert doc[0].rotation == 90

    def test_remove_pages_in_place(self, sample_pdfs):
        """Garante que excluir páginas sobrescrevendo o mesmo caminho funciona atomicamente."""
        pdf1 = sample_pdfs[0]
        PDFStructuralEngine.remove_pages(pdf1, [1], pdf1)
        with fitz.open(pdf1) as doc:
            assert len(doc) == 1
            assert "Folha 2" in doc[0].get_text()

    def test_crop_uniform_margins_mm(self, sample_pdfs, tmp_path):
        pdf1 = sample_pdfs[0]
        out_crop = str(tmp_path / "cropped.pdf")
        PDFStructuralEngine.crop_uniform_margins_mm(pdf1, out_crop, margin_mm=10.0)
        with fitz.open(out_crop) as doc:
            assert doc[0].cropbox.width < 595
            assert doc[0].cropbox.height < 842

    def test_export_to_docx(self, sample_pdfs, tmp_path):
        pdf1 = sample_pdfs[0]
        out_docx = str(tmp_path / "exported.docx")
        res = PDFStructuralEngine.export_to_docx(pdf1, out_docx)
        assert Path(res).is_file()
        assert Path(res).stat().st_size > 0

