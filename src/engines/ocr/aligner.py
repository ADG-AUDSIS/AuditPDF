"""
Motor de alinhamento espacial entre transcrições do VLM e geometria de palavras do Tesseract.
Suporta casamento difflib, redistribuição proporcional em substituições N:M e estruturação
de blocos órfãos via projeção horizontal de tinta (Otsu).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

# Importação dos modelos estruturais do pacote OCR com fallback de contingência
try:
    from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord, VlmRegion
except (ImportError, ModuleNotFoundError):
    try:
        from .models import BBox, OcrBlock, OcrLine, OcrWord, VlmRegion
    except (ImportError, ModuleNotFoundError):
        from dataclasses import dataclass, field

        @dataclass
        class BBox:
            x0: float
            y0: float
            x1: float
            y1: float

            @property
            def width(self) -> float:
                return max(0.0, self.x1 - self.x0)

            @property
            def height(self) -> float:
                return max(0.0, self.y1 - self.y0)

        @dataclass
        class OcrWord:
            text: str
            bbox: BBox
            confidence: float = 90.0
            line_index: int = 0
            source: str = "vlm_aligned"

        @dataclass
        class OcrLine:
            words: List[OcrWord] = field(default_factory=list)
            bbox: Optional[BBox] = None
            line_index: int = 0

            @property
            def text(self) -> str:
                return " ".join(w.text for w in self.words)

        @dataclass
        class OcrBlock:
            bbox: BBox
            lines: List[OcrLine] = field(default_factory=list)
            words: List[OcrWord] = field(default_factory=list)
            text: str = ""
            mean_confidence: float = 90.0
            is_orphan: bool = False
            label: str = "impresso"

        @dataclass
        class VlmRegion:
            bbox: BBox
            label: str = "impresso"
            confidence: float = 90.0

logger = logging.getLogger("AuditPDF.OCR.Aligner")


def _create_bbox(x0: float, y0: float, x1: float, y1: float) -> BBox:
    """Instancia uma BBox garantindo conversão explícita para float."""
    return BBox(x0=float(x0), y0=float(y0), x1=float(x1), y1=float(y1))


def _create_ocr_word(
    text: str, bbox: BBox, confidence: float, line_index: int, source: str
) -> OcrWord:
    """Instancia um OcrWord compatível com as possíveis assinaturas do modelo."""
    try:
        return OcrWord(
            text=text,
            bbox=bbox,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
    except TypeError:
        try:
            return OcrWord(
                text=text, bbox=bbox, confidence=confidence, line_index=line_index
            )
        except TypeError:
            try:
                return OcrWord(text=text, bbox=bbox, confidence=confidence)
            except TypeError:
                return OcrWord(text=text, bbox=bbox)


def _create_ocr_line(words: List[OcrWord], bbox: BBox, line_index: int) -> OcrLine:
    """Instancia uma OcrLine compatível com as possíveis assinaturas do modelo."""
    line_text = " ".join(w.text for w in words)
    try:
        return OcrLine(words=words, bbox=bbox, line_index=line_index, text=line_text)
    except TypeError:
        try:
            return OcrLine(words=words, bbox=bbox, line_index=line_index)
        except TypeError:
            try:
                return OcrLine(words=words, bbox=bbox)
            except TypeError:
                return OcrLine(words, bbox)


def normalize_token_for_match(token: str) -> str:
    """
    Normaliza um token individual para casamento determinístico difflib:
    - Aplica normalização NFKC do Unicode e conversão para minúsculas.
    - Remove pontuação das extremidades periféricas (strip).
    - Preserva o token intacto caso seja composto exclusivamente por pontuações (miolo).
    """
    if not token:
        return ""
    norm = unicodedata.normalize("NFKC", token).lower()
    chars_to_strip = '.,;:!?()[]{}"\'«»-'
    stripped = norm.strip(chars_to_strip)
    return stripped if stripped else norm


def tokenize_vlm_text(text: str) -> List[str]:
    """
    Higieniza e tokeniza a transcrição textual fornecida pelo VLM:
    - Remove cercas triplas de código markdown (```...```).
    - Preserva o conteúdo textual útil e divide por whitespaces em tokens não vazios.
    """
    if not text:
        return []
    # Remove blocos completos com cercas triplas (ex.: ```markdown ... ``` ou ``` ... ```)
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    # Remove eventuais marcadores residuais de cercas
    cleaned = cleaned.replace("```", " ")
    return [tok for tok in cleaned.split() if tok]


def interpolate_words_in_bbox(
    tokens: List[str],
    target_bbox: BBox,
    confidence: float = 90.0,
    line_index: int = 0,
    source: str = "vlm_interpolated",
) -> List[OcrWord]:
    """
    Dada uma lista de tokens e uma caixa delimitadora (target_bbox), distribui
    horizontalmente as caixas de cada token proporcionalmente à quantidade de
    caracteres (max(1, len(tok))), inserindo um pequeno espaçamento virtual
    equivalente a 1 caractere de espaço entre palavras para evitar colisão visual.

    Garante matematicamente que todas as caixas de palavras fiquem estritamente
    contidas dentro do intervalo [target_bbox.x0, target_bbox.x1].
    """
    if not tokens:
        return []

    x0 = float(target_bbox.x0)
    x1 = float(target_bbox.x1)
    y0 = float(target_bbox.y0)
    y1 = float(target_bbox.y1)

    total_width = max(1.0, x1 - x0)
    n_tokens = len(tokens)

    # Caso trivial: apenas 1 palavra preenche a extensão da caixa alvo
    if n_tokens == 1:
        box = _create_bbox(x0, y0, x1, y1)
        word = _create_ocr_word(
            text=tokens[0],
            bbox=box,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        return [word]

    # Distribuição proporcional ponderada pela contagem de caracteres
    char_weights = [max(1, len(tok)) for tok in tokens]
    # Espaço virtual de 1 unidade entre palavras adjacentes
    virtual_spaces = n_tokens - 1
    total_weight = sum(char_weights) + float(virtual_spaces)

    unit_width = total_width / total_weight
    gap_width = 1.0 * unit_width

    words: List[OcrWord] = []
    current_x = x0

    for i, tok in enumerate(tokens):
        w_len = char_weights[i] * unit_width
        word_x0 = current_x
        word_x1 = current_x + w_len

        # O último token é ancorado exatamente no limite direito para absorver erros de arredondamento
        if i == n_tokens - 1:
            word_x1 = x1

        # Clamping estrito para garantir que as palavras permaneçam dentro de target_bbox
        clamped_x0 = max(x0, min(word_x0, x1 - 0.5))
        clamped_x1 = max(clamped_x0 + 0.5, min(word_x1, x1))

        box = _create_bbox(
            round(clamped_x0, 2),
            round(y0, 2),
            round(clamped_x1, 2),
            round(y1, 2),
        )
        word = _create_ocr_word(
            text=tok,
            bbox=box,
            confidence=confidence,
            line_index=line_index,
            source=source,
        )
        words.append(word)

        # Incrementa o cursor horizontal para o próximo token
        current_x = word_x1 + gap_width

    return words


def detect_horizontal_text_bands(
    crop_bgr: Optional[np.ndarray],
    bbox: BBox,
    num_expected_lines: int,
) -> List[BBox]:
    """
    Detecta as faixas horizontais de texto em uma região do documento:
    - Se a imagem de recorte (crop_bgr) estiver disponível, binariza via Otsu invertido
      e calcula o perfil de projeção horizontal (np.sum(ink, axis=1)).
    - Se o número de faixas detectadas corresponder à quantidade de linhas esperadas,
      mapeia as faixas de pixels para as coordenadas absolutas da bbox.
    - Se crop_bgr for None ou se a contagem não bater, reparte a altura de bbox
      uniformemente em faixas com 10% de padding vertical entre elas.
    """
    n_lines = max(1, num_expected_lines)
    x0, y0, x1, y1 = float(bbox.x0), float(bbox.y0), float(bbox.x1), float(bbox.y1)
    total_h = max(1.0, y1 - y0)

    def _uniform_bands() -> List[BBox]:
        """Divisão geométrica uniforme de fallback."""
        bands: List[BBox] = []
        slot_h = total_h / n_lines
        pad = slot_h * 0.10  # 10% de padding vertical
        for k in range(n_lines):
            by0 = y0 + k * slot_h + pad
            by1 = y0 + (k + 1) * slot_h - pad
            if by1 <= by0:
                by0 = y0 + k * slot_h
                by1 = y0 + (k + 1) * slot_h
            bands.append(_create_bbox(x0, round(by0, 2), x1, round(by1, 2)))
        return bands

    if crop_bgr is None or not isinstance(crop_bgr, np.ndarray) or crop_bgr.size == 0:
        return _uniform_bands()

    crop_h, crop_w = crop_bgr.shape[:2]
    if crop_h < 5 or crop_w < 5:
        return _uniform_bands()

    try:
        # Conversão em escala de cinza e binarização Otsu invertida (tinta = 255, fundo = 0)
        gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if len(crop_bgr.shape) == 3 else crop_bgr
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # Perfil de projeção horizontal
        ink_profile = np.sum(thresh > 0, axis=1)

        # Limiar de tinta por linha de varredura (1% da largura do crop)
        min_ink_pixels = max(1.0, 0.01 * crop_w)
        has_ink = ink_profile >= min_ink_pixels

        # Agrupamento de linhas consecutivas contendo tinta
        raw_bands: List[Tuple[int, int]] = []
        in_band = False
        start_y = 0
        for y in range(crop_h):
            if has_ink[y] and not in_band:
                in_band = True
                start_y = y
            elif not has_ink[y] and in_band:
                in_band = False
                if (y - start_y) >= 3:  # Altura mínima de 3 pixels
                    raw_bands.append((start_y, y))
        if in_band and (crop_h - start_y) >= 3:
            raw_bands.append((start_y, crop_h))

        # Fusão de faixas excessivamente próximas (gap < 4 pixels)
        merged_bands: List[Tuple[int, int]] = []
        for band in raw_bands:
            if not merged_bands:
                merged_bands.append(band)
            else:
                prev_s, prev_e = merged_bands[-1]
                if band[0] - prev_e < 4:
                    merged_bands[-1] = (prev_s, band[1])
                else:
                    merged_bands.append(band)

        # Reconcilia quantidade de faixas detectadas com n_lines evitando fallback cego para _uniform_bands
        if merged_bands:
            reconciled = list(merged_bands)
            # Se detectou mais faixas que linhas esperadas (ruído/sublinhado), funde os pares com menor gap
            while len(reconciled) > n_lines and len(reconciled) >= 2:
                best_idx = 0
                best_gap = float("inf")
                for idx in range(len(reconciled) - 1):
                    gap = reconciled[idx + 1][0] - reconciled[idx][1]
                    if gap < best_gap:
                        best_gap = gap
                        best_idx = idx
                merged_pair = (reconciled[best_idx][0], reconciled[best_idx + 1][1])
                reconciled[best_idx : best_idx + 2] = [merged_pair]

            # Se detectou menos faixas que linhas esperadas (linhas coladas), subdivide a faixa mais alta
            while len(reconciled) < n_lines:
                tallest_idx = max(
                    range(len(reconciled)),
                    key=lambda idx: reconciled[idx][1] - reconciled[idx][0],
                )
                sy, ey = reconciled[tallest_idx]
                if (ey - sy) < 4:
                    break
                mid = (sy + ey) // 2
                reconciled[tallest_idx : tallest_idx + 1] = [(sy, mid), (mid, ey)]

            if len(reconciled) == n_lines:
                detected_boxes: List[BBox] = []
                for sy, ey in reconciled:
                    by0 = y0 + (sy / float(crop_h)) * total_h
                    by1 = y0 + (ey / float(crop_h)) * total_h
                    detected_boxes.append(_create_bbox(x0, round(by0, 2), x1, round(by1, 2)))
                return detected_boxes

    except Exception as e:
        logger.debug(f"Falha na detecção morfológica de faixas de texto: {e}")

    # Fallback determinístico uniforme
    return _uniform_bands()


def _align_orphan_block(
    bbox: BBox,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
) -> List[OcrLine]:
    """
    Estrutura linhas e palavras para blocos órfãos (ex.: manuscritos, carimbos)
    ou blocos de baixa confiança:
    - Permite até 35 linhas conforme a quantidade de linhas e palavras (sem limite artificial de 5).
    - Obtém faixas horizontais via detecção morfológica ou divisão uniforme.
    - Interpola palavras limitando a altura individual a no máximo 90.0 px centralizadas na faixa da linha.
    """
    if not vlm_text:
        return []

    # Divide o texto do VLM em linhas não vazias
    raw_lines = [ln.strip() for ln in vlm_text.splitlines() if ln.strip()]
    if not raw_lines:
        return []

    # Se houver linhas com muitos tokens em uma caixa alta, particiona em múltiplas linhas (até 35)
    if bbox.height > 60.0:
        words_per_line = max(5, min(12, int(np.ceil(bbox.width / 120.0))))
        partitioned: List[str] = []
        for line_str in raw_lines:
            line_tokens = line_str.split()
            if len(line_tokens) > int(words_per_line * 1.5) and len(partitioned) < 35:
                for i in range(0, len(line_tokens), words_per_line):
                    chunk = " ".join(line_tokens[i : i + words_per_line])
                    if chunk:
                        partitioned.append(chunk)
            else:
                partitioned.append(line_str)
        raw_lines = partitioned[:35]
    else:
        raw_lines = raw_lines[:35]

    # Localiza as caixas delimitadoras para cada linha
    bands = detect_horizontal_text_bands(crop_bgr, bbox, len(raw_lines))

    ocr_lines: List[OcrLine] = []
    for idx, line_str in enumerate(raw_lines):
        line_bbox = bands[idx] if idx < len(bands) else bands[-1]
        words_tokens = line_str.split()

        if words_tokens:
            words = interpolate_words_in_bbox(
                tokens=words_tokens,
                target_bbox=line_bbox,
                confidence=88.0,
                line_index=idx,
                source="vlm_orphan",
            )
            # Limita a altura das palavras individuais (word_h <= 90.0 px) centralizadas na faixa da linha
            for w_i, w in enumerate(words):
                if hasattr(w, "word_index"):
                    w.word_index = w_i
                w_h = w.bbox.height
                if w_h > 90.0:
                    mid_y = (w.bbox.y0 + w.bbox.y1) / 2.0
                    w.bbox = _create_bbox(
                        w.bbox.x0,
                        round(mid_y - 45.0, 2),
                        w.bbox.x1,
                        round(mid_y + 45.0, 2),
                    )
        else:
            words = []

        # Ajusta também a altura da caixa da linha se superior a 90.0 px
        line_h = line_bbox.height
        if line_h > 90.0:
            mid_y = (line_bbox.y0 + line_bbox.y1) / 2.0
            line_bbox = _create_bbox(
                line_bbox.x0,
                round(mid_y - 45.0, 2),
                line_bbox.x1,
                round(mid_y + 45.0, 2),
            )

        line = _create_ocr_line(words=words, bbox=line_bbox, line_index=idx)
        ocr_lines.append(line)

    return ocr_lines


def layout_orphan_block_lines(
    bbox: BBox,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
) -> List[OcrLine]:
    """
    Estrutura linhas e palavras para blocos órfãos (compatibilidade retroativa).
    Delega para _align_orphan_block.
    """
    return _align_orphan_block(bbox=bbox, vlm_text=vlm_text, crop_bgr=crop_bgr)


def align_vlm_to_tesseract_block(block: OcrBlock, vlm_text: str) -> List[OcrLine]:
    """
    Casa a transcrição textual de alta qualidade do VLM com a geometria de palavras do Tesseract:
    - Se o bloco for órfão (sem palavras no Tesseract), delega para layout_orphan_block_lines.
    - Executa casamento difflib.SequenceMatcher entre tokens normalizados.
    - Trata tags de alinhamento:
        * 'equal': preserva bbox do Tesseract e usa texto/acentuação do VLM.
        * 'replace' 1:1: preserva bbox e line_index de cada palavra original.
        * 'replace' N:M: calcula união de caixas e interpola proporcionalmente por caractere.
        * 'insert': calcula caixa âncora adjacente e interpola novos tokens.
        * 'delete': descarta artefatos e ruídos espúrios do Tesseract.
    - Reagrupa o resultado final por line_index em instâncias de OcrLine com BBox recalculada.
    """
    tess_words: List[OcrWord] = list(getattr(block, "words", []))

    # Caso órfão: bloco sem palavras extraídas previamente pelo Tesseract
    if not tess_words:
        return layout_orphan_block_lines(block.bbox, vlm_text)

    vlm_tokens = tokenize_vlm_text(vlm_text)
    if not vlm_tokens:
        # Se o VLM retornou texto vazio, preserva as linhas originais do bloco Tesseract
        return list(getattr(block, "lines", []))

    # Normalização de tokens para alinhamento estrutural robusto
    norm_tess = [normalize_token_for_match(w.text) for w in tess_words]
    norm_vlm = [normalize_token_for_match(t) for t in vlm_tokens]

    matcher = difflib.SequenceMatcher(None, norm_tess, norm_vlm, autojunk=False)
    opcodes = matcher.get_opcodes()

    result_words: List[OcrWord] = []

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            # Casamento 1:1 exato: mantém caixa do Tesseract e atualiza com grafia e acentuação do VLM
            for k in range(i2 - i1):
                tw = tess_words[i1 + k]
                vlm_tok = vlm_tokens[j1 + k]
                conf = max(float(getattr(tw, "confidence", 90.0)), 92.0)
                word = _create_ocr_word(
                    text=vlm_tok,
                    bbox=tw.bbox,
                    confidence=conf,
                    line_index=getattr(tw, "line_index", 0),
                    source="vlm_aligned",
                )
                result_words.append(word)

        elif tag == "replace":
            sub_tess = tess_words[i1:i2]
            sub_vlm = vlm_tokens[j1:j2]

            if (i2 - i1) == (j2 - j1):
                # Substituição 1:1: cada palavra do VLM recebe exatamente a caixa e linha do Tesseract
                for k in range(i2 - i1):
                    tw = sub_tess[k]
                    vlm_tok = sub_vlm[k]
                    conf = max(float(getattr(tw, "confidence", 85.0)), 90.0)
                    word = _create_ocr_word(
                        text=vlm_tok,
                        bbox=tw.bbox,
                        confidence=conf,
                        line_index=getattr(tw, "line_index", 0),
                        source="vlm_aligned",
                    )
                    result_words.append(word)
            else:
                # Substituição N:M (diferente quantidade de tokens)
                lines_map: Dict[int, List[OcrWord]] = {}
                for tw in sub_tess:
                    l_idx = getattr(tw, "line_index", 0)
                    lines_map.setdefault(l_idx, []).append(tw)

                if len(lines_map) == 1:
                    # Todas as palavras substituídas pertencem à mesma linha física
                    l_idx = next(iter(lines_map.keys()))
                    union_x0 = min(w.bbox.x0 for w in sub_tess)
                    union_y0 = min(w.bbox.y0 for w in sub_tess)
                    union_x1 = max(w.bbox.x1 for w in sub_tess)
                    union_y1 = max(w.bbox.y1 for w in sub_tess)
                    union_bbox = _create_bbox(union_x0, union_y0, union_x1, union_y1)

                    interp = interpolate_words_in_bbox(
                        tokens=sub_vlm,
                        target_bbox=union_bbox,
                        confidence=90.0,
                        line_index=l_idx,
                        source="vlm_aligned",
                    )
                    result_words.extend(interp)
                else:
                    # Múltiplas linhas do bloco abrangidas pela substituição N:M
                    line_items = list(lines_map.items())
                    line_bboxes = []
                    for _, words_in_l in line_items:
                        lx0 = min(w.bbox.x0 for w in words_in_l)
                        ly0 = min(w.bbox.y0 for w in words_in_l)
                        lx1 = max(w.bbox.x1 for w in words_in_l)
                        ly1 = max(w.bbox.y1 for w in words_in_l)
                        line_bboxes.append(_create_bbox(lx0, ly0, lx1, ly1))

                    total_m = len(sub_vlm)
                    n_lines_count = len(line_items)
                    widths = [max(1.0, b.x1 - b.x0) for b in line_bboxes]
                    sum_w = max(1.0, sum(widths))
                    char_counts = [
                        max(1.0, float(sum(len(w.text) for w in words_in_l)))
                        for _, words_in_l in line_items
                    ]
                    sum_chars = max(1.0, sum(char_counts))
                    weights = [
                        0.70 * (char_counts[idx] / sum_chars) + 0.30 * (widths[idx] / sum_w)
                        for idx in range(n_lines_count)
                    ]

                    # Reparte tokens ponderando quantidade de caracteres originais e largura da linha
                    if total_m >= n_lines_count:
                        counts = [max(1, int(round(total_m * w))) for w in weights]
                        diff = total_m - sum(counts)
                        if diff != 0:
                            counts[-1] = max(1, counts[-1] + diff)
                    else:
                        counts = [
                            1 if c_i < total_m else 0 for c_i in range(n_lines_count)
                        ]

                    vlm_idx = 0
                    for l_i, (l_idx, _) in enumerate(line_items):
                        n_toks = counts[l_i]
                        toks_for_l = sub_vlm[vlm_idx : vlm_idx + n_toks]
                        vlm_idx += n_toks
                        if toks_for_l:
                            interp = interpolate_words_in_bbox(
                                tokens=toks_for_l,
                                target_bbox=line_bboxes[l_i],
                                confidence=90.0,
                                line_index=l_idx,
                                source="vlm_aligned",
                            )
                            result_words.extend(interp)

        elif tag == "insert":
            # Inserção de tokens gerados pelo VLM inexistentes no Tesseract
            insert_vlm = vlm_tokens[j1:j2]
            if not insert_vlm:
                continue

            prev_word = tess_words[i1 - 1] if i1 > 0 else None
            next_word = tess_words[i1] if i1 < len(tess_words) else None

            # Determinação da caixa âncora vizinha
            if (
                prev_word is not None
                and next_word is not None
                and getattr(prev_word, "line_index", 0)
                == getattr(next_word, "line_index", 0)
            ):
                target_l_idx = getattr(prev_word, "line_index", 0)
                ax0 = float(prev_word.bbox.x1)
                ax1 = float(next_word.bbox.x0)
                ay0 = min(float(prev_word.bbox.y0), float(next_word.bbox.y0))
                ay1 = max(float(prev_word.bbox.y1), float(next_word.bbox.y1))
                if ax1 <= ax0 + 2.0:
                    prev_w = max(1.0, float(prev_word.bbox.x1) - float(prev_word.bbox.x0))
                    next_w = max(1.0, float(next_word.bbox.x1) - float(next_word.bbox.x0))
                    mid_x = (ax0 + ax1) / 2.0
                    min_left = max(float(block.bbox.x0), float(prev_word.bbox.x0) + 0.75 * prev_w)
                    max_right = min(float(block.bbox.x1), float(next_word.bbox.x1) - 0.75 * next_w)
                    ax0 = max(min_left, mid_x - 10.0)
                    ax1 = min(max_right, mid_x + 10.0)
                    if ax1 <= ax0 + 2.0:
                        ax0 = max(float(block.bbox.x0), mid_x - 1.5)
                        ax1 = min(float(block.bbox.x1), ax0 + 3.0)
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            elif prev_word is not None:
                target_l_idx = getattr(prev_word, "line_index", 0)
                ay0 = float(prev_word.bbox.y0)
                ay1 = float(prev_word.bbox.y1)
                ax0 = float(prev_word.bbox.x1)
                pw = max(10.0, float(prev_word.bbox.x1) - float(prev_word.bbox.x0))
                ax1 = min(float(block.bbox.x1), ax0 + pw * len(insert_vlm))
                if ax1 <= ax0 + 2.0:
                    ax1 = min(float(block.bbox.x1), ax0 + 30.0)
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            elif next_word is not None:
                target_l_idx = getattr(next_word, "line_index", 0)
                ay0 = float(next_word.bbox.y0)
                ay1 = float(next_word.bbox.y1)
                ax1 = float(next_word.bbox.x0)
                nw = max(10.0, float(next_word.bbox.x1) - float(next_word.bbox.x0))
                ax0 = max(float(block.bbox.x0), ax1 - nw * len(insert_vlm))
                if ax0 >= ax1 - 2.0:
                    ax0 = max(float(block.bbox.x0), ax1 - 30.0)
                anchor_bbox = _create_bbox(ax0, ay0, ax1, ay1)

            else:
                target_l_idx = 0
                anchor_bbox = block.bbox

            interp = interpolate_words_in_bbox(
                tokens=insert_vlm,
                target_bbox=anchor_bbox,
                confidence=88.0,
                line_index=target_l_idx,
                source="vlm_interpolated",
            )
            result_words.extend(interp)

        elif tag == "delete":
            # Descarta palavras do Tesseract consideradas ruído espúrio
            continue

    if not result_words:
        return []

    # Reagrupamento das palavras geradas por line_index
    grouped_lines: Dict[int, List[OcrWord]] = {}
    for w in result_words:
        l_idx = getattr(w, "line_index", 0)
        grouped_lines.setdefault(l_idx, []).append(w)

    reconstructed_lines: List[OcrLine] = []
    for l_idx in sorted(grouped_lines.keys()):
        words_in_line = grouped_lines[l_idx]
        # Ordena as palavras da linha da esquerda para a direita (x0 ascendente)
        words_in_line.sort(key=lambda w: w.bbox.x0)
        for w_i, w in enumerate(words_in_line):
            if hasattr(w, "word_index"):
                w.word_index = w_i
            if hasattr(w, "line_index"):
                w.line_index = l_idx
        lx0 = min(w.bbox.x0 for w in words_in_line)
        ly0 = min(w.bbox.y0 for w in words_in_line)
        lx1 = max(w.bbox.x1 for w in words_in_line)
        ly1 = max(w.bbox.y1 for w in words_in_line)
        line_box = _create_bbox(lx0, ly0, lx1, ly1)
        line = _create_ocr_line(words=words_in_line, bbox=line_box, line_index=l_idx)
        reconstructed_lines.append(line)

    return reconstructed_lines


def validate_and_align(
    block: OcrBlock,
    vlm_text: str,
    crop_bgr: Optional[np.ndarray] = None,
) -> Tuple[bool, List[OcrLine], str]:
    """
    Valida e alinha a transcrição visual com a geometria do bloco:
    - Se (block.is_orphan and not block.words) ou (block.label in ("manuscrito", "assinatura") and block.mean_confidence < 65.0):
      trata diretamente via _align_orphan_block, evitando que o length_ratio descarte o texto VLM.
    - Caso contrário, avalia pelas guardas anti-alucinação e alinha via align_vlm_to_tesseract_block.
    Retorna tupla: (accepted: bool, lines: List[OcrLine], decision: str).
    """
    is_orphan_cond = (
        getattr(block, "is_orphan", False)
        or not getattr(block, "words", [])
    )
    is_handwritten_low_conf = (
        getattr(block, "label", "impresso") in ("manuscrito", "assinatura")
        and float(getattr(block, "mean_confidence", 0.0)) < 65.0
    )

    if is_orphan_cond or is_handwritten_low_conf:
        # Poda de cercas e repetições
        cleaned = re.sub(r"```[\s\S]*?```", " ", vlm_text or "").replace("```", " ").strip()
        stripped_lower = re.sub(r"[\[\]\.\s]+", "", cleaned.lower())
        if not cleaned or stripped_lower in {"ilegível", "ilegivel", "illegible", ""}:
            return (False, list(getattr(block, "lines", [])), "rejected_empty_vlm")

        from src.engines.ocr.guards import truncate_repetition_loops
        cleaned, was_truncated = truncate_repetition_loops(cleaned)

        lines = _align_orphan_block(bbox=block.bbox, vlm_text=cleaned, crop_bgr=crop_bgr)
        decision = "accepted_orphan_truncated" if was_truncated else "accepted_orphan"
        return (True, lines, decision)

    # Blocos padrão avaliados contra as guardas completas
    from src.engines.ocr.guards import evaluate_vlm_block_transcription
    guard = evaluate_vlm_block_transcription(block, vlm_text)
    if guard.accepted:
        lines = align_vlm_to_tesseract_block(block, guard.final_text)
        return (True, lines, guard.reason)
    else:
        return (False, list(getattr(block, "lines", [])), guard.reason)
