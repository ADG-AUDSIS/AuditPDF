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
Motor estrutural de inspeção e renderização de PDF baseado no PyMuPDF C-API (MuPDF 1.24+).
Provê inspeção de metadados, extração de texto e renderização de páginas e miniaturas
em alta performance para os componentes de visualização e workers de IA.
(Operações genéricas de edição de documentos foram descontinuadas do escopo).
AuditPDF - CGM-Rio.
"""
import io
import logging
import math
import os
import threading
from collections import OrderedDict
from enum import StrEnum
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
from PySide6.QtGui import QImage

from src.config.constants import BATCH_SIZE, DEFAULT_THUMBNAIL_DPI, MAX_RENDER_PIXELS, is_image_file
from src.core.memory_governor import MemoryGovernor
from src.utils.image_helpers import pixmap_to_qimage

logger = logging.getLogger("AuditPDF.PDFStructural")


class PdfAccessStatus(StrEnum):
    """Estados de acessibilidade e integridade estrutural de um arquivo PDF."""
    OK = "OK"
    PASSWORD_REQUIRED = "PASSWORD_REQUIRED"
    RESTRICTED_PERMISSIONS = "RESTRICTED_PERMISSIONS"
    CORRUPTED = "CORRUPTED"
    EMPTY_DOCUMENT = "EMPTY_DOCUMENT"


class PDFStructuralEngine:
    """Operações estruturais de alta performance na árvore de objetos de documentos PDF."""

    _SESSION_PASSWORDS: dict[str, str] = {}
    _SESSION_PASSWORDS_LOCK = threading.RLock()
    _IMAGE_PDF_CACHE: "OrderedDict[tuple[str, int, int], bytes]" = OrderedDict()
    _IMAGE_PDF_CACHE_MAX = 4
    _IMAGE_PDF_CACHE_MAX_BYTES = 64 * 1024 * 1024
    _IMAGE_PDF_CACHE_LOCK = threading.Lock()

    @staticmethod
    def _normalize_path_key(file_path: str) -> str:
        try:
            return os.path.normcase(str(Path(file_path).resolve()))
        except Exception:
            return os.path.normcase(str(file_path))

    @classmethod
    def register_session_password(cls, file_path: str, password: Optional[str]) -> None:
        """Registra em memória a senha de sessão para o documento PDF informado."""
        if not file_path:
            return
        key = cls._normalize_path_key(file_path)
        with cls._SESSION_PASSWORDS_LOCK:
            if password:
                cls._SESSION_PASSWORDS[key] = password
            else:
                cls._SESSION_PASSWORDS.pop(key, None)

    @classmethod
    def clear_session_passwords(cls) -> None:
        """Limpa todas as senhas de sessão armazenadas em memória."""
        with cls._SESSION_PASSWORDS_LOCK:
            cls._SESSION_PASSWORDS.clear()

    @classmethod
    def clear_image_cache(cls) -> None:
        """Limpa o cache LRU de imagens convertidas em PDF."""
        with cls._IMAGE_PDF_CACHE_LOCK:
            cls._IMAGE_PDF_CACHE.clear()

    @staticmethod
    def _build_pdf_bytes_with_pillow(file_path: Path) -> bytes:
        """
        Converte uma imagem (simples ou multipágina, incluindo WebP e correção EXIF)
        para bytes de um documento PDF válido em memória sem alterar o arquivo original.
        """
        from PIL import Image, ImageOps, ImageSequence

        Image.MAX_IMAGE_PIXELS = 50_000_000

        pdf_doc = fitz.open()
        max_frames = 500
        max_cumulative_pixels = MAX_RENDER_PIXELS * 40  # ~1 GPx acumulado
        cumulative_pixels = 0
        try:
            with Image.open(file_path) as img:
                for idx, frame in enumerate(ImageSequence.Iterator(img)):
                    if idx >= max_frames:
                        logger.warning(f"Imagem multipágina excedeu {max_frames} quadros; truncando leitura.")
                        break
                    fw, fh = frame.size
                    if (fw * fh) > 50_000_000:
                        raise ValueError(f"Quadro {idx + 1} excede limite seguro de 50 MPx: {fw}x{fh}")
                    frame_copy = frame.copy()
                    frame_norm = ImageOps.exif_transpose(frame_copy)

                    if frame_norm.mode in ("RGBA", "LA") or (
                        frame_norm.mode == "P" and "transparency" in frame_norm.info
                    ):
                        rgba = frame_norm.convert("RGBA")
                        bg = Image.new("RGB", rgba.size, (255, 255, 255))
                        bg.paste(rgba, mask=rgba.split()[3])
                        rgb_img = bg
                    elif frame_norm.mode != "RGB":
                        rgb_img = frame_norm.convert("RGB")
                    else:
                        rgb_img = frame_norm

                    total_pixels = rgb_img.width * rgb_img.height
                    if total_pixels > MAX_RENDER_PIXELS and total_pixels > 0:
                        scale = (MAX_RENDER_PIXELS / float(total_pixels)) ** 0.5
                        new_w = max(1, int(rgb_img.width * scale))
                        new_h = max(1, int(rgb_img.height * scale))
                        logger.warning(
                            f"Quadro de imagem ({rgb_img.width}x{rgb_img.height}) excede {MAX_RENDER_PIXELS:,} px; "
                            f"redimensionando para {new_w}x{new_h}."
                        )
                        rgb_img = rgb_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                        total_pixels = rgb_img.width * rgb_img.height

                    cumulative_pixels += total_pixels
                    if cumulative_pixels > max_cumulative_pixels:
                        raise ValueError(
                            f"Imagem multipágina excedeu orçamento acumulado de memória ({max_cumulative_pixels:,} px)."
                        )

                    dpi_info = frame.info.get("dpi")
                    dpi_x, dpi_y = 96.0, 96.0
                    if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2:
                        try:
                            cand_x = float(dpi_info[0])
                            cand_y = float(dpi_info[1])
                            if (
                                math.isfinite(cand_x)
                                and math.isfinite(cand_y)
                                and 36.0 <= cand_x <= 2400.0
                                and 36.0 <= cand_y <= 2400.0
                            ):
                                dpi_x, dpi_y = cand_x, cand_y
                        except (TypeError, ValueError, ZeroDivisionError):
                            pass

                    w_pt = max(1.0, rgb_img.width * 72.0 / dpi_x)
                    h_pt = max(1.0, rgb_img.height * 72.0 / dpi_y)

                    buf = io.BytesIO()
                    rgb_img.save(buf, format="PNG")
                    page = pdf_doc.new_page(width=w_pt, height=h_pt)
                    page.insert_image(page.rect, stream=buf.getvalue())
                    if (idx + 1) % 20 == 0:
                        from src.core.memory_governor import MemoryGovernor
                        MemoryGovernor.check_and_reclaim()

            if len(pdf_doc) == 0:
                raise ValueError(f"Imagem sem quadros válidos: {file_path}")
            return pdf_doc.tobytes(deflate=True)
        finally:
            pdf_doc.close()

    @classmethod
    def _image_to_pdf_bytes(cls, file_path: Path) -> bytes:
        """
        Converte transparentemente arquivo de imagem em bytes PDF em memória com cache LRU
        indexado por (caminho, mtime_ns, tamanho), evitando reconversão repetida por navegação.
        """
        cache_key: Optional[tuple[str, int, int]] = None
        try:
            st = file_path.stat()
            cache_key = (cls._normalize_path_key(str(file_path)), int(st.st_mtime_ns), int(st.st_size))
            with cls._IMAGE_PDF_CACHE_LOCK:
                cached = cls._IMAGE_PDF_CACHE.get(cache_key)
                if cached is not None:
                    cls._IMAGE_PDF_CACHE.move_to_end(cache_key)
                    return cached
        except OSError:
            cache_key = None

        from PIL import Image

        Image.MAX_IMAGE_PIXELS = 50_000_000

        with Image.open(file_path) as img:
            img_w, img_h = img.size
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            exif = img.getexif()
            orientation = exif.get(274, 1) if exif else 1
            is_webp = (
                file_path.suffix.lower() == ".webp"
                or str(getattr(img, "format", "")).upper() == "WEBP"
            )

        oversized_px = (img_w * img_h) > MAX_RENDER_PIXELS
        # Imagens multipágina (TIFF/GIF/WebP) passam sempre pelo Pillow com limite de frames e pixels
        if is_webp or orientation != 1 or oversized_px or n_frames > 1:
            pdf_bytes = cls._build_pdf_bytes_with_pillow(file_path)
        else:
            try:
                with fitz.open(str(file_path)) as img_doc:
                    if len(img_doc) == 0:
                        raise ValueError(f"Imagem vazia: {file_path}")
                    pdf_bytes = img_doc.convert_to_pdf()
            except Exception as exc_fitz:
                logger.debug(
                    f"Fallback para Pillow na conversão de imagem '{file_path.name}': {exc_fitz}"
                )
                pdf_bytes = cls._build_pdf_bytes_with_pillow(file_path)

        if cache_key is not None and pdf_bytes and len(pdf_bytes) <= cls._IMAGE_PDF_CACHE_MAX_BYTES:
            with cls._IMAGE_PDF_CACHE_LOCK:
                cls._IMAGE_PDF_CACHE[cache_key] = pdf_bytes
                cls._IMAGE_PDF_CACHE.move_to_end(cache_key)
                total_bytes = sum(len(v) for v in cls._IMAGE_PDF_CACHE.values())
                while (
                    len(cls._IMAGE_PDF_CACHE) > cls._IMAGE_PDF_CACHE_MAX
                    or total_bytes > cls._IMAGE_PDF_CACHE_MAX_BYTES
                ) and cls._IMAGE_PDF_CACHE:
                    _, popped = cls._IMAGE_PDF_CACHE.popitem(last=False)
                    total_bytes -= len(popped)

        return pdf_bytes

    @classmethod
    def open_document_as_pdf(
        cls, file_path: str, password: Optional[str] = None
    ) -> fitz.Document:
        """
        Abre um documento PDF ou converte transparentemente uma imagem suportada
        em um `fitz.Document` PDF válido em memória (sem modificar o arquivo original).
        """
        p = Path(file_path)
        if is_image_file(p):
            pdf_bytes = cls._image_to_pdf_bytes(p)
            return fitz.open("pdf", pdf_bytes)

        doc = fitz.open(str(file_path))
        if not doc.is_pdf:
            try:
                if len(doc) > 200:
                    raise ValueError(
                        f"Documento não-PDF excede limite seguro de conversão ({len(doc)} > 200 páginas)."
                    )
                pdf_bytes = doc.convert_to_pdf()
            finally:
                doc.close()
            return fitz.open("pdf", pdf_bytes)

        if doc.needs_pass:
            effective_pwd = password
            if effective_pwd is None:
                with cls._SESSION_PASSWORDS_LOCK:
                    effective_pwd = cls._SESSION_PASSWORDS.get(cls._normalize_path_key(file_path))
            try:
                auth_ok = bool(effective_pwd) and doc.authenticate(effective_pwd) > 0
            except Exception:
                doc.close()
                raise
            if not auth_ok:
                doc.close()
                raise PermissionError("Documento protegido por senha.")
        return doc

    @staticmethod
    def _inspect_pdf_document(
        file_path: str, password: Optional[str] = None, keep_open: bool = False
    ) -> tuple[PdfAccessStatus, dict[str, Any], Optional[fitz.Document]]:
        """Valida integridade/permissões em abertura única, mantendo doc aberto se keep_open=True."""
        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

        is_img = is_image_file(p)
        try:
            doc = (
                PDFStructuralEngine.open_document_as_pdf(str(p))
                if is_img
                else fitz.open(str(p))
            )
        except Exception as e:
            return (PdfAccessStatus.CORRUPTED, {"error": str(e)}, None)

        close_doc = True
        try:
            was_encrypted = bool(getattr(doc, "is_encrypted", False) or doc.needs_pass)
            if doc.needs_pass:
                effective_pwd = password
                if effective_pwd is None:
                    with PDFStructuralEngine._SESSION_PASSWORDS_LOCK:
                        effective_pwd = PDFStructuralEngine._SESSION_PASSWORDS.get(
                            PDFStructuralEngine._normalize_path_key(str(p))
                        )
                if effective_pwd:
                    auth_result = doc.authenticate(effective_pwd)
                    if auth_result <= 0:
                        return (
                            PdfAccessStatus.PASSWORD_REQUIRED,
                            {"needs_auth": True, "auth_failed": True},
                            None,
                        )
                else:
                    return (
                        PdfAccessStatus.PASSWORD_REQUIRED,
                        {"needs_auth": True},
                        None,
                    )

            if len(doc) == 0:
                return (PdfAccessStatus.EMPTY_DOCUMENT, {"page_count": 0}, None)

            if was_encrypted or doc.is_encrypted:
                perms = int(getattr(doc, "permissions", 0) or 0)
                required_mask = getattr(fitz, "PDF_PERM_COPY", 0) | getattr(fitz, "PDF_PERM_PRINT", 0)
                is_restricted = (perms & required_mask) == 0 if required_mask else (perms == 0)
                status = (
                    PdfAccessStatus.RESTRICTED_PERMISSIONS
                    if is_restricted
                    else PdfAccessStatus.OK
                )
                details = {
                    "is_encrypted": True,
                    "permissions": perms,
                    "page_count": len(doc),
                    "is_repaired": getattr(doc, "is_repaired", False),
                    "is_image": is_img,
                }
            else:
                status = PdfAccessStatus.OK
                details = {
                    "page_count": len(doc),
                    "is_repaired": getattr(doc, "is_repaired", False),
                    "is_image": is_img,
                }

            if keep_open:
                close_doc = False
                return (status, details, doc)
            return (status, details, None)
        except Exception as e:
            return (PdfAccessStatus.CORRUPTED, {"error": str(e)}, None)
        finally:
            if close_doc:
                try:
                    doc.close()
                except Exception:
                    pass

    @staticmethod
    def validate_pdf_access(
        file_path: str, password: Optional[str] = None
    ) -> tuple[PdfAccessStatus, dict[str, Any]]:
        """
        Valida a integridade física, encriptação e permissões de acesso ao PDF ou imagem via MuPDF.
        Levanta FileNotFoundError se o caminho não existir fisicamente.
        """
        status, details, _ = PDFStructuralEngine._inspect_pdf_document(
            file_path, password=password, keep_open=False
        )
        return status, details

    @staticmethod
    def get_document_info(file_path: str, password: Optional[str] = None) -> dict[str, Any]:
        """Extrai metadados essenciais de um documento PDF ou imagem em abertura única."""
        status, details, doc = PDFStructuralEngine._inspect_pdf_document(
            file_path, password=password, keep_open=True
        )
        if status == PdfAccessStatus.CORRUPTED:
            raise ValueError(f"Documento corrompido ou ilegível: {details.get('error', 'desconhecido')}")
        if status == PdfAccessStatus.PASSWORD_REQUIRED:
            raise PermissionError("Documento protegido por senha.")
        if status == PdfAccessStatus.EMPTY_DOCUMENT:
            raise ValueError("Documento PDF está vazio (0 páginas).")

        assert doc is not None
        try:
            p = Path(file_path)
            size_bytes = p.stat().st_size
            return {
                "file_name": p.name,
                "file_path": str(p),
                "page_count": len(doc),
                "file_size_bytes": size_bytes,
                "file_size_mb": round(size_bytes / (1024 * 1024), 2),
                "is_encrypted": bool(doc.is_encrypted or details.get("is_encrypted", False)),
                "access_status": status.value,
                "metadata": doc.metadata or {},
            }
        finally:
            try:
                doc.close()
            except Exception:
                pass

    @staticmethod
    def _safe_zoom_matrix(page: fitz.Page, zoom: float) -> fitz.Matrix:
        """Limita o fator de zoom para impedir estouro de RAM em folhas de dimensões gigantes."""
        from src.engines.ocr.preprocess import MAX_RENDER_PIXELS, clamp_safe_dpi

        try:
            raw_z = float(zoom)
        except (TypeError, ValueError):
            raw_z = 1.0
        req_zoom = max(0.1, raw_z) if math.isfinite(raw_z) else 1.0
        req_dpi = max(1, int(round(req_zoom * 72.0)))
        safe_dpi = clamp_safe_dpi(page.rect, req_dpi)
        eff_zoom = min(req_zoom, safe_dpi / 72.0)

        # Proteção extra para folhas cuja área em pontos já excede MAX_RENDER_PIXELS mesmo a 72 DPI
        est_px = abs(float(page.rect.width)) * abs(float(page.rect.height)) * (eff_zoom ** 2)
        if est_px > MAX_RENDER_PIXELS and est_px > 0:
            eff_zoom *= math.sqrt(float(MAX_RENDER_PIXELS) / est_px)
        return fitz.Matrix(eff_zoom, eff_zoom)

    @staticmethod
    def render_thumbnail_from_doc(doc: fitz.Document, page_number: int, dpi: int = DEFAULT_THUMBNAIL_DPI) -> QImage:
        """Renderiza miniatura de página a partir de documento pré-aberto (alta performance em loops)."""
        idx = page_number - 1
        if idx < 0 or idx >= len(doc):
            raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
        page = doc[idx]
        mat = PDFStructuralEngine._safe_zoom_matrix(page, float(dpi) / 72.0)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
        return pixmap_to_qimage(pix)

    @staticmethod
    def render_thumbnail_qimage(file_path: str, page_number: int, dpi: int = DEFAULT_THUMBNAIL_DPI) -> QImage:
        """Renderiza miniatura de página em 72 DPI como QImage (100% thread-safe para workers)."""
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            return PDFStructuralEngine.render_thumbnail_from_doc(doc, page_number, dpi=dpi)

    @staticmethod
    def render_page_qimage_from_doc(doc: fitz.Document, page_number: int, zoom: float = 1.0) -> QImage:
        """Renderiza página para o palco A4 a partir de documento já aberto (evita reaberturas)."""
        idx = page_number - 1
        if idx < 0 or idx >= len(doc):
            raise IndexError(f"Página {page_number} fora do intervalo (1 a {len(doc)})")
        page = doc[idx]
        mat = PDFStructuralEngine._safe_zoom_matrix(page, zoom)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
        return pixmap_to_qimage(pix)

    @staticmethod
    def render_page_qimage(file_path: str, page_number: int, zoom: float = 1.0) -> QImage:
        """Renderiza página para o palco A4 central como QImage (100% thread-safe para workers)."""
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            return PDFStructuralEngine.render_page_qimage_from_doc(doc, page_number, zoom=zoom)

    @staticmethod
    def extract_text(file_path: str, page_number: Optional[int] = None) -> str:
        """Extrai texto bruto da página selecionada ou do documento integral."""
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            if page_number is not None:
                idx = page_number - 1
                return doc[idx].get_text() if 0 <= idx < len(doc) else ""
            chunks: list[str] = []
            for idx, page in enumerate(doc, start=1):
                chunks.append(page.get_text())
                if idx % BATCH_SIZE == 0:
                    MemoryGovernor.enforce_clean_cycle()
            return "\n--- PÁGINA ---\n".join(chunks)

    @staticmethod
    def extract_page_words_from_doc(doc: fitz.Document, page_number: int) -> list[dict[str, Any]]:
        """Extrai palavras estruturais a partir de documento já aberto."""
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
    def extract_page_words(file_path: str, page_number: int) -> list[dict[str, Any]]:
        """Extrai palavras individuais com caixas delimitadoras e posições estruturais na página."""
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            return PDFStructuralEngine.extract_page_words_from_doc(doc, page_number)

    @staticmethod
    def search_page_text(file_path: str, page_number: int, query: str) -> list[tuple[float, float, float, float]]:
        """Busca ocorrências de texto na página especificada e retorna seus bounding boxes."""
        if not query or not query.strip():
            return []
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            if page_number < 1 or page_number > len(doc):
                return []
            rects = doc[page_number - 1].search_for(query.strip())
            return [
                (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                for r in rects
                if r.width > 0 and r.height > 0
            ]

    @staticmethod
    def search_document_text(
        file_path: str, query: str, max_results: Optional[int] = 5000
    ) -> list[dict[str, Any]]:
        """Busca ocorrências de texto em todo o documento, retornando página e bounding box de cada uma."""
        if not query or not query.strip():
            return []
        results: list[dict[str, Any]] = []
        term = query.strip()
        with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
            for idx, page in enumerate(doc):
                rects = page.search_for(term)
                for r in rects:
                    if r.width > 0 and r.height > 0:
                        results.append({
                            "page_number": idx + 1,
                            "bbox": (float(r.x0), float(r.y0), float(r.x1), float(r.y1)),
                        })
                        if max_results is not None and len(results) >= max_results:
                            return results
                if (idx + 1) % BATCH_SIZE == 0:
                    MemoryGovernor.enforce_clean_cycle()
        return results
