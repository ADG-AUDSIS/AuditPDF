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
Localizador de Entidades de Auditoria (AuditNER) e Validação Matemática do Módulo 11.
Mapeia CPFs, CNPJs, datas processuais (numéricas e por extenso), valores monetários,
processos administrativos/SEI, e-mails, telefones e nomes em contexto LGPD.
Suporta fallback OCR em folhas digitalizadas, exportação Excel e tarjamento digital PDF.
AuditPDF - CGM-Rio.
"""
import datetime
import logging
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz

from src.config.constants import BATCH_SIZE
from src.core.memory_governor import MemoryGovernor
from src.utils.formatters import (
    PII_ENTITY_TYPES,
    format_cnpj,
    format_cpf,
    mask_pii_value,
    sanitize_excel_text,
)

logger = logging.getLogger("AuditPDF.AuditNER")


@dataclass
class NEREntity:
    entity_type: str         # "CPF", "CNPJ", "VALOR_BRL", "DATA", "PROCESSO_SEI", "EMAIL", "TELEFONE", "PESSOA_LGPD", "TARJA_MANUAL"
    raw_value: str
    normalized_value: str
    is_valid_mod11: bool
    page_number: int         # 1-based
    bbox: tuple[float, float, float, float]  # (x0, y0, x1, y1) em pontos do PDF
    bboxes: tuple[tuple[float, float, float, float], ...] = ()
    entity_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    is_manual: bool = False


class AuditNER:
    """Extração, validação algorítmica e tarjamento de dados sensíveis e entidades institucionais."""

    _RE_PROCESSO = re.compile(
        r"\b(?:SEI[-\s]*)?\d{2,6}/\d{3}\.?\d{3}/\d{4}\b|\b\d{5}\.\d{6}/\d{4}-\d{2}\b"
    )
    _RE_CNPJ = re.compile(
        r"(?<!\d)(?:\d{2}(?:\.\s*|\s)?\d{3}(?:\.\s*|\s)?\d{3}\s*/\s*\d{4}(?:-\s*|\s)?\d{2}|\d{14})(?!\d)"
    )
    _RE_CPF = re.compile(
        r"(?<!\d)\d{3}(?:\.\s*|\s)?\d{3}(?:\.\s*|\s)?\d{3}(?:-\s*|\s)?\d{2}(?!\d|/\d{4}-?\d{2})"
    )
    _RE_VALOR = re.compile(
        r"(?:-\s*)?(?:R\$|RS)\s*(?:\(\s*)?-?\s*(?:\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:,\d{2})?)(?:\s*\))?"
    )
    _RE_DATA_NUM = re.compile(r"\b([0-3]?\d)[/\.-]([01]?\d)[/\.-]((?:19|20)\d{2})\b")
    _RE_DATA_ISO = re.compile(r"\b((?:19|20)\d{2})-([01]\d)-([0-3]\d)\b")
    _RE_DATA_EXT = re.compile(
        r"\b([0-3]?\d(?:º|°)?)\s+de\s+"
        r"(janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
        r"\s+de\s+((?:19|20)\d{2})\b",
        re.IGNORECASE,
    )
    _RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _RE_TEL = re.compile(
        r"(?<!\d)(?:"
        r"\+55\s*(?:\([1-9]\d\)|[1-9]\d)\s*(?:9\s?)?\d{4}[-\.\s]?\d{4}"
        r"|\([1-9]\d\)\s*(?:9\s?)?\d{4}[-\.\s]?\d{4}"
        r"|[1-9]\d\s+(?:9\s?)?\d{4}[-\.]\d{4}"
        r")(?!\d)"
    )
    _RE_PESSOA = re.compile(
        r"(?i:Servidor(?:a)?|Interessad[oa]|Requerente|Contratad[oa]|Representante|"
        r"Respons[aá]vel|Auditor(?:a)?|Nome|Sr\.?\(?a?\)?|Signat[aá]ri[oa])\s*[:\-]\s*"
        r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ](?:[a-záéíóúâêôãõç'’]+|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{1,}|\.)"
        r"(?:[ \t]+(?:da|de|do|dos|das|e|DA|DE|DO|DOS|DAS|E|"
        r"[A-ZÁÉÍÓÚÂÊÔÃÕÇ](?:[a-záéíóúâêôãõç'’]+|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{1,}|\.))){1,11})"
    )

    @staticmethod
    def validate_cpf_modulo11(cpf_raw: Optional[str]) -> bool:
        """
        Validação matemática oficial do algoritmo Módulo 11 da Receita Federal para CPFs.
        Calcula os dois dígitos verificadores e rejeita sequências repetidas.
        """
        if not isinstance(cpf_raw, str) or not cpf_raw:
            return False
        digits = [int(c) for c in re.sub(r"\D", "", cpf_raw)]
        if len(digits) != 11:
            return False

        if len(set(digits)) == 1:
            return False

        sum1 = sum(digits[i] * (10 - i) for i in range(9))
        rem1 = sum1 % 11
        d1 = 0 if rem1 < 2 else 11 - rem1
        if digits[9] != d1:
            return False

        sum2 = sum(digits[i] * (11 - i) for i in range(10))
        rem2 = sum2 % 11
        d2 = 0 if rem2 < 2 else 11 - rem2
        return digits[10] == d2

    @staticmethod
    def validate_cnpj_modulo11(cnpj_raw: Optional[str]) -> bool:
        """
        Validação matemática oficial do algoritmo Módulo 11 para CNPJs.
        """
        if not isinstance(cnpj_raw, str) or not cnpj_raw:
            return False
        digits = [int(c) for c in re.sub(r"\D", "", cnpj_raw)]
        if len(digits) != 14:
            return False

        if len(set(digits)) == 1:
            return False

        weights1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        sum1 = sum(digits[i] * weights1[i] for i in range(12))
        rem1 = sum1 % 11
        d1 = 0 if rem1 < 2 else 11 - rem1
        if digits[12] != d1:
            return False

        weights2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        sum2 = sum(digits[i] * weights2[i] for i in range(13))
        rem2 = sum2 % 11
        d2 = 0 if rem2 < 2 else 11 - rem2
        return digits[13] == d2

    @staticmethod
    def _extract_ocr_text_and_words(
        page: fitz.Page, dpi: int = 200, lang: Optional[str] = None
    ) -> tuple[str, list[tuple[float, float, float, float, str]]]:
        """Executa OCR leve em memória para folhas digitalizadas ou híbridas com imagem dominante."""
        try:
            import cv2

            from src.config.settings import settings
            from src.engines.ocr.tesseract_layout import extract_tesseract_layout
            from src.engines.pdf_structural import PDFStructuralEngine
            from src.utils.image_helpers import pixmap_to_opencv

            eff_lang = (lang or getattr(settings, "ocr_language", "por") or "por").strip()
            rect = page.rect
            mat = PDFStructuralEngine._safe_zoom_matrix(page, float(dpi) / 72.0)
            pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
            rgb = cv2.cvtColor(pixmap_to_opencv(pix), cv2.COLOR_BGR2RGB)
            blocks = extract_tesseract_layout(rgb, lang=eff_lang)
            scale_x = float(rect.width) / float(max(1, pix.width))
            scale_y = float(rect.height) / float(max(1, pix.height))
            ocr_words: list[tuple[float, float, float, float, str]] = []
            lines_txt: list[str] = []
            for blk in blocks:
                for line in blk.lines:
                    line_tokens = []
                    for w in line.words:
                        txt = w.text.strip()
                        if not txt:
                            continue
                        line_tokens.append(txt)
                        ocr_words.append((
                            w.bbox.x0 * scale_x + float(rect.x0),
                            w.bbox.y0 * scale_y + float(rect.y0),
                            w.bbox.x1 * scale_x + float(rect.x0),
                            w.bbox.y1 * scale_y + float(rect.y0),
                            txt,
                        ))
                    if line_tokens:
                        lines_txt.append(" ".join(line_tokens))
            return "\n".join(lines_txt), ocr_words
        except Exception as exc:
            logger.debug(f"Fallback OCR no AuditNER falhou: {exc}")
            return "", []

    @staticmethod
    def _page_has_dominant_image(page: fitz.Page, min_area_ratio: float = 0.25) -> bool:
        """
        Verifica se a folha contém imagem raster cobrindo fração relevante da área da página
        (ex.: anexo escaneado com carimbo/cabeçalho nativo SEI-Rio).
        """
        try:
            page_rect = page.rect
            page_area = float(page_rect.width) * float(page_rect.height)
            if page_area <= 0.0:
                return False
            covered_area = 0.0
            seen_xrefs: set[int] = set()
            for img_info in page.get_images(full=False):
                xref = int(img_info[0])
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                for r in page.get_image_rects(xref):
                    inter = r & page_rect
                    if not inter.is_empty:
                        area = float(inter.width) * float(inter.height)
                        if area / page_area >= min_area_ratio:
                            return True
                        covered_area += area
                        if covered_area / page_area >= min_area_ratio:
                            return True
        except Exception as exc:
            logger.debug(f"Falha ao inspecionar cobertura de imagens na página: {exc}")
        return False

    @staticmethod
    def _match_glued_token_suffix(token: str, target_clean: str) -> str:
        """
        Para tokens com prefixo colado (ex.: 'cpf:123.456.' frente a '123.456.789-01'),
        retorna o sufixo do token que coincide com o início de target_clean, ou ''.
        """
        if not token or not target_clean:
            return ""
        # 1. Tenta sufixos imediatamente após delimitadores comuns (:, #, (, [, =, /, ;, ,)
        for idx, ch in enumerate(token):
            if ch in ":#([=/;,-":
                suffix = token[idx + 1 :]
                if len(suffix) >= 2 and target_clean.startswith(suffix):
                    return suffix
        # 2. Fallback: maior sufixo significativo (>= 2 chars) que seja prefixo de target_clean
        max_len = min(len(token) - 1, len(target_clean))
        for length in range(max_len, 1, -1):
            suffix = token[-length:]
            if target_clean.startswith(suffix):
                return suffix
        return ""

    @staticmethod
    def _resolve_entity_bboxes(
        page: fitz.Page,
        raw_value: str,
        occurrence_cache: dict[str, int],
        page_words: Optional[list[tuple[float, float, float, float, str]]] = None,
        used_word_starts: Optional[set[object]] = None,
        ocr_mode: bool = False,
        context_anchor: Optional[str] = None,
    ) -> tuple[tuple[float, float, float, float], ...]:
        """
        Resolve uma ou mais caixas delimitadoras (por linha, sem união entre linhas)
        da k-ésima ocorrência do termo na página.
        """
        collapsed = " ".join(raw_value.split())
        occ_key = (context_anchor or collapsed).strip().lower()
        occ_idx = occurrence_cache.get(occ_key, 0)
        occurrence_cache[occ_key] = occ_idx + 1
        target_clean = re.sub(r"\s+", "", raw_value).lower()

        # 1. Busca direta no PyMuPDF quando há camada de texto nativa
        if not ocr_mode:
            candidates = []
            for query in (raw_value.strip(), collapsed):
                if not query:
                    continue
                try:
                    found = page.search_for(query)
                except Exception:
                    found = []
                if found:
                    candidates = found
                    break

            if candidates and context_anchor:
                anchor_collapsed = " ".join(context_anchor.split())
                anchor_rects: list[fitz.Rect] = []
                for aq in (context_anchor.strip(), anchor_collapsed):
                    if not aq:
                        continue
                    try:
                        af = page.search_for(aq)
                    except Exception:
                        af = []
                    if af:
                        anchor_rects = af
                        break
                if anchor_rects:
                    anchor_ref = anchor_rects[occ_idx] if occ_idx < len(anchor_rects) else anchor_rects[-1]
                    filtered = [
                        r for r in candidates
                        if r.intersects(anchor_ref)
                        or (min(r.y1, anchor_ref.y1) - max(r.y0, anchor_ref.y0)) > 0
                    ]
                    if filtered:
                        candidates = filtered

            if candidates:
                groups: list[list[fitz.Rect]] = []
                cur_group: list[fitz.Rect] = []
                cur_acc = ""
                for rect in candidates:
                    try:
                        clip_txt = re.sub(r"\s+", "", page.get_text("text", clip=rect) or "").lower()
                    except Exception:
                        clip_txt = ""
                    if not cur_group and target_clean and target_clean in clip_txt:
                        groups.append([rect])
                    else:
                        cur_group.append(rect)
                        cur_acc += clip_txt
                        if not target_clean or target_clean in cur_acc:
                            groups.append(cur_group)
                            cur_group = []
                            cur_acc = ""
                if cur_group:
                    groups.append(cur_group)

                chosen_group = groups[occ_idx] if occ_idx < len(groups) else groups[-1]
                return tuple(
                    (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                    for r in chosen_group
                )

        # 2. Fallback por sequência de palavras (suporta quebras de linha por linha separada e prefixos colados)
        if page_words:
            if not target_clean:
                return ((0.0, 0.0, 0.0, 0.0),)
            used = used_word_starts if used_word_starts is not None else set()
            n_words = len(page_words)
            for start_i in range(n_words):
                pair_key = (start_i, target_clean)
                if start_i in used or pair_key in used:
                    continue
                acc = ""
                end_i = start_i
                while end_i < n_words and len(acc) < len(target_clean) + 12:
                    w_txt = re.sub(r"\s+", "", str(page_words[end_i][4])).lower()
                    if end_i == start_i:
                        if target_clean in w_txt:
                            acc = target_clean
                        elif target_clean.startswith(w_txt):
                            acc = w_txt
                        else:
                            glued = AuditNER._match_glued_token_suffix(w_txt, target_clean)
                            if not glued:
                                break
                            acc = glued
                    else:
                        acc += w_txt
                    if target_clean in acc:
                        # Agrupa palavras por linha para não cruzar toda a largura da página em quebra de linha
                        line_boxes: list[tuple[float, float, float, float]] = []
                        if end_i == start_i and len(w_txt) > len(target_clean):
                            pos_sub = w_txt.find(target_clean)
                            pw0 = page_words[start_i]
                            bx0, by0, bx1, by1 = float(pw0[0]), float(pw0[1]), float(pw0[2]), float(pw0[3])
                            if pos_sub >= 0 and bx1 > bx0:
                                bw = bx1 - bx0
                                sub_x0 = bx0 + bw * (float(pos_sub) / float(len(w_txt)))
                                sub_x1 = bx0 + bw * (float(pos_sub + len(target_clean)) / float(len(w_txt)))
                                line_boxes.append((sub_x0, by0, max(sub_x0 + 1.0, sub_x1), by1))
                            else:
                                line_boxes.append((bx0, by0, bx1, by1))
                            used.add(pair_key)
                            return tuple(line_boxes)
                        cur_words = [page_words[start_i]]
                        for k in range(start_i + 1, end_i + 1):
                            pw = page_words[k]
                            prev_w = cur_words[-1]
                            line_h = max(4.0, float(prev_w[3]) - float(prev_w[1]))
                            if abs(float(pw[1]) - float(prev_w[1])) <= max(4.0, line_h * 0.65):
                                cur_words.append(pw)
                            else:
                                line_boxes.append((
                                    min(float(w[0]) for w in cur_words),
                                    min(float(w[1]) for w in cur_words),
                                    max(float(w[2]) for w in cur_words),
                                    max(float(w[3]) for w in cur_words),
                                ))
                                cur_words = [pw]
                        line_boxes.append((
                            min(float(w[0]) for w in cur_words),
                            min(float(w[1]) for w in cur_words),
                            max(float(w[2]) for w in cur_words),
                            max(float(w[3]) for w in cur_words),
                        ))
                        used.add(pair_key)
                        return tuple(line_boxes)
                    if not target_clean.startswith(acc):
                        break
                    end_i += 1

        return ((0.0, 0.0, 0.0, 0.0),)

    @staticmethod
    def _overlaps_span(span: tuple[int, int], occupied: list[tuple[int, int]]) -> bool:
        s0, s1 = span
        return any(s0 < o1 and s1 > o0 for o0, o1 in occupied)

    @staticmethod
    def _bboxes_overlap(
        a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 4.0
    ) -> bool:
        ax0, ay0, ax1, ay1 = a
        bx0, by0, bx1, by1 = b
        if ax1 <= ax0 or ay1 <= ay0 or bx1 <= bx0 or by1 <= by0:
            return False
        return (ax0 - pad) < bx1 and (ax1 + pad) > bx0 and (ay0 - pad) < by1 and (ay1 + pad) > by0

    @classmethod
    def find_entities_in_page(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        allowed_types: Optional[set[str]] = None,
        strict_mod11: bool = True,
        use_ocr_fallback: bool = True,
    ) -> list[NEREntity]:
        """
        Busca e mapeia coordenadas geométricas de todas as entidades reconhecidas na folha.
        Em páginas híbridas (texto nativo curto + imagem escaneada dominante), executa OCR
        complementar para evitar omissão de PII em anexos digitalizados com carimbo SEI.
        """
        native_text = page.get_text("text") or ""
        native_stripped = native_text.strip()
        active_types = allowed_types if allowed_types is not None else {"CPF", "CNPJ", "VALOR_BRL", "DATA"}
        has_images = len(page.get_images()) > 0 if use_ocr_fallback else False

        # Caso 1: Página essencialmente escaneada (< 15 chars nativos) -> OCR integral (preserva nativo curto se existir)
        ocr_pre_entities: list[NEREntity] = []
        if len(native_stripped) < 15:
            if has_images:
                ocr_text, ocr_words = cls._extract_ocr_text_and_words(page)
                if ocr_text.strip():
                    ocr_pre_entities = cls._extract_entities_from_text(
                        page=page,
                        text=ocr_text,
                        page_number=page_number,
                        active_types=active_types,
                        strict_mod11=strict_mod11,
                        page_words=ocr_words,
                        ocr_mode=True,
                    )
                    if not native_stripped:
                        return ocr_pre_entities
            if not native_stripped:
                return []

        # Caso 2: Extração na camada de texto nativa
        try:
            raw_pw = page.get_text("words")
            native_words = [
                (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
                for w in raw_pw
                if len(w) >= 5 and str(w[4]).strip()
            ]
        except Exception:
            native_words = []

        entities = cls._extract_entities_from_text(
            page=page,
            text=native_text,
            page_number=page_number,
            active_types=active_types,
            strict_mod11=strict_mod11,
            page_words=native_words,
            ocr_mode=False,
        )

        # Caso 3: Folha híbrida (texto nativo + imagem raster dominante) ou fusão do Caso 1
        if ocr_pre_entities or (has_images and cls._page_has_dominant_image(page)):
            if not ocr_pre_entities:
                ocr_text, ocr_words = cls._extract_ocr_text_and_words(page)
                if ocr_text.strip():
                    ocr_pre_entities = cls._extract_entities_from_text(
                        page=page,
                        text=ocr_text,
                        page_number=page_number,
                        active_types=active_types,
                        strict_mod11=strict_mod11,
                        page_words=ocr_words,
                        ocr_mode=True,
                    )
            for cand in ocr_pre_entities:
                is_dup = any(
                    e.entity_type == cand.entity_type
                    and e.normalized_value == cand.normalized_value
                    and (
                        cls._bboxes_overlap(e.bbox, cand.bbox)
                        or cand.bbox == (0.0, 0.0, 0.0, 0.0)
                    )
                    for e in entities
                )
                if not is_dup:
                    entities.append(cand)

        return entities

    @classmethod
    def _extract_entities_from_text(
        cls,
        page: fitz.Page,
        text: str,
        page_number: int,
        active_types: set[str],
        strict_mod11: bool,
        page_words: list[tuple[float, float, float, float, str]],
        ocr_mode: bool,
    ) -> list[NEREntity]:
        """Executa o casamento regex + validação Módulo 11 + resolução de bbox em uma camada textual."""
        if not text or not text.strip():
            return []

        entities: list[NEREntity] = []
        occurrence_cache: dict[str, int] = {}
        used_word_starts: set[int] = set()
        claimed_spans: list[tuple[int, int]] = []

        re_processo = cls._RE_PROCESSO
        re_cnpj = cls._RE_CNPJ
        re_cpf = cls._RE_CPF
        re_valor = cls._RE_VALOR
        re_data_num = cls._RE_DATA_NUM
        re_data_iso = cls._RE_DATA_ISO
        re_data_ext = cls._RE_DATA_EXT
        re_email = cls._RE_EMAIL
        re_tel = cls._RE_TEL
        re_pessoa = cls._RE_PESSOA

        # 1. Processos SEI / Administrativos (sempre reserva spans para evitar colisão em CPF/Telefone)
        for m in re_processo.finditer(text):
            raw = m.group().strip()
            claimed_spans.append(m.span())
            if "PROCESSO_SEI" in active_types:
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="PROCESSO_SEI",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        # 2. CNPJ (sempre reserva spans válidos antes de CPF porque 14 dígitos contêm 11 dígitos)
        for m in re_cnpj.finditer(text):
            if cls._overlaps_span(m.span(), claimed_spans):
                continue
            raw = m.group().strip()
            digits = re.sub(r"\D", "", raw)
            if len(digits) != 14 or len(set(digits)) == 1:
                continue
            is_valid = cls.validate_cnpj_modulo11(raw)
            if strict_mod11 and not is_valid:
                continue
            claimed_spans.append(m.span())
            if "CNPJ" in active_types:
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="CNPJ",
                        raw_value=raw,
                        normalized_value=format_cnpj(raw),
                        is_valid_mod11=is_valid,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        # 3. CPF
        if "CPF" in active_types:
            for m in re_cpf.finditer(text):
                if cls._overlaps_span(m.span(), claimed_spans):
                    continue
                raw = m.group().strip()
                digits = re.sub(r"\D", "", raw)
                if len(digits) != 11 or len(set(digits)) == 1:
                    continue
                is_valid = cls.validate_cpf_modulo11(raw)
                if strict_mod11 and not is_valid:
                    continue
                claimed_spans.append(m.span())
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="CPF",
                        raw_value=raw,
                        normalized_value=format_cpf(raw),
                        is_valid_mod11=is_valid,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        # 4. Valores Monetários em Reais
        if "VALOR_BRL" in active_types:
            for m in re_valor.finditer(text):
                raw = m.group().strip()
                if not re.search(r"\d", raw):
                    continue
                # Se OCR leu "RS" em vez de "R$", exige centavos ",dd" para evitar falso positivo ("RS 2026")
                if "R$" not in raw.upper() and not re.search(r",\d{2}", raw):
                    continue
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                norm_val = re.sub(r"\bRS\s*(?=(?:\(\s*)?-?\s*\d)", "R$ ", re.sub(r"\s+", " ", raw))
                entities.append(
                    NEREntity(
                        entity_type="VALOR_BRL",
                        raw_value=raw,
                        normalized_value=norm_val,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        # 5. Datas (numéricas, ISO e por extenso em português)
        if "DATA" in active_types:
            seen_data_spans: list[tuple[int, int]] = []
            _pt_months = {
                "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4,
                "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
                "outubro": 10, "novembro": 11, "dezembro": 12,
            }
            for m in re_data_num.finditer(text):
                day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
                try:
                    datetime.date(year, month, day)
                except ValueError:
                    continue
                seen_data_spans.append(m.span())
                raw = m.group().strip()
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=raw,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

            for m in re_data_iso.finditer(text):
                if cls._overlaps_span(m.span(), seen_data_spans):
                    continue
                year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
                try:
                    datetime.date(year, month, day)
                except ValueError:
                    continue
                seen_data_spans.append(m.span())
                raw = m.group().strip()
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=raw,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

            for m in re_data_ext.finditer(text):
                day_num = int(re.sub(r"\D", "", m.group(1)) or "0")
                month_num = _pt_months.get(m.group(2).lower(), 0)
                year_num = int(m.group(3))
                try:
                    datetime.date(year_num, month_num, day_num)
                except ValueError:
                    continue
                raw = m.group().strip()
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        # 6. Entidades adicionais de LGPD (E-mail, Telefone e Nomes em contexto)
        if "EMAIL" in active_types:
            for m in re_email.finditer(text):
                raw = m.group().strip()
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="EMAIL",
                        raw_value=raw,
                        normalized_value=raw.lower(),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        if "TELEFONE" in active_types:
            for m in re_tel.finditer(text):
                if cls._overlaps_span(m.span(), claimed_spans):
                    continue
                raw = m.group().strip()
                boxes = cls._resolve_entity_bboxes(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="TELEFONE",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        if "PESSOA_LGPD" in active_types:
            for m in re_pessoa.finditer(text):
                raw = m.group(1).strip()
                if len(raw) < 5:
                    continue
                boxes = cls._resolve_entity_bboxes(
                    page,
                    raw,
                    occurrence_cache,
                    page_words,
                    used_word_starts,
                    ocr_mode,
                    context_anchor=m.group(0).strip(),
                )
                entities.append(
                    NEREntity(
                        entity_type="PESSOA_LGPD",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=boxes[0],
                        bboxes=boxes,
                    )
                )

        return entities

    @classmethod
    def scan_document(
        cls,
        file_path: str,
        pages: Optional[list[int]] = None,
        allowed_types: Optional[set[str]] = None,
        strict_mod11: bool = True,
        use_ocr_fallback: bool = True,
        worker: Optional[Any] = None,
    ) -> list[NEREntity]:
        """Varre o documento em streaming retornando todas as entidades mapeadas."""
        from src.engines.pdf_structural import PDFStructuralEngine

        all_entities = []
        try:
            with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
                page_list = list(pages) if pages is not None else list(range(1, len(doc) + 1))
                total_p = max(1, len(page_list))
                for step_idx, p_num in enumerate(page_list, start=1):
                    if worker is not None:
                        if getattr(worker, "is_cancelled", False):
                            break
                        if hasattr(worker, "check_pause"):
                            worker.check_pause()
                        if hasattr(worker, "emit_progress"):
                            worker.emit_progress(step_idx - 1, total_p, f"Auditando entidades da folha {p_num}...")
                    idx = p_num - 1
                    if 0 <= idx < len(doc):
                        page_entities = cls.find_entities_in_page(
                            doc[idx],
                            page_number=p_num,
                            allowed_types=allowed_types,
                            strict_mod11=strict_mod11,
                            use_ocr_fallback=use_ocr_fallback,
                        )
                        all_entities.extend(page_entities)
                    if step_idx % BATCH_SIZE == 0:
                        MemoryGovernor.enforce_clean_cycle()
        finally:
            MemoryGovernor.enforce_clean_cycle()
        return all_entities

    @classmethod
    def _compute_cpf_partial_redaction_boxes(
        cls,
        page: fitz.Page,
        ent: NEREntity,
        box: tuple[float, float, float, float],
    ) -> list[tuple[float, float, float, float]]:
        """
        Calcula duas sub-caixas de tarjamento parcial para CPF (padrão Portal da Transparência / CGU):
        oculta os 3 primeiros dígitos e os 2 últimos dígitos, preservando os 6 dígitos centrais.
        """
        x0, y0, x1, y1 = (float(c) for c in box)
        if x1 <= x0 or y1 <= y0:
            return []

        target_digits = re.sub(r"\D", "", str(getattr(ent, "raw_value", "") or ""))
        if len(target_digits) != 11:
            target_digits = re.sub(r"\D", "", str(getattr(ent, "normalized_value", "") or ""))

        # Caminho A: inspeção precisa em nível de glifo (rawdict) quando há camada de texto nativa
        saw_native_chars = False
        try:
            clip_rect = fitz.Rect(x0 - 2.0, y0 - 2.0, x1 + 2.0, y1 + 2.0)
            raw_dict = page.get_text("rawdict", clip=clip_rect)
            box_cy = 0.5 * (y0 + y1)
            box_h = max(4.0, y1 - y0)
            line_candidates: list[list[tuple[str, tuple[float, float, float, float]]]] = []
            for blk in raw_dict.get("blocks", []):
                if blk.get("type", 0) != 0:
                    continue
                for line in blk.get("lines", []):
                    ldir = line.get("dir", (1.0, 0.0))
                    # Em texto rotacionado (vertical/inclinado), falha fechado tarjando o CPF inteiro
                    line_chars: list[tuple[str, tuple[float, float, float, float]]] = []
                    for span in line.get("spans", []):
                        for ch in span.get("chars", []):
                            cb = ch.get("bbox")
                            c_txt = str(ch.get("c", ""))
                            if not cb or len(cb) != 4 or not c_txt:
                                continue
                            cx = 0.5 * (float(cb[0]) + float(cb[2]))
                            cy = 0.5 * (float(cb[1]) + float(cb[3]))
                            if (x0 - 2.0) <= cx <= (x1 + 2.0) and (y0 - 2.0) <= cy <= (y1 + 2.0):
                                saw_native_chars = True
                                if abs(float(ldir[0])) < 0.7:
                                    return [(x0, y0, x1, y1)]
                                if abs(cy - box_cy) <= max(3.0, box_h * 0.65):
                                    line_chars.append((
                                        c_txt,
                                        (float(cb[0]), float(cb[1]), float(cb[2]), float(cb[3])),
                                    ))
                    if line_chars:
                        line_chars.sort(key=lambda item: item[1][0])
                        line_candidates.append(line_chars)

            chosen_line: Optional[list[tuple[str, tuple[float, float, float, float]]]] = None
            chosen_digits = None
            if len(target_digits) == 11:
                for lc in line_candidates:
                    d_items = [(idx, txt, b) for idx, (txt, b) in enumerate(lc) if txt.isdigit()]
                    if len(d_items) < 11:
                        continue
                    all_d_str = "".join(t for _, t, _ in d_items)
                    pos = all_d_str.find(target_digits)
                    if pos >= 0:
                        chosen_line = lc
                        chosen_digits = d_items[pos : pos + 11]
                        break

            if chosen_line is not None and chosen_digits is not None:
                # Sub-caixa esquerda: 3 primeiros dígitos (índices 0..2)
                d0_char_idx = chosen_digits[0][0]
                d2_char_idx = chosen_digits[2][0]
                left_x0 = min(chosen_digits[i][2][0] for i in range(3))
                left_y0 = min(chosen_digits[i][2][1] for i in range(3))
                left_x1 = max(chosen_digits[i][2][2] for i in range(3))
                left_y1 = max(chosen_digits[i][2][3] for i in range(3))
                # Garante folga segura antes do 4º dígito sem encolher para dentro do 3º dígito
                d3_x0 = chosen_digits[3][2][0]
                d2_x1 = chosen_digits[2][2][2]
                if d2_char_idx + 1 < len(chosen_line):
                    next_char_x0 = chosen_line[d2_char_idx + 1][1][0]
                    guard_x1 = min(next_char_x0, d3_x0) - 0.25
                    if guard_x1 >= d2_x1 - 0.1 and guard_x1 > left_x0 + 1.0:
                        left_x1 = min(left_x1, guard_x1)
                elif d3_x0 - 0.25 >= d2_x1 - 0.1 and d3_x0 - 0.25 > left_x0 + 1.0:
                    left_x1 = min(left_x1, d3_x0 - 0.25)

                # Sub-caixa direita: 2 últimos dígitos (índices 9..10)
                d9_char_idx = chosen_digits[9][0]
                right_x0 = min(chosen_digits[i][2][0] for i in (9, 10))
                right_y0 = min(chosen_digits[i][2][1] for i in (9, 10))
                right_x1 = max(chosen_digits[i][2][2] for i in (9, 10))
                right_y1 = max(chosen_digits[i][2][3] for i in (9, 10))
                # Garante folga segura após o 9º dígito sem encolher para dentro do 10º dígito
                d8_x1 = chosen_digits[8][2][2]
                d9_x0 = chosen_digits[9][2][0]
                if d9_char_idx - 1 >= 0:
                    prev_char_x1 = chosen_line[d9_char_idx - 1][1][2]
                    guard_x0 = max(prev_char_x1, d8_x1) + 0.25
                    if guard_x0 <= d9_x0 + 0.1 and guard_x0 < right_x1 - 1.0:
                        right_x0 = max(right_x0, guard_x0)
                elif d8_x1 + 0.25 <= d9_x0 + 0.1 and d8_x1 + 0.25 < right_x1 - 1.0:
                    right_x0 = max(right_x0, d8_x1 + 0.25)

                if d0_char_idx >= 0 and left_x1 > left_x0 and right_x1 > right_x0:
                    return [
                        (left_x0, left_y0, left_x1, left_y1),
                        (right_x0, right_y0, right_x1, right_y1),
                    ]
            if saw_native_chars:
                # Falha fechado (LGPD): camada nativa existe mas sequência exata de 11 dígitos não casou
                return [(x0, y0, x1, y1)]
        except Exception as exc:
            logger.debug(f"Fallback proporcional para tarjamento parcial de CPF: {exc}")

        # Caminho B: fallback proporcional calibrado para documentos escaneados/imagem ou caixas sintéticas
        raw = str(getattr(ent, "raw_value", "") or "").strip()
        if not raw or sum(1 for ch in raw if ch.isdigit()) != 11:
            raw = "123.456.789-01"
        # Pesos proporcionais: dígitos (~1.0) são mais largos que pontos/hífens (~0.38)
        weights = [1.0 if ch.isdigit() else 0.38 for ch in raw]
        total_w = max(1.0, sum(weights))
        digit_positions = [idx for idx, ch in enumerate(raw) if ch.isdigit()]
        left_w = sum(weights[: digit_positions[2] + 1])
        right_w = sum(weights[: digit_positions[9]])
        # Margem de segurança (+1.5%) para evitar exposição parcial do 3º e 10º dígitos em fontes proporcionais
        left_frac = min(0.36, max(0.18, (left_w / total_w) + 0.015))
        right_frac = max(0.64, min(0.88, (right_w / total_w) - 0.015))

        w = x1 - x0
        left_box = (x0, y0, x0 + w * left_frac, y1)
        right_box = (x0 + w * right_frac, y0, x1, y1)
        return [left_box, right_box]

    @classmethod
    def apply_redactions_to_pdf(
        cls,
        input_path: str,
        output_path: str,
        entities: list[NEREntity],
        redact_types: Optional[set[str]] = None,
        partial_cpf: bool = True,
    ) -> str:
        """
        Aplica tarjamento digital permanente (LGPD) sobre as entidades mapeadas,
        removendo glifos de texto e destruindo irreversivelmente os pixels das imagens
        sob as caixas tarjadas (PDF_REDACT_IMAGE_PIXELS), preservando o restante da folha.
        Quando `partial_cpf=True`, oculta os 3 primeiros e os 2 últimos dígitos do CPF,
        mantendo os 6 dígitos centrais visíveis (padrão Portal da Transparência / CGU).
        """
        import math

        target_types = (
            {str(t).strip().upper() for t in redact_types}
            if redact_types is not None
            else set(PII_ENTITY_TYPES)
        )
        by_page: dict[int, list[tuple[NEREntity, list[tuple[float, float, float, float]]]]] = {}
        invalid_bbox_count = 0
        for ent in entities:
            ent_type_norm = str(getattr(ent, "entity_type", "")).strip().upper()
            if ent_type_norm in target_types:
                raw_boxes = ent.bboxes if getattr(ent, "bboxes", ()) else (ent.bbox,)
                valid_boxes = [
                    box for box in raw_boxes
                    if len(box) == 4
                    and all(math.isfinite(float(c)) for c in box)
                    and box[2] > box[0]
                    and box[3] > box[1]
                ]
                if valid_boxes:
                    by_page.setdefault(ent.page_number, []).append((ent, valid_boxes))
                else:
                    invalid_bbox_count += 1

        if invalid_bbox_count > 0:
            logger.warning(
                f"Tarjamento LGPD: {invalid_bbox_count} entidade(s) PII sem coordenadas válidas "
                f"(bbox nula) detectada(s) em {input_path}."
            )

        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_redact_{uuid.uuid4().hex}.pdf"

        from src.engines.pdf_structural import PDFStructuralEngine

        try:
            with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
                # Remove anotações, widgets de formulário AcroForm e arquivos embutidos que possam conter PII residual
                for pg in doc:
                    for annot in list(pg.annots() or []):
                        try:
                            pg.delete_annot(annot)
                        except Exception:
                            pass
                    for widget in list(pg.widgets() or []):
                        try:
                            pg.delete_widget(widget)
                        except Exception:
                            pass
                try:
                    for emb_name in list(doc.embfile_names() or []):
                        try:
                            doc.embfile_del(emb_name)
                        except Exception:
                            pass
                except Exception:
                    pass

                from src.core.memory_governor import MemoryGovernor
                processed_pages = 0
                for p_num, page_entries in by_page.items():
                    idx = p_num - 1
                    if 0 <= idx < len(doc):
                        page = doc[idx]
                        for ent, valid_boxes in page_entries:
                            ent_type_norm = str(getattr(ent, "entity_type", "")).strip().upper()
                            # Em CPF quebrado em múltiplas linhas (len > 1), falha fechado tarjando todas as caixas
                            can_partial = partial_cpf and ent_type_norm == "CPF" and len(valid_boxes) == 1
                            for box in valid_boxes:
                                if can_partial:
                                    sub_boxes = cls._compute_cpf_partial_redaction_boxes(page, ent, box)
                                    for sub_box in sub_boxes:
                                        page.add_redact_annot(fitz.Rect(sub_box), fill=(0, 0, 0))
                                else:
                                    page.add_redact_annot(fitz.Rect(box), fill=(0, 0, 0))
                        page.apply_redactions(
                            images=fitz.PDF_REDACT_IMAGE_PIXELS,
                            graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                        )
                        processed_pages += 1
                        if processed_pages % 25 == 0:
                            MemoryGovernor.check_and_reclaim()
                try:
                    doc.set_metadata({})
                except Exception:
                    pass
                try:
                    doc.del_xml_metadata()
                except Exception:
                    pass
                try:
                    doc.set_toc([])
                except Exception:
                    pass
                doc.save(str(tmp_file), deflate=True, garbage=3)

            from src.utils.atomic_io import replace_file_atomic
            replace_file_atomic(tmp_file, out_file)
        except Exception:
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except OSError:
                    pass
            raise
        finally:
            try:
                from src.core.memory_governor import MemoryGovernor
                MemoryGovernor.enforce_clean_cycle()
            except Exception:
                pass
        logger.info(f"Tarjamento LGPD aplicado em {len(by_page)} folha(s): {out_file}")
        return str(out_file)

    @classmethod
    def export_entities_to_excel(
        cls,
        entities: list[NEREntity],
        output_path: str,
        include_raw_pii: bool = False,
    ) -> str:
        """
        Exporta inventário de entidades mapeadas para planilha Excel com proteção LGPD
        (PII mascarado por padrão) e sanitização contra Formula Injection (CWE-1236).
        """
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_ner_{uuid.uuid4().hex}.xlsx"

        wb = openpyxl.Workbook()
        try:
            ws = wb.active
            ws.title = "Entidades_AuditNER"

            from src.config.constants import BRAND_COLOR_GRAFITE, EXCEL_HEADER_FONT_FAMILY

            headers = ["Folha", "Classe", "Valor Encontrado", "Normalizado / LGPD", "Módulo 11", "Coordenadas (pts)"]
            grafite_hex = BRAND_COLOR_GRAFITE.lstrip("#")
            header_fill = PatternFill(start_color=grafite_hex, end_color=grafite_hex, fill_type="solid")
            header_font = Font(name=EXCEL_HEADER_FONT_FAMILY, size=11, bold=True, color="FFFFFF")

            for col_idx, h in enumerate(headers, start=1):
                c = ws.cell(row=1, column=col_idx, value=h)
                c.fill = header_fill
                c.font = header_font
                c.alignment = Alignment(horizontal="center", vertical="center")

            for row_idx, ent in enumerate(entities, start=2):
                ent_type = str(getattr(ent, "entity_type", "")).strip()
                ent_type_norm = ent_type.upper()
                is_pii = ent_type_norm in PII_ENTITY_TYPES
                lgpd_val = mask_pii_value(ent_type_norm, ent.normalized_value) if is_pii else ent.normalized_value
                if ent_type_norm == "TARJA_MANUAL" and not ent.raw_value:
                    found_val = "Região tarjada manualmente"
                else:
                    found_val = (
                        ent.raw_value
                        if (include_raw_pii or not is_pii)
                        else mask_pii_value(ent_type_norm, ent.raw_value)
                    )
                mod11_txt = (
                    "Válido" if ent.is_valid_mod11 else "Dígito Inválido / Simulado"
                ) if ent_type_norm in ("CPF", "CNPJ") else "N/A"
                raw_bbox = getattr(ent, "bbox", (0.0, 0.0, 0.0, 0.0))
                try:
                    b0, b1, b2, b3 = (float(raw_bbox[i]) for i in range(4))
                except Exception:
                    b0, b1, b2, b3 = 0.0, 0.0, 0.0, 0.0
                bbox_txt = f"({b0:.1f}, {b1:.1f}, {b2:.1f}, {b3:.1f})"

                ws.cell(row=row_idx, column=1, value=ent.page_number)
                ws.cell(row=row_idx, column=2, value=sanitize_excel_text(ent_type))
                ws.cell(row=row_idx, column=3, value=sanitize_excel_text(found_val))
                ws.cell(row=row_idx, column=4, value=sanitize_excel_text(lgpd_val))
                ws.cell(row=row_idx, column=5, value=sanitize_excel_text(mod11_txt))
                ws.cell(row=row_idx, column=6, value=sanitize_excel_text(bbox_txt))

            for col in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col), default=10)
                ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 4, 12), 48)

            wb.save(str(tmp_file))
            with open(tmp_file, "r+b") as _f:
                os.fsync(_f.fileno())
            wb.close()
            from src.utils.atomic_io import replace_file_atomic
            replace_file_atomic(tmp_file, out_file)
        except Exception:
            try:
                wb.close()
            except Exception:
                pass
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except OSError:
                    pass
            raise
        logger.info(f"Relatório AuditNER exportado: {out_file}")
        return str(out_file)
