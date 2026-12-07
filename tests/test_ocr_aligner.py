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
Testes unitários para o motor de alinhamento espacial OCR Híbrido (aligner.py).
AuditPDF - CGM-Rio.
"""
import numpy as np

from src.engines.ocr.aligner import (
    _align_orphan_block,
    align_vlm_to_tesseract_block,
    layout_orphan_block_lines,
    normalize_token_for_match,
    tokenize_vlm_text,
    validate_and_align,
)
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord


class TestOcrAlignerTokenization:
    """Valida funções puras de higienização e normalização de tokens."""

    def test_normalize_token_punctuation_stripping(self):
        assert normalize_token_for_match("Prefeitura,") == "prefeitura"
        assert normalize_token_for_match("(Rio)") == "rio"
        assert normalize_token_for_match("«Processo»") == "processo"
        assert normalize_token_for_match("---") == "---"
        assert normalize_token_for_match("") == ""

    def test_tokenize_vlm_text_strips_code_blocks_and_fences(self):
        """Descarta blocos de código markdown e marcadores residuais mantendo texto útil."""
        text_with_code = "Despacho do Prefeito ```bloco de codigo``` Rio de Janeiro"
        tokens = tokenize_vlm_text(text_with_code)
        assert tokens == ["Despacho", "do", "Prefeito", "Rio", "de", "Janeiro"]

        clean_text = "Despacho do Secretário Municipal"
        assert tokenize_vlm_text(clean_text) == ["Despacho", "do", "Secretário", "Municipal"]
        assert tokenize_vlm_text("") == []


class TestOcrAlignerMatching:
    """Valida casamento difflib: equal, replace 1:1, replace N:M, insert e delete."""

    def test_equal_matching_preserves_tesseract_bbox(self):
        """Casamento 1:1 ('equal'): preserva exatamente a caixa do Tesseract."""
        w1 = OcrWord(text="Prefeitura", bbox=BBox(10.0, 20.0, 90.0, 40.0), confidence=88.0, line_index=0)
        w2 = OcrWord(text="do", bbox=BBox(95.0, 20.0, 115.0, 40.0), confidence=92.0, line_index=0)
        w3 = OcrWord(text="Rio", bbox=BBox(120.0, 20.0, 160.0, 40.0), confidence=90.0, line_index=0)

        line = OcrLine(words=[w1, w2, w3], bbox=BBox(10.0, 20.0, 160.0, 40.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10.0, 20.0, 160.0, 40.0))

        vlm_transcription = "Prefeitura do Rio"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 3

        assert [w.text for w in res_words] == ["Prefeitura", "do", "Rio"]
        assert res_words[0].bbox.as_tuple() == (10.0, 20.0, 90.0, 40.0)
        assert res_words[1].bbox.as_tuple() == (95.0, 20.0, 115.0, 40.0)
        assert res_words[2].bbox.as_tuple() == (120.0, 20.0, 160.0, 40.0)
        assert all(w.source == "vlm_aligned" for w in res_words)

    def test_replace_1_to_1_preserves_original_bbox(self):
        """Substituição 1:1 ('replace'): corrige erro 'Prefeltura' -> 'Prefeitura' mantendo a caixa original."""
        w1 = OcrWord(text="Prefeltura", bbox=BBox(10.0, 20.0, 90.0, 40.0), confidence=70.0, line_index=0)
        w2 = OcrWord(text="do", bbox=BBox(95.0, 20.0, 115.0, 40.0), confidence=95.0, line_index=0)
        w3 = OcrWord(text="Rio", bbox=BBox(120.0, 20.0, 160.0, 40.0), confidence=95.0, line_index=0)

        line = OcrLine(words=[w1, w2, w3], bbox=BBox(10.0, 20.0, 160.0, 40.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10.0, 20.0, 160.0, 40.0))

        vlm_transcription = "Prefeitura do Rio"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 3

        assert res_words[0].text == "Prefeitura"
        # Deve preservar exatamente a caixa original de 'Prefeltura'
        assert res_words[0].bbox.as_tuple() == (10.0, 20.0, 90.0, 40.0)
        assert res_words[0].source == "vlm_aligned"
        assert res_words[1].bbox.as_tuple() == (95.0, 20.0, 115.0, 40.0)
        assert res_words[2].bbox.as_tuple() == (120.0, 20.0, 160.0, 40.0)

    def test_vlm_corrects_and_expands_rio_to_rio_de_janeiro(self):
        """VLM expande 'Rio' para 'Rio de Janeiro': palavras originais mantêm bboxes e palavras extras são inseridas."""
        w1 = OcrWord(text="Prefeitura", bbox=BBox(10.0, 20.0, 90.0, 40.0), confidence=90.0, line_index=0)
        w2 = OcrWord(text="do", bbox=BBox(95.0, 20.0, 115.0, 40.0), confidence=90.0, line_index=0)
        w3 = OcrWord(text="Rio", bbox=BBox(120.0, 20.0, 160.0, 40.0), confidence=90.0, line_index=0)

        line = OcrLine(words=[w1, w2, w3], bbox=BBox(10.0, 20.0, 160.0, 40.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(10.0, 20.0, 160.0, 40.0))

        vlm_transcription = "Prefeitura do Rio de Janeiro"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 5
        assert [w.text for w in res_words] == ["Prefeitura", "do", "Rio", "de", "Janeiro"]

        # 3 primeiras palavras preservam as caixas originais do Tesseract
        assert res_words[0].bbox.as_tuple() == (10.0, 20.0, 90.0, 40.0)
        assert res_words[1].bbox.as_tuple() == (95.0, 20.0, 115.0, 40.0)
        assert res_words[2].bbox.as_tuple() == (120.0, 20.0, 160.0, 40.0)

        # Palavras inseridas possuem source='vlm_interpolated', largura mínima legível e separação sem sobreposição
        assert res_words[3].source == "vlm_interpolated"
        assert res_words[4].source == "vlm_interpolated"
        assert res_words[3].bbox.width >= 2.0
        assert res_words[4].bbox.width >= 3.0
        assert res_words[2].bbox.x0 <= res_words[3].bbox.x0
        assert res_words[3].bbox.x1 <= res_words[4].bbox.x0
        assert res_words[4].bbox.x1 <= 160.0

    def test_replace_n_to_m_redistributes_proportionally(self):
        """Substituição N:M: redistribui proporcionalmente ao tamanho dos tokens dentro dos limites [x0, x1]."""
        w1 = OcrWord(text="Proc", bbox=BBox(100.0, 50.0, 180.0, 70.0), confidence=75.0, line_index=0)
        w2 = OcrWord(text="Adm", bbox=BBox(190.0, 50.0, 300.0, 70.0), confidence=75.0, line_index=0)

        line = OcrLine(words=[w1, w2], bbox=BBox(100.0, 50.0, 300.0, 70.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(100.0, 50.0, 300.0, 70.0))

        vlm_transcription = "Processo Administrativo Municipal"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 3
        assert [w.text for w in res_words] == ["Processo", "Administrativo", "Municipal"]

        # Todas as palavras devem estar contidas no intervalo [100.0, 300.0] e sem largura zero
        for w in res_words:
            assert w.bbox.x0 >= 100.0
            assert w.bbox.x1 <= 300.0
            assert w.bbox.width > 0.0

        # Palavra mais longa ('Administrativo', 14 chars) deve ter largura maior que 'Processo' (8 chars)
        w_proc = res_words[0]
        w_adm = res_words[1]
        w_mun = res_words[2]
        assert w_adm.bbox.width > w_proc.bbox.width
        assert w_adm.bbox.width > w_mun.bbox.width

        # Ordem geométrica da esquerda para a direita
        assert w_proc.bbox.x1 <= w_adm.bbox.x0
        assert w_adm.bbox.x1 <= w_mun.bbox.x0

    def test_insert_word_interpolates_within_bounds(self):
        """Inserção ('insert'): token extra gerado pelo VLM é interpolado mantendo limites e width > 0."""
        w1 = OcrWord(text="Prefeitura", bbox=BBox(100.0, 50.0, 200.0, 70.0), confidence=90.0, line_index=0)
        w2 = OcrWord(text="Rio", bbox=BBox(250.0, 50.0, 300.0, 70.0), confidence=90.0, line_index=0)

        line = OcrLine(words=[w1, w2], bbox=BBox(100.0, 50.0, 300.0, 70.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(100.0, 50.0, 300.0, 70.0))

        vlm_transcription = "Prefeitura do Rio"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 3
        assert [w.text for w in res_words] == ["Prefeitura", "do", "Rio"]

        w_do = res_words[1]
        assert w_do.text == "do"
        assert w_do.source == "vlm_interpolated"
        assert w_do.bbox.width > 0.0
        assert w_do.bbox.x0 >= 200.0
        assert w_do.bbox.x1 <= 250.0

    def test_delete_discards_noise_tokens(self):
        """Exclusão ('delete'): descarta tokens espúrios do Tesseract não confirmados pelo VLM."""
        w1 = OcrWord(text="Prefeitura", bbox=BBox(100.0, 50.0, 180.0, 70.0), confidence=90.0, line_index=0)
        w_noise = OcrWord(text="||||", bbox=BBox(185.0, 50.0, 200.0, 70.0), confidence=25.0, line_index=0)
        w2 = OcrWord(text="do", bbox=BBox(205.0, 50.0, 225.0, 70.0), confidence=90.0, line_index=0)
        w3 = OcrWord(text="Rio", bbox=BBox(230.0, 50.0, 280.0, 70.0), confidence=90.0, line_index=0)

        line = OcrLine(words=[w1, w_noise, w2, w3], bbox=BBox(100.0, 50.0, 280.0, 70.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=BBox(100.0, 50.0, 280.0, 70.0))

        vlm_transcription = "Prefeitura do Rio"
        result_lines = align_vlm_to_tesseract_block(block, vlm_transcription)

        assert len(result_lines) == 1
        res_words = result_lines[0].words
        assert len(res_words) == 3
        assert [w.text for w in res_words] == ["Prefeitura", "do", "Rio"]
        assert all(w.text != "||||" for w in res_words)


class TestOcrAlignerOrphanBlocks:
    """Valida estruturação de blocos órfãos (manuscritos, carimbos sem Tesseract)."""

    def test_layout_orphan_block_lines_with_synthetic_crop(self):
        """Detecta faixas de tinta e cria OcrLines com source='vlm_orphan' dentro do BBox."""
        block_box = BBox(100.0, 200.0, 500.0, 320.0)
        vlm_text = "Despacho favorável\nEm 27/10/2026"

        # Crop sintético branco de 120x400 com duas faixas pretas horizontais
        crop = np.full((120, 400, 3), 255, dtype=np.uint8)
        crop[20:40, 50:350] = 0   # Primeira linha de texto
        crop[70:90, 50:350] = 0   # Segunda linha de texto

        lines = layout_orphan_block_lines(block_box, vlm_text, crop_bgr=crop)

        assert len(lines) == 2
        assert lines[0].text == "Despacho favorável"
        assert lines[1].text == "Em 27/10/2026"

        all_words = [w for ln in lines for w in ln.words]
        assert len(all_words) == 4
        for w in all_words:
            assert w.source == "vlm_orphan"
            assert w.bbox.width > 0.0
            assert w.bbox.x0 >= block_box.x0
            assert w.bbox.x1 <= block_box.x1
            assert w.bbox.y0 >= block_box.y0
            assert w.bbox.y1 <= block_box.y1

        # A primeira linha deve estar geometricamente acima da segunda
        assert lines[0].bbox.y1 <= lines[1].bbox.y0

    def test_layout_orphan_block_lines_uniform_fallback(self):
        """Quando crop_bgr é None, particiona uniformemente a altura do BBox."""
        block_box = BBox(100.0, 200.0, 500.0, 320.0)
        vlm_text = "Linha Um\nLinha Dois"

        lines = layout_orphan_block_lines(block_box, vlm_text, crop_bgr=None)

        assert len(lines) == 2
        assert lines[0].text == "Linha Um"
        assert lines[1].text == "Linha Dois"
        for ln in lines:
            assert ln.bbox.x0 == 100.0
            assert ln.bbox.x1 == 500.0
            assert all(w.source == "vlm_orphan" for w in ln.words)

    def test_align_vlm_delegates_to_orphan_when_block_has_no_words(self):
        """align_vlm_to_tesseract_block delega para layout_orphan_block_lines se words=[]"""
        block_box = BBox(50.0, 50.0, 400.0, 150.0)
        block = OcrBlock(block_id=1, lines=[], bbox=block_box, is_orphan=True)

        lines = align_vlm_to_tesseract_block(block, "Anotação manuscrita\nAssinatura do fiscal")
        assert len(lines) == 2
        assert all(w.source == "vlm_orphan" for ln in lines for w in ln.words)

    def test_align_vlm_empty_text_returns_original_lines(self):
        """Se o VLM retornar texto vazio, preserva as linhas originais do Tesseract."""
        w = OcrWord(text="Original", bbox=BBox(10.0, 10.0, 80.0, 30.0), confidence=95.0)
        orig_line = OcrLine(words=[w], bbox=BBox(10.0, 10.0, 80.0, 30.0))
        block = OcrBlock(block_id=1, lines=[orig_line], bbox=BBox(10.0, 10.0, 80.0, 30.0))

        result_lines = align_vlm_to_tesseract_block(block, "")
        assert len(result_lines) == 1
        assert result_lines[0].words[0].text == "Original"

    def test_align_orphan_block_supports_up_to_35_lines(self):
        """_align_orphan_block suporta blocos extensos (12 e 45 linhas) sem truncamento artificial."""
        block_box = BBox(50.0, 50.0, 500.0, 800.0)
        lines_12 = "\n".join(f"Linha de despacho numero {i}" for i in range(1, 13))
        lines = _align_orphan_block(block_box, lines_12)
        assert len(lines) == 12
        assert lines[0].words[0].text == "Linha"
        assert lines[11].words[-1].text == "12"

        lines_45_text = "\n".join(f"Item {i:02d} conforme parecer" for i in range(1, 46))
        lines_45 = _align_orphan_block(block_box, lines_45_text)
        assert len(lines_45) == 45
        assert lines_45[0].words[1].text == "01"
        assert lines_45[-1].words[1].text == "45"

    def test_align_orphan_block_word_height_clamping(self):
        """Em caixas muito altas, altura individual das palavras é limitada a 90.0 px centralizada."""
        # Caixa de 300 px de altura para uma única linha
        block_box = BBox(50.0, 100.0, 400.0, 400.0)
        lines = _align_orphan_block(block_box, "PalavraGrande")
        assert len(lines) == 1
        word = lines[0].words[0]
        assert word.bbox.height <= 90.0
        # Centralizado na faixa da linha (faixa y0=100 a y1=400, centro em 250)
        line_mid = (100.0 + 400.0) / 2.0
        word_mid = (word.bbox.y0 + word.bbox.y1) / 2.0
        assert abs(word_mid - line_mid) <= 1.0

    def test_validate_and_align_handwritten_low_confidence_bypasses_length_ratio(self):
        """validate_and_align aceita bloco manuscrito de baixa confiança evitando descarte por length_ratio."""
        w_noise = OcrWord(text="||", bbox=BBox(10.0, 10.0, 30.0, 20.0), confidence=35.0)
        line_noise = OcrLine(words=[w_noise], bbox=BBox(10.0, 10.0, 30.0, 20.0))
        block = OcrBlock(
            block_id=5,
            lines=[line_noise],
            bbox=BBox(10.0, 10.0, 500.0, 300.0),
            label="manuscrito",
            is_orphan=False,
        )
        # Transcrição longa (length_ratio seria > 20 se avaliado contra "||")
        vlm_text = "Certifico que o processo administrativo foi despachado e deferido pelo auditor competente."
        accepted, lines, decision = validate_and_align(block, vlm_text)
        assert accepted is True
        assert decision == "accepted_orphan"
        assert len(lines) >= 1
        assert any("despachado" in [w.text for w in ln.words] for ln in lines)

    def test_align_orphan_block_partitions_dense_paragraphs_in_tall_box(self):
        """_align_orphan_block particiona parágrafos longos quando a caixa é alta para manter proporção."""
        block_box = BBox(50.0, 50.0, 400.0, 500.0)
        p1 = "Despacho do auditor responsavel:"
        p2 = "O processo administrativo foi deferido com base na documentacao comprovatoria apresentada pelo requerente conforme estabelecido no regulamento interno da CGM-Rio de 2026."
        text = f"{p1}\n{p2}"
        lines = _align_orphan_block(block_box, text)
        assert len(lines) > 2  # Particionou o segundo parágrafo longo em múltiplas linhas
        assert lines[0].words[0].text == "Despacho"
        assert any("comprovatoria" in [w.text for w in ln.words] for ln in lines)

    def test_validate_and_align_high_conf_handwritten_and_wide_page_lines(self):
        """Bloco manuscrito com conf=78% usa layout órfão completo e página larga preserva linhas extensas."""
        w1 = OcrWord(text="nove", bbox=BBox(20.0, 20.0, 80.0, 45.0), confidence=78.0)
        w2 = OcrWord(text="SIAM", bbox=BBox(90.0, 20.0, 160.0, 45.0), confidence=78.0)
        block = OcrBlock(
            block_id=9,
            lines=[OcrLine(words=[w1, w2], bbox=BBox(20.0, 20.0, 160.0, 45.0))],
            bbox=BBox(20.0, 20.0, 2200.0, 320.0),
            label="manuscrito",
            is_orphan=False,
        )
        vlm_line = (
            "Compendário de divórcios e IPTU, com riscos em 50%(aproximadamente) "
            "do total de contribuintes que correspondem - 2/3 do total"
        )
        accepted, aligned_lines, reason = validate_and_align(block, vlm_line)
        assert accepted is True
        assert reason == "accepted_orphan"
        # Em caixa larga (width=2180 px -> até ~22 palavras por linha), não corta a linha única ao meio
        assert len(aligned_lines) == 1
        words_texts = [w.text for w in aligned_lines[0].words]
        assert "50%(aproximadamente)" in words_texts
        assert "2/3" in words_texts

        # Em trust_vlm=True com texto divergente em bloco impresso, usa fallback _align_orphan_block sem truncar
        printed_divergent = OcrBlock(
            block_id=10,
            lines=[OcrLine(words=[w1], bbox=BBox(20.0, 20.0, 80.0, 45.0))],
            bbox=BBox(20.0, 20.0, 1200.0, 200.0),
            label="impresso",
            is_orphan=False,
        )
        ok_trust, trust_lines, reason_trust = validate_and_align(
            printed_divergent, vlm_line, trust_vlm=True
        )
        assert ok_trust is True
        assert reason_trust == "accepted_trust_vlm"
        assert all(w.source == "vlm_orphan" for ln in trust_lines for w in ln.words)

    def test_detect_horizontal_text_bands_trims_short_lines_and_strips_ruled_lines(self):
        """Linhas curtas sobre papel pautado recebem largura real [x0, x1] sem esticar nem contar pauta vazia."""
        block_box = BBox(0.0, 0.0, 1000.0, 600.0)
        crop = np.full((600, 1000, 3), 255, dtype=np.uint8)

        # 4 pautas horizontais finas (2px) simulando folha de caderno (a 4ª pauta em y=460 está vazia)
        for ry in (100, 220, 340, 460):
            crop[ry : ry + 2, 80:920] = 0

        # Traços espessos de texto sobre as 3 primeiras pautas (cobertura vertical total ~15% < 25%)
        crop[72:102, 120:420] = 0   # Linha 1 curta (x=120..420)
        crop[192:222, 120:880] = 0  # Linha 2 longa (x=120..880)
        crop[312:342, 120:360] = 0  # Linha 3 curta (x=120..360)

        vlm_text = "Ordem de serviço: 163/2024.\nObjetivo geral: verificação completa dos controles.\nLocal: sala 506."
        lines = _align_orphan_block(block_box, vlm_text, crop_bgr=crop)

        assert len(lines) == 3
        # Linha 1 e Linha 3 não são esticadas para 0..1000
        assert 100.0 <= lines[0].bbox.x0 <= 135.0
        assert 405.0 <= lines[0].bbox.x1 <= 450.0
        assert lines[1].bbox.x1 >= 860.0
        assert 100.0 <= lines[2].bbox.x0 <= 135.0
        assert 345.0 <= lines[2].bbox.x1 <= 390.0
        # Não caiu em _uniform_bands() nem deslocou para a pauta vazia em y=460
        assert lines[2].bbox.y1 < 370.0

    def test_align_orphan_block_wraps_long_vlm_paragraph_across_multiple_visual_bands(self):
        """Parágrafo lógico único do VLM é distribuído pelas 4 faixas físicas reais respeitando larguras."""
        block_box = BBox(0.0, 0.0, 800.0, 400.0)
        crop = np.full((400, 800, 3), 255, dtype=np.uint8)
        # 4 faixas visuais com larguras diferentes (4ª linha bem mais curta)
        crop[40:68, 100:660] = 0
        crop[115:143, 100:720] = 0
        crop[190:218, 100:720] = 0
        crop[265:293, 100:320] = 0

        single_para = (
            "Maior risco envolve o SIAM por dificuldades de manutenção e atualização "
            "impedindo criação de novas rotinas e evitando erros falhas e travamentos."
        )
        lines = _align_orphan_block(block_box, single_para, crop_bgr=crop)

        assert len(lines) == 4
        assert lines[0].words[0].text == "Maior"
        assert lines[3].words[-1].text == "travamentos."
        # 4ª linha estreita respeita largura física (~220px), sem esticar até 800px
        assert lines[3].bbox.x1 <= 345.0
        assert lines[0].bbox.y1 < lines[1].bbox.y0 < lines[2].bbox.y0 < lines[3].bbox.y0


class TestOcrAlignerVisualPrecision:
    """Valida precisão visual 2D, snapping à tinta, âncoras curtas/multicoluna e preenchimento inline."""

    def test_typographic_weights_give_wide_tokens_more_width_than_narrow_tokens(self):
        """interpolate_words_in_bbox usa pesos tipográficos (WWW mais largo que iii)."""
        from src.engines.ocr.aligner import interpolate_words_in_bbox

        words = interpolate_words_in_bbox(
            tokens=["iii", "WWW"],
            target_bbox=BBox(0.0, 0.0, 200.0, 30.0),
        )
        assert len(words) == 2
        assert words[1].bbox.width > words[0].bbox.width * 1.8
        assert words[0].bbox.x1 < words[1].bbox.x0

    def test_orphan_block_preserves_column_gap_without_floating_words_in_whitespace(self):
        """Linha com duas colunas separadas por grande espaço vazio mantém palavras sobre cada coluna de tinta."""
        block_box = BBox(0.0, 0.0, 900.0, 120.0)
        crop = np.full((120, 900, 3), 255, dtype=np.uint8)
        # Coluna esquerda (40..280) e coluna direita (620..860) com 340px de espaço vazio no meio
        crop[40:72, 40:280] = 0
        crop[40:72, 620:860] = 0

        lines = _align_orphan_block(block_box, "Data: 12/05/2026 Assinatura: João", crop_bgr=crop)
        assert len(lines) == 1
        words = lines[0].words
        assert len(words) == 4
        # Primeiras 2 palavras na coluna esquerda, últimas 2 na coluna direita — nenhuma no vão (300..600)
        assert words[0].bbox.x0 >= 35.0 and words[1].bbox.x1 <= 290.0
        assert words[2].bbox.x0 >= 610.0 and words[3].bbox.x1 <= 870.0

    def test_orphan_block_snaps_words_to_actual_ink_clusters(self):
        """Quando há clusters de tinta correspondentes às palavras com espaçamento irregular, faz snapping exato."""
        block_box = BBox(0.0, 0.0, 600.0, 100.0)
        crop = np.full((100, 600, 3), 255, dtype=np.uint8)
        # 3 palavras com espaços irregulares (50px e 80px)
        crop[30:62, 50:140] = 0
        crop[30:62, 190:350] = 0
        crop[30:62, 430:510] = 0

        lines = _align_orphan_block(block_box, "Rio Prefeitura CGM", crop_bgr=crop)
        assert len(lines) == 1
        w0, w1, w2 = lines[0].words
        assert abs(w0.bbox.x0 - 50.0) <= 4.0 and abs(w0.bbox.x1 - 140.0) <= 4.0
        assert abs(w1.bbox.x0 - 190.0) <= 4.0 and abs(w1.bbox.x1 - 350.0) <= 4.0
        assert abs(w2.bbox.x0 - 430.0) <= 4.0 and abs(w2.bbox.x1 - 510.0) <= 4.0

    def test_extract_visual_bands_merges_diacritics_and_handles_uneven_shadow(self):
        """Funde acentos isolados acima da linha e normaliza sombra irregular de scanner."""
        from src.engines.ocr.aligner import _extract_visual_bands_from_crop

        # Fundo com gradiente forte de sombra (esquerda 140 -> direita 245)
        h, w = 220, 600
        grad = np.linspace(140, 245, w, dtype=np.uint8)
        crop = np.repeat(grad[None, :], h, axis=0)
        crop_bgr = np.stack([crop, crop, crop], axis=-1)

        # Linha 1 com acento isolado 6px acima (h=4px)
        crop_bgr[40:44, 180:205] = 25
        crop_bgr[50:80, 60:480] = 25
        # Linha 2 normal
        crop_bgr[130:160, 60:440] = 25

        bands, _, _ = _extract_visual_bands_from_crop(crop_bgr, BBox(0.0, 0.0, float(w), float(h)))
        assert len(bands) == 2
        # Acento em y=40 foi absorvido na primeira faixa
        assert bands[0][0] <= 42 and bands[0][1] >= 78
        assert bands[1][0] >= 125 and bands[1][1] <= 165

    def test_extract_visual_bands_splits_touching_lines_at_valley(self):
        """Separa duas linhas tocantes por um traço fino no vale de mínima projeção horizontal."""
        from src.engines.ocr.aligner import _extract_visual_bands_from_crop

        crop = np.full((300, 600, 3), 255, dtype=np.uint8)
        crop[30:60, 60:500] = 0     # Linha 1 (h=30)
        crop[100:130, 60:500] = 0   # Linha 2 (h=30)
        crop[140:170, 60:500] = 0   # Linha 3 (h=30)
        # Traço ascendente fino ligando linha 2 e linha 3 (y=130..140, 8px de largura)
        crop[130:140, 220:228] = 0
        crop[220:250, 60:500] = 0   # Linha 4 (h=30)

        bands, _, _ = _extract_visual_bands_from_crop(crop, BBox(0.0, 0.0, 600.0, 300.0))
        assert len(bands) == 4
        assert bands[1][1] <= 142
        assert bands[2][0] >= 128

    def test_align_vlm_normalizes_vertical_outlier_word_height(self):
        """Normaliza caixa vertical degenerada (ex.: 3px) em uma linha de palavras normais."""
        w1 = OcrWord(text="Artigo", bbox=BBox(10.0, 100.0, 80.0, 124.0), confidence=95.0, line_index=0)
        w2 = OcrWord(text="10", bbox=BBox(88.0, 118.0, 110.0, 121.0), confidence=80.0, line_index=0)  # outlier 3px
        w3 = OcrWord(text="vigente", bbox=BBox(118.0, 100.0, 200.0, 124.0), confidence=95.0, line_index=0)
        line = OcrLine(words=[w1, w2, w3], bbox=BBox(10.0, 100.0, 200.0, 124.0), line_index=0)
        block = OcrBlock(block_id=1, lines=[line], bbox=line.bbox)

        aligned = align_vlm_to_tesseract_block(block, "Artigo 10 vigente")
        assert len(aligned) == 1
        assert aligned[0].words[1].bbox.height >= 20.0
        assert aligned[0].words[0].bbox.as_tuple() == (10.0, 100.0, 80.0, 124.0)

    def test_full_page_anchors_short_headings_markdown_and_inline_handwriting(self):
        """align_full_page_vlm_with_anchors ancora títulos curtos (1-2 palavras), ignora '---' e posiciona valor inline."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((600, 900, 3), 255, dtype=np.uint8)
        # Título 1 palavra (y=60..92, x=320..560)
        page[60:92, 320:560] = 0
        # Rótulo 2 palavras (y=160..190, x=80..260) + preenchimento manuscrito inline à direita (x=290..620)
        page[160:190, 80:260] = 0
        page[162:188, 290:620] = 0

        heading_block = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[OcrWord(text="RELATORIO", bbox=BBox(320.0, 60.0, 560.0, 92.0), confidence=96.0)],
                    bbox=BBox(320.0, 60.0, 560.0, 92.0),
                )
            ],
            bbox=BBox(320.0, 60.0, 560.0, 92.0),
            label="impresso",
        )
        label_block = OcrBlock(
            block_id=2,
            lines=[
                OcrLine(
                    words=[
                        OcrWord(text="Processo", bbox=BBox(80.0, 160.0, 195.0, 190.0), confidence=95.0),
                        OcrWord(text="nº:", bbox=BBox(205.0, 160.0, 260.0, 190.0), confidence=93.0),
                    ],
                    bbox=BBox(80.0, 160.0, 260.0, 190.0),
                )
            ],
            bbox=BBox(80.0, 160.0, 260.0, 190.0),
            label="impresso",
        )

        vlm_text = "## **RELATÓRIO**\n---\n**Processo nº:** 04/123456/2026"
        ok, blocks, _reason = align_full_page_vlm_with_anchors(page, [heading_block, label_block], vlm_text, dpi=150)

        assert ok is True
        all_words = [w for b in blocks for w in b.words]
        words_by_text = {w.text: w for w in all_words}
        assert "---" not in words_by_text
        assert "##" not in words_by_text
        # Título curto preservou bbox exata do Tesseract sem asteriscos/cerquilhas Markdown
        assert words_by_text["RELATÓRIO"].bbox.as_tuple() == (320.0, 60.0, 560.0, 92.0)
        # Rótulo preservou bbox exata
        assert words_by_text["Processo"].bbox.as_tuple() == (80.0, 160.0, 195.0, 190.0)
        # Valor manuscrito inline foi posicionado à direita do rótulo na MESMA faixa vertical (não abaixo)
        val_w = words_by_text["04/123456/2026"]
        assert val_w.bbox.x0 >= 260.0
        assert val_w.bbox.x1 <= 640.0
        assert 150.0 <= val_w.bbox.y0 <= 175.0
        assert 175.0 <= val_w.bbox.y1 <= 200.0

    def test_full_page_two_column_reading_order_anchors_all_blocks(self):
        """Em página de 2 colunas onde o VLM lê coluna por coluna, todas as 4 âncoras são preservadas."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((600, 1000, 3), 255, dtype=np.uint8)
        specs = [
            (1, 50.0, 80.0, 420.0, 110.0, ["Coluna", "Esquerda", "Primeiro", "Paragrafo"]),
            (2, 550.0, 80.0, 920.0, 110.0, ["Coluna", "Direita", "Primeiro", "Topico"]),
            (3, 50.0, 200.0, 420.0, 230.0, ["Coluna", "Esquerda", "Segundo", "Paragrafo"]),
            (4, 550.0, 200.0, 920.0, 230.0, ["Coluna", "Direita", "Segundo", "Topico"]),
        ]
        tess_blocks = []
        for bid, x0, y0, x1, y1, toks in specs:
            page[int(y0) : int(y1), int(x0) : int(x1)] = 0
            step = (x1 - x0) / len(toks)
            words = [
                OcrWord(text=t, bbox=BBox(x0 + i * step, y0, x0 + (i + 1) * step - 4.0, y1), confidence=95.0)
                for i, t in enumerate(toks)
            ]
            ln = OcrLine(words=words, bbox=BBox(x0, y0, x1, y1))
            tess_blocks.append(OcrBlock(block_id=bid, lines=[ln], bbox=ln.bbox, label="impresso"))

        # VLM transcreve Coluna Esquerda inteira primeiro, depois Coluna Direita inteira
        vlm_text = (
            "Coluna Esquerda Primeiro Parágrafo\n"
            "Coluna Esquerda Segundo Parágrafo\n"
            "Coluna Direita Primeiro Tópico\n"
            "Coluna Direita Segundo Tópico"
        )
        ok, blocks, _ = align_full_page_vlm_with_anchors(page, tess_blocks, vlm_text, dpi=150)
        assert ok is True
        anchored = [b for b in blocks if b.routing_reason == "accurate_full_page_vlm_anchor"]
        assert len(anchored) == 4
        # Verifica que 'Tópico' da coluna direita manteve x0 > 500
        right_words = [w for b in anchored for w in b.words if w.text == "Tópico"]
        assert len(right_words) == 2
        assert all(w.bbox.x0 >= 550.0 for w in right_words)

    def test_full_page_decomposes_mixed_multiline_block_preserving_solid_lines(self):
        """Bloco multilinha com 1 linha ruidosa é decomposto preservando as caixas exatas das linhas sólidas."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((500, 900, 3), 255, dtype=np.uint8)
        page[80:110, 100:600] = 0
        page[180:210, 100:520] = 0
        page[280:310, 100:620] = 0

        l1 = OcrLine(
            words=[
                OcrWord(text="Controladoria", bbox=BBox(100.0, 80.0, 280.0, 110.0), confidence=95.0, line_index=0),
                OcrWord(text="Geral", bbox=BBox(290.0, 80.0, 390.0, 110.0), confidence=94.0, line_index=0),
                OcrWord(text="Municipio", bbox=BBox(400.0, 80.0, 600.0, 110.0), confidence=93.0, line_index=0),
            ],
            bbox=BBox(100.0, 80.0, 600.0, 110.0),
            line_index=0,
        )
        # Linha 2 severamente degradada/manuscrita (confiança 28%) derruba o bloco como um todo
        l2 = OcrLine(
            words=[
                OcrWord(text="xqz", bbox=BBox(100.0, 180.0, 220.0, 210.0), confidence=28.0, line_index=1),
                OcrWord(text="kmp", bbox=BBox(240.0, 180.0, 360.0, 210.0), confidence=25.0, line_index=1),
                OcrWord(text="zrw", bbox=BBox(380.0, 180.0, 500.0, 210.0), confidence=30.0, line_index=1),
            ],
            bbox=BBox(100.0, 180.0, 500.0, 210.0),
            line_index=1,
        )
        l3 = OcrLine(
            words=[
                OcrWord(text="Auditoria", bbox=BBox(100.0, 280.0, 260.0, 310.0), confidence=96.0, line_index=2),
                OcrWord(text="Interna", bbox=BBox(270.0, 280.0, 410.0, 310.0), confidence=95.0, line_index=2),
                OcrWord(text="Aprovada", bbox=BBox(420.0, 280.0, 620.0, 310.0), confidence=94.0, line_index=2),
            ],
            bbox=BBox(100.0, 280.0, 620.0, 310.0),
            line_index=2,
        )
        mixed_block = OcrBlock(block_id=1, lines=[l1, l2, l3], bbox=BBox(100.0, 80.0, 620.0, 310.0), label="impresso")

        vlm_text = (
            "Controladoria Geral Município\n"
            "Despacho manuscrito favorável\n"
            "Auditoria Interna Aprovada"
        )
        ok, blocks, _ = align_full_page_vlm_with_anchors(page, [mixed_block], vlm_text, dpi=150)
        assert ok is True
        words_by_text = {w.text: w for b in blocks for w in b.words}
        # Linhas 1 e 3 preservaram coordenadas exatas do Tesseract
        assert words_by_text["Controladoria"].bbox.as_tuple() == (100.0, 80.0, 280.0, 110.0)
        assert words_by_text["Aprovada"].bbox.as_tuple() == (420.0, 280.0, 620.0, 310.0)
        # Linha 2 manuscrita ficou estritamente entre y=110 e y=280
        assert 150.0 <= words_by_text["Despacho"].bbox.y0 <= 215.0
        assert words_by_text["favorável"].bbox.y1 <= 240.0

    def test_clean_markdown_preserves_form_underscores_and_strips_br_tags(self):
        """Preserva sublinhados de formulário ('____') enquanto limpa negrito pareado e '<br>'."""
        from src.engines.ocr.aligner import _clean_markdown_line_for_ocr

        assert _clean_markdown_line_for_ocr("Nome: ____ Data: ____") == "Nome: ____ Data: ____"
        assert _clean_markdown_line_for_ocr("Assinatura: ________") == "Assinatura: ________"
        assert _clean_markdown_line_for_ocr("__Negrito__ e **Outro**") == "Negrito e Outro"
        assert _clean_markdown_line_for_ocr("| Item 1<br>extra | 100 |") == "Item 1 extra 100"

    def test_full_page_half_empty_anchors_bottom_single_word_using_ink_span(self):
        """Em página com texto concentrado no topo (ex.: 30% superior), normaliza expected_pos pela área útil de tinta."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((3000, 1000, 3), 255, dtype=np.uint8)
        page[200:230, 80:700] = 0
        page[300:330, 80:700] = 0
        page[400:430, 80:700] = 0
        page[500:530, 80:300] = 0

        b1 = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("Primeiro", BBox(80.0, 200.0, 220.0, 230.0), 95.0),
                        OcrWord("paragrafo", BBox(230.0, 200.0, 400.0, 230.0), 95.0),
                        OcrWord("impresso", BBox(410.0, 200.0, 560.0, 230.0), 95.0),
                        OcrWord("longo", BBox(570.0, 200.0, 700.0, 230.0), 95.0),
                    ],
                    bbox=BBox(80.0, 200.0, 700.0, 230.0),
                )
            ],
            bbox=BBox(80.0, 200.0, 700.0, 230.0),
            label="impresso",
        )
        b2 = OcrBlock(
            block_id=2,
            lines=[
                OcrLine(
                    words=[OcrWord("CONCLUSAO", BBox(80.0, 500.0, 300.0, 530.0), 96.0)],
                    bbox=BBox(80.0, 500.0, 300.0, 530.0),
                )
            ],
            bbox=BBox(80.0, 500.0, 300.0, 530.0),
            label="impresso",
        )
        vlm = (
            "Primeiro parágrafo impresso longo\n"
            "Texto manuscrito linha dois com muitas palavras extras para deslocar o índice\n"
            "Mais texto manuscrito linha três com outras palavras adicionais aqui\n"
            "CONCLUSÃO"
        )
        ok, blocks, _ = align_full_page_vlm_with_anchors(page, [b1, b2], vlm, dpi=300)
        assert ok is True
        concl = [w for b in blocks for w in b.words if w.text == "CONCLUSÃO"]
        assert len(concl) == 1
        assert concl[0].bbox.as_tuple() == (80.0, 500.0, 300.0, 530.0)

    def test_full_page_two_column_unmatched_gaps_stay_scoped_to_their_columns(self):
        """Lacunas não ancoradas na mesma faixa Y em página de 2 colunas ficam restritas às suas colunas sem colisão."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((600, 1000, 3), 255, dtype=np.uint8)
        page[80:110, 50:420] = 0
        page[150:180, 50:400] = 0   # Lacuna coluna esquerda
        page[220:250, 50:420] = 0
        page[80:110, 550:920] = 0
        page[150:180, 550:900] = 0  # Lacuna coluna direita
        page[220:250, 550:920] = 0

        def _mk_blk(bid: int, x0: float, y0: float, x1: float, y1: float, toks: list[str]) -> OcrBlock:
            step = (x1 - x0) / len(toks)
            ws = [OcrWord(t, BBox(x0 + i * step, y0, x0 + (i + 1) * step - 4.0, y1), 95.0) for i, t in enumerate(toks)]
            return OcrBlock(block_id=bid, lines=[OcrLine(words=ws, bbox=BBox(x0, y0, x1, y1))], bbox=BBox(x0, y0, x1, y1), label="impresso")

        tb = [
            _mk_blk(1, 50.0, 80.0, 420.0, 110.0, ["Coluna", "Esquerda", "Topo", "Um"]),
            _mk_blk(2, 50.0, 220.0, 420.0, 250.0, ["Coluna", "Esquerda", "Base", "Dois"]),
            _mk_blk(3, 550.0, 80.0, 920.0, 110.0, ["Coluna", "Direita", "Topo", "Tres"]),
            _mk_blk(4, 550.0, 220.0, 920.0, 250.0, ["Coluna", "Direita", "Base", "Quatro"]),
        ]
        vlm = (
            "Coluna Esquerda Topo Um\n"
            "Nota esquerda manuscrita\n"
            "Coluna Esquerda Base Dois\n"
            "Coluna Direita Topo Tres\n"
            "Nota direita manuscrita\n"
            "Coluna Direita Base Quatro"
        )
        ok, blocks, _ = align_full_page_vlm_with_anchors(page, tb, vlm, dpi=150)
        assert ok is True
        gaps = {b.text: b.bbox for b in blocks if b.routing_reason == "accurate_full_page_vlm_gap"}
        assert "Nota esquerda manuscrita" in gaps and "Nota direita manuscrita" in gaps
        assert gaps["Nota esquerda manuscrita"].x1 <= 430.0
        assert gaps["Nota direita manuscrita"].x0 >= 520.0

    def test_orphan_block_heals_broken_letter_cluster_and_ignores_stray_segment(self):
        """Funde clusters extras de letras quebradas para snapping exato e ignora mancha isolada em linha de 1 palavra."""
        crop_broken = np.full((100, 600, 3), 255, dtype=np.uint8)
        crop_broken[30:62, 50:90] = 0
        crop_broken[30:62, 100:140] = 0   # gap de 10px dentro da 1ª palavra
        crop_broken[30:62, 220:360] = 0
        crop_broken[30:62, 440:520] = 0

        lines = _align_orphan_block(BBox(0.0, 0.0, 600.0, 100.0), "Rio Prefeitura CGM", crop_bgr=crop_broken)
        w0, w1, w2 = lines[0].words
        assert abs(w0.bbox.x0 - 50.0) <= 3.0 and abs(w0.bbox.x1 - 140.0) <= 3.0
        assert abs(w1.bbox.x0 - 220.0) <= 3.0 and abs(w1.bbox.x1 - 360.0) <= 3.0
        assert abs(w2.bbox.x0 - 440.0) <= 3.0 and abs(w2.bbox.x1 - 520.0) <= 3.0

        crop_stray = np.full((100, 800, 3), 255, dtype=np.uint8)
        crop_stray[30:62, 50:180] = 0
        crop_stray[35:55, 740:755] = 0
        single_lines = _align_orphan_block(BBox(0.0, 0.0, 800.0, 100.0), "TOTAL", crop_bgr=crop_stray)
        assert single_lines[0].words[0].bbox.x1 <= 190.0

    def test_split_band_remeasures_tight_horizontal_bounds_and_handles_two_band_valley(self):
        """Ao dividir faixa tocante, recalcula largura horizontal por subfaixa e suporta 3 linhas com 2 tocantes."""
        from src.engines.ocr.aligner import _extract_visual_bands_from_crop, detect_horizontal_text_bands

        crop_split = np.full((200, 600, 3), 255, dtype=np.uint8)
        crop_split[30:60, 50:550] = 0
        crop_split[60:68, 120:132] = 0
        crop_split[68:98, 50:180] = 0
        bands = detect_horizontal_text_bands(crop_split, BBox(0.0, 0.0, 600.0, 200.0), 2)
        assert len(bands) == 2
        assert bands[0].x1 >= 540.0
        assert bands[1].x1 <= 190.0

        crop_two = np.full((250, 600, 3), 255, dtype=np.uint8)
        crop_two[20:50, 50:500] = 0
        crop_two[90:120, 50:500] = 0
        crop_two[120:130, 200:212] = 0
        crop_two[130:160, 50:500] = 0
        ve, _, _ = _extract_visual_bands_from_crop(crop_two, BBox(0.0, 0.0, 600.0, 250.0))
        assert len(ve) == 3

    def test_insert_narrow_left_edge_stays_non_negative_and_suffix_inline_right_aligns(self):
        """Inserção antes de palavra estreita em x0=0 nunca gera x0 negativo, e sufixo inline sem tinta alinha à direita."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        nw = OcrWord("a", BBox(0.0, 10.0, 5.0, 30.0), 95.0, line_index=0)
        blk = OcrBlock(block_id=1, lines=[OcrLine(words=[nw], bbox=BBox(0.0, 10.0, 5.0, 30.0), line_index=0)], bbox=BBox(0.0, 10.0, 5.0, 30.0))
        aligned = align_vlm_to_tesseract_block(blk, "Novo a")
        assert all(w.bbox.x0 >= 0.0 and w.bbox.x1 > w.bbox.x0 for w in aligned[0].words)

        page = np.full((300, 900, 3), 255, dtype=np.uint8)
        page[100:130, 500:800] = 0
        b_right = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("Assinatura", BBox(500.0, 100.0, 650.0, 130.0), 95.0),
                        OcrWord("Autorizada", BBox(660.0, 100.0, 800.0, 130.0), 95.0),
                    ],
                    bbox=BBox(500.0, 100.0, 800.0, 130.0),
                )
            ],
            bbox=BBox(500.0, 100.0, 800.0, 130.0),
            label="impresso",
        )
        ok, blocks, _ = align_full_page_vlm_with_anchors(page, [b_right], "Visto Assinatura Autorizada", dpi=150)
        assert ok is True
        visto = [w for b in blocks for w in b.words if w.text == "Visto"][0]
        assert visto.bbox.x0 >= 350.0 and visto.bbox.x1 <= 500.0

    def test_full_page_rejects_repetition_loop_when_solid_anchors_exist(self):
        """Saída VLM em loop repetitivo é rejeitada quando há âncoras sólidas do Tesseract (>= 15 palavras)."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        page = np.full((600, 800, 3), 255, dtype=np.uint8)
        words = [
            OcrWord(f"Palavra{i}", BBox(40.0 + (i % 5) * 140.0, 50.0 + (i // 5) * 40.0, 160.0 + (i % 5) * 140.0, 80.0 + (i // 5) * 40.0), 94.0, line_index=i // 5, word_index=i % 5)
            for i in range(18)
        ]
        lines = [
            OcrLine(words=words[k : k + 5], bbox=BBox(40.0, 50.0 + (k // 5) * 40.0, 740.0, 80.0 + (k // 5) * 40.0), line_index=k // 5)
            for k in range(0, 18, 5)
        ]
        solid_block = OcrBlock(block_id=1, lines=lines, bbox=BBox(40.0, 50.0, 740.0, 210.0), label="impresso")

        # Loop repetitivo com < 40% de cobertura / sem match nas âncoras reais
        loop_vlm = "Rio\n" + "\n".join(["PREFEITURA"] * 40) + "\nPREF"
        ok, out_blocks, decision = align_full_page_vlm_with_anchors(page, [solid_block], loop_vlm, dpi=150)
        assert ok is False
        assert decision in (
            "rejected_full_page_low_coverage",
            "rejected_full_page_no_anchor_match",
            "rejected_full_page_repetition_loop",
        )
        assert out_blocks == [solid_block]

    def test_full_page_handles_none_page_bgr_without_type_error(self):
        """page_bgr=None não gera TypeError nos ramos sem âncoras nem nas lacunas entre âncoras."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        # Sem âncoras
        ok_empty, blocks_empty, _ = align_full_page_vlm_with_anchors(
            None, [], "Despacho manuscrito folha inteira", dpi=150
        )
        assert ok_empty is True
        assert len(blocks_empty) >= 1

        # Com âncoras e lacunas
        anchor_blk = OcrBlock(
            block_id=1,
            lines=[
                OcrLine(
                    words=[
                        OcrWord("Processo", BBox(10.0, 20.0, 40.0, 35.0), 95.0),
                        OcrWord("Auditado", BBox(45.0, 20.0, 80.0, 35.0), 95.0),
                    ],
                    bbox=BBox(10.0, 20.0, 80.0, 35.0),
                )
            ],
            bbox=BBox(10.0, 20.0, 80.0, 35.0),
            label="impresso",
        )
        ok_mixed, blocks_mixed, _ = align_full_page_vlm_with_anchors(
            None, [anchor_blk], "Processo Auditado\nNota complementar manuscrita", dpi=150
        )
        assert ok_mixed is True
        all_text = " ".join(b.text for b in blocks_mixed)
        assert "Processo" in all_text and "complementar" in all_text

    def test_full_page_no_double_counting_of_decomposed_anchor_words(self):
        """Sub-âncoras curtas de primary_anchors decompostos não são contadas duas vezes na cobertura."""
        from src.engines.ocr.aligner import align_full_page_vlm_with_anchors

        # Bloco primário de 12 palavras composto por 6 linhas de 2 palavras (< 15 palavras reais).
        # Antes da correção, se falhasse como bloco todo, cada linha de 2 palavras era anexada a
        # secondary_anchors dobrando a contagem para 24 (>= 15) e acionando rejeição indevida.
        lines = []
        for row in range(6):
            y0, y1 = 10.0 + row * 25.0, 30.0 + row * 25.0
            w1 = OcrWord(f"Termo{row}A", BBox(10.0, y0, 45.0, y1), 95.0, line_index=row, word_index=0)
            w2 = OcrWord(f"Termo{row}B", BBox(50.0, y0, 85.0, y1), 95.0, line_index=row, word_index=1)
            lines.append(OcrLine(words=[w1, w2], bbox=BBox(10.0, y0, 85.0, y1), line_index=row))
        blk_12 = OcrBlock(block_id=1, lines=lines, bbox=BBox(10.0, 10.0, 85.0, 160.0), label="impresso")

        # VLM retorna apenas 6 palavras (50% de 12, mas < 40% de 24 se fosse contado em dobro).
        ok, _, decision = align_full_page_vlm_with_anchors(
            None, [blk_12], "Texto divergente curto com seis palavras", dpi=150
        )
        assert decision != "rejected_full_page_low_coverage"
        assert ok is True

    def test_orphan_block_expands_uniformly_when_all_vlm_lines_are_long_paragraphs(self):
        """Quando todos os parágrafos do VLM são longos, distribui tokens por todas as ~14 faixas visuais pautadas."""
        from src.engines.ocr.aligner import _align_orphan_block

        # Simula 14 linhas pautadas manuscritas (y=20..720, altura 24px, vão 24px)
        crop = np.full((760, 1000, 3), 255, dtype=np.uint8)
        for row in range(14):
            y0 = 20 + row * 48
            crop[y0 : y0 + 24, 40:920] = 0

        # 5 parágrafos todos longos (70-165 chars) — caso real retornado pelos modelos 4B na Ata C1
        vlm_text = (
            "A Secretaria entende que os principais riscos relacionados ao IPTU são:\n"
            "Maior risco envolve o SIAM por dificuldades de manutenção e atualização, impedindo criação de novas rotinas e evitando erros, falhas e travamentos.\n"
            "Riscos políticos impedem ajustes que resultem em aumento do tributo cobrado.\n"
            "Riscos relacionados à informalidade na cidade, construções irregulares, áreas de risco que dificultam ou impedem a atualização cadastral.\n"
            "Complexidade do universo do IPTU, com isenções em 50% (aproximadamente) do total de contribuintes que correspondem a 2/3 do total de construções."
        )
        lines = _align_orphan_block(
            bbox=BBox(0.0, 0.0, 1000.0, 760.0),
            vlm_text=vlm_text,
            crop_bgr=crop,
        )
        assert len(lines) >= 12
        assert lines[0].bbox.y0 <= 45.0
        assert lines[-1].bbox.y1 >= 600.0

