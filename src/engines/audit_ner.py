"""
Localizador de Entidades de Auditoria (AuditNER) e Validação Matemática do Módulo 11.
Mapeia CPFs, CNPJs, datas processuais (numéricas e por extenso), valores monetários,
processos administrativos/SEI, e-mails, telefones e nomes em contexto LGPD.
Suporta fallback OCR em folhas digitalizadas, exportação Excel e tarjamento digital PDF.
AuditPDF - CGM-Rio.
"""
import os
import re
import uuid
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple, Optional, Set, Dict
import fitz

from src.config.constants import BATCH_SIZE
from src.core.memory_governor import MemoryGovernor
from src.utils.formatters import format_cpf, format_cnpj, mask_cpf

logger = logging.getLogger("AuditPDF.AuditNER")


@dataclass
class NEREntity:
    entity_type: str         # "CPF", "CNPJ", "VALOR_BRL", "DATA", "PROCESSO_SEI", "EMAIL", "TELEFONE", "PESSOA_LGPD"
    raw_value: str
    normalized_value: str
    is_valid_mod11: bool
    page_number: int         # 1-based
    bbox: Tuple[float, float, float, float]  # (x0, y0, x1, y1) em pontos do PDF


class AuditNER:
    """Extração, validação algorítmica e tarjamento de dados sensíveis e entidades institucionais."""

    _RE_PROCESSO = re.compile(
        r"\b(?:SEI[-\s]*)?\d{2,6}/\d{3}\.?\d{3}/\d{4}\b|\b\d{5}\.\d{6}/\d{4}-\d{2}\b"
    )
    _RE_CNPJ = re.compile(
        r"(?<!\d)(?:\d{2}[\.\s]?\d{3}[\.\s]?\d{3}\s*/\s*\d{4}[-\s]?\d{2}|\d{14})(?!\d)"
    )
    _RE_CPF = re.compile(
        r"(?<![\d/])\d{3}[\.\s]?\d{3}[\.\s]?\d{3}[-\s]?\d{2}(?![\d/])"
    )
    _RE_VALOR = re.compile(
        r"(?:-\s*)?(?:R\$|RS)\s*(?:\(\s*)?-?\s*\d{1,3}(?:\.\d{3})*(?:,\d{2})?(?:\s*\))?"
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
    _RE_TEL = re.compile(r"(?<!\d)(?:\+55\s*)?(?:\(\d{2}\)\s*|\d{2}\s+)(?:9\s?)?\d{4}[-\s]\d{4}(?!\d)")
    _RE_PESSOA = re.compile(
        r"(?:Servidor(?:a)?|Interessad[oa]|Requerente|Contratad[oa]|Representante|"
        r"Respons[aá]vel|Auditor(?:a)?|Nome|Sr\.?\(?a?\)?|Signat[aá]ri[oa])\s*[:\-]\s*"
        r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+(?:\s+(?:da|de|do|dos|das|e|[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+)){1,5})"
    )

    @staticmethod
    def validate_cpf_modulo11(cpf_raw: str) -> bool:
        """
        Validação matemática oficial do algoritmo Módulo 11 da Receita Federal para CPFs.
        Calcula os dois dígitos verificadores e rejeita sequências repetidas.
        """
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
        if digits[10] != d2:
            return False

        return True

    @staticmethod
    def validate_cnpj_modulo11(cnpj_raw: str) -> bool:
        """
        Validação matemática oficial do algoritmo Módulo 11 para CNPJs.
        """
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
        if digits[13] != d2:
            return False

        return True

    @staticmethod
    def _extract_ocr_text_and_words(
        page: fitz.Page, dpi: int = 200
    ) -> Tuple[str, List[Tuple[float, float, float, float, str]]]:
        """Executa OCR leve em memória para folhas digitalizadas sem camada de texto."""
        try:
            import numpy as np
            from src.engines.ocr.tesseract_layout import extract_tesseract_layout

            pix = page.get_pixmap(dpi=dpi, alpha=False)
            rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                rgb = rgb[:, :, :3]
            blocks = extract_tesseract_layout(rgb, lang="por")
            scale = 72.0 / float(dpi)
            rect = page.rect
            ocr_words: List[Tuple[float, float, float, float, str]] = []
            lines_txt: List[str] = []
            for blk in blocks:
                for line in blk.lines:
                    line_tokens = []
                    for w in line.words:
                        txt = w.text.strip()
                        if not txt:
                            continue
                        line_tokens.append(txt)
                        ocr_words.append((
                            w.bbox.x0 * scale + float(rect.x0),
                            w.bbox.y0 * scale + float(rect.y0),
                            w.bbox.x1 * scale + float(rect.x0),
                            w.bbox.y1 * scale + float(rect.y0),
                            txt,
                        ))
                    if line_tokens:
                        lines_txt.append(" ".join(line_tokens))
            return "\n".join(lines_txt), ocr_words
        except Exception as exc:
            logger.debug(f"Fallback OCR no AuditNER falhou: {exc}")
            return "", []

    @staticmethod
    def _resolve_entity_bbox(
        page: fitz.Page,
        raw_value: str,
        occurrence_cache: Dict[str, int],
        page_words: Optional[List[Tuple[float, float, float, float, str]]] = None,
        used_word_starts: Optional[Set[int]] = None,
        ocr_mode: bool = False,
    ) -> Tuple[float, float, float, float]:
        """
        Resolve a bounding box exata da k-ésima ocorrência do termo na página,
        evitando atribuir `bboxes[0]` repetidamente a ocorrências distintas.
        """
        collapsed = " ".join(raw_value.split())
        occ_key = collapsed.lower()
        occ_idx = occurrence_cache.get(occ_key, 0)
        occurrence_cache[occ_key] = occ_idx + 1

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

            if candidates:
                chosen = candidates[occ_idx] if occ_idx < len(candidates) else candidates[-1]
                return (float(chosen.x0), float(chosen.y0), float(chosen.x1), float(chosen.y1))

        # 2. Fallback por sequência de palavras (suporta quebras de linha e folhas OCR)
        if page_words:
            target_clean = re.sub(r"\s+", "", raw_value).lower()
            if not target_clean:
                return (0.0, 0.0, 0.0, 0.0)
            used = used_word_starts if used_word_starts is not None else set()
            n_words = len(page_words)
            for start_i in range(n_words):
                if start_i in used:
                    continue
                acc = ""
                end_i = start_i
                while end_i < n_words and len(acc) < len(target_clean) + 12:
                    w_txt = re.sub(r"\s+", "", str(page_words[end_i][4])).lower()
                    acc += w_txt
                    if target_clean in acc:
                        # Calcula união das caixas das palavras de start_i..end_i
                        xs0 = [float(page_words[k][0]) for k in range(start_i, end_i + 1)]
                        ys0 = [float(page_words[k][1]) for k in range(start_i, end_i + 1)]
                        xs1 = [float(page_words[k][2]) for k in range(start_i, end_i + 1)]
                        ys1 = [float(page_words[k][3]) for k in range(start_i, end_i + 1)]
                        used.add(start_i)
                        return (min(xs0), min(ys0), max(xs1), max(ys1))
                    if not target_clean.startswith(acc):
                        break
                    end_i += 1

        return (0.0, 0.0, 0.0, 0.0)

    @staticmethod
    def _overlaps_span(span: Tuple[int, int], occupied: List[Tuple[int, int]]) -> bool:
        s0, s1 = span
        return any(s0 < o1 and s1 > o0 for o0, o1 in occupied)

    @classmethod
    def find_entities_in_page(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        allowed_types: Optional[Set[str]] = None,
        strict_mod11: bool = True,
        use_ocr_fallback: bool = True,
    ) -> List[NEREntity]:
        """
        Busca e mapeia coordenadas geométricas de todas as entidades reconhecidas na folha.
        """
        text = page.get_text("text")
        ocr_mode = False
        page_words: List[Tuple[float, float, float, float, str]] = []

        if (not text or len(text.strip()) < 15) and use_ocr_fallback and len(page.get_images()) > 0:
            ocr_text, ocr_words = cls._extract_ocr_text_and_words(page)
            if ocr_text.strip():
                text = ocr_text
                page_words = ocr_words
                ocr_mode = True

        if not text or not text.strip():
            return []

        if not ocr_mode:
            try:
                raw_pw = page.get_text("words")
                page_words = [
                    (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
                    for w in raw_pw
                    if len(w) >= 5 and str(w[4]).strip()
                ]
            except Exception:
                page_words = []

        entities: List[NEREntity] = []
        active_types = allowed_types if allowed_types is not None else {"CPF", "CNPJ", "VALOR_BRL", "DATA"}
        occurrence_cache: Dict[str, int] = {}
        used_word_starts: Set[int] = set()
        claimed_spans: List[Tuple[int, int]] = []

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

        # 1. Processos SEI / Administrativos (antes de CPF/Telefone para evitar colisão numérica)
        if "PROCESSO_SEI" in active_types:
            for m in re_processo.finditer(text):
                raw = m.group().strip()
                claimed_spans.append(m.span())
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="PROCESSO_SEI",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        # 2. CNPJ (antes de CPF porque 14 dígitos contêm 11 dígitos)
        if "CNPJ" in active_types:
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
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="CNPJ",
                        raw_value=raw,
                        normalized_value=format_cnpj(raw),
                        is_valid_mod11=is_valid,
                        page_number=page_number,
                        bbox=bbox,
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
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="CPF",
                        raw_value=raw,
                        normalized_value=format_cpf(raw),
                        is_valid_mod11=is_valid,
                        page_number=page_number,
                        bbox=bbox,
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
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                norm_val = re.sub(r"\s+", " ", raw).replace("RS ", "R$ ")
                entities.append(
                    NEREntity(
                        entity_type="VALOR_BRL",
                        raw_value=raw,
                        normalized_value=norm_val,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        # 5. Datas (numéricas, ISO e por extenso em português)
        if "DATA" in active_types:
            seen_data_spans: List[Tuple[int, int]] = []
            for m in re_data_num.finditer(text):
                day, month, _year = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if not (1 <= day <= 31 and 1 <= month <= 12):
                    continue
                seen_data_spans.append(m.span())
                raw = m.group().strip()
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=raw,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

            for m in re_data_iso.finditer(text):
                if cls._overlaps_span(m.span(), seen_data_spans):
                    continue
                month, day = int(m.group(2)), int(m.group(3))
                if not (1 <= day <= 31 and 1 <= month <= 12):
                    continue
                seen_data_spans.append(m.span())
                raw = m.group().strip()
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=raw,
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

            for m in re_data_ext.finditer(text):
                day_num = int(re.sub(r"\D", "", m.group(1)) or "0")
                if not (1 <= day_num <= 31):
                    continue
                raw = m.group().strip()
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        # 6. Entidades adicionais de LGPD (E-mail, Telefone e Nomes em contexto)
        if "EMAIL" in active_types:
            for m in re_email.finditer(text):
                raw = m.group().strip()
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="EMAIL",
                        raw_value=raw,
                        normalized_value=raw.lower(),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        if "TELEFONE" in active_types:
            for m in re_tel.finditer(text):
                if cls._overlaps_span(m.span(), claimed_spans):
                    continue
                raw = m.group().strip()
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="TELEFONE",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        if "PESSOA_LGPD" in active_types:
            for m in re_pessoa.finditer(text):
                raw = m.group(1).strip()
                if len(raw) < 5:
                    continue
                bbox = cls._resolve_entity_bbox(
                    page, raw, occurrence_cache, page_words, used_word_starts, ocr_mode
                )
                entities.append(
                    NEREntity(
                        entity_type="PESSOA_LGPD",
                        raw_value=raw,
                        normalized_value=" ".join(raw.split()),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        return entities

    @classmethod
    def scan_document(
        cls,
        file_path: str,
        pages: Optional[List[int]] = None,
        allowed_types: Optional[Set[str]] = None,
        strict_mod11: bool = True,
        use_ocr_fallback: bool = True,
    ) -> List[NEREntity]:
        """Varre o documento em streaming retornando todas as entidades mapeadas."""
        from src.engines.pdf_structural import PDFStructuralEngine

        all_entities = []
        try:
            with PDFStructuralEngine.open_document_as_pdf(file_path) as doc:
                page_list = pages or list(range(1, len(doc) + 1))
                for step_idx, p_num in enumerate(page_list, start=1):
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
    def apply_redactions_to_pdf(
        cls,
        input_path: str,
        output_path: str,
        entities: List[NEREntity],
        redact_types: Optional[Set[str]] = None,
    ) -> str:
        """
        Aplica tarjamento digital permanente (LGPD) sobre as entidades mapeadas,
        removendo os glifos de texto sob a tarja e preservando imagens fora das caixas.
        """
        target_types = redact_types or {"CPF", "CNPJ", "EMAIL", "TELEFONE", "PESSOA_LGPD"}
        by_page: Dict[int, List[NEREntity]] = {}
        for ent in entities:
            if ent.entity_type in target_types:
                x0, y0, x1, y1 = ent.bbox
                if x1 > x0 and y1 > y0:
                    by_page.setdefault(ent.page_number, []).append(ent)

        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = out_file.parent / f".tmp_redact_{uuid.uuid4().hex}.pdf"

        from src.engines.pdf_structural import PDFStructuralEngine

        with PDFStructuralEngine.open_document_as_pdf(input_path) as doc:
            for p_num, page_ents in by_page.items():
                idx = p_num - 1
                if 0 <= idx < len(doc):
                    page = doc[idx]
                    for ent in page_ents:
                        page.add_redact_annot(fitz.Rect(ent.bbox), fill=(0, 0, 0))
                    page.apply_redactions(
                        images=fitz.PDF_REDACT_IMAGE_NONE,
                        graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                    )
            doc.save(str(tmp_file), deflate=True, garbage=3)

        os.replace(str(tmp_file), str(out_file))
        logger.info(f"Tarjamento LGPD aplicado em {len(by_page)} folha(s): {out_file}")
        return str(out_file)

    @classmethod
    def export_entities_to_excel(
        cls,
        entities: List[NEREntity],
        output_path: str,
    ) -> str:
        """Exporta inventário de entidades mapeadas e mascaradas (LGPD) para planilha Excel."""
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Entidades_AuditNER"

        headers = ["Folha", "Classe", "Valor Encontrado", "Normalizado / LGPD", "Módulo 11", "Coordenadas (pts)"]
        header_fill = PatternFill(start_color="293241", end_color="293241", fill_type="solid")
        header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")

        for col_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=1, column=col_idx, value=h)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center")

        for row_idx, ent in enumerate(entities, start=2):
            lgpd_val = mask_cpf(ent.normalized_value) if ent.entity_type == "CPF" else ent.normalized_value
            mod11_txt = (
                "Válido" if ent.is_valid_mod11 else "Dígito Inválido / Simulado"
            ) if ent.entity_type in ("CPF", "CNPJ") else "N/A"
            bbox_txt = f"({ent.bbox[0]:.1f}, {ent.bbox[1]:.1f}, {ent.bbox[2]:.1f}, {ent.bbox[3]:.1f})"

            ws.cell(row=row_idx, column=1, value=ent.page_number)
            ws.cell(row=row_idx, column=2, value=ent.entity_type)
            ws.cell(row=row_idx, column=3, value=ent.raw_value)
            ws.cell(row=row_idx, column=4, value=lgpd_val)
            ws.cell(row=row_idx, column=5, value=mod11_txt)
            ws.cell(row=row_idx, column=6, value=bbox_txt)

        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 4, 12), 48)

        wb.save(str(out_file))
        wb.close()
        logger.info(f"Relatório AuditNER exportado: {out_file}")
        return str(out_file)
