"""
Motor determinístico de OCR e geração de PDF/A pesquisável (Tesseract 5 + OpenCV).
Implementa auto-deskew, detecção de folhas em branco, ajuste visual e camada de texto oculta (SAD v1.0 / RF01 / RF05 / RF07).
AuditPDF - CGM-Rio.
"""
import io
import os
import uuid
import shutil
import logging
from pathlib import Path
from typing import Optional, List, Tuple
import cv2
import numpy as np
import fitz
import pytesseract
from PIL import Image

from src.config.constants import BATCH_SIZE, CHECKPOINT_FREQUENCY
from src.core.chunk_streamer import ChunkStreamer
from src.core.checkpoint_manager import CheckpointManager
from src.core.memory_governor import MemoryGovernor
from src.utils.image_helpers import pixmap_to_opencv

logger = logging.getLogger("AuditPDF.OCREngine")

# Localização automática do executável do Tesseract no Windows
TESSERACT_DEFAULT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(TESSERACT_DEFAULT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_DEFAULT_PATH
elif shutil.which("tesseract"):
    pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract")

class OCREngine:
    """Pipeline de OCR determinístico de alto rendimento para processos volumosos."""

    @staticmethod
    def detect_deskew_angle(cv_img: np.ndarray) -> float:
        """
        Detecta o ângulo de inclinação de páginas escaneadas tortas via Transformada de Hough.
        Retorna o ângulo em graus (restringe a correções entre ±0,5° e ±45°).
        """
        try:
            gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY) if len(cv_img.shape) == 3 else cv_img
            _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

            edges = cv2.Canny(thresh, 50, 150, apertureSize=3)
            lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 100, minLineLength=100, maxLineGap=10)

            if lines is None:
                return 0.0

            angles = []
            for line in lines:
                x1, y1, x2, y2 = line[0]
                if x2 == x1:
                    continue
                angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
                if -45.0 <= angle <= 45.0:
                    angles.append(angle)

            if not angles:
                return 0.0

            median_angle = float(np.median(angles))
            if abs(median_angle) >= 0.5:
                return median_angle
            return 0.0
        except Exception as e:
            logger.warning(f"Falha na detecção de inclinação: {e}")
            return 0.0

    @staticmethod
    def deskew_image(cv_img: np.ndarray, angle: float) -> np.ndarray:
        """Rotaciona a imagem para retificar a inclinação detectada."""
        if abs(angle) < 0.5:
            return cv_img
        h, w = cv_img.shape[:2]
        center = (w // 2, h // 2)
        rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(
            cv_img, rot_mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )

    @staticmethod
    def is_blank_page(cv_img: np.ndarray, std_threshold: float = 6.0) -> bool:
        """
        Identifica páginas em branco ou com ruídos insignificantes.
        Calcula o desvio padrão da luminosidade e percentual de pixels brancos.
        """
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY) if len(cv_img.shape) == 3 else cv_img
        std = np.std(gray)
        if std < std_threshold:
            return True
        white_ratio = np.sum(gray > 245) / float(gray.size)
        return bool(white_ratio > 0.992)

    @classmethod
    def detect_blank_pages(cls, input_path: str, worker=None) -> List[int]:
        """Varre o documento em streaming e retorna lista de folhas (1-based) em branco."""
        blank_pages: List[int] = []
        with fitz.open(input_path) as doc:
            total_pages = len(doc)
            for chunk in ChunkStreamer.get_chunks(total_pages, batch_size=BATCH_SIZE):
                if worker and worker.is_cancelled:
                    break
                for page_idx in chunk.page_indices:
                    if worker:
                        worker.check_pause()
                        if worker.is_cancelled:
                            break
                    pix = doc[page_idx].get_pixmap(dpi=100, alpha=False)
                    cv_img = pixmap_to_opencv(pix)
                    if cls.is_blank_page(cv_img):
                        blank_pages.append(page_idx + 1)
                MemoryGovernor.enforce_clean_cycle()
        return blank_pages

    @classmethod
    def visual_adjust_pdf(
        cls,
        input_path: str,
        output_path: str,
        deskew: bool = True,
        denoise: bool = True,
        worker=None,
    ) -> str:
        """
        Aplica otimização visual (auto-deskew e realce adaptativo de contraste/eliminação de ruído)
        em lotes de 50 páginas mantendo o teto de memória (RNF03).
        """
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_vis_{uuid.uuid4().hex}.pdf"

        src_doc = fitz.open(input_path)
        total_pages = len(src_doc)
        output_doc = fitz.open()
        completed_pages = 0

        try:
            for chunk in ChunkStreamer.get_chunks(total_pages, batch_size=BATCH_SIZE):
                if worker and worker.is_cancelled:
                    break
                for page_idx in chunk.page_indices:
                    if worker:
                        worker.check_pause()
                        if worker.is_cancelled:
                            break

                    page = src_doc[page_idx]
                    rect = page.rect
                    pix = page.get_pixmap(dpi=150, alpha=False)
                    cv_img = pixmap_to_opencv(pix)

                    if deskew:
                        angle = cls.detect_deskew_angle(cv_img)
                        if abs(angle) >= 0.5:
                            cv_img = cls.deskew_image(cv_img, angle)

                    if denoise:
                        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
                        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                        enhanced = clahe.apply(gray)
                        denoised = cv2.GaussianBlur(enhanced, (3, 3), 0)
                        cv_img = cv2.cvtColor(denoised, cv2.COLOR_GRAY2BGR)

                    success, encoded = cv2.imencode(".png", cv_img)
                    if success:
                        new_page = output_doc.new_page(width=rect.width, height=rect.height)
                        new_page.insert_image(rect, stream=encoded.tobytes())
                    else:
                        output_doc.insert_pdf(src_doc, from_page=page_idx, to_page=page_idx)

                    completed_pages += 1
                    if worker:
                        worker.emit_progress(
                            completed_pages,
                            total_pages,
                            f"Otimizando visualmente folha {completed_pages} de {total_pages}...",
                        )

                MemoryGovernor.enforce_clean_cycle()

            output_doc.save(str(tmp_file), deflate=True, garbage=3)
        finally:
            src_doc.close()
            output_doc.close()
            MemoryGovernor.enforce_clean_cycle()

        os.replace(str(tmp_file), str(out_file))
        if worker:
            worker.emit_finished(True, str(out_file))
        return str(out_file)

    @classmethod
    def ocr_page_to_pdf_bytes(
        cls,
        page: fitz.Page,
        lang: str = "por",
        auto_deskew: bool = True,
        dpi: int = 200,
    ) -> Tuple[Optional[bytes], bool]:
        """
        Converte uma folha em PDF pesquisável de página única com camada de texto oculta.
        Retorna (pdf_bytes, foi_detectada_como_branca).
        """
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        cv_img = pixmap_to_opencv(pix)

        if cls.is_blank_page(cv_img):
            return None, True

        if auto_deskew:
            angle = cls.detect_deskew_angle(cv_img)
            if abs(angle) >= 0.5:
                cv_img = cls.deskew_image(cv_img, angle)

        rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)

        pdf_bytes = pytesseract.image_to_pdf_or_hocr(
            pil_img,
            lang=lang,
            extension="pdf",
            config="--psm 1 --oem 1",
        )
        return pdf_bytes, False

    @classmethod
    def generate_searchable_pdf(
        cls,
        input_path: str,
        output_path: str,
        lang: str = "por",
        force_ocr: bool = False,
        auto_deskew: bool = True,
        remove_blank: bool = False,
        worker=None,
    ) -> str:
        """
        Executa OCR pesquisável com arquitetura de streaming em lotes de 50 páginas.
        Suporta cancelamento seguro e gravação de checkpoint incremental (RNF05).
        """
        src_doc = fitz.open(input_path)
        total_pages = len(src_doc)
        output_doc = fitz.open()
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_ocr_{uuid.uuid4().hex}.pdf"

        logger.info(f"Iniciando OCR Pesquisável de {total_pages} páginas em {input_path}")
        completed_pages = 0

        try:
            for chunk in ChunkStreamer.get_chunks(total_pages, batch_size=BATCH_SIZE):
                if worker and worker.is_cancelled:
                    logger.info("Processamento cancelado pelo usuário durante OCR.")
                    break

                for page_idx in chunk.page_indices:
                    if worker:
                        worker.check_pause()
                        if worker.is_cancelled:
                            break

                    page_num = page_idx + 1
                    page = src_doc[page_idx]

                    has_text = len(page.get_text().strip()) > 50
                    if has_text and not force_ocr:
                        output_doc.insert_pdf(src_doc, from_page=page_idx, to_page=page_idx)
                    else:
                        pdf_bytes, is_blank = cls.ocr_page_to_pdf_bytes(
                            page, lang=lang, auto_deskew=auto_deskew
                        )
                        if is_blank and remove_blank:
                            logger.info(f"Folha {page_num} descartada por estar em branco.")
                        elif pdf_bytes:
                            with fitz.open("pdf", pdf_bytes) as ocr_subdoc:
                                output_doc.insert_pdf(ocr_subdoc)
                        else:
                            output_doc.insert_pdf(src_doc, from_page=page_idx, to_page=page_idx)

                    completed_pages += 1
                    if worker:
                        worker.emit_progress(
                            completed_pages,
                            total_pages,
                            f"Processando folha {completed_pages} de {total_pages}...",
                        )
                        worker.signals.page_completed.emit(page_num, "OK")

                    if completed_pages % CHECKPOINT_FREQUENCY == 0:
                        CheckpointManager.save_checkpoint(
                            job_id=0,
                            session_hash="",
                            total_pages=total_pages,
                            last_completed_page=completed_pages,
                            batch_size=BATCH_SIZE,
                            output_partial_file=str(out_file),
                        )

                MemoryGovernor.enforce_clean_cycle()

            if len(output_doc) > 0:
                output_doc.save(str(tmp_file), deflate=True, garbage=3)
            CheckpointManager.clear_checkpoint()
            logger.info(f"Geração de PDF Pesquisável concluída com sucesso: {output_path}")

        finally:
            src_doc.close()
            output_doc.close()
            MemoryGovernor.enforce_clean_cycle()

        if tmp_file.exists():
            os.replace(str(tmp_file), str(out_file))

        if worker:
            worker.emit_finished(not worker.is_cancelled, str(out_file))

        return str(out_file)
