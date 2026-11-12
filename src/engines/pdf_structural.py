"""
Motor estrutural de inspeção e renderização de PDF baseado no PyMuPDF C-API (MuPDF 1.24+).
Provê inspeção de metadados, extração de texto e renderização de páginas e miniaturas
em alta performance para os componentes de visualização e workers de IA.
(Operações genéricas de edição de documentos foram descontinuadas do escopo).
AuditPDF - CGM-Rio.
"""
import os
import fitz
import logging
from enum import Enum
from typing import Dict, Optional, Any, List, Tuple
from pathlib import Path
from PySide6.QtGui import QPixmap, QImage

from src.utils.image_helpers import pixmap_to_qpixmap, pixmap_to_qimage
from src.config.constants import DEFAULT_THUMBNAIL_DPI

logger = logging.getLogger("AuditPDF.PDFStructural")


class PdfAccessStatus(str, Enum):
    """Estados de acessibilidade e integridade estrutural de um arquivo PDF."""
    OK = "OK"
    PASSWORD_REQUIRED = "PASSWORD_REQUIRED"
    RESTRICTED_PERMISSIONS = "RESTRICTED_PERMISSIONS"
    CORRUPTED = "CORRUPTED"
    EMPTY_DOCUMENT = "EMPTY_DOCUMENT"


class PDFStructuralEngine:
    """Operações estruturais de alta performance na árvore de objetos de documentos PDF."""

    @staticmethod
    def _atomic_save_closed_source(tmp_path: Path, final_path: Path) -> str:
        """Substitui atomicamente o arquivo de destino após fechamento dos descritores MuPDF."""
        final_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(tmp_path), str(final_path))
        return str(final_path)

    @staticmethod
    def validate_pdf_access(
        file_path: str, password: Optional[str] = None
    ) -> Tuple[PdfAccessStatus, Dict[str, Any]]:
        """
        Valida a integridade física, encriptação e permissões de acesso ao PDF via MuPDF.
        Levanta FileNotFoundError se o caminho não existir fisicamente.
        """
        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

        try:
            doc = fitz.open(str(p))
        except Exception as e:
            return (PdfAccessStatus.CORRUPTED, {"error": str(e)})

        try:
            # 1. Checagem de proteção por senha
            if doc.needs_pass:
                if password:
                    auth_result = doc.authenticate(password)
                    if auth_result <= 0:
                        return (
                            PdfAccessStatus.PASSWORD_REQUIRED,
                            {"needs_auth": True, "auth_failed": True},
                        )
                else:
                    return (
                        PdfAccessStatus.PASSWORD_REQUIRED,
                        {"needs_auth": True},
                    )

            # 2. Checagem de documento sem páginas
            if len(doc) == 0:
                return (PdfAccessStatus.EMPTY_DOCUMENT, {"page_count": 0})

            # 3. Checagem de encriptação / restrições de permissões
            if doc.is_encrypted:
                status = (
                    PdfAccessStatus.RESTRICTED_PERMISSIONS
                    if not doc.permissions
                    else PdfAccessStatus.OK
                )
                return (
                    status,
                    {
                        "is_encrypted": True,
                        "permissions": doc.permissions,
                        "page_count": len(doc),
                        "is_repaired": getattr(doc, "is_repaired", False),
                    },
                )

            # 4. Documento íntegro e desbloqueado
            return (
                PdfAccessStatus.OK,
                {
                    "page_count": len(doc),
                    "is_repaired": getattr(doc, "is_repaired", False),
                },
            )
        except Exception as e:
            return (PdfAccessStatus.CORRUPTED, {"error": str(e)})
        finally:
            try:
                doc.close()
            except Exception:
                pass

    @staticmethod
    def get_document_info(file_path: str, password: Optional[str] = None) -> Dict[str, Any]:
        """Extrai metadados essenciais de um documento PDF validando previamente seu acesso."""
        status, details = PDFStructuralEngine.validate_pdf_access(file_path, password=password)
        if status == PdfAccessStatus.CORRUPTED:
            raise ValueError(f"Documento corrompido ou ilegível: {details.get('error', 'desconhecido')}")
        if status == PdfAccessStatus.PASSWORD_REQUIRED:
            raise PermissionError("Documento protegido por senha.")
        if status == PdfAccessStatus.EMPTY_DOCUMENT:
            raise ValueError("Documento PDF está vazio (0 páginas).")

        p = Path(file_path)
        with fitz.open(str(p)) as doc:
            if password:
                doc.authenticate(password)
            return {
                "file_name": p.name,
                "file_path": str(p),
                "page_count": len(doc),
                "file_size_bytes": p.stat().st_size,
                "file_size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                "is_encrypted": doc.is_encrypted,
                "access_status": status.value,
                "metadata": doc.metadata or {},
            }

    @staticmethod
    def render_thumbnail_from_doc(doc: fitz.Document, page_number: int, dpi: int = DEFAULT_THUMBNAIL_DPI) -> QImage:
        """Renderiza miniatura de página a partir de documento pré-aberto (alta performance em loops)."""
        idx = page_number - 1
        if idx < 0 or idx >= len(doc):
            raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
        page = doc[idx]
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return pixmap_to_qimage(pix)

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
    def extract_page_words(file_path: str, page_number: int) -> List[Dict[str, Any]]:
        """Extrai palavras individuais com caixas delimitadoras e posições estruturais na página."""
        with fitz.open(file_path) as doc:
            if page_number < 1 or page_number > len(doc):
                return []
            raw_words = doc[page_number - 1].get_text("words")
            return [
                {
                    "bbox": (float(w[0]), float(w[1]), float(w[2]), float(w[3])),
                    "text": str(w[4]),
                    "block_no": int(w[5]),
                    "line_no": int(w[6]),
                    "word_no": int(w[7]),
                }
                for w in raw_words
                if len(w) >= 8 and str(w[4]).strip()
            ]

    @staticmethod
    def search_page_text(file_path: str, page_number: int, query: str) -> List[Tuple[float, float, float, float]]:
        """Busca ocorrências de texto na página especificada e retorna seus bounding boxes."""
        if not query or not query.strip():
            return []
        with fitz.open(file_path) as doc:
            if page_number < 1 or page_number > len(doc):
                return []
            rects = doc[page_number - 1].search_for(query.strip())
            return [
                (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                for r in rects
                if r.width > 0 and r.height > 0
            ]

    @staticmethod
    def search_document_text(file_path: str, query: str) -> List[Dict[str, Any]]:
        """Busca ocorrências de texto em todo o documento, retornando página e bounding box de cada uma."""
        if not query or not query.strip():
            return []
        results: List[Dict[str, Any]] = []
        with fitz.open(file_path) as doc:
            for idx, page in enumerate(doc):
                rects = page.search_for(query.strip())
                for r in rects:
                    if r.width > 0 and r.height > 0:
                        results.append({
                            "page_number": idx + 1,
                            "bbox": (float(r.x0), float(r.y0), float(r.x1), float(r.y1)),
                        })
        return results
