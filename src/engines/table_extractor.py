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
import pymupdf as fitz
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

    @staticmethod
    def _find_tables_compat(page: fitz.Page, strategy: str = "lines", refine: bool = True):
        """Invoca page.find_tables com compatibilidade para PyMuPDF 2.0 e mocks."""
        try:
            return page.find_tables(strategy=strategy, use_layout=False, refine=refine)
        except TypeError:
            try:
                return page.find_tables(strategy=strategy)
            except TypeError:
                return page.find_tables()

    @staticmethod
    def _is_valid_table_structure(
        rows_text: List[List[str]],
        bbox: Tuple[float, float, float, float],
        page_rect: fitz.Rect,
        is_stream: bool = False,
    ) -> bool:
        """
        Filtra falsos positivos (texto corrido, cabeçalhos, molduras de página).
        Garante que apenas tabelas estruturadas reais sejam aceitas.
        """
        row_count = len(rows_text)
        col_count = max((len(r) for r in rows_text), default=0)
        if row_count < 2 or col_count < 2:
            return False

        non_empty = [c.strip() for row in rows_text for c in row if c and str(c).strip()]
        total_slots = max(1, row_count * col_count)
        if len(non_empty) < 4 or (len(non_empty) / float(total_slots)) < 0.30:
            return False

        lengths = [len(c) for c in non_empty]
        avg_len = sum(lengths) / float(len(lengths))
        max_len = max(lengths)
        sorted_lens = sorted(lengths)
        median_len = sorted_lens[len(sorted_lens) // 2]

        bx0, by0, bx1, by1 = bbox
        bbox_area = max(0.0, float(bx1 - bx0)) * max(0.0, float(by1 - by0))
        page_area = max(1.0, float(page_rect.width) * float(page_rect.height))

        # Rejeita moldura de página contendo apenas 1-2 colunas de texto corrido longo
        if col_count <= 2 and bbox_area > 0.78 * page_area and avg_len > 90.0:
            return False

        if col_count <= 2 and row_count <= 3 and avg_len > 180.0:
            return False

        if is_stream:
            if avg_len > 110.0 or max_len > 260:
                return False
            # Verifica quantas colunas possuem conteúdo em ao menos 2 linhas
            active_cols = 0
            for c_idx in range(col_count):
                filled_in_col = sum(
                    1 for r in rows_text if c_idx < len(r) and str(r[c_idx] or "").strip()
                )
                if filled_in_col >= 2:
                    active_cols += 1
            if active_cols < 2:
                return False

            has_tabular_token = any(
                parse_brazilian_currency_to_float(c) is not None
                or any(ch.isdigit() for ch in c)
                for c in non_empty
            )
            if not has_tabular_token and median_len > 45:
                return False

        return True

    @classmethod
    def _grid_from_pymupdf_table(
        cls,
        tab: Any,
        page: fitz.Page,
        table_idx: int,
        page_number: int,
        is_stream: bool = False,
        merge_spans: bool = True,
        convert_float: bool = True,
    ) -> Optional[TableGrid]:
        """Constrói um TableGrid validado a partir de um objeto Table do PyMuPDF."""
        placements = getattr(tab, "placements", None)
        if placements and isinstance(placements, list):
            # Constrói matriz ocupada respeitando colspan/rowspan reais do PyMuPDF 2.0
            occupied = set()
            col_count = 0
            row_count = len(placements)
            rows_text: List[List[str]] = [[] for _ in range(row_count)]
            cells: List[TableCell] = []

            for r_idx, p_row in enumerate(placements):
                c_idx = 0
                for sc in p_row:
                    while (r_idx, c_idx) in occupied:
                        c_idx += 1
                    cs = max(1, int(getattr(sc, "colspan", 1) or 1)) if merge_spans else 1
                    rs = max(1, int(getattr(sc, "rowspan", 1) or 1)) if merge_spans else 1
                    for dr in range(rs):
                        for dc in range(cs):
                            occupied.add((r_idx + dr, c_idx + dc))
                    col_count = max(col_count, c_idx + cs)

                    raw_txt = str(getattr(sc, "text", "") or "").strip()
                    sc_bbox = getattr(sc, "bbox", None)
                    if not raw_txt and sc_bbox is not None:
                        raw_txt = page.get_text("text", clip=fitz.Rect(sc_bbox)).strip()

                    while len(rows_text[r_idx]) <= c_idx:
                        rows_text[r_idx].append("")
                    rows_text[r_idx][c_idx] = raw_txt

                    num_val = parse_brazilian_currency_to_float(raw_txt) if convert_float else None
                    bbox_int = tuple(int(round(v)) for v in sc_bbox) if sc_bbox else (0, 0, 0, 0)
                    cells.append(
                        TableCell(
                            row_idx=r_idx,
                            col_idx=c_idx,
                            rowspan=rs,
                            colspan=cs,
                            raw_text=raw_txt,
                            numeric_value=num_val,
                            bbox=bbox_int,
                        )
                    )
                    c_idx += cs

            tab_bbox = tuple(float(v) for v in getattr(tab, "bbox", (0, 0, 0, 0)))
            if not cls._is_valid_table_structure(rows_text, tab_bbox, page.rect, is_stream=is_stream):
                return None

            return TableGrid(
                table_index=table_idx,
                page_number=page_number,
                row_count=row_count,
                col_count=col_count,
                cells=cells,
                bbox=tuple(int(round(v)) for v in tab_bbox),
            )

        # Fallback para tabelas sem `placements`
        extracted = tab.extract()
        if not extracted or len(extracted) < 2:
            return None

        rows_text = [[str(c or "").strip() for c in row] for row in extracted]
        tab_bbox = tuple(float(v) for v in getattr(tab, "bbox", (0, 0, 0, 0)))
        if not cls._is_valid_table_structure(rows_text, tab_bbox, page.rect, is_stream=is_stream):
            return None

        row_count = len(rows_text)
        col_count = max((len(r) for r in rows_text), default=0)
        cells: List[TableCell] = []
        for r_idx, row in enumerate(rows_text):
            for c_idx, txt in enumerate(row):
                num = parse_brazilian_currency_to_float(txt) if convert_float else None
                cells.append(
                    TableCell(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        raw_text=txt,
                        numeric_value=num,
                    )
                )

        return TableGrid(
            table_index=table_idx,
            page_number=page_number,
            row_count=row_count,
            col_count=col_count,
            cells=cells,
            bbox=tuple(int(round(v)) for v in tab_bbox),
        )

    @classmethod
    def detect_lattice_tables(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        dpi: int = 200,
        merge_spans: bool = True,
        convert_float: bool = True,
    ) -> List[TableGrid]:
        """
        Detecção Lattice (grades fechadas com bordas):
        1. Tenta extração vetorial nativa via PyMuPDF (`strategy="lines"` + `refine=True`).
        2. Se a página for digitalizada/rasterizada (sem caminhos vetoriais), usa
           segmentação morfológica OpenCV com clusterização de grade e cálculo de spans.
        Nunca faz fallback silencioso para modo Stream quando nenhuma tabela com bordas existe.
        """
        valid_tables: List[TableGrid] = []

        # 1. Tentativa vetorial nativa (rápida e imune a ruído de rasterização)
        try:
            has_text_layer = len(page.get_text("text").strip()) > 0
            if has_text_layer:
                tf = cls._find_tables_compat(page, strategy="lines", refine=True)
                tabs = getattr(tf, "tables", None) or []
                for idx, tab in enumerate(tabs, start=1):
                    grid = cls._grid_from_pymupdf_table(
                        tab,
                        page=page,
                        table_idx=idx,
                        page_number=page_number,
                        is_stream=False,
                        merge_spans=merge_spans,
                        convert_float=convert_float,
                    )
                    if grid:
                        valid_tables.append(grid)
                if valid_tables:
                    return valid_tables
        except Exception as exc_vec:
            logger.debug(f"Detecção vetorial Lattice falhou na folha {page_number}: {exc_vec}")

        # 2. Segmentação morfológica OpenCV para páginas digitalizadas / imagens
        from src.engines.ocr.preprocess import clamp_safe_dpi

        safe_dpi = clamp_safe_dpi(page.rect, dpi)
        pix = page.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
        scale_x = float(page.rect.width) / float(max(1, pix.width))
        scale_y = float(page.rect.height) / float(max(1, pix.height))
        cv_img = pixmap_to_opencv(pix)
        del pix
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # Binarização adaptativa inversa (C positivo garante que fundos uniformes permaneçam pretos)
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 5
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
        table_idx = 0

        for cnt in contours:
            tx, ty, tw, th = cv2.boundingRect(cnt)
            # Filtra retângulos com área significativa (evita ruídos menores que 180x90px)
            if tw > 180 and th > 90:
                grid = cls._process_table_cells(
                    gray,
                    table_mask,
                    tx,
                    ty,
                    tw,
                    th,
                    table_idx + 1,
                    page_number,
                    page,
                    safe_dpi,
                    merge_spans=merge_spans,
                    convert_float=convert_float,
                    scale_x=scale_x,
                    scale_y=scale_y,
                )
                if grid and grid.row_count > 1 and grid.col_count > 1:
                    table_idx += 1
                    grid.table_index = table_idx
                    valid_tables.append(grid)

        return valid_tables

    @classmethod
    def extract_tables(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        method: str = "lattice",
        dpi: int = 200,
        merge_spans: bool = True,
        convert_float: bool = True,
    ) -> List[TableGrid]:
        """Extrai tabelas contábeis segundo o método selecionado ('lattice' ou 'stream')."""
        if method == "stream":
            return cls._extract_stream_tables(
                page,
                page_number,
                dpi=dpi,
                merge_spans=merge_spans,
                convert_float=convert_float,
            )
        return cls.detect_lattice_tables(
            page,
            page_number=page_number,
            dpi=dpi,
            merge_spans=merge_spans,
            convert_float=convert_float,
        )

    @staticmethod
    def _cluster_coords(values: List[int], tolerance: int = 10) -> List[int]:
        """Agrupa coordenadas próximas (bordas de grade) em linhas/colunas únicas."""
        if not values:
            return []
        sorted_vals = sorted(values)
        clusters: List[List[int]] = [[sorted_vals[0]]]
        for v in sorted_vals[1:]:
            if v - clusters[-1][-1] <= tolerance:
                clusters[-1].append(v)
            else:
                clusters.append([v])
        return [int(round(sum(c) / len(c))) for c in clusters]

    @staticmethod
    def _deduplicate_cell_boxes(boxes: List[Tuple[int, int, int, int]]) -> List[Tuple[int, int, int, int]]:
        """Remove contornos duplicados de borda dupla/interna gerados por RETR_TREE."""
        # Ordena do maior para o menor para avaliar contenção e IoU
        sorted_boxes = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)
        kept: List[Tuple[int, int, int, int]] = []
        for cand in sorted_boxes:
            cx, cy, cw, ch = cand
            cand_area = float(cw * ch)
            is_dup = False
            for existing in kept:
                ex, ey, ew, eh = existing
                ix0 = max(cx, ex)
                iy0 = max(cy, ey)
                ix1 = min(cx + cw, ex + ew)
                iy1 = min(cy + ch, ey + eh)
                if ix1 > ix0 and iy1 > iy0:
                    inter = float((ix1 - ix0) * (iy1 - iy0))
                    union = cand_area + float(ew * eh) - inter
                    if union > 0 and (inter / union) >= 0.72:
                        is_dup = True
                        break
            if not is_dup:
                kept.append(cand)
        return kept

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
        merge_spans: bool = True,
        convert_float: bool = True,
        scale_x: Optional[float] = None,
        scale_y: Optional[float] = None,
    ) -> Optional[TableGrid]:
        """Recorta as células individuais dentro do retângulo da tabela e detecta spans."""
        roi_mask = table_mask[ty : ty + th, tx : tx + tw]
        cell_contours, _ = cv2.findContours(roi_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

        raw_cells: List[Tuple[int, int, int, int]] = []
        for c in cell_contours:
            cx, cy, cw, ch = cv2.boundingRect(c)
            # Ignora o contorno externo total da tabela
            if cw >= tw - 5 and ch >= th - 5:
                continue
            if cw > 20 and ch > 12:
                raw_cells.append((tx + cx, ty + cy, cw, ch))

        raw_cells = cls._deduplicate_cell_boxes(raw_cells)
        if len(raw_cells) < 4:
            return None

        # Clusteriza divisores de coluna (X) e linha (Y) para detectar spans reais
        x_coords = [x for (x, _y, cw, _ch) in raw_cells] + [x + cw for (x, _y, cw, _ch) in raw_cells]
        y_coords = [y for (_x, y, _cw, ch) in raw_cells] + [y + ch for (_x, y, _cw, ch) in raw_cells]
        x_lines = cls._cluster_coords(x_coords, tolerance=10)
        y_lines = cls._cluster_coords(y_coords, tolerance=10)

        col_count = max(1, len(x_lines) - 1)
        row_count = max(1, len(y_lines) - 1)
        if row_count < 2 or col_count < 2:
            return None

        sx = float(scale_x) if scale_x is not None else (72.0 / dpi)
        sy = float(scale_y) if scale_y is not None else (72.0 / dpi)
        page_x0 = float(page.rect.x0)
        page_y0 = float(page.rect.y0)
        cells: List[TableCell] = []
        rows_text: List[List[str]] = [["" for _ in range(col_count)] for _ in range(row_count)]

        def _nearest_line_idx(val: int, lines: List[int]) -> int:
            return min(range(len(lines)), key=lambda i: abs(lines[i] - val))

        occupied = set()
        raw_cells.sort(key=lambda r: (r[1], r[0]))
        roi_ocr_words: Optional[List[Tuple[float, float, int, int, str]]] = None

        for cx, cy, cw, ch in raw_cells:
            c_start = min(col_count - 1, _nearest_line_idx(cx, x_lines))
            c_end = max(c_start + 1, min(col_count, _nearest_line_idx(cx + cw, x_lines)))
            r_start = min(row_count - 1, _nearest_line_idx(cy, y_lines))
            r_end = max(r_start + 1, min(row_count, _nearest_line_idx(cy + ch, y_lines)))

            if (r_start, c_start) in occupied:
                continue

            colspan = (c_end - c_start) if merge_spans else 1
            rowspan = (r_end - r_start) if merge_spans else 1
            for dr in range(rowspan):
                for dc in range(colspan):
                    occupied.add((r_start + dr, c_start + dc))

            pdf_rect = fitz.Rect(
                page_x0 + cx * sx,
                page_y0 + cy * sy,
                page_x0 + (cx + cw) * sx,
                page_y0 + (cy + ch) * sy,
            )
            cell_text = page.get_text("text", clip=pdf_rect).strip()

            if not cell_text:
                # OCR único na ROI completa da tabela (evita 1-2 subprocessos Tesseract por célula)
                if roi_ocr_words is None:
                    roi_ocr_words = cls._ocr_table_roi_words(gray_img, roi_mask, tx, ty, tw, th)
                matched_words = [
                    (ln, lx, txt)
                    for (wcx, wcy, ln, lx, txt) in roi_ocr_words
                    if cx <= wcx <= (cx + cw) and cy <= wcy <= (cy + ch)
                ]
                if matched_words:
                    matched_words.sort(key=lambda item: (item[0], item[1]))
                    cell_text = " ".join(item[2] for item in matched_words).strip()
                else:
                    cell_crop = gray_img[cy : cy + ch, cx : cx + cw]
                    # Só dispara fallback por célula se o interior realmente apresentar tinta
                    pad_in = min(4, max(1, min(ch, cw) // 10))
                    inner = (
                        cell_crop[pad_in : ch - pad_in, pad_in : cw - pad_in]
                        if ch > 2 * pad_in + 4 and cw > 2 * pad_in + 4
                        else cell_crop
                    )
                    if inner.size > 0 and float(np.std(inner)) >= 6.0:
                        cell_text = cls._ocr_cell_crop(cell_crop)

            rows_text[r_start][c_start] = cell_text
            numeric_val = parse_brazilian_currency_to_float(cell_text) if convert_float else None

            cells.append(
                TableCell(
                    row_idx=r_start,
                    col_idx=c_start,
                    rowspan=rowspan,
                    colspan=colspan,
                    raw_text=cell_text,
                    numeric_value=numeric_val,
                    bbox=(cx, cy, cw, ch),
                )
            )

        img_h, img_w = gray_img.shape[:2]
        pdf_bbox = (
            page_x0 + tx * sx,
            page_y0 + ty * sy,
            page_x0 + (tx + tw) * sx,
            page_y0 + (ty + th) * sy,
        )
        # Rejeita moldura de página contendo texto corrido longo
        if not cls._is_valid_table_structure(rows_text, pdf_bbox, page.rect, is_stream=False):
            return None

        return TableGrid(
            table_index=table_idx,
            page_number=page_num,
            row_count=row_count,
            col_count=col_count,
            cells=cells,
            bbox=(tx, ty, tw, th),
        )

    @staticmethod
    def _ocr_table_roi_words(
        gray_img: np.ndarray,
        roi_mask: np.ndarray,
        tx: int,
        ty: int,
        tw: int,
        th: int,
    ) -> List[Tuple[float, float, int, int, str]]:
        """
        Executa uma única passada de `pytesseract.image_to_data` sobre toda a ROI da tabela
        (apagando previamente as linhas da grade para evitar artefatos '|'), retornando
        palavras com centro geométrico em coordenadas da página: (cx, cy, line_num, left, text).
        """
        roi_gray = gray_img[ty : ty + th, tx : tx + tw]
        if roi_gray.size == 0 or th < 10 or tw < 10:
            return []
        try:
            cleaned = roi_gray.copy()
            bg_val = int(np.median(cleaned))
            if roi_mask.shape[:2] == cleaned.shape[:2]:
                line_mask = cv2.dilate(roi_mask, np.ones((3, 3), np.uint8), iterations=1)
                cleaned[line_mask > 0] = bg_val

            pad = 12
            padded = cv2.copyMakeBorder(cleaned, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=bg_val)
            try:
                data = pytesseract.image_to_data(
                    Image.fromarray(padded),
                    lang="por",
                    config="--psm 6",
                    output_type=pytesseract.Output.DICT,
                )
            except Exception:
                data = pytesseract.image_to_data(
                    Image.fromarray(padded),
                    config="--psm 6",
                    output_type=pytesseract.Output.DICT,
                )

            words: List[Tuple[float, float, int, int, str]] = []
            texts = data.get("text") or []
            for i, raw_tok in enumerate(texts):
                tok = str(raw_tok or "").strip()
                if not tok or tok in ("|", "||", "___"):
                    continue
                left = int(data["left"][i]) - pad
                top = int(data["top"][i]) - pad
                w_px = int(data["width"][i])
                h_px = int(data["height"][i])
                if w_px <= 0 or h_px <= 0:
                    continue
                wcx = float(tx + left + w_px / 2.0)
                wcy = float(ty + top + h_px / 2.0)
                line_num = int(data.get("block_num", [0] * len(texts))[i]) * 1000 + int(
                    data.get("line_num", [0] * len(texts))[i]
                )
                words.append((wcx, wcy, line_num, tx + left, tok))
            return words
        except Exception as exc_roi:
            logger.debug(f"OCR único por tabela falhou, usando fallback por célula: {exc_roi}")
            return []

    @staticmethod
    def _run_tesseract_str(img_arr: np.ndarray, psm: int = 6) -> str:
        """Executa Tesseract em uma imagem pré-processada com fallback de idioma."""
        cfg = f"--psm {psm}"
        try:
            return pytesseract.image_to_string(
                Image.fromarray(img_arr),
                lang="por",
                config=cfg,
            ).strip()
        except Exception:
            return pytesseract.image_to_string(
                Image.fromarray(img_arr),
                config=cfg,
            ).strip()

    @classmethod
    def _ocr_cell_crop(cls, cell_crop: np.ndarray) -> str:
        """
        Prepara recorte de célula para OCR (inset de borda, upscale linear,
        padding replicado) evitando ruído de linhas da grade e perda de tokens curtos.
        """
        if cell_crop.size == 0:
            return ""
        ch, cw = cell_crop.shape[:2]
        if ch < 4 or cw < 4:
            return ""

        pad_in = min(4, max(1, min(ch, cw) // 10))
        if ch > 2 * pad_in + 4 and cw > 2 * pad_in + 4:
            crop = cell_crop[pad_in : ch - pad_in, pad_in : cw - pad_in]
        else:
            crop = cell_crop

        if float(np.std(crop)) < 3.0:
            return ""

        if crop.shape[0] < 160 or crop.shape[1] < 320:
            crop = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)

        bg_val = int(np.median(crop))
        padded = cv2.copyMakeBorder(crop, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=bg_val)

        text = cls._run_tesseract_str(padded, psm=6)
        if not text:
            text = cls._run_tesseract_str(padded, psm=7)
        return text

    @classmethod
    def _extract_stream_tables_from_ocr(
        cls,
        page: fitz.Page,
        page_number: int,
        dpi: int = 200,
        convert_float: bool = True,
    ) -> List[TableGrid]:
        """
        Fallback para modo Stream em páginas digitalizadas/rasterizadas sem camada de texto:
        agrupa palavras do Tesseract por linha visual e colunas separadas por lacunas horizontais.
        """
        from src.engines.ocr.preprocess import clamp_safe_dpi

        safe_dpi = clamp_safe_dpi(page.rect, dpi)
        pix = page.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
        scale_x = float(page.rect.width) / float(max(1, pix.width))
        scale_y = float(page.rect.height) / float(max(1, pix.height))
        cv_img = pixmap_to_opencv(pix)
        del pix
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
        _, page_w = gray.shape[:2]

        # Remove linhas longas de grade/caixas antes do OCR global para evitar artefatos '|'
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 5
        )
        scale = max(20, page_w // 40)
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (scale, 1))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, scale))
        h_lines = cv2.dilate(cv2.erode(binary, h_kernel, iterations=2), h_kernel, iterations=2)
        v_lines = cv2.dilate(cv2.erode(binary, v_kernel, iterations=2), v_kernel, iterations=2)
        line_mask = cv2.dilate(cv2.add(h_lines, v_lines), np.ones((3, 3), np.uint8), iterations=1)
        ocr_gray = gray.copy()
        ocr_gray[line_mask > 0] = int(np.median(gray))

        try:
            data = pytesseract.image_to_data(
                Image.fromarray(ocr_gray),
                lang="por",
                config="--psm 6",
                output_type=pytesseract.Output.DICT,
            )
        except Exception:
            data = pytesseract.image_to_data(
                Image.fromarray(ocr_gray),
                config="--psm 6",
                output_type=pytesseract.Output.DICT,
            )

        words = []
        n_items = len(data.get("text", []))
        for i in range(n_items):
            txt = str(data["text"][i] or "").strip()
            if not txt:
                continue
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                conf = 0.0
            if conf < 0 or (conf < 35.0 and len(txt) <= 2):
                continue
            x = int(data["left"][i])
            y = int(data["top"][i])
            w = int(data["width"][i])
            h = int(data["height"][i])
            if w > 0 and h > 0:
                words.append((x, y, w, h, txt, conf))

        if len(words) < 4:
            return []

        heights = sorted(w[3] for w in words)
        median_h = max(8, heights[len(heights) // 2])
        y_tol = max(6, int(median_h * 0.65))

        # Agrupa palavras em linhas visuais por coordenada vertical central
        words_sorted = sorted(words, key=lambda item: (item[1] + item[3] / 2.0, item[0]))
        visual_rows: List[List[Tuple[int, int, int, int, str, float]]] = []
        row_centers: List[float] = []
        for wd in words_sorted:
            cy = wd[1] + wd[3] / 2.0
            if not visual_rows or abs(cy - row_centers[-1]) > y_tol:
                visual_rows.append([wd])
                row_centers.append(cy)
            else:
                visual_rows[-1].append(wd)
                row_centers[-1] = sum(item[1] + item[3] / 2.0 for item in visual_rows[-1]) / len(visual_rows[-1])

        # Segmenta cada linha em segmentos de célula quando houver lacuna horizontal larga
        col_gap_thresh = max(18, int(median_h * 1.4))
        row_segments: List[List[Tuple[int, int, int, int, str, float]]] = []
        for r_words in visual_rows:
            r_sorted = sorted(r_words, key=lambda item: item[0])
            segs: List[Tuple[int, int, int, int, str, float]] = []
            cur_x0, cur_y0, cur_w, cur_h, cur_txt, cur_conf = r_sorted[0]
            cur_x1 = cur_x0 + cur_w
            cur_y1 = cur_y0 + cur_h
            conf_sum = cur_conf
            conf_cnt = 1
            for nx, ny, nw, nh, ntxt, nconf in r_sorted[1:]:
                if (nx - cur_x1) <= col_gap_thresh:
                    cur_x1 = max(cur_x1, nx + nw)
                    cur_y0 = min(cur_y0, ny)
                    cur_y1 = max(cur_y1, ny + nh)
                    cur_txt = f"{cur_txt} {ntxt}"
                    conf_sum += nconf
                    conf_cnt += 1
                else:
                    segs.append((cur_x0, cur_y0, cur_x1, cur_y1, cur_txt, conf_sum / conf_cnt))
                    cur_x0, cur_y0, cur_x1, cur_y1, cur_txt = nx, ny, nx + nw, ny + nh, ntxt
                    conf_sum, conf_cnt = nconf, 1
            segs.append((cur_x0, cur_y0, cur_x1, cur_y1, cur_txt, conf_sum / conf_cnt))
            row_segments.append(segs)

        # Agrupa sequências contíguas de linhas com >= 2 segmentos (candidatas a tabela aberta)
        blocks: List[List[List[Tuple[int, int, int, int, str, float]]]] = []
        cur_block: List[List[Tuple[int, int, int, int, str, float]]] = []
        for segs in row_segments:
            if len(segs) >= 2:
                cur_block.append(segs)
            else:
                if len(cur_block) >= 2:
                    blocks.append(cur_block)
                cur_block = []
        if len(cur_block) >= 2:
            blocks.append(cur_block)

        valid_grids: List[TableGrid] = []

        for block in blocks:
            seg_confs = [s[5] for segs in block for s in segs]
            if seg_confs and (sum(seg_confs) / len(seg_confs)) < 60.0:
                continue

            # Funde intervalos horizontais de todos os segmentos para definir colunas
            intervals = sorted((s[0], s[2]) for segs in block for s in segs)
            col_ranges: List[List[int]] = []
            for x0, x1 in intervals:
                if not col_ranges or x0 > col_ranges[-1][1] + 4:
                    col_ranges.append([x0, x1])
                else:
                    col_ranges[-1][1] = max(col_ranges[-1][1], x1)

            col_count = len(col_ranges)
            row_count = len(block)
            if col_count < 2 or row_count < 2:
                continue

            # Evita falsos positivos de cabeçalho + carimbo lateral separados por grande vazio
            if col_count == 2 and row_count <= 3:
                inter_col_gap = col_ranges[1][0] - col_ranges[0][1]
                if inter_col_gap > int(page_w * 0.25):
                    continue

            rows_text: List[List[str]] = [["" for _ in range(col_count)] for _ in range(row_count)]
            cells: List[TableCell] = []

            bx0 = min(s[0] for segs in block for s in segs)
            by0 = min(s[1] for segs in block for s in segs)
            bx1 = max(s[2] for segs in block for s in segs)
            by1 = max(s[3] for segs in block for s in segs)

            for r_idx, segs in enumerate(block):
                for sx0, sy0, sx1, sy1, stxt, _sconf in segs:
                    sc_mid = (sx0 + sx1) / 2.0
                    c_idx = min(
                        range(col_count),
                        key=lambda ci: 0.0
                        if col_ranges[ci][0] <= sc_mid <= col_ranges[ci][1]
                        else min(abs(sc_mid - col_ranges[ci][0]), abs(sc_mid - col_ranges[ci][1])),
                    )
                    if rows_text[r_idx][c_idx]:
                        rows_text[r_idx][c_idx] = f"{rows_text[r_idx][c_idx]} {stxt}".strip()
                    else:
                        rows_text[r_idx][c_idx] = stxt.strip()

            # Em tabelas OCR de apenas 2 colunas, exige ao menos uma coluna numérica consistente
            if col_count == 2:
                has_numeric_col = any(
                    sum(1 for r in rows_text if parse_brazilian_currency_to_float(r[ci]) is not None) >= 2
                    for ci in range(col_count)
                )
                if not has_numeric_col:
                    continue

            page_x0 = float(page.rect.x0)
            page_y0 = float(page.rect.y0)
            pdf_bbox = (
                page_x0 + bx0 * scale_x,
                page_y0 + by0 * scale_y,
                page_x0 + bx1 * scale_x,
                page_y0 + by1 * scale_y,
            )
            if not cls._is_valid_table_structure(rows_text, pdf_bbox, page.rect, is_stream=True):
                continue

            for r_idx in range(row_count):
                for c_idx in range(col_count):
                    txt = rows_text[r_idx][c_idx]
                    num_val = parse_brazilian_currency_to_float(txt) if convert_float else None
                    cells.append(
                        TableCell(
                            row_idx=r_idx,
                            col_idx=c_idx,
                            raw_text=txt,
                            numeric_value=num_val,
                        )
                    )

            valid_grids.append(
                TableGrid(
                    table_index=len(valid_grids) + 1,
                    page_number=page_number,
                    row_count=row_count,
                    col_count=col_count,
                    cells=cells,
                    bbox=(bx0, by0, bx1 - bx0, by1 - by0),
                )
            )

        return valid_grids

    @classmethod
    def _extract_stream_tables(
        cls,
        page: fitz.Page,
        page_number: int,
        dpi: int = 200,
        merge_spans: bool = True,
        convert_float: bool = True,
    ) -> List[TableGrid]:
        """Extrai todas as tabelas abertas válidas (Stream Mode) rejeitando texto corrido."""
        valid_grids: List[TableGrid] = []
        for strat in ("text", "lines"):
            try:
                tables = cls._find_tables_compat(page, strategy=strat, refine=True)
            except Exception:
                continue
            tab_list = getattr(tables, "tables", None) or []
            for tab in tab_list:
                grid = cls._grid_from_pymupdf_table(
                    tab,
                    page=page,
                    table_idx=len(valid_grids) + 1,
                    page_number=page_number,
                    is_stream=True,
                    merge_spans=merge_spans,
                    convert_float=convert_float,
                )
                if grid:
                    valid_grids.append(grid)
            if valid_grids:
                break

        if not valid_grids and len(page.get_text("text").strip()) == 0:
            try:
                valid_grids = cls._extract_stream_tables_from_ocr(
                    page,
                    page_number=page_number,
                    dpi=dpi,
                    convert_float=convert_float,
                )
            except Exception as exc_ocr_stream:
                logger.debug(f"Fallback Stream via OCR falhou na folha {page_number}: {exc_ocr_stream}")

        return valid_grids

    @classmethod
    def _fallback_stream_extraction(cls, page: fitz.Page, page_number: int) -> Optional[TableGrid]:
        """Fallback de compatibilidade para tabelas abertas sem bordas (Stream Mode)."""
        grids = cls._extract_stream_tables(page, page_number)
        return grids[0] if grids else None
