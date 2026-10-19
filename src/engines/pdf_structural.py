"""
Motor estrutural de manipulação de PDF baseado no PyMuPDF C-API (MuPDF 1.24+).
Executa merge, split, rotate, crop, remoção e renderização sem perda visual (SAD v1.0 / RF04).
Implementa gravação atômica via arquivo temporário e os.replace para evitar bloqueios no Windows NTFS.
AuditPDF - CGM-Rio.
"""
import os
import uuid
import fitz
import logging
from typing import List, Tuple, Dict, Optional, Any
from pathlib import Path
from PySide6.QtGui import QPixmap, QImage

from src.utils.image_helpers import pixmap_to_qpixmap, pixmap_to_qimage
from src.config.constants import DEFAULT_THUMBNAIL_DPI

logger = logging.getLogger("AuditPDF.PDFStructural")

class PDFStructuralEngine:
    """Operações estruturais de alta performance na árvore de objetos de documentos PDF."""

    @staticmethod
    def _atomic_save_closed_source(tmp_path: Path, final_path: Path) -> str:
        """Substitui atomicamente o arquivo de destino após fechamento dos descritores MuPDF."""
        final_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(tmp_path), str(final_path))
        return str(final_path)

    @staticmethod
    def get_document_info(file_path: str) -> Dict[str, Any]:
        """Extrai metadados essenciais de um documento PDF."""
        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

        with fitz.open(str(p)) as doc:
            return {
                "file_name": p.name,
                "file_path": str(p),
                "page_count": len(doc),
                "file_size_bytes": p.stat().st_size,
                "file_size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                "is_encrypted": doc.is_encrypted,
                "metadata": doc.metadata or {},
            }

    @staticmethod
    def render_thumbnail_qimage(file_path: str, page_number: int, dpi: int = DEFAULT_THUMBNAIL_DPI) -> QImage:
        """Renderiza miniatura de página em 72 DPI como QImage (100% thread-safe para workers)."""
        with fitz.open(file_path) as doc:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            return pixmap_to_qimage(pix)

    @staticmethod
    def render_thumbnail(file_path: str, page_number: int, dpi: int = DEFAULT_THUMBNAIL_DPI) -> QPixmap:
        """Renderiza miniatura de página em 72 DPI para o grid."""
        with fitz.open(file_path) as doc:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            return pixmap_to_qpixmap(pix)

    @staticmethod
    def render_page_qimage(file_path: str, page_number: int, zoom: float = 1.0) -> QImage:
        """Renderiza página para o palco A4 central como QImage (100% thread-safe para workers)."""
        with fitz.open(file_path) as doc:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
            page = doc[idx]
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            return pixmap_to_qimage(pix)

    @staticmethod
    def render_page(file_path: str, page_number: int, zoom: float = 1.0) -> QPixmap:
        """Renderiza página para o palco A4 central com fator de zoom."""
        with fitz.open(file_path) as doc:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
            page = doc[idx]
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            return pixmap_to_qpixmap(pix)

    @staticmethod
    def extract_text(file_path: str, page_number: Optional[int] = None) -> str:
        """Extrai texto bruto da página selecionada ou do documento integral."""
        with fitz.open(file_path) as doc:
            if page_number is not None:
                idx = page_number - 1
                return doc[idx].get_text() if 0 <= idx < len(doc) else ""
            return "\n--- PÁGINA ---\n".join([page.get_text() for page in doc])

    @staticmethod
    def export_to_docx(file_path: str, output_path: str) -> str:
        """Exporta o conteúdo textual página a página para documento Microsoft Word (.docx)."""
        import docx

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        word_doc = docx.Document()
        word_doc.add_heading(f"Transcrição Documental — {Path(file_path).name}", level=1)

        with fitz.open(file_path) as doc:
            total = len(doc)
            for idx, page in enumerate(doc):
                word_doc.add_heading(f"Folha {idx + 1} de {total}", level=2)
                text = page.get_text("text").strip()
                if text:
                    for paragraph in text.split("\n\n"):
                        cleaned = paragraph.strip()
                        if cleaned:
                            word_doc.add_paragraph(cleaned)
                else:
                    word_doc.add_paragraph("[Folha sem camada de texto extraível — execute OCR se necessário]")
                if idx < total - 1:
                    word_doc.add_page_break()

        word_doc.save(str(out))
        logger.info(f"Exportação Word (.docx) concluída: {output_path}")
        return str(out)

    @staticmethod
    def merge_pdfs(input_paths: List[str], output_path: str) -> str:
        """Une múltiplos arquivos PDF preservando todos os streams originais intactos."""
        if not input_paths:
            raise ValueError("Nenhum arquivo fornecido para fusão.")

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".tmp_merge_{uuid.uuid4().hex}.pdf"

        merged_doc = fitz.open()
        try:
            for path in input_paths:
                with fitz.open(path) as doc:
                    merged_doc.insert_pdf(doc)
            # Salva com deflate=True para otimização sem recompressão com perdas
            merged_doc.save(str(tmp_out), deflate=True, garbage=3)
        finally:
            merged_doc.close()

        PDFStructuralEngine._atomic_save_closed_source(tmp_out, out)
        logger.info(f"Fusão de {len(input_paths)} PDFs concluída: {output_path}")
        return str(out)

    @staticmethod
    def split_pdf(
        input_path: str,
        ranges: List[Tuple[int, int]],
        output_dir: str,
        base_name: Optional[str] = None,
    ) -> List[str]:
        """Divide o PDF em volumes menores a partir de intervalos de folhas (1-based)."""
        p = Path(input_path)
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        name_prefix = base_name or p.stem

        created_files = []
        with fitz.open(input_path) as src_doc:
            total_pages = len(src_doc)
            for i, (start_pg, end_pg) in enumerate(ranges, 1):
                s_idx = max(0, start_pg - 1)
                e_idx = min(total_pages - 1, end_pg - 1)
                if s_idx > e_idx:
                    continue

                sub_doc = fitz.open()
                try:
                    sub_doc.insert_pdf(src_doc, from_page=s_idx, to_page=e_idx)
                    out_file = out_dir / f"{name_prefix}_Vol_{i}_Fls_{start_pg}-{end_pg}.pdf"
                    sub_doc.save(str(out_file), deflate=True)
                    created_files.append(str(out_file))
                finally:
                    sub_doc.close()

        logger.info(f"Divisão concluída: {len(created_files)} arquivos gerados.")
        return created_files

    @staticmethod
    def rotate_pages(
        input_path: str,
        rotations: Dict[int, int], # {page_number_1based: rotation_degrees (90, 180, 270)}
        output_path: str,
    ) -> str:
        """Aplica rotação estrutural sem recodificar imagens, com substituição atômica."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".tmp_rot_{uuid.uuid4().hex}.pdf"

        with fitz.open(input_path) as doc:
            for page_num, deg in rotations.items():
                idx = page_num - 1
                if 0 <= idx < len(doc):
                    current_rot = doc[idx].rotation
                    doc[idx].set_rotation((current_rot + deg) % 360)
            doc.save(str(tmp_out), deflate=True)

        return PDFStructuralEngine._atomic_save_closed_source(tmp_out, out)

    @staticmethod
    def remove_pages(input_path: str, pages_to_remove: List[int], output_path: str) -> str:
        """Remove páginas indicadas (1-based) mantendo a integridade do arquivo, com substituição atômica."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".tmp_rem_{uuid.uuid4().hex}.pdf"

        remove_indices = sorted(list({p - 1 for p in pages_to_remove}), reverse=True)
        with fitz.open(input_path) as doc:
            if len(remove_indices) >= len(doc):
                raise ValueError("Não é permitido remover todas as páginas do documento.")
            for idx in remove_indices:
                if 0 <= idx < len(doc):
                    doc.delete_page(idx)
            doc.save(str(tmp_out), deflate=True, garbage=3)

        return PDFStructuralEngine._atomic_save_closed_source(tmp_out, out)

    @staticmethod
    def crop_margins(
        input_path: str,
        crop_boxes: Dict[int, Tuple[float, float, float, float]], # {page_1based: (x0, y0, x1, y1)}
        output_path: str,
    ) -> str:
        """Ajusta as margens (cropbox) das páginas indicadas com substituição atômica."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".tmp_crop_{uuid.uuid4().hex}.pdf"

        with fitz.open(input_path) as doc:
            for page_num, rect in crop_boxes.items():
                idx = page_num - 1
                if 0 <= idx < len(doc):
                    doc[idx].set_cropbox(fitz.Rect(rect))
            doc.save(str(tmp_out), deflate=True)

        return PDFStructuralEngine._atomic_save_closed_source(tmp_out, out)

    @staticmethod
    def crop_uniform_margins_mm(
        input_path: str,
        output_path: str,
        margin_mm: float = 10.0,
        pages: Optional[List[int]] = None,
    ) -> str:
        """Recorta uma margem uniforme em milímetros em todas as páginas (ou páginas selecionadas)."""
        pts = max(0.0, float(margin_mm) * 72.0 / 25.4)
        crop_boxes: Dict[int, Tuple[float, float, float, float]] = {}

        with fitz.open(input_path) as doc:
            target_pages = pages or list(range(1, len(doc) + 1))
            for p_num in target_pages:
                idx = p_num - 1
                if 0 <= idx < len(doc):
                    r = doc[idx].rect
                    if (r.width - 2 * pts) > 50 and (r.height - 2 * pts) > 50:
                        crop_boxes[p_num] = (r.x0 + pts, r.y0 + pts, r.x1 - pts, r.y1 - pts)

        if not crop_boxes:
            return str(output_path)
        return PDFStructuralEngine.crop_margins(input_path, crop_boxes, output_path)

    @staticmethod
    def redact_areas(
        input_path: str,
        redactions: Dict[int, List[Tuple[float, float, float, float]]], # {page_1based: [(x0,y0,x1,y1)]}
        output_path: str,
    ) -> str:
        """Aplica tarjamento digital permanente (redaction) na camada visual e OCR com substituição atômica."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".tmp_red_{uuid.uuid4().hex}.pdf"

        with fitz.open(input_path) as doc:
            for page_num, bboxes in redactions.items():
                idx = page_num - 1
                if 0 <= idx < len(doc):
                    page = doc[idx]
                    for bbox in bboxes:
                        rect = fitz.Rect(bbox)
                        page.add_redact_annot(rect, fill=(0, 0, 0)) # Tarja preta definitiva
                    page.apply_redactions()
            doc.save(str(tmp_out), deflate=True, garbage=3)

        return PDFStructuralEngine._atomic_save_closed_source(tmp_out, out)
