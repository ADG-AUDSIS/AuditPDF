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
Guardas determinísticas anti-alucinação para auditoria e validação de transcrições de VLM.
Implementa detecção e corte de repetição degenerada, verificação de densidade de tinta em
regiões órfãs (Otsu) e checagem de similaridade/proporção contra texto confiável do Tesseract.

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

from src.engines.ocr.models import OcrBlock
from src.engines.ocr.preprocess import has_meaningful_ink
from src.utils.formatters import unwrap_markdown_fences

logger = logging.getLogger("AuditPDF.OCR.Guards")


@dataclass
class GuardResult:
    """
    Representa o resultado formal da auditoria de transcrição gerada pelo VLM.

    Atributos:
        accepted: Indica se a transcrição do VLM foi aprovada para substituir o Tesseract.
        final_text: Texto consolidado a ser gravado (transcrição do VLM ou fallback Tesseract).
        reason: Código identificador da decisão da guarda.
        similarity: Coeficiente difflib de similaridade com a leitura prévia do Tesseract [0.0, 1.0].
        length_ratio: Razão entre o tamanho da transcrição VLM e o texto original do Tesseract.
    """
    accepted: bool
    final_text: str
    reason: str
    similarity: float = 1.0
    length_ratio: float = 1.0


def truncate_repetition_loops(text: str, max_repeats: int = 4) -> Tuple[str, bool]:
    """
    Identifica e elimina laços de repetição degenerados comuns em saídas de modelos VLM pequenos:
    - Trunca repetições consecutivas de um mesmo caractere excedentes a 12 ocorrências.
    - Trunca sequências consecutivas repetidas de n-gramas de 1 a 12 tokens excedentes a max_repeats,
      preservando quebras de linha.

    Retorna uma tupla contendo (texto_higienizado, foi_truncado).
    """
    if not text:
        return ("", False)

    eff_max_repeats = max(1, int(max_repeats))
    was_truncated = False

    # 1. Trunca repetições degeneradas de um mesmo caractere (> 12 ocorrências seguidas)
    def _char_sub(m: re.Match) -> str:
        nonlocal was_truncated
        was_truncated = True
        return m.group(1) * 12

    cleaned = re.sub(r"(.)\1{12,}", _char_sub, text)

    def _dedup_seq(items: list[str]) -> list[str]:
        nonlocal was_truncated
        if len(items) <= eff_max_repeats:
            return items
        seq = list(items)
        for L in range(min(12, len(seq) // 2), 0, -1):
            i = 0
            while i + L <= len(seq):
                pattern_lower = [t.lower() for t in seq[i : i + L]]
                repeats = 1
                while i + (repeats + 1) * L <= len(seq):
                    candidate = seq[i + repeats * L : i + (repeats + 1) * L]
                    if [t.lower() for t in candidate] == pattern_lower:
                        repeats += 1
                    else:
                        break
                if repeats > eff_max_repeats:
                    keep_end = i + eff_max_repeats * L
                    discard_end = i + repeats * L
                    seq = seq[:keep_end] + seq[discard_end:]
                    was_truncated = True
                    i = keep_end
                else:
                    i += 1
        return seq

    # 2. Trunca laços por linha preservando quebras de linha, e depois linhas inteiras repetidas
    lines = cleaned.splitlines()
    had_trailing_nl = cleaned.endswith("\n")
    out_lines: list[str] = []
    for ln in lines:
        toks = ln.split()
        deduped_toks = _dedup_seq(toks)
        out_lines.append(" ".join(deduped_toks))

    if len(out_lines) > eff_max_repeats:
        out_lines = _dedup_seq(out_lines)

    cleaned_out = "\n".join(out_lines)
    if had_trailing_nl and cleaned_out:
        cleaned_out += "\n"
    return (cleaned_out, was_truncated)


def compute_text_similarity(text_a: str, text_b: str) -> float:
    """
    Calcula a similaridade difflib normalizada entre duas strings:
    - Remove acentos diacríticos (NFKD), aplica caixa baixa e colapsa espaços.
    - Retorna a métrica de proximidade textual no intervalo [0.0, 1.0].
    """
    if not text_a and not text_b:
        return 1.0
    if not text_a or not text_b:
        return 0.0

    def _norm(s: str) -> str:
        nfkd = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", s))
        no_acc = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
        return " ".join(no_acc.lower().split())

    norm_a = _norm(text_a)
    norm_b = _norm(text_b)

    if norm_a == norm_b:
        return 1.0

    return difflib.SequenceMatcher(None, norm_a, norm_b).ratio()


def validate_orphan_region_ink(
    crop_bgr: Optional[np.ndarray], min_ink_ratio: float = 0.01
) -> Tuple[bool, float, str]:
    """
    Verifica se uma região recortada apontada como órfã (manuscrito, carimbo)
    contém quantidade mínima de tinta física na imagem via binarização de Otsu invertida.

    Retorna (is_valid, ink_ratio, reason).
    """
    if crop_bgr is None or not isinstance(crop_bgr, np.ndarray) or crop_bgr.size == 0:
        return (False, 0.0, "empty_image_crop")

    try:
        is_valid, ink_ratio = has_meaningful_ink(crop_bgr, min_ink_ratio=min_ink_ratio)
        if is_valid:
            return (True, ink_ratio, "valid_ink")
        return (False, ink_ratio, "insufficient_ink")
    except Exception as e:
        logger.warning(f"Erro ao calcular razão de tinta na região: {e}")
        return (False, 0.0, f"error_processing_ink: {e}")


def evaluate_vlm_block_transcription(
    block: OcrBlock,
    vlm_text: str,
    trust_vlm: bool = False,
) -> GuardResult:
    """
    Audita a saída transcrita pelo VLM contra o bloco de OCR original:
    1. Higieniza blocos e cercas markdown. Se o texto resultante for vazio ou
       declarar explicitamente '[ilegível]' (independentemente da confiança do Tesseract),
       rejeita incondicionalmente a substituição mantendo o texto do Tesseract.
    2. Rejeita recusas conversacionais do VLM e aplica truncamento determinístico de laços repetitivos.
    3. Se o bloco for órfão, manuscrito/assinatura ou se trust_vlm=True (modo ACCURATE),
       aceita a saída higienizada sem deixar rascunhos ruidosos do Tesseract vetarem o VLM.
    4. Para blocos impressos/carimbos padrão no modo HYBRID com texto Tesseract prévio:
       - Guarda de comprimento: se tess_len >= 10, razão de comprimento fora de [0.4, 2.5]
         e confiança do Tesseract >= 55.0, rejeita (rejected_length_ratio).
       - Guarda de divergência: se bloco impresso com confiança >= 70.0 e similaridade < 0.35,
         rejeita a transcrição do VLM (rejected_low_similarity_high_conf_tess).
       - Caso contrário, aceita a transcrição enriquecida do VLM.
    """
    # 1. Higienização preliminar de cercas de código markdown preservando o conteúdo interno
    cleaned_vlm = unwrap_markdown_fences(vlm_text or "", strip_inline_code_blocks=False)

    tess_text = block.text.strip() if getattr(block, "text", None) else ""
    mean_conf = float(getattr(block, "mean_confidence", 0.0))
    label = getattr(block, "label", "impresso")
    is_handwritten = label in ("manuscrito", "assinatura", "handwriting", "signature")
    is_orphan = bool(
        getattr(block, "is_orphan", False)
        or not getattr(block, "words", None)
        or is_handwritten
    )

    norm_illegible = re.sub(r"[\[\]\(\)\.\!\s,:;\-_/]+", "", cleaned_vlm.lower())
    is_illegible_or_empty = (
        not cleaned_vlm
        or norm_illegible in {"ilegivel", "ilegível", "illegible", "indecifravel", "indecifrável"}
    )

    # Rejeição imediata e incondicional se o VLM produziu saída vazia ou declarou '[ilegível]',
    # evitando injetar o marcador literal '[ilegível]' na camada de texto pesquisável do PDF.
    if is_illegible_or_empty:
        return GuardResult(
            accepted=False,
            final_text=tess_text,
            reason="rejected_empty_vlm",
            similarity=0.0,
            length_ratio=0.0,
        )

    lower_vlm = cleaned_vlm.lower()
    _refusal_phrases = (
        "não consigo ler",
        "nao consigo ler",
        "não é possível ler",
        "nao e possivel ler",
        "não é possível transcrever",
        "nao e possivel transcrever",
        "i cannot transcribe",
        "cannot read this",
        "unable to transcribe",
        "como modelo de ia",
        "as an ai",
        "desculpe, não",
        "desculpe, nao",
        "i'm sorry",
    )
    if len(cleaned_vlm) <= 220 and any(ph in lower_vlm for ph in _refusal_phrases):
        return GuardResult(
            accepted=False,
            final_text=tess_text,
            reason="rejected_conversational_refusal",
            similarity=0.0,
            length_ratio=0.0,
        )

    # 2. Poda de laços repetitivos degenerados
    cleaned_vlm, was_truncated = truncate_repetition_loops(cleaned_vlm)

    # 3. Tratamento de blocos órfãos, manuscritos/assinaturas ou modo de prioridade ao VLM
    if is_orphan or trust_vlm:
        length_ratio = len(cleaned_vlm) / float(max(1, len(tess_text))) if tess_text else 1.0
        similarity = compute_text_similarity(tess_text, cleaned_vlm) if tess_text else 1.0
        if is_orphan:
            reason = "accepted_orphan_truncated" if was_truncated else "accepted_orphan"
        else:
            reason = "truncated_repetition_loop" if was_truncated else "accepted_trust_vlm"
        return GuardResult(
            accepted=True,
            final_text=cleaned_vlm,
            reason=reason,
            similarity=similarity,
            length_ratio=length_ratio,
        )

    # 4. Avaliação contra leitura prévia do Tesseract
    length_ratio = len(cleaned_vlm) / float(max(1, len(tess_text)))
    similarity = compute_text_similarity(tess_text, cleaned_vlm)

    # Guarda contra alucinação longa em bloco curto confiável (< 10 chars)
    if len(tess_text) < 10 and mean_conf >= 75.0 and len(cleaned_vlm) > max(24, 4 * len(tess_text)) and similarity < 0.20:
        return GuardResult(
            accepted=False,
            final_text=tess_text,
            reason="rejected_short_block_expansion",
            similarity=similarity,
            length_ratio=length_ratio,
        )

    # Guarda de comprimento desproporcional
    if (
        len(tess_text) >= 10
        and (length_ratio < 0.4 or length_ratio > 2.5)
        and mean_conf >= 55.0
    ):
        return GuardResult(
            accepted=False,
            final_text=tess_text,
            reason="rejected_length_ratio",
            similarity=similarity,
            length_ratio=length_ratio,
        )

    # Guarda de divergência semântica em bloco impresso ou carimbo de alta confiança
    label = getattr(block, "label", "impresso")
    if (label == "impresso" and mean_conf >= 70.0 and similarity < 0.35) or (
        label == "carimbo" and mean_conf >= 75.0 and similarity < 0.25
    ):
        return GuardResult(
            accepted=False,
            final_text=tess_text,
            reason="rejected_low_similarity_high_conf_tess",
            similarity=similarity,
            length_ratio=length_ratio,
        )

    # Transcrição aprovada pelas guardas
    reason = "truncated_repetition_loop" if was_truncated else "accepted"
    return GuardResult(
        accepted=True,
        final_text=cleaned_vlm,
        reason=reason,
        similarity=similarity,
        length_ratio=length_ratio,
    )
