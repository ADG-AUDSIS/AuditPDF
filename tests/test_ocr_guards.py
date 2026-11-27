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
Testes unitários para guardas anti-alucinação e validação de OCR (guards.py).
AuditPDF - CGM-Rio.
"""
import numpy as np

from src.engines.ocr.guards import (
    evaluate_vlm_block_transcription,
    truncate_repetition_loops,
    validate_orphan_region_ink,
)
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord


class TestOcrGuardsRepetitionLoops:
    """Valida identificação e corte determinístico de repetições degeneradas."""

    def test_truncate_1gram_repetition_loop(self):
        """Loop de 1 palavra repetida além do teto é truncado para 4 repetições."""
        raw_text = "assinado assinado assinado assinado assinado assinado assinado"
        cleaned, was_truncated = truncate_repetition_loops(raw_text, max_repeats=4)
        assert was_truncated is True
        assert cleaned == "assinado assinado assinado assinado"

    def test_truncate_multigram_repetition_loop(self):
        """Loop de bi-grama ('em anexo') repetido é truncado para 4 repetições."""
        raw_text = "em anexo em anexo em anexo em anexo em anexo em anexo"
        cleaned, was_truncated = truncate_repetition_loops(raw_text, max_repeats=4)
        assert was_truncated is True
        assert cleaned == "em anexo em anexo em anexo em anexo"

    def test_truncate_single_character_over_12(self):
        """Caractere repetido > 12 vezes seguidas é truncado para 12 ocorrências."""
        raw_text = "R$ 100,00......................."
        cleaned, was_truncated = truncate_repetition_loops(raw_text)
        assert was_truncated is True
        assert cleaned == "R$ 100,00............"
        assert "." * 12 in cleaned
        assert "." * 13 not in cleaned

    def test_normal_text_without_loop_not_truncated(self):
        """Texto documental padrão sem loops repetitivos é mantido inalterado."""
        text = "Relatório de Auditoria Contábil e Financeira do Exercício 2025"
        cleaned, was_truncated = truncate_repetition_loops(text)
        assert was_truncated is False
        assert cleaned == text

    def test_empty_text_handled_safely(self):
        cleaned, was_truncated = truncate_repetition_loops("")
        assert was_truncated is False
        assert cleaned == ""


class TestOcrGuardsBlockEvaluation:
    """Valida regras de aceitação e rejeição de transcrições VLM contra blocos Tesseract."""

    def _build_block(self, words_text_conf: list, label: str = "impresso", is_orphan: bool = False) -> OcrBlock:
        words = []
        for i, (text, conf) in enumerate(words_text_conf):
            box = BBox(float(i * 50), 0.0, float((i + 1) * 50), 20.0)
            words.append(OcrWord(text=text, bbox=box, confidence=conf, line_index=0, word_index=i))
        full_box = BBox(0.0, 0.0, float(max(1, len(words) * 50)), 20.0)
        line = OcrLine(words=words, bbox=full_box, line_index=0)
        return OcrBlock(
            block_id=1,
            lines=[line] if words else [],
            bbox=full_box,
            label=label,
            is_orphan=is_orphan,
        )

    def test_reject_hallucination_divergence_high_conf_tesseract(self):
        """Bloco impresso com conf=85.0 rejeita alucinação divergente (similarity < 0.35)."""
        block = self._build_block([
            ("Processo", 85.0),
            ("Administrativo", 85.0),
            ("04/123.456/2026", 85.0),
        ], label="impresso")

        hallucinated = "Receita de bolo de cenoura com chocolate"
        result = evaluate_vlm_block_transcription(block, hallucinated)

        assert result.accepted is False
        assert result.reason == "rejected_low_similarity_high_conf_tess"
        assert result.final_text == block.text.strip()
        assert result.similarity < 0.35

    def test_reject_length_ratio_too_long(self):
        """Bloco com texto de 40 chars rejeita transcrição desproporcionalmente longa (razão > 2.5)."""
        base_text = "Certifico que as certidões foram juntad"  # 40 chars
        tokens = base_text.split()
        block = self._build_block([(t, 65.0) for t in tokens], label="impresso")
        assert len(block.text.strip()) == len(base_text)

        vlm_long = "X" * 200  # Razão 5.0 > 2.5
        result = evaluate_vlm_block_transcription(block, vlm_long)

        assert result.accepted is False
        assert result.reason == "rejected_length_ratio"
        assert result.final_text == block.text.strip()

    def test_reject_length_ratio_too_short(self):
        """Bloco com texto de 40 chars rejeita transcrição desproporcionalmente curta (razão < 0.4)."""
        base_text = "Certifico que as certidões foram juntad"  # 40 chars
        tokens = base_text.split()
        block = self._build_block([(t, 65.0) for t in tokens], label="impresso")

        vlm_short = "Sim"  # 3 chars, razão 3/40 = 0.075 < 0.4
        result = evaluate_vlm_block_transcription(block, vlm_short)

        assert result.accepted is False
        assert result.reason == "rejected_length_ratio"
        assert result.final_text == block.text.strip()

    def test_accept_legitimate_ocr_correction(self):
        """Erros de OCR corrigidos pelo VLM são aceitos com sucesso."""
        block = self._build_block([
            ("Pr0cess0", 70.0),
            ("Adm1n1strat1v0", 70.0),
        ], label="impresso")

        vlm_corrected = "Processo Administrativo"
        result = evaluate_vlm_block_transcription(block, vlm_corrected)

        assert result.accepted is True
        assert result.reason == "accepted"
        assert result.final_text == "Processo Administrativo"
        assert result.similarity > 0.70

    def test_reject_empty_or_illegible_vlm_on_confident_tesseract(self):
        """VLM retornando '[ilegível]' ou vazio quando Tesseract tem boa confiança é rejeitado."""
        block = self._build_block([("Secretaria", 80.0), ("Municipal", 80.0)], label="impresso")

        res_illegible = evaluate_vlm_block_transcription(block, "[ilegível]")
        assert res_illegible.accepted is False
        assert res_illegible.reason == "rejected_empty_vlm"
        assert res_illegible.final_text == block.text.strip()

        res_illegible_en = evaluate_vlm_block_transcription(block, "[illegible]")
        assert res_illegible_en.accepted is False
        assert res_illegible_en.reason == "rejected_empty_vlm"

        res_empty = evaluate_vlm_block_transcription(block, "   ")
        assert res_empty.accepted is False
        assert res_empty.reason == "rejected_empty_vlm"

    def test_accept_orphan_block_transcription(self):
        """Bloco órfão (sem palavras no Tesseract) é aceito sem confrontação de similaridade."""
        block = OcrBlock(
            block_id=99,
            lines=[],
            bbox=BBox(10.0, 10.0, 200.0, 80.0),
            label="manuscrito",
            is_orphan=True,
        )

        vlm_text = "Anotação do fiscal: ciente em 27/10."
        result = evaluate_vlm_block_transcription(block, vlm_text)

        assert result.accepted is True
        assert result.reason == "accepted_orphan"
        assert result.final_text == vlm_text

    def test_accept_handwritten_and_trust_vlm_bypass_tesseract_veto(self):
        """Blocos manuscritos (mesmo com conf >= 70) e trust_vlm=True aceitam texto completo do VLM sem veto do Tesseract."""
        noisy_hand_block = self._build_block(
            [("nove", 76.0), ("a", 78.0), ("SIAM", 74.0), ("por", 75.0), ("difícil", 77.0)],
            label="manuscrito",
            is_orphan=False,
        )
        full_vlm_hand = (
            "Maior risco envolve o SIAM por dificuldades de manutenção e atualização "
            "impedindo cadastro de novas restrições e contendo erros, falta a tratamentos;"
        )
        res_hand = evaluate_vlm_block_transcription(noisy_hand_block, full_vlm_hand)
        assert res_hand.accepted is True
        assert res_hand.reason == "accepted_orphan"
        assert res_hand.final_text == full_vlm_hand

        printed_block = self._build_block([("paio", 78.0), ("dados", 79.0)], label="impresso")
        res_trust = evaluate_vlm_block_transcription(
            printed_block,
            "Compendário de divórcios e IPTU, com riscos em 50%(aproximadamente) do total de contribuintes",
            trust_vlm=True,
        )
        assert res_trust.accepted is True
        assert res_trust.reason == "accepted_trust_vlm"

        # Recusa conversacional e [ilegível] continuam bloqueados mesmo com trust_vlm=True
        assert evaluate_vlm_block_transcription(printed_block, "[ilegível]", trust_vlm=True).accepted is False
        assert evaluate_vlm_block_transcription(
            printed_block, "Desculpe, não consigo ler esta imagem.", trust_vlm=True
        ).accepted is False


class TestOcrGuardsInkValidation:
    """Valida verificação de tinta física via Otsu em recortes órfãos."""

    def test_validate_orphan_region_ink_white_image(self):
        """Recorte 100% branco não possui tinta suficiente (is_valid=False)."""
        white_crop = np.full((80, 200, 3), 255, dtype=np.uint8)
        is_valid, ink_ratio, reason = validate_orphan_region_ink(white_crop, min_ink_ratio=0.01)

        assert is_valid is False
        assert ink_ratio == 0.0
        assert reason == "insufficient_ink"

    def test_validate_orphan_region_ink_with_ink_traces(self):
        """Recorte com tinta (> 2% dos pixels) é validado com sucesso (is_valid=True)."""
        crop = np.full((80, 200, 3), 255, dtype=np.uint8)
        # 10 linhas x 50 colunas de pixels pretos = 500 pixels de 16.000 (~3.1%)
        crop[:10, :50] = 0

        is_valid, ink_ratio, reason = validate_orphan_region_ink(crop, min_ink_ratio=0.01)

        assert is_valid is True
        assert ink_ratio > 0.02
        assert reason == "valid_ink"

    def test_validate_orphan_region_ink_empty_or_none(self):
        """Recorte nulo ou vazio retorna False imediatamente."""
        is_valid, ink_ratio, reason = validate_orphan_region_ink(None)
        assert is_valid is False
        assert reason == "empty_image_crop"

        empty_crop = np.zeros((0, 0, 3), dtype=np.uint8)
        is_valid, _, reason = validate_orphan_region_ink(empty_crop)
        assert is_valid is False
        assert reason == "empty_image_crop"

    def test_guards_edge_cases_repeats_ngrams_refusals_and_noisy_blank(self):
        """Cobre max_repeats <= 0 (piso 1), n-gramas > 5, recusas do VLM e ruído leve de scanner em folha branca."""
        from src.engines.ocr.guards import truncate_repetition_loops

        # 1. max_repeats <= 0 aplica piso seguro igual a 1 sem loop infinito ou falha
        out0, trunc0 = truncate_repetition_loops("ok ok ok", max_repeats=0)
        assert trunc0 is True
        assert out0 == "ok"

        # 2. Loop de 6-grama (> 5 palavras) deve ser truncado
        phrase6 = "Auditoria da Controladoria Geral do Rio"
        loop_text = " ".join([phrase6] * 5)
        truncated, was_trunc = truncate_repetition_loops(loop_text, max_repeats=3)
        assert was_trunc is True
        assert truncated.count("Auditoria da Controladoria Geral do Rio") <= 3

        # 3. Frases de recusa em bloco com Tesseract confiante são rejeitadas
        block = OcrBlock(
            block_id=7,
            lines=[
                OcrLine(
                    words=[OcrWord(text="Despacho", bbox=BBox(10, 10, 120, 30), confidence=92.0)],
                    bbox=BBox(10, 10, 120, 30),
                )
            ],
            bbox=BBox(10, 10, 120, 30),
            label="impresso",
            is_orphan=False,
        )
        refusal_res = evaluate_vlm_block_transcription(block, "Desculpe, não posso ajudar com isso.")
        assert refusal_res.accepted is False

        # 4. Fundo claro com leve ruído de digitalização (std ~ 3) deve ser rejeitado como sem tinta
        rng = np.random.default_rng(42)
        noisy_white = np.clip(250 + rng.normal(0, 3, size=(80, 200, 3)), 0, 255).astype(np.uint8)
        is_valid, _, reason = validate_orphan_region_ink(noisy_white, min_ink_ratio=0.01)
        assert is_valid is False
        assert reason == "insufficient_ink"
