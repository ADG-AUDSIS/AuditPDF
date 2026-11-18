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

import cv2
import numpy as np

# Importação dos modelos estruturais do pacote OCR com fallback de contingência
try:
    from src.engines.ocr.models import BBox, OcrBlock
except (ImportError, ModuleNotFoundError):
    try:
        from .models import BBox, OcrBlock
    except (ImportError, ModuleNotFoundError):
        from dataclasses import field
        from typing import List

        @dataclass
        class BBox:
            x0: float
            y0: float
            x1: float
            y1: float

        @dataclass
        class OcrBlock:
            bbox: BBox
            lines: List = field(default_factory=list)
            words: List = field(default_factory=list)
            text: str = ""
            mean_confidence: float = 90.0
            is_orphan: bool = False
            label: str = "impresso"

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
    - Trunca sequências consecutivas repetidas de n-gramas de 1 a 5 tokens excedentes a max_repeats.

    Retorna uma tupla contendo (texto_higienizado, foi_truncado).
    """
    if not text:
        return ("", False)

    was_truncated = False

    # 1. Trunca repetições degeneradas de um mesmo caractere (> 12 ocorrências seguidas)
    def _char_sub(m: re.Match) -> str:
        nonlocal was_truncated
        was_truncated = True
        return m.group(1) * 12

    cleaned = re.sub(r"(.)\1{12,}", _char_sub, text)

    # 2. Trunca laços de repetição de n-gramas de palavras (comprimentos de 5 descendo até 1)
    tokens = cleaned.split()
    if len(tokens) <= max_repeats:
        return (cleaned, was_truncated)

    tokens_modified = False
    for L in (5, 4, 3, 2, 1):
        i = 0
        while i + L <= len(tokens):
            pattern = tokens[i : i + L]
            pattern_lower = [t.lower() for t in pattern]

            # Contabiliza ocorrências consecutivas do mesmo padrão L-grama
            repeats = 1
            while i + (repeats + 1) * L <= len(tokens):
                candidate = tokens[i + repeats * L : i + (repeats + 1) * L]
                if [t.lower() for t in candidate] == pattern_lower:
                    repeats += 1
                else:
                    break

            if repeats > max_repeats:
                # Mantém no máximo max_repeats ocorrências do bloco e elimina o excesso
                keep_end = i + max_repeats * L
                discard_end = i + repeats * L
                tokens = tokens[:keep_end] + tokens[discard_end:]
                tokens_modified = True
                was_truncated = True
                i = keep_end
            else:
                i += 1

    if tokens_modified:
        cleaned = " ".join(tokens)

    return (cleaned, was_truncated)


def compute_text_similarity(text_a: str, text_b: str) -> float:
    """
    Calcula a similaridade difflib normalizada entre duas strings:
    - Aplica normalização NFKC, caixa baixa e colapso de espaços múltiplos.
    - Retorna a métrica de proximidade textual no intervalo [0.0, 1.0].
    """
    if not text_a and not text_b:
        return 1.0
    if not text_a or not text_b:
        return 0.0

    norm_a = " ".join(unicodedata.normalize("NFKC", text_a).lower().split())
    norm_b = " ".join(unicodedata.normalize("NFKC", text_b).lower().split())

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
        gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if len(crop_bgr.shape) == 3 else crop_bgr
        # Binarização com Otsu invertido: tinta = 255, fundo de papel = 0
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        ink_pixels = int(np.sum(thresh > 0))
        total_pixels = max(1, thresh.size)
        ink_ratio = float(ink_pixels) / float(total_pixels)

        if ink_ratio >= min_ink_ratio:
            return (True, ink_ratio, "valid_ink")
        else:
            return (False, ink_ratio, "insufficient_ink")
    except Exception as e:
        logger.warning(f"Erro ao calcular razão de tinta na região: {e}")
        return (False, 0.0, f"error_processing_ink: {e}")


def evaluate_vlm_block_transcription(block: OcrBlock, vlm_text: str) -> GuardResult:
    """
    Audita a saída transcrita pelo VLM contra o bloco de OCR original:
    1. Higieniza blocos e cercas markdown. Se o texto resultante for vazio ou
       declarar explicitamente '[ilegível]' enquanto o Tesseract possuía leitura prévia
       com confiança >= 60.0, rejeita a substituição mantendo o texto do Tesseract.
    2. Aplica truncamento determinístico de laços repetitivos degenerados.
    3. Se o bloco for órfão (is_orphan ou sem palavras no Tesseract), aceita a saída higienizada.
    4. Para blocos com texto Tesseract prévio:
       - Guarda de comprimento: se tess_len >= 10, razão de comprimento fora de [0.4, 2.5]
         e confiança do Tesseract >= 55.0, rejeita (rejected_length_ratio).
       - Guarda de divergência: se bloco impresso com confiança >= 70.0 e similaridade < 0.35,
         rejeita a transcrição do VLM (rejected_low_similarity_high_conf_tess).
       - Caso contrário, aceita a transcrição enriquecida do VLM.
    """
    # 1. Higienização preliminar de cercas de código markdown e espaços
    cleaned_vlm = re.sub(r"```[\s\S]*?```", " ", vlm_text or "").replace("```", " ").strip()

    tess_text = block.text.strip() if getattr(block, "text", None) else ""
    mean_conf = float(getattr(block, "mean_confidence", 0.0))
    is_orphan = bool(
        getattr(block, "is_orphan", False)
        or not getattr(block, "words", None)
        or (
            getattr(block, "label", "impresso") in ("manuscrito", "assinatura")
            and mean_conf < 65.0
        )
    )

    is_illegible_or_empty = (
        not cleaned_vlm
        or cleaned_vlm.lower() in {"[ilegível]", "[ilegivel]", "ilegível", "ilegivel", "[illegible]", "illegible"}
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

    # 2. Poda de laços repetitivos degenerados
    cleaned_vlm, was_truncated = truncate_repetition_loops(cleaned_vlm)

    # 3. Tratamento de blocos órfãos (manuscritos, carimbos sem palavras do Tesseract)
    if is_orphan:
        reason = "accepted_orphan_truncated" if was_truncated else "accepted_orphan"
        return GuardResult(
            accepted=True,
            final_text=cleaned_vlm,
            reason=reason,
            similarity=1.0,
            length_ratio=1.0,
        )

    # 4. Avaliação contra leitura prévia do Tesseract
    length_ratio = len(cleaned_vlm) / float(max(1, len(tess_text)))
    similarity = compute_text_similarity(tess_text, cleaned_vlm)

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

    # Guarda de divergência semântica em bloco impresso de alta confiança
    label = getattr(block, "label", "impresso")
    if label == "impresso" and mean_conf >= 70.0 and similarity < 0.35:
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
