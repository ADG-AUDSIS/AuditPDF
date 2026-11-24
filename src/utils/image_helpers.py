"""
Auxiliares de conversão de imagens entre PyMuPDF, OpenCV e PySide6 (Qt6).
AuditPDF - CGM-Rio.
"""
import pymupdf as fitz
import numpy as np
import cv2
from PySide6.QtGui import QImage, QPixmap

def _ensure_rgb_pixmap(pix: fitz.Pixmap, keep_alpha: bool = True) -> fitz.Pixmap:
    """
    Normaliza pixmaps grayscale (n=1/2) ou CMYK (n=4/5) para RGB/RGBA antes de converter
    para QImage ou OpenCV, evitando falhas de reshape e distorção de canais.
    """
    color_channels = pix.n - (1 if pix.alpha else 0)
    if color_channels == 3 and (keep_alpha or not pix.alpha):
        return pix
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

def opencv_to_qpixmap(img_cv: np.ndarray) -> QPixmap:
    """Converte matriz BGR do OpenCV em QPixmap."""
    h, w, ch = img_cv.shape
    bytes_per_line = ch * w
    rgb_image = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)
    qimg = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())
