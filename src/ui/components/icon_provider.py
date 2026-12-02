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
Provedor Centralizado de Ícones SVG e Assets de Identidade Visual.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Elimina emojis e renderiza vetores SVG em alta fidelidade com cache de memória (RNF03).
"""
from typing import Dict, Tuple, Optional

from PySide6.QtCore import Qt, QSize, QByteArray, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QGuiApplication
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSizePolicy

from src.config.constants import ICONS_DIR, BRANDING_DIR
from src.ui.theme import PALETA

__all__ = ["IconProvider", "BrandMark"]


_FALLBACK_DIAMOND_SVG = (
    '<svg viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">'
    f'<path d="M50 10 L90 50 L50 90 L10 50 Z" fill="{PALETA["azul"]}"/>'
    f'<path d="M10 50 L50 50 L50 90 Z" fill="{PALETA["grafite"]}"/>'
    f'<path d="M50 10 L90 50 L50 50 Z" fill="{PALETA["laranja"]}"/>'
    f'<path d="M10 50 L30 30 L50 50 Z" fill="{PALETA["verde"]}"/>'
    "</svg>"
).encode("utf-8")


def _load_diamond_svg_bytes() -> bytes:
    """Lê os bytes SVG do losango institucional ou retorna fallback embutido."""
    svg_path = BRANDING_DIR / "auditpdf_diamond.svg"
    if svg_path.exists():
        return svg_path.read_bytes()
    return _FALLBACK_DIAMOND_SVG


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

        svg_content = _load_diamond_svg_bytes()

        self._renderer = QSvgRenderer(QByteArray(svg_content))
        self._renderer.setAspectRatioMode(Qt.KeepAspectRatio)

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def minimumSizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def paintEvent(self, event) -> None:
        """Renderiza o losango centrado mantendo proporção 1:1 sem corte."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)

            side = min(self.width(), self.height())
            x = (self.width() - side) / 2.0
            y = (self.height() - side) / 2.0
            target_rect = QRectF(x, y, side, side)

            self._renderer.render(painter, target_rect)
        finally:
            if painter.isActive():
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

        if size <= 0 or QGuiApplication.instance() is None:
            return QPixmap()

        renderer = QSvgRenderer(QByteArray(svg_content.encode("utf-8")))
        px_size = int(round(size * dpr))
        pixmap = QPixmap(px_size, px_size)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            renderer.render(painter, QRectF(0, 0, px_size, px_size))
        finally:
            if painter.isActive():
                painter.end()

        pixmap.setDevicePixelRatio(dpr)
        if len(cls._pixmap_cache) >= 256:
            cls._pixmap_cache.clear()
        cls._pixmap_cache[cache_key] = pixmap
        return pixmap

    @classmethod
    def clear_cache(cls) -> None:
        """Limpa os caches internos de ícones e pixmaps."""
        cls._pixmap_cache.clear()
        cls._icon_cache.clear()

    @classmethod
    def get_icon(cls, name: str, color: Optional[str] = None, size: int = 24) -> QIcon:
        """Retorna QIcon baseado no SVG renderizado com suporte a HiDPI."""
        if size <= 0 or QGuiApplication.instance() is None:
            return QIcon()
        app = QGuiApplication.instance()
        dpr = max(1.0, float(app.devicePixelRatio())) if app else 1.0
        cache_key = (name, color or "default", size, dpr)
        if cache_key in cls._icon_cache:
            return cls._icon_cache[cache_key]

        pix = cls.get_pixmap(name, color=color, size=size)
        icon = QIcon(pix)
        if len(cls._icon_cache) >= 256:
            cls._icon_cache.clear()
        cls._icon_cache[cache_key] = icon
        return icon

    @classmethod
    def get_diamond_logo_pixmap(cls, size: int = 48) -> QPixmap:
        """Renderiza o losango institucional oficial dos wireframes em alta resolução (HiDPI)."""
        if size <= 0 or QGuiApplication.instance() is None:
            return QPixmap()
        app = QGuiApplication.instance()
        dpr = max(1.0, float(app.devicePixelRatio())) if app else 1.0
        cache_key = ("auditpdf_diamond", "brand", size, dpr)
        if cache_key in cls._pixmap_cache:
            return cls._pixmap_cache[cache_key]

        svg_content = _load_diamond_svg_bytes()

        renderer = QSvgRenderer(QByteArray(svg_content))
        px_size = int(round(size * dpr))
        pixmap = QPixmap(px_size, px_size)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            renderer.render(painter, QRectF(0, 0, px_size, px_size))
        finally:
            if painter.isActive():
                painter.end()

        pixmap.setDevicePixelRatio(dpr)
        if len(cls._pixmap_cache) >= 256:
            cls._pixmap_cache.clear()
        cls._pixmap_cache[cache_key] = pixmap
        return pixmap

    @classmethod
    def get_diamond_logo_icon(cls, size: int = 48) -> QIcon:
        """Retorna QIcon do losango para ícone de janela e botões."""
        return QIcon(cls.get_diamond_logo_pixmap(size=size))
