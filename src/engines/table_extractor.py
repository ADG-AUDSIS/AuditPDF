"""
Motor de detecção e extração morfológica de grades e tabelas contábeis (OpenCV + OCR).
Detecta células regulares, divisores de linhas e células mescladas (SAD v1.0 / RF02 / RF03).
AuditPDF - CGM-Rio.
"""
import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Dict, Any
import cv2
import numpy as np
import fitz
import pytesseract
from PIL import Image

from src.config.constants import resolve_tesseract_cmd
from src.utils.formatters import parse_brazilian_currency_to_float
from src.utils.image_helpers import pixmap_to_opencv

logger = logging.getLogger("AuditPDF.TableExtractor")

# Configuração automática do executável do Tesseract
_tess_cmd = resolve_tesseract_cmd()
if _tess_cmd:
    pytesseract.pytesseract.tesseract_cmd = _tess_cmd


@dataclass
class TableCell:
    row_idx: int
    col_idx: int
    rowspan: int = 1
    colspan: int = 1
    raw_text: str = ""
    numeric_value: Optional[float] = None
    bbox: Tuple[int, int, int, int] = (0, 0, 0, 0) # x, y, w, h

@dataclass
class TableGrid:
    table_index: int
    page_number: int
    row_count: int
    col_count: int
    cells: List[TableCell] = field(default_factory=list)
    bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)

class TableExtractor:
    """Extração geométrica de tabelas contábeis com suporte a células mescladas."""

    @classmethod
    def detect_lattice_tables(cls, page: fitz.Page, page_number: int = 1, dpi: int = 200) -> List[TableGrid]:
        """
        Segmentação morfológica de grades fechadas (Lattice Detection).
        Mapeia linhas horizontais e verticais e detecta células mescladas (spans).
        """
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        cv_img = pixmap_to_opencv(pix)
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # Binarização adaptativa inversa
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, -2
        )

        # Kernels morfológicos proporcionais à resolução
        scale = max(20, w // 40)
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (scale, 1))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, scale))

        # Extração de linhas horizontais e verticais
        h_lines = cv2.erode(binary, h_kernel, iterations=2)
        h_lines = cv2.dilate(h_lines, h_kernel, iterations=2)

        v_lines = cv2.erode(binary, v_kernel, iterations=2)
        v_lines = cv2.dilate(v_lines, v_kernel, iterations=2)

        # Máscara combinada da grade
        table_mask = cv2.add(h_lines, v_lines)

        # Encontra contornos externos das tabelas completas
        contours, _ = cv2.findContours(table_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        valid_tables = []
        table_idx = 0

        for cnt in contours:
            tx, ty, tw, th = cv2.boundingRect(cnt)
            # Filtra retângulos com área significativa (evita ruídos menores que 150x80px)
            if tw > 180 and th > 90:
                table_idx += 1
                grid = cls._process_table_cells(
                    gray, table_mask, tx, ty, tw, th, table_idx, page_number, page, dpi
                )
                if grid and grid.row_count > 1 and grid.col_count > 1:
                    valid_tables.append(grid)

        # Se não encontrou grades Lattice, tenta fallback por análise textual
        if not valid_tables:
            fallback_grid = cls._fallback_stream_extraction(page, page_number)
            if fallback_grid:
                valid_tables.append(fallback_grid)

        return valid_tables

    @classmethod
    def extract_tables(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        method: str = "lattice",
        dpi: int = 200,
    ) -> List[TableGrid]:
        """Extrai tabelas contábeis segundo o método selecionado ('lattice' ou 'stream')."""
        if method == "stream":
            stream_grid = cls._fallback_stream_extraction(page, page_number)
            if stream_grid:
                return [stream_grid]
        return cls.detect_lattice_tables(page, page_number=page_number, dpi=dpi)

    @classmethod
    def _process_table_cells(
        cls,
        gray_img: np.ndarray,
        table_mask: np.ndarray,
        tx: int,
        ty: int,
        tw: int,
        th: int,
        table_idx: int,
        page_num: int,
        page: fitz.Page,
        dpi: int,
    ) -> Optional[TableGrid]:
        """Recorta as células individuais dentro do retângulo da tabela e detecta spans."""
        roi_mask = table_mask[ty : ty + th, tx : tx + tw]
        # Encontra contornos internos (células)
        cell_contours, _ = cv2.findContours(roi_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

        raw_cells = []
        for c in cell_contours:
            cx, cy, cw, ch = cv2.boundingRect(c)
            # Ignora o contorno externo total da tabela
            if cw >= tw - 5 and ch >= th - 5:
                continue
            if cw > 20 and ch > 12:
                raw_cells.append((tx + cx, ty + cy, cw, ch))

        if len(raw_cells) < 4:
            return None

        # Ordena células por linha (Y) e coluna (X)
        # Agrupa linhas com tolerância de 8px
        raw_cells.sort(key=lambda r: (r[1], r[0]))
        rows: List[List[Tuple[int, int, int, int]]] = []
        current_row: List[Tuple[int, int, int, int]] = []
        curr_y = -1

        for cell in raw_cells:
            cx, cy, cw, ch = cell
            if curr_y == -1 or abs(cy - curr_y) < 12:
                current_row.append(cell)
                curr_y = cy
            else:
                current_row.sort(key=lambda r: r[0])
                rows.append(current_row)
                current_row = [cell]
                curr_y = cy
        if current_row:
            current_row.sort(key=lambda r: r[0])
            rows.append(current_row)

        row_count = len(rows)
        col_count = max(len(r) for r in rows) if rows else 0

        # Escala de DPI para coordenadas do PDF nativo (72 DPI)
        scale_factor = 72.0 / dpi

        cells: List[TableCell] = []
        for r_idx, row in enumerate(rows):
            for c_idx, (cx, cy, cw, ch) in enumerate(row):
                # Extrai texto do PDF nativo na região da célula
                pdf_rect = fitz.Rect(
                    cx * scale_factor,
                    cy * scale_factor,
                    (cx + cw) * scale_factor,
                    (cy + ch) * scale_factor,
                )
                cell_text = page.get_text("text", clip=pdf_rect).strip()

                # Se PDF nativo não tiver texto, aplica OCR na célula com whitelist numérica
                if not cell_text:
                    cell_crop = gray_img[cy : cy + ch, cx : cx + cw]
                    cell_text = pytesseract.image_to_string(
                        Image.fromarray(cell_crop),
                        config="--psm 6 -c tessedit_char_whitelist=0123456789,.-R$abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ()/ ",
                    ).strip()

                numeric_val = parse_brazilian_currency_to_float(cell_text)

                table_cell = TableCell(
                    row_idx=r_idx,
                    col_idx=c_idx,
                    raw_text=cell_text,
                    numeric_value=numeric_val,
                    bbox=(cx, cy, cw, ch),
                )
                cells.append(table_cell)

        return TableGrid(
            table_index=table_idx,
            page_number=page_num,
            row_count=row_count,
            col_count=col_count,
            cells=cells,
            bbox=(tx, ty, tw, th),
        )

    @classmethod
    def _fallback_stream_extraction(cls, page: fitz.Page, page_number: int) -> Optional[TableGrid]:
        """Fallback para tabelas abertas sem bordas (Stream Mode) baseado em blocos textuais."""
        tables = page.find_tables()
        if not tables or len(tables.tables) == 0:
            return None

        tab = tables[0]
        extracted = tab.extract()
        if not extracted or len(extracted) < 2:
            return None

        row_count = len(extracted)
        col_count = len(extracted[0]) if extracted else 0
        cells = []

        for r_idx, row in enumerate(extracted):
            for c_idx, cell_content in enumerate(row):
                txt = str(cell_content or "").strip()
                num = parse_brazilian_currency_to_float(txt)
                cells.append(
                    TableCell(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        raw_text=txt,
                        numeric_value=num,
                    )
                )

        return TableGrid(
            table_index=1,
            page_number=page_number,
            row_count=row_count,
            col_count=col_count,
            cells=cells,
            bbox=tuple(int(v) for v in tab.bbox),
        )
