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
Módulo de pré-processamento de imagens e retificação geométrica para OCR.
Garante estabilidade, rotação ortogonal (OSD) e deskew com cálculo e
armazenamento explícito de matrizes afins homogêneas 3x3 reversíveis.

AuditPDF - CGM-Rio.
"""
import logging
import math
import re
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pymupdf as fitz
import pytesseract
from PIL import Image

from src.config.constants import MAX_RENDER_PIXELS, configure_tesseract_runtime
from src.engines.ocr.models import BBox, OcrBlock, VlmRegion
from src.utils.image_helpers import pixmap_to_opencv

logger = logging.getLogger("AuditPDF.OCRPreprocess")

def _ensure_tesseract_cmd() -> None:
    """Sincroniza executável do Tesseract e TESSDATA_PREFIX sob demanda."""
    configure_tesseract_runtime()


_ensure_tesseract_cmd()


@dataclass
class PreparedPage:
    """
    Representação da página após renderização em alta resolução e correções geométricas.
    Armazena os buffers de imagem e as matrizes homogêneas 3x3 direta e inversa
    para permitir projetar qualquer elemento detectado de volta ao espaço da página bruta.
    """
    cv_bgr: np.ndarray  # Imagem BGR (OpenCV) após eventuais rotações e deskew
    rgb: np.ndarray  # Imagem RGB correspondente para envio a modelos de OCR/VLM
    dpi: int  # Densidade de pixels por polegada utilizada na renderização (ex: 300)
    width_px: int  # Largura da imagem pré-processada em pixels
    height_px: int  # Altura da imagem pré-processada em pixels
    osd_rotation_deg: int  # Rotação horária OSD aplicada (0, 90, 180, 270)
    deskew_angle_deg: float  # Inclinação residual retificada via Hough em graus decimais
    is_blank: bool  # Indicador se a folha foi diagnosticada como vazia/em branco
    forward_matrix: np.ndarray  # Matriz 3x3 homogênea: (x_raw, y_raw, 1) -> (x_prep, y_prep, 1)
    inverse_matrix: np.ndarray  # Matriz 3x3 homogênea inversa: (x_prep, y_prep, 1) -> (x_raw, y_raw, 1)

    @property
    def bgr(self) -> np.ndarray:
        """Alias para cv_bgr."""
        return self.cv_bgr

    def map_bbox_to_raw_pixels(self, bbox: BBox) -> tuple[float, float, float, float]:
        """
        Aplica a matriz inversa (inverse_matrix) aos 4 vértices da caixa delimitadora
        pré-processada e retorna a tupla (min_x, min_y, max_x, max_y) correspondente
        no espaço original de pixels renderizados da página (antes de OSD e deskew).
        """
        corners = [
            np.array([bbox.x0, bbox.y0, 1.0], dtype=np.float64),
            np.array([bbox.x1, bbox.y0, 1.0], dtype=np.float64),
            np.array([bbox.x1, bbox.y1, 1.0], dtype=np.float64),
            np.array([bbox.x0, bbox.y1, 1.0], dtype=np.float64),
        ]
        raw_xs: list[float] = []
        raw_ys: list[float] = []
        for c in corners:
            transformed = self.inverse_matrix @ c
            # Normalização por coordenadas homogêneas caso a terceira componente seja diferente de 1
            w_norm = transformed[2] if abs(transformed[2]) > 1e-9 else 1.0
            raw_xs.append(float(transformed[0] / w_norm))
            raw_ys.append(float(transformed[1] / w_norm))

        return (min(raw_xs), min(raw_ys), max(raw_xs), max(raw_ys))


def _to_gray(img: np.ndarray) -> np.ndarray:
    """Converte imagens BGR, BGRA ou 3D monocromáticas (H, W, 1) para matriz 2D em tons de cinza."""
    if img.ndim == 2:
        return img
    if img.ndim == 3:
        if img.shape[2] == 1:
            return img[:, :, 0]
        if img.shape[2] == 4:
            return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def detect_deskew_angle(cv_img: np.ndarray) -> float:
    """
    Detecta o ângulo de inclinação de páginas escaneadas tortas via Transformada de Hough.
    Retorna o ângulo em graus (restringe a correções entre ±0,5° e ±15°).
    """
    try:
        gray = _to_gray(cv_img)
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        edges = cv2.Canny(thresh, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 100, minLineLength=100, maxLineGap=10)

        if lines is None:
            return 0.0

        angles = []
        for line in lines:
            coords = np.asarray(line).reshape(-1)
            if coords.size < 4:
                continue
            x1, y1, x2, y2 = int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])
            if x2 == x1:
                continue
            if x2 < x1:
                x1, y1, x2, y2 = x2, y2, x1, y1
            angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if -15.0 <= angle <= 15.0:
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


def deskew_image_with_matrix(cv_img: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray]:
    """
    Rotaciona a imagem para retificar a inclinação detectada (deskew).
    Retorna uma tupla contendo a imagem corrigida e a matriz afim homogênea 3x3 correspondente.
    Se o ângulo for insignificante (< 0.5°) ou não finito, retorna a imagem inalterada e a matriz identidade.
    """
    if not math.isfinite(float(angle)) or abs(angle) < 0.5 or abs(angle) > 45.0:
        return cv_img, np.eye(3, dtype=np.float64)

    h, w = cv_img.shape[:2]
    center = (w / 2.0, h / 2.0)
    # cv2.getRotationMatrix2D aplica rotação em torno do centro geométrico
    rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    if cv_img.ndim == 2:
        border_px = np.concatenate([cv_img[0, :], cv_img[-1, :], cv_img[:, 0], cv_img[:, -1]])
        med_val = float(np.median(border_px)) if border_px.size > 0 else 255.0
        border_val: Any = med_val if med_val >= 128.0 else 255.0
    else:
        ch = cv_img.shape[2]
        top = cv_img[0, :, :].reshape(-1, ch)
        bot = cv_img[-1, :, :].reshape(-1, ch)
        lft = cv_img[:, 0, :].reshape(-1, ch)
        rgt = cv_img[:, -1, :].reshape(-1, ch)
        border_px = np.vstack([top, bot, lft, rgt])
        med_c = np.median(border_px, axis=0) if border_px.size > 0 else np.full((ch,), 255.0)
        border_val = tuple(float(v) for v in med_c) if float(np.mean(med_c)) >= 128.0 else (255.0,) * ch
    deskewed = cv2.warpAffine(
        cv_img,
        rot_mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )
    # Expande a matriz 2x3 afim do OpenCV para uma matriz homogênea 3x3
    m_3x3 = np.vstack([rot_mat, np.array([0.0, 0.0, 1.0], dtype=np.float64)])
    return deskewed, m_3x3


def detect_osd_rotation(cv_img: np.ndarray) -> int:
    """
    Detecta a rotação ortogonal necessária para orientar a página na vertical via Tesseract OSD.
    Retorna o valor em graus no sentido horário (0, 90, 180 ou 270).
    Em caso de falha, página com pouco texto ou erro interno, retorna silenciosamente 0.
    """
    try:
        if cv_img is None or cv_img.size == 0:
            return 0
        _ensure_tesseract_cmd()
        rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB) if len(cv_img.shape) == 3 else cv_img
        pil_img = Image.fromarray(rgb)
        osd_data = pytesseract.image_to_osd(pil_img, config="--psm 0", timeout=30)

        conf_match = re.search(r"Orientation confidence:\s*([0-9]+(?:\.[0-9]+)?)", osd_data)
        if conf_match and float(conf_match.group(1)) < 2.0:
            return 0

        # Procura o campo Rotate: <graus> no retorno do OSD
        match = re.search(r"Rotate:\s*(\d+)", osd_data)
        if match:
            rot = int(match.group(1)) % 360
            if rot in (90, 180, 270):
                return rot
        return 0
    except Exception as e:
        logger.debug(f"OSD não identificou orientação confiável: {e}")
        return 0


def rotate_orthogonal_with_matrix(cv_img: np.ndarray, cw_degrees: int) -> tuple[np.ndarray, np.ndarray]:
    """
    Rotaciona a imagem ortogonalmente em 0, 90, 180 ou 270 graus no sentido horário.
    Retorna uma tupla contendo:
    - Imagem rotacionada (np.ndarray).
    - Matriz homogênea 3x3 direta (forward_matrix) que mapeia (x, y, 1) da imagem original
      para (x', y', 1) na imagem rotacionada.
    Garante matematicamente que np.linalg.inv(forward_matrix) @ forward_matrix == np.eye(3).
    """
    deg = cw_degrees % 360
    h, w = cv_img.shape[:2]

    if deg == 0:
        return cv_img.copy(), np.eye(3, dtype=np.float64)

    if deg == 90:
        rotated = cv2.rotate(cv_img, cv2.ROTATE_90_CLOCKWISE)
        # Ao girar 90° CW, nova largura é h e nova altura é w.
        # Coordenadas contínuas: x' = h - y, y' = x
        m_fwd = np.array([
            [0.0, -1.0, float(h)],
            [1.0,  0.0,      0.0],
            [0.0,  0.0,      1.0]
        ], dtype=np.float64)
        return rotated, m_fwd

    if deg == 180:
        rotated = cv2.rotate(cv_img, cv2.ROTATE_180)
        # Ao girar 180°, dimensões permanecem (w, h).
        # Coordenadas contínuas: x' = w - x, y' = h - y
        m_fwd = np.array([
            [-1.0,  0.0, float(w)],
            [ 0.0, -1.0, float(h)],
            [ 0.0,  0.0,      1.0]
        ], dtype=np.float64)
        return rotated, m_fwd

    if deg == 270:
        rotated = cv2.rotate(cv_img, cv2.ROTATE_90_COUNTERCLOCKWISE)
        # Ao girar 270° CW (90° CCW), nova largura é h e nova altura é w.
        # Coordenadas contínuas: x' = y, y' = w - x
        m_fwd = np.array([
            [ 0.0, 1.0,      0.0],
            [-1.0, 0.0, float(w)],
            [ 0.0, 0.0,      1.0]
        ], dtype=np.float64)
        return rotated, m_fwd

    raise ValueError(f"Ângulo de rotação ortogonal inválido: {cw_degrees}. Esperado 0, 90, 180 ou 270.")


def is_blank_page(cv_img: np.ndarray, std_threshold: float = 6.0) -> bool:
    """
    Identifica páginas em branco ou com ruídos insignificantes.
    Inspeciona componentes conexos de tinta escura na área útil (descartando bordas de scanner)
    para evitar falsos positivos em despachos curtos ou assinaturas esparsas.
    """
    if cv_img is None or cv_img.size == 0:
        return True
    gray = _to_gray(cv_img)
    h, w = gray.shape[:2]
    if h > 40 and w > 40:
        my = max(1, int(h * 0.03))
        mx = max(1, int(w * 0.03))
        inner = gray[my : h - my, mx : w - mx]
    else:
        inner = gray

    std_inner = float(np.std(inner))
    if std_inner < 1.5:
        # Folha perfeitamente uniforme (toda branca ou toda escura/preta sem conteúdo textual)
        return True

    # Detecta pixels de tinta escura usando limiar Otsu limitado (ou fallback < 200)
    try:
        otsu_val, _ = cv2.threshold(inner, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        eff_thresh = min(float(otsu_val), 200.0) if otsu_val > 0 else 185.0
    except Exception:
        eff_thresh = 185.0
    ink_mask = (inner < eff_thresh).astype(np.uint8)
    ink_count = int(np.count_nonzero(ink_mask))
    ink_ratio = float(ink_count) / float(max(1, inner.size))
    if ink_count >= 120 and ink_ratio <= 0.85:
        num_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(ink_mask, connectivity=8)
        sig_ink = int(sum(int(stats[i, cv2.CC_STAT_AREA]) for i in range(1, num_labels) if stats[i, cv2.CC_STAT_AREA] >= 12))
        if sig_ink >= 120:
            return False

    if std_inner < std_threshold:
        return True
    white_ratio = float(np.sum(inner > 245) / float(inner.size))
    return bool(white_ratio > 0.992)


def has_meaningful_ink(crop_bgr: np.ndarray, min_ink_ratio: float = 0.01) -> tuple[bool, float]:
    """
    Avalia se um recorte de imagem contém conteúdo gráfico/textual significativo (tinta).
    Converte para escala de cinza, aplica binarização inversa de Otsu e mede a proporção
    de pixels de tinta escura em relação à área total do recorte.
    Retorna uma tupla (has_ink: bool, ink_ratio: float).
    """
    if crop_bgr is None or crop_bgr.size == 0:
        return (False, 0.0)

    gray = _to_gray(crop_bgr)

    # Exige contraste mínimo para evitar classificar fundos uniformes ou blocos escuros lisos como tinta
    contrast = float(np.max(gray)) - float(np.min(gray))
    if float(np.std(gray)) < 2.0 or contrast < 25.0:
        return (False, 0.0)

    # Otsu com teto máximo para não classificar papel branco sombreado como tinta
    otsu_val, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    eff_thresh = min(float(otsu_val), 185.0) if otsu_val > 0 else 185.0
    ink_pixels = int(np.count_nonzero(gray < eff_thresh))
    total_pixels = int(gray.size)

    if total_pixels == 0:
        return (False, 0.0)

    ink_ratio = float(ink_pixels / total_pixels)
    if ink_ratio > 0.85:
        return (False, ink_ratio)
    return (ink_ratio >= min_ink_ratio, ink_ratio)


def clamp_safe_dpi(
    page_rect: fitz.Rect,
    requested_dpi: int,
    max_pixels: int = MAX_RENDER_PIXELS,
) -> int:
    """
    Limita proporcionalmente o DPI de renderização para evitar estouro de RAM
    (PDF Decompression Bomb / páginas fora de escala), mantendo mínimo de 72 DPI.
    """
    dpi = max(72, int(requested_dpi))
    w_pt = abs(float(page_rect.width))
    h_pt = abs(float(page_rect.height))
    if w_pt <= 0.0 or h_pt <= 0.0 or max_pixels <= 0:
        return dpi

    est_pixels = (w_pt / 72.0 * dpi) * (h_pt / 72.0 * dpi)
    if est_pixels > max_pixels:
        scale = math.sqrt(float(max_pixels) / est_pixels)
        safe_dpi = max(1, int(dpi * scale + 1e-9))
        logger.warning(
            f"Página fora de escala ({w_pt:.0f}x{h_pt:.0f} pt a {dpi} DPI ≈ {est_pixels:,.0f} px > "
            f"{max_pixels:,} px). Reduzindo DPI efetivo para {safe_dpi}."
        )
        return safe_dpi
    return dpi


def prepare_page(
    page: fitz.Page,
    dpi: int = 300,
    auto_deskew: bool = True,
    enable_osd: bool = True
) -> PreparedPage:
    """
    Renderiza uma página do documento PDF para análise com alta fidelidade (300 DPI por padrão),
    sem alterar a estrutura do documento original.
    Aplica sequencialmente detecção de página em branco, orientação ortogonal (OSD)
    e retificação de inclinação (deskew), mantendo as matrizes de transformação afim
    para mapeamento reverso exato de coordenadas.
    """
    effective_dpi = clamp_safe_dpi(page.rect, dpi)

    # Renderização da prancha do PDF para bitmap rasterizado sem transparência
    pix = page.get_pixmap(dpi=effective_dpi, alpha=False)
    cv_bgr = pixmap_to_opencv(pix)
    del pix

    # Identificação rápida de folha em branco
    if is_blank_page(cv_bgr):
        rgb = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2RGB)
        h, w = cv_bgr.shape[:2]
        identity = np.eye(3, dtype=np.float64)
        return PreparedPage(
            cv_bgr=cv_bgr,
            rgb=rgb,
            dpi=effective_dpi,
            width_px=w,
            height_px=h,
            osd_rotation_deg=0,
            deskew_angle_deg=0.0,
            is_blank=True,
            forward_matrix=identity,
            inverse_matrix=identity,
        )

    # Processamento geométrico da página ativa
    curr_bgr = cv_bgr
    m_osd = np.eye(3, dtype=np.float64)
    osd_deg = 0

    if enable_osd:
        osd_deg = detect_osd_rotation(curr_bgr)
        if osd_deg in (90, 180, 270):
            curr_bgr, m_osd = rotate_orthogonal_with_matrix(curr_bgr, osd_deg)

    m_deskew = np.eye(3, dtype=np.float64)
    deskew_deg = 0.0

    if auto_deskew:
        deskew_deg = detect_deskew_angle(curr_bgr)
        if abs(deskew_deg) >= 0.5:
            curr_bgr, m_deskew = deskew_image_with_matrix(curr_bgr, deskew_deg)

    # Composição matricial homogênea: p_prep = M_deskew @ (M_osd @ p_raw)
    forward_matrix = m_deskew @ m_osd
    inverse_matrix = np.linalg.inv(forward_matrix)

    rgb = cv2.cvtColor(curr_bgr, cv2.COLOR_BGR2RGB)
    h, w = curr_bgr.shape[:2]

    return PreparedPage(
        cv_bgr=curr_bgr,
        rgb=rgb,
        dpi=effective_dpi,
        width_px=w,
        height_px=h,
        osd_rotation_deg=osd_deg,
        deskew_angle_deg=deskew_deg,
        is_blank=False,
        forward_matrix=forward_matrix,
        inverse_matrix=inverse_matrix,
    )


def detect_unmapped_ink_regions(
    page_bgr: np.ndarray,
    blocks: list[OcrBlock],
    dpi: int = 300,
) -> list[VlmRegion]:
    """
    Detecta regiões de tinta física (manuscritos, anotações e rubricas) ignoradas
    ou fragmentadas pelo Tesseract, escalonando parâmetros pelo DPI efetivo e filtrando
    elementos gráficos densos não-textuais.
    """
    if page_bgr is None or not isinstance(page_bgr, np.ndarray) or page_bgr.size == 0:
        return []

    h, w = page_bgr.shape[:2]
    if h < 50 or w < 50:
        return []

    dpi_scale = max(0.25, min(2.0, float(dpi) / 300.0))
    dil_w = max(14, int(round(95 * dpi_scale)))
    dil_h = max(10, int(round(60 * dpi_scale)))
    min_ink_px = max(80, int(round(650 * (dpi_scale ** 2))))
    pad_px = max(4, int(round(18 * dpi_scale)))

    try:
        # Conversão para escala de cinza
        gray = _to_gray(page_bgr)

        # 1. Binarização Otsu invertida limitada a min(otsu_val, 185)
        otsu_val, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        effective_thresh = min(float(otsu_val), 185.0) if otsu_val > 0 else 185.0
        _, binary_ink = cv2.threshold(gray, effective_thresh, 255, cv2.THRESH_BINARY_INV)

        # 2. Remoção morfológica de linhas horizontais e verticais longas de tabelas/molduras
        k_w = max(20, w // 30)
        k_h = max(20, h // 40)
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_w, 1))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, k_h))

        lines_h = cv2.morphologyEx(binary_ink, cv2.MORPH_OPEN, h_kernel)
        lines_v = cv2.morphologyEx(binary_ink, cv2.MORPH_OPEN, v_kernel)
        table_lines = cv2.bitwise_or(lines_h, lines_v)
        ink_no_lines = cv2.bitwise_and(binary_ink, cv2.bitwise_not(table_lines))

        # 3. Mascaramento apenas de blocos impressos estritamente estáveis (evita que fragmentos
        # espúrios do Tesseract abram buracos e dividam parágrafos manuscritos ao meio)
        trusted_mask = np.zeros((h, w), dtype=np.uint8)
        for b in blocks or []:
            b_words = getattr(b, "words", [])
            mean_conf = float(getattr(b, "mean_confidence", 0.0))
            low_ratio = (
                float(b.low_confidence_word_ratio(65.0))
                if hasattr(b, "low_confidence_word_ratio")
                else 0.0
            )
            if mean_conf >= 82.0 and len(b_words) >= 2 and low_ratio <= 0.15:
                bx0 = max(0, min(w, int(np.floor(b.bbox.x0))))
                by0 = max(0, min(h, int(np.floor(b.bbox.y0))))
                bx1 = max(0, min(w, int(np.ceil(b.bbox.x1))))
                by1 = max(0, min(h, int(np.ceil(b.bbox.y1))))
                if bx1 > bx0 and by1 > by0:
                    trusted_mask[by0:by1, bx0:bx1] = 255

            if mean_conf >= 75.0:
                for word in b_words:
                    w_conf = float(getattr(word, "confidence", 0.0))
                    w_txt = str(getattr(word, "text", "") or "").strip()
                    if w_conf >= 88.0 and len(w_txt) >= 3:
                        wx0 = max(0, min(w, int(np.floor(word.bbox.x0))))
                        wy0 = max(0, min(h, int(np.floor(word.bbox.y0))))
                        wx1 = max(0, min(w, int(np.ceil(word.bbox.x1))))
                        wy1 = max(0, min(h, int(np.ceil(word.bbox.y1))))
                        if wx1 > wx0 and wy1 > wy0:
                            trusted_mask[wy0:wy1, wx0:wx1] = 255

        unmapped_ink = cv2.bitwise_and(ink_no_lines, cv2.bitwise_not(trusted_mask))

        # 4. Dilatação morfológica proporcional ao DPI
        dilate_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (dil_w, dil_h))
        dilated_ink = cv2.dilate(unmapped_ink, dilate_kernel, iterations=1)

        # 5. Componentes conexos
        num_labels, labels_im, stats, _ = cv2.connectedComponentsWithStats(dilated_ink, connectivity=8)

        candidate_regions: list[VlmRegion] = []
        for lbl_idx in range(1, num_labels):
            cx = int(stats[lbl_idx, cv2.CC_STAT_LEFT])
            cy = int(stats[lbl_idx, cv2.CC_STAT_TOP])
            cw = int(stats[lbl_idx, cv2.CC_STAT_WIDTH])
            ch = int(stats[lbl_idx, cv2.CC_STAT_HEIGHT])
            c_area = cw * ch

            if c_area <= 0:
                continue

            comp_mask = (labels_im[cy : cy + ch, cx : cx + cw] == lbl_idx)
            crop_unmapped = unmapped_ink[cy : cy + ch, cx : cx + cw]
            ink_y, ink_x = np.where((crop_unmapped > 0) & comp_mask)
            ink_pixels = int(len(ink_y))

            # Filtro 1: Área mínima de tinta escalonada pelo DPI
            if ink_pixels < min_ink_px:
                continue

            # Calcula caixa ajustada da tinta real antes da medição de cobertura/densidade
            tx0 = cx + int(np.min(ink_x))
            ty0 = cy + int(np.min(ink_y))
            tx1 = min(w, cx + int(np.max(ink_x)) + 1)
            ty1 = min(h, cy + int(np.max(ink_y)) + 1)
            tight_w = max(1, tx1 - tx0)
            tight_h = max(1, ty1 - ty0)
            tight_area = tight_w * tight_h

            # Filtro 2: Densidade de tinta na caixa dilatada e rejeição de blocos pretos maciços
            density = float(ink_pixels) / float(c_area)
            tight_density = float(ink_pixels) / float(tight_area)
            if not (0.010 <= density <= 0.78) or tight_density > 0.72:
                continue

            # Filtro 3: Cobertura por blocos confiáveis medida sobre a caixa ajustada (não dilatada)
            tight_trusted = trusted_mask[ty0:ty1, tx0:tx1]
            trusted_cov = float(np.count_nonzero(tight_trusted)) / float(tight_area)
            if trusted_cov >= 0.45:
                continue

            # Filtro 4: Rejeita apenas blocos gráficos maciços/sólidos (preservando cursiva contínua e carimbos)
            tight_crop = crop_unmapped[(ty0 - cy) : (ty1 - cy), (tx0 - cx) : (tx1 - cx)]
            if tight_crop.size > 0 and tight_density > 0.55:
                aspect = float(tight_w) / float(tight_h)
                n_raw, _l_raw, raw_stats, _ = cv2.connectedComponentsWithStats(
                    (tight_crop > 0).astype(np.uint8), connectivity=8
                )
                if n_raw > 1:
                    max_raw_area = int(np.max(raw_stats[1:, cv2.CC_STAT_AREA]))
                    if (
                        0.70 <= aspect <= 1.40
                        and ink_pixels >= max(1500, min_ink_px * 2)
                        and (float(max_raw_area) / float(tight_area)) > 0.55
                    ):
                        continue

            real_x0 = max(0.0, float(tx0 - pad_px))
            real_y0 = max(0.0, float(ty0 - pad_px))
            real_x1 = min(float(w), float(tx1 + pad_px))
            real_y1 = min(float(h), float(ty1 + pad_px))

            if (real_x1 - real_x0) >= 5.0 and (real_y1 - real_y0) >= 5.0:
                region = VlmRegion(
                    bbox=BBox(x0=real_x0, y0=real_y0, x1=real_x1, y1=real_y1),
                    label="manuscrito",
                    raw_bbox_norm=(
                        (real_x0 / w) * 1000.0,
                        (real_y0 / h) * 1000.0,
                        (real_x1 / w) * 1000.0,
                        (real_y1 / h) * 1000.0,
                    ),
                )
                candidate_regions.append(region)

        return candidate_regions

    except Exception as exc:
        logger.warning(f"Falha na detecção morfológica de tinta não mapeada: {exc}")
        return []


def compute_page_ink_bbox(page_bgr: np.ndarray, dpi: int = 300) -> BBox:
    """
    Calcula a caixa delimitadora global da tinta útil da página (descartando ruídos de borda
    de scanner, linhas marginais espúrias e manchas isoladas), para posicionamento espacial
    fiel quando a página inteira é transcrita diretamente pelo VLM.
    """
    if page_bgr is None or not isinstance(page_bgr, np.ndarray) or page_bgr.size == 0:
        return BBox(x0=0.0, y0=0.0, x1=100.0, y1=100.0)

    h, w = page_bgr.shape[:2]
    mx = max(2, int(round(w * 0.025))) if w > 60 else (max(2, int(round(w * 0.02))) if w > 40 else 0)
    my = max(2, int(round(h * 0.025))) if h > 60 else (max(2, int(round(h * 0.02))) if h > 40 else 0)

    try:
        gray = _to_gray(page_bgr)
        inner = gray[my : h - my, mx : w - mx]
        if inner.size > 0:
            inner_h, inner_w = inner.shape[:2]
            otsu_val, _ = cv2.threshold(inner, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            eff_thresh = min(float(otsu_val), 190.0) if otsu_val > 0 else 185.0
            ink_mask = (inner < eff_thresh).astype(np.uint8)

            dpi_scale = max(0.25, min(2.0, float(dpi) / 300.0))
            min_comp_area = max(6, int(round(16.0 * (dpi_scale ** 2))))
            max_border_thick = max(6, int(round(8.0 * dpi_scale)))

            num_labels, _lbls, stats, _ = cv2.connectedComponentsWithStats(ink_mask, connectivity=8)
            valid_boxes: list[tuple[int, int, int, int]] = []
            for idx in range(1, num_labels):
                cx = int(stats[idx, cv2.CC_STAT_LEFT])
                cy = int(stats[idx, cv2.CC_STAT_TOP])
                cw = int(stats[idx, cv2.CC_STAT_WIDTH])
                ch = int(stats[idx, cv2.CC_STAT_HEIGHT])
                area = int(stats[idx, cv2.CC_STAT_AREA])
                if area < min_comp_area:
                    continue
                # Ignora traços de borda de scanner quase de ponta a ponta rentes às extremidades
                is_edge_h = cw >= int(inner_w * 0.90) and ch <= max_border_thick and (cy <= max_border_thick or (cy + ch) >= inner_h - max_border_thick)
                is_edge_v = ch >= int(inner_h * 0.90) and cw <= max_border_thick and (cx <= max_border_thick or (cx + cw) >= inner_w - max_border_thick)
                if is_edge_h or is_edge_v:
                    continue
                valid_boxes.append((cx, cy, cx + cw, cy + ch))

            pad = max(4.0, round(10.0 * dpi_scale))
            if valid_boxes:
                x0 = max(0.0, float(mx + min(b[0] for b in valid_boxes)) - pad)
                y0 = max(0.0, float(my + min(b[1] for b in valid_boxes)) - pad)
                x1 = min(float(w), float(mx + max(b[2] for b in valid_boxes)) + pad)
                y1 = min(float(h), float(my + max(b[3] for b in valid_boxes)) + pad)
                if (x1 - x0) >= 20.0 and (y1 - y0) >= 20.0:
                    return BBox(x0=x0, y0=y0, x1=x1, y1=y1)

            ys, xs = np.where(ink_mask > 0)
            if len(ys) >= 50:
                x0 = max(0.0, float(mx + int(np.min(xs))) - pad)
                y0 = max(0.0, float(my + int(np.min(ys))) - pad)
                x1 = min(float(w), float(mx + int(np.max(xs)) + 1) + pad)
                y1 = min(float(h), float(my + int(np.max(ys)) + 1) + pad)
                if (x1 - x0) >= 20.0 and (y1 - y0) >= 20.0:
                    return BBox(x0=x0, y0=y0, x1=x1, y1=y1)
    except Exception:
        pass

    fallback_mx = float(max(0, min(w // 20, 40)))
    fallback_my = float(max(0, min(h // 20, 40)))
    return BBox(
        x0=fallback_mx,
        y0=fallback_my,
        x1=max(fallback_mx + 10.0, float(w) - fallback_mx),
        y1=max(fallback_my + 10.0, float(h) - fallback_my),
    )
