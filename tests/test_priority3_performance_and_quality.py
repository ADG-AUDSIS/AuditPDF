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
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pymupdf as fitz
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPixmap

from src.config.constants import resolve_mmproj_path
from src.core.memory_governor import MemoryGovernor
from src.engines.model_discovery import find_matching_mmproj
from src.engines.ocr.text_layer import _FONT_RESOLUTION_CACHE, _resolve_cached_ocr_font
from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.table_extractor import TableExtractor
from src.ui.components.a4_viewer import A4DocumentViewer, _A4OverlayCanvas
from src.ui.components.page_grid import PageGridWorkspace
from src.ui.theme import DARK_DESIGN_TOKENS, DESIGN_TOKENS, get_theme_stylesheet


def test_pdf_structural_image_to_pdf_cache_avoids_reconversion(tmp_path):
    """Abrir a mesma imagem múltiplas vezes reutiliza os bytes PDF em cache LRU."""
    img_path = tmp_path / "scan_cached.png"
    Image.new("RGB", (200, 300), color=(240, 240, 240)).save(img_path)

    with PDFStructuralEngine._IMAGE_PDF_CACHE_LOCK:
        PDFStructuralEngine._IMAGE_PDF_CACHE.clear()

    b1 = PDFStructuralEngine._image_to_pdf_bytes(img_path)
    with patch.object(
        PDFStructuralEngine,
        "_build_pdf_bytes_with_pillow",
        side_effect=AssertionError("Não deve reconverter imagem já em cache"),
    ):
        b2 = PDFStructuralEngine._image_to_pdf_bytes(img_path)
    assert b1 == b2
    assert len(b1) > 0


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


def test_table_extractor_single_pass_roi_ocr_avoids_per_cell_subprocesses(tmp_path):
    """Tabela rasterizada executa image_to_data 1x na ROI da tabela sem disparar image_to_string por célula."""
    # Desenha grade 3x2 limpa em imagem branca (sem camada de texto nativa no PDF)
    img = np.full((300, 400), 255, dtype=np.uint8)
    for y in (20, 100, 180, 260):
        cv2.line(img, (20, y), (380, y), 0, 2)
    for x in (20, 200, 380):
        cv2.line(img, (x, 20), (x, 260), 0, 2)

    img_bytes = cv2.imencode(".png", img)[1].tobytes()
    pdf_path = tmp_path / "scanned_table.pdf"
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(page.rect, stream=img_bytes)
    doc.save(str(pdf_path))
    doc.close()

    # Fake image_to_data retornando palavras posicionadas dentro das 6 células da ROI (pad=12)
    # A ROI da tabela começa em ~(20, 20) na imagem renderizada; calculamos posições relativas
    def fake_image_to_data(pil_img, **kwargs):
        w, h = pil_img.size
        # 3 linhas x 2 colunas dentro da área útil (descontando pad=12)
        inner_w = w - 24
        inner_h = h - 24
        entries = [
            ("Item", 12 + int(inner_w * 0.15), 12 + int(inner_h * 0.12), 1),
            ("Valor", 12 + int(inner_w * 0.65), 12 + int(inner_h * 0.12), 1),
            ("Servico", 12 + int(inner_w * 0.15), 12 + int(inner_h * 0.48), 2),
            ("1.500,00", 12 + int(inner_w * 0.65), 12 + int(inner_h * 0.48), 2),
            ("Material", 12 + int(inner_w * 0.15), 12 + int(inner_h * 0.82), 3),
            ("500,00", 12 + int(inner_w * 0.65), 12 + int(inner_h * 0.82), 3),
        ]
        return {
            "text": [e[0] for e in entries],
            "left": [e[1] for e in entries],
            "top": [e[2] for e in entries],
            "width": [40] * len(entries),
            "height": [14] * len(entries),
            "block_num": [1] * len(entries),
            "line_num": [e[3] for e in entries],
        }

    with patch("src.engines.table_extractor.pytesseract.image_to_data", side_effect=fake_image_to_data) as mock_data, \
         patch("src.engines.table_extractor.pytesseract.image_to_string", side_effect=AssertionError("Não deve chamar image_to_string por célula!")):
        with fitz.open(str(pdf_path)) as d:
            grids = TableExtractor.extract_tables(d[0], page_number=1, method="lattice")

    assert len(grids) == 1
    assert mock_data.call_count == 1
    nums = [c.numeric_value for c in grids[0].cells if c.numeric_value is not None]
    assert 1500.0 in nums
    assert 500.0 in nums


def test_theme_tokens_parity_and_clean_qss():
    """DESIGN_TOKENS e DARK_DESIGN_TOKENS têm chaves simétricas e theme.qss não contém CSS inválido para Qt."""
    assert set(DESIGN_TOKENS.keys()) == set(DARK_DESIGN_TOKENS.keys())

    qss_light = get_theme_stylesheet("light")
    qss_dark = get_theme_stylesheet("dark")
    assert qss_light and qss_dark
    for ss in (qss_light, qss_dark):
        assert "opacity:" not in ss
        assert "text-transform:" not in ss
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


def test_text_layer_font_cache_and_memory_governor_handle():
    """_resolve_cached_ocr_font reutiliza resultado em cache e MemoryGovernor reutiliza psutil.Process."""
    _FONT_RESOLUTION_CACHE.clear()
    res1 = _resolve_cached_ocr_font(None)
    res2 = _resolve_cached_ocr_font(None)
    assert res1 is res2

    assert MemoryGovernor._process is not None
    assert MemoryGovernor.get_current_rss_mb() > 0.0
