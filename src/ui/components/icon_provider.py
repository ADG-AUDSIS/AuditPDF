"""
Provedor Centralizado de Ícones SVG e Assets de Identidade Visual.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Elimina emojis e renderiza vetores SVG em alta fidelidade com cache de memória (RNF03).
"""
import os
from pathlib import Path
from typing import Dict, Tuple, Optional

from PySide6.QtCore import Qt, QSize, QByteArray, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QGuiApplication
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSizePolicy

from src.config.constants import ICONS_DIR, BRANDING_DIR

__all__ = ["IconProvider", "BrandMark"]


class BrandMark(QWidget):
    """
    Widget vetorial dedicado ao losango institucional oficial da CGM / AuditPDF.
    Renderiza diretamente via QSvgRenderer sem corte ou distorção em qualquer resolução (HiDPI).
    """

    def __init__(self, size: int = 48, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        svg_path = BRANDING_DIR / "auditpdf_diamond.svg"
        if svg_path.exists():
            svg_content = svg_path.read_bytes()
        else:
            svg_content = b"""<svg viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M50 10 L90 50 L50 90 L10 50 Z" fill="#3d5a80"/>
                <path d="M10 50 L50 50 L50 90 Z" fill="#293241"/>
                <path d="M50 10 L90 50 L50 50 Z" fill="#fc814a"/>
                <path d="M10 50 L30 30 L50 50 Z" fill="#7dcd85"/>
            </svg>"""

        self._renderer = QSvgRenderer(QByteArray(svg_content))
        self._renderer.setAspectRatioMode(Qt.KeepAspectRatio)

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def minimumSizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def paintEvent(self, event) -> None:
        """Renderiza o losango centrado mantendo proporção 1:1 sem corte."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        side = min(self.width(), self.height())
        x = (self.width() - side) / 2.0
        y = (self.height() - side) / 2.0
        target_rect = QRectF(x, y, side, side)

        self._renderer.render(painter, target_rect)
        painter.end()


class IconProvider:
    """Gerenciador com cache para renderização vetorial de ícones e brasão CGM."""
    _icon_cache: Dict[Tuple[str, str, int, float], QIcon] = {}
    _pixmap_cache: Dict[Tuple[str, str, int, float], QPixmap] = {}

    @classmethod
    def get_pixmap(cls, name: str, color: Optional[str] = None, size: int = 24) -> QPixmap:
        """Retorna QPixmap nítido para o SVG solicitado com suporte a HiDPI e cor customizável."""
        app = QGuiApplication.instance()
        dpr = max(1.0, float(app.devicePixelRatio())) if app else 1.0
        cache_key = (name, color or "default", size, dpr)
        if cache_key in cls._pixmap_cache:
            return cls._pixmap_cache[cache_key]

        # Verifica se é ícone de ferramenta/ação ou asset de branding
        svg_path = ICONS_DIR / f"{name}.svg"
        if not svg_path.exists():
            svg_path = BRANDING_DIR / f"{name}.svg"

        if not svg_path.exists():
            # Fallback seguro caso o arquivo não seja encontrado
            px_size = int(round(size * dpr))
            pix = QPixmap(px_size, px_size)
            pix.fill(Qt.transparent)
            pix.setDevicePixelRatio(dpr)
            return pix

        svg_content = svg_path.read_text(encoding="utf-8")
        if color:
            # Substitui currentColor pela cor solicitada
            svg_content = svg_content.replace('stroke="currentColor"', f'stroke="{color}"')
            svg_content = svg_content.replace("currentColor", color)

        renderer = QSvgRenderer(QByteArray(svg_content.encode("utf-8")))
        px_size = int(round(size * dpr))
        pixmap = QPixmap(px_size, px_size)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        renderer.render(painter, QRectF(0, 0, px_size, px_size))
        painter.end()

        pixmap.setDevicePixelRatio(dpr)
        cls._pixmap_cache[cache_key] = pixmap
        return pixmap

    @classmethod
    def get_icon(cls, name: str, color: Optional[str] = None, size: int = 24) -> QIcon:
        """Retorna QIcon baseado no SVG renderizado com suporte a HiDPI."""
        app = QGuiApplication.instance()
        dpr = max(1.0, float(app.devicePixelRatio())) if app else 1.0
        cache_key = (name, color or "default", size, dpr)
        if cache_key in cls._icon_cache:
            return cls._icon_cache[cache_key]

        pix = cls.get_pixmap(name, color=color, size=size)
        icon = QIcon(pix)
        cls._icon_cache[cache_key] = icon
        return icon

    @classmethod
    def get_diamond_logo_pixmap(cls, size: int = 48) -> QPixmap:
        """Renderiza o losango institucional oficial dos wireframes em alta resolução (HiDPI)."""
        app = QGuiApplication.instance()
        dpr = max(1.0, float(app.devicePixelRatio())) if app else 1.0
        cache_key = ("auditpdf_diamond", "brand", size, dpr)
        if cache_key in cls._pixmap_cache:
            return cls._pixmap_cache[cache_key]

        svg_path = BRANDING_DIR / "auditpdf_diamond.svg"
        if svg_path.exists():
            svg_content = svg_path.read_text(encoding="utf-8")
        else:
            svg_content = """<svg viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M50 10 L90 50 L50 90 L10 50 Z" fill="#3d5a80"/>
                <path d="M10 50 L50 50 L50 90 Z" fill="#293241"/>
                <path d="M50 10 L90 50 L50 50 Z" fill="#fc814a"/>
                <path d="M10 50 L30 30 L50 50 Z" fill="#7dcd85"/>
            </svg>"""

        renderer = QSvgRenderer(QByteArray(svg_content.encode("utf-8")))
        px_size = int(round(size * dpr))
        pixmap = QPixmap(px_size, px_size)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        renderer.render(painter, QRectF(0, 0, px_size, px_size))
        painter.end()

        pixmap.setDevicePixelRatio(dpr)
        cls._pixmap_cache[cache_key] = pixmap
        return pixmap

    @classmethod
    def get_diamond_logo_icon(cls, size: int = 48) -> QIcon:
        """Retorna QIcon do losango para ícone de janela e botões."""
        return QIcon(cls.get_diamond_logo_pixmap(size=size))

    @classmethod
    def create_brand_header_widget(cls, diamond_size: int = 36, font_size: int = 11, parent=None) -> QWidget:
        """
        Cria o componente visual oficial da marca:
        Losango geométrico CGM no topo com 'AuditPDF' centralizado embaixo.
        """
        w = QWidget(parent)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignCenter)

        logo_mark = BrandMark(size=diamond_size, parent=w)
        layout.addWidget(logo_mark, alignment=Qt.AlignCenter)

        text_lbl = QLabel("<b>Audit</b><span style='color: #fc814a;'>PDF</span>")
        text_lbl.setAlignment(Qt.AlignCenter)
        text_lbl.setStyleSheet(f"""
            font-family: 'Barlow Semi Condensed', sans-serif;
            font-size: {font_size}px;
            font-weight: 800;
            color: #293241;
            letter-spacing: 0.5px;
        """)
        layout.addWidget(text_lbl)

        return w
