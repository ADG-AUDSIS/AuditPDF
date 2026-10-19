"""
Auxiliares de conversão de imagens entre PyMuPDF, OpenCV e PySide6 (Qt6).
AuditPDF - CGM-Rio.
"""
import fitz
import numpy as np
import cv2
from PySide6.QtGui import QImage, QPixmap

def pixmap_to_qimage(pix: fitz.Pixmap) -> QImage:
    """Converte fitz.Pixmap do PyMuPDF em QImage sem cópias redundantes de memória."""
    if pix.alpha:
        # Se tem canal alpha, converte para RGBA
        fmt = QImage.Format.Format_RGBA8888
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt)
    else:
        fmt = QImage.Format.Format_RGB888
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt)
    return img.copy() # Cria cópia desvinculada do buffer C do MuPDF

def pixmap_to_qpixmap(pix: fitz.Pixmap) -> QPixmap:
    """Converte fitz.Pixmap diretamente em QPixmap para renderização no Qt."""
    qimg = pixmap_to_qimage(pix)
    return QPixmap.fromImage(qimg)

def pixmap_to_opencv(pix: fitz.Pixmap) -> np.ndarray:
    """Converte fitz.Pixmap em imagem BGR do OpenCV."""
    # Garante espaço RGB
    if pix.n - pix.alpha < 3:
        # Grayscale
        img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width))
        return cv2.cvtColor(img_np, cv2.COLOR_GRAY2BGR)
    
    img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width, pix.n))
    if pix.alpha:
        return cv2.cvtColor(img_np, cv2.COLOR_RGBA2BGR)
    return cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)

def opencv_to_qpixmap(img_cv: np.ndarray) -> QPixmap:
    """Converte matriz BGR do OpenCV em QPixmap."""
    h, w, ch = img_cv.shape
    bytes_per_line = ch * w
    rgb_image = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)
    qimg = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())
