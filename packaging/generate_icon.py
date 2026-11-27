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
Gera o ícone nativo Windows multi-resolução (resources/branding/auditpdf.ico)
a partir do vetor oficial resources/branding/auditpdf_diamond.svg.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "resources" / "branding" / "auditpdf_diamond.svg"
ICO_PATH = ROOT / "resources" / "branding" / "auditpdf.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def render_svg_to_pil(svg_bytes: bytes, size: int) -> Image.Image:
    renderer = QSvgRenderer(QByteArray(svg_bytes))
    qimg = QImage(size, size, QImage.Format.Format_RGBA8888)
    qimg.fill(Qt.GlobalColor.transparent)
    painter = QPainter(qimg)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pad = size * 0.04
        renderer.render(painter, QRectF(pad, pad, size - 2 * pad, size - 2 * pad))
    finally:
        if painter.isActive():
            painter.end()
    raw = bytes(qimg.constBits())
    return Image.frombytes("RGBA", (size, size), raw)


def main() -> int:
    if not SVG_PATH.is_file():
        print(f"[ERRO] SVG não encontrado: {SVG_PATH}", file=sys.stderr)
        return 1

    app = QGuiApplication.instance() or QGuiApplication([])
    svg_bytes = SVG_PATH.read_bytes()

    base_256 = render_svg_to_pil(svg_bytes, 256)
    ICO_PATH.parent.mkdir(parents=True, exist_ok=True)
    base_256.save(
        str(ICO_PATH),
        format="ICO",
        sizes=[(s, s) for s in SIZES],
    )
    print(f"[OK] Ícone multi-resolução gerado: {ICO_PATH} ({ICO_PATH.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
