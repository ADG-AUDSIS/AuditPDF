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

        all_words = [w for l in lines for w in l.words]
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
        for l in lines:
            assert l.bbox.x0 == 100.0
            assert l.bbox.x1 == 500.0
            assert all(w.source == "vlm_orphan" for w in l.words)

    def test_align_vlm_delegates_to_orphan_when_block_has_no_words(self):
        """align_vlm_to_tesseract_block delega para layout_orphan_block_lines se words=[]"""
        block_box = BBox(50.0, 50.0, 400.0, 150.0)
        block = OcrBlock(block_id=1, lines=[], bbox=block_box, is_orphan=True)

        lines = align_vlm_to_tesseract_block(block, "Anotação manuscrita\nAssinatura do fiscal")
        assert len(lines) == 2
        assert all(w.source == "vlm_orphan" for l in lines for w in l.words)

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
        assert any("despachado" in [w.text for w in l.words] for l in lines)

    def test_align_orphan_block_partitions_dense_paragraphs_in_tall_box(self):
        """_align_orphan_block particiona parágrafos longos quando a caixa é alta para manter proporção."""
        block_box = BBox(50.0, 50.0, 400.0, 500.0)
        p1 = "Despacho do auditor responsavel:"
        p2 = "O processo administrativo foi deferido com base na documentacao comprovatoria apresentada pelo requerente conforme estabelecido no regulamento interno da CGM-Rio de 2026."
        text = f"{p1}\n{p2}"
        lines = _align_orphan_block(block_box, text)
        assert len(lines) > 2  # Particionou o segundo parágrafo longo em múltiplas linhas
        assert lines[0].words[0].text == "Despacho"
        assert any("comprovatoria" in [w.text for w in l.words] for l in lines)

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
