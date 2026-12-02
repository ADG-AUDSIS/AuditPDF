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
Auxiliares de conversão de imagens entre PyMuPDF, OpenCV e PySide6 (Qt6).
AuditPDF - CGM-Rio.
"""
import cv2
import numpy as np
import pymupdf as fitz
from PySide6.QtGui import QImage, QPixmap


def _ensure_rgb_pixmap(pix: fitz.Pixmap, keep_alpha: bool = True) -> fitz.Pixmap:
    """
    Normaliza pixmaps grayscale (n=1/2) ou CMYK (n=4/5) para RGB/RGBA antes de converter
    para QImage ou OpenCV, evitando falhas de reshape e distorção de canais.
    """
    if pix.colorspace is None:
        raise ValueError("Pixmap sem colorspace definido (máscara alpha isolada).")
    color_channels = pix.n - (1 if pix.alpha else 0)
    if color_channels == 3:
        if keep_alpha or not pix.alpha:
            return pix
        return fitz.Pixmap(pix, 0)
    rgb_pix = fitz.Pixmap(fitz.csRGB, pix)
    if not keep_alpha and rgb_pix.alpha:
        rgb_pix = fitz.Pixmap(rgb_pix, 0)
    return rgb_pix


def pixmap_to_qimage(pix: fitz.Pixmap) -> QImage:
    """Converte fitz.Pixmap (RGB, RGBA, Grayscale ou CMYK) em QImage de forma segura."""
    norm_pix = _ensure_rgb_pixmap(pix, keep_alpha=True)
    if norm_pix.alpha:
        fmt = QImage.Format.Format_RGBA8888
    else:
        fmt = QImage.Format.Format_RGB888
    img = QImage(norm_pix.samples, norm_pix.width, norm_pix.height, norm_pix.stride, fmt)
    return img.copy()  # Cria cópia desvinculada do buffer C do MuPDF


def pixmap_to_qpixmap(pix: fitz.Pixmap) -> QPixmap:
    """Converte fitz.Pixmap diretamente em QPixmap para renderização no Qt."""
    qimg = pixmap_to_qimage(pix)
    return QPixmap.fromImage(qimg)


def pixmap_to_opencv(pix: fitz.Pixmap) -> np.ndarray:
    """Converte fitz.Pixmap (Grayscale, Gray+Alpha, RGB, RGBA ou CMYK) em imagem BGR do OpenCV."""
    if pix.n == 1 and not pix.alpha:
        img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width))
        return cv2.cvtColor(img_np, cv2.COLOR_GRAY2BGR)
    norm_pix = _ensure_rgb_pixmap(pix, keep_alpha=False)
    img_np = np.frombuffer(norm_pix.samples, dtype=np.uint8).reshape((norm_pix.height, norm_pix.width, 3))
    return cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
