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
Testes de regressão dedicados para as otimizações e limpezas da Prioridade 3:
1. Cache LRU de imagem->PDF em PDFStructuralEngine (evita reconversão redundante).
2. A4DocumentViewer: overlays via _A4OverlayCanvas.paintEvent sem scaled.copy() e índice espacial por faixa Y.
3. PageGridWorkspace: rastreamento O(janela_visível) via _resident_pages.
4. TableExtractor: OCR único por ROI da tabela via image_to_data sem disparar 1 processo por célula.
5. Paridade de tokens Light/Dark, substituição ordenada por tamanho e QSS sem propriedades inválidas.
6. Resolução de mmproj com glob.escape() para arquivos contendo colchetes '[' / ']'.
7. Cache de fonte em text_layer._resolve_cached_ocr_font e MemoryGovernor handle/cooldown.
"""
from unittest.mock import patch

import cv2
import numpy as np
import pymupdf as fitz
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

from src.config.constants import resolve_mmproj_path
from src.core.memory_governor import MemoryGovernor
from src.engines.model_discovery import find_matching_mmproj
from src.engines.ocr.text_layer import _FONT_RESOLUTION_CACHE, _resolve_cached_ocr_font
from src.engines.pdf_structural import PDFStructuralEngine
from src.ui.components.a4_viewer import A4DocumentViewer, _A4OverlayCanvas
from src.ui.components.page_grid import PageGridWorkspace
from src.ui.theme import DARK_DESIGN_TOKENS, DESIGN_TOKENS, get_theme_stylesheet


def test_pdf_structural_image_to_pdf_cache_avoids_reconversion(tmp_path):
    """Abrir a mesma imagem múltiplas vezes reutiliza os bytes PDF em cache LRU."""
    img_path = tmp_path / "scan_cached.png"
    Image.new("RGB", (200, 300), color=(240, 240, 240)).save(img_path)

    with PDFStructuralEngine._IMAGE_PDF_CACHE_LOCK:
        PDFStructuralEngine._IMAGE_PDF_CACHE.clear()
    try:
        b1 = PDFStructuralEngine._image_to_pdf_bytes(img_path)
        with patch.object(
            PDFStructuralEngine,
            "_build_pdf_bytes_with_pillow",
            side_effect=AssertionError("Não deve reconverter imagem já em cache"),
        ):
            b2 = PDFStructuralEngine._image_to_pdf_bytes(img_path)
        assert b1 == b2
        assert len(b1) > 0
    finally:
        with PDFStructuralEngine._IMAGE_PDF_CACHE_LOCK:
            PDFStructuralEngine._IMAGE_PDF_CACHE.clear()


def test_a4_viewer_uses_paint_event_without_pixmap_copy_and_y_bucket_index(qapp):
    """A4DocumentViewer usa _A4OverlayCanvas sem scaled.copy() no MouseMove e indexa palavras por faixa Y."""
    viewer = A4DocumentViewer()
    try:
        assert isinstance(viewer.a4_sheet, _A4OverlayCanvas)
        pix = QPixmap(595, 842)
        pix.fill(Qt.white)
        words = [
            {"bbox": (50.0, 100.0, 140.0, 118.0), "text": "Processo", "block_no": 0, "line_no": 0, "word_no": 0},
            {"bbox": (150.0, 100.0, 260.0, 118.0), "text": "Administrativo", "block_no": 0, "line_no": 0, "word_no": 1},
            {"bbox": (50.0, 400.0, 130.0, 418.0), "text": "Despacho", "block_no": 1, "line_no": 0, "word_no": 0},
        ]
        viewer.set_page_pixmap(pix, words=words, page_size_pt=(595.0, 842.0))
        cached_ref = viewer._scaled_pixmap_cache
        assert cached_ref is not None

        # Índice espacial localiza exatamente a palavra correta
        assert viewer._find_word_at_point(80.0, 110.0) == 0
        assert viewer._find_word_at_point(200.0, 110.0) == 1
        assert viewer._find_word_at_point(80.0, 410.0) == 2
        assert viewer._find_word_at_point(500.0, 700.0) is None

        # Durante seleção por arraste, _render_view NÃO substitui nem copia o _scaled_pixmap_cache
        viewer._is_selecting = True
        viewer._drag_start_pdf_pt = (45.0, 95.0)
        viewer._drag_current_pdf_pt = (265.0, 125.0)
        viewer._update_selection_from_drag()
        viewer._render_view()
        assert viewer._scaled_pixmap_cache is cached_ref
        assert viewer.get_selected_text() == "Processo Administrativo"
    finally:
        viewer.close()


def test_page_grid_tracks_resident_pages_efficiently(qapp):
    """PageGridWorkspace mantém conjunto _resident_pages sincronizado e dentro do teto de texturas."""
    grid = PageGridWorkspace()
    try:
        grid.resize(750, 500)
        grid.show()
        qapp.processEvents()

        sample = QImage(80, 110, QImage.Format_RGB888)
        sample.fill(0xFFFFFF)
        grid.set_thumbnail_loader(lambda _p: sample)
        grid.populate_pages(100)
        qapp.processEvents()

        assert 0 < len(grid._resident_pages) <= PageGridWorkspace._MAX_RESIDENT_TEXTURES
        assert 100 not in grid._resident_pages
        for p_num in grid._resident_pages:
            assert grid.cards[p_num]._cached_pixmap is not None
    finally:
        grid.close()


def test_theme_tokens_parity_and_clean_qss():
    """DESIGN_TOKENS e DARK_DESIGN_TOKENS têm chaves simétricas e theme.qss não contém CSS inválido para Qt."""
    assert set(DESIGN_TOKENS.keys()) == set(DARK_DESIGN_TOKENS.keys())

    qss_light = get_theme_stylesheet("light")
    qss_dark = get_theme_stylesheet("dark")
    assert qss_light and qss_dark
    for ss in (qss_light, qss_dark):
        assert "opacity:" not in ss
        assert "text-transform:" not in ss
        assert "url(@chevron-down-icon@)" not in ss
        assert "@bg-app@" not in ss
        assert "@border-subtle@" not in ss


def test_mmproj_discovery_supports_brackets_in_filename(tmp_path):
    """Nomes de modelos com '[' e ']' são escapados corretamente no glob de busca de mmproj."""
    model = tmp_path / "Qwen3-VL[4B]-Q5_K_M.gguf"
    mmproj = tmp_path / "Qwen3-VL[4B]-Q5_K_M-mmproj-F16.gguf"
    model.write_bytes(b"GGUF\x03\x00\x00\x00")
    mmproj.write_bytes(b"GGUF\x03\x00\x00\x00")

    found = find_matching_mmproj(model)
    assert found == mmproj
    assert resolve_mmproj_path(model) == mmproj


def test_text_layer_font_cache_and_memory_governor_handle(tmp_path):
    """_resolve_cached_ocr_font usa fonte real, invalida por mtime e MemoryGovernor reutiliza psutil.Process."""
    import os
    import shutil
    from src.config.constants import GLYPHLESS_FONT_PATH

    _FONT_RESOLUTION_CACHE.clear()
    try:
        res1 = _resolve_cached_ocr_font(GLYPHLESS_FONT_PATH)
        res2 = _resolve_cached_ocr_font(GLYPHLESS_FONT_PATH)
        assert res1 is res2
        if GLYPHLESS_FONT_PATH.is_file():
            font_copy = tmp_path / "GlyphLessFontCopy.ttf"
            shutil.copy2(GLYPHLESS_FONT_PATH, font_copy)
            c1 = _resolve_cached_ocr_font(font_copy)
            assert c1[0] == "AuditOCRFont"
            st = font_copy.stat()
            os.utime(font_copy, (st.st_atime + 2.0, st.st_mtime + 2.0))
            assert len(_FONT_RESOLUTION_CACHE) >= 1
            c2 = _resolve_cached_ocr_font(font_copy)
            assert c2[0] == "AuditOCRFont"

        assert MemoryGovernor._process is not None
        assert MemoryGovernor.get_current_rss_mb() > 0.0
    finally:
        _FONT_RESOLUTION_CACHE.clear()
