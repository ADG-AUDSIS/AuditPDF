"""
Localizador de Entidades de Auditoria (AuditNER) e Validação Matemática do Módulo 11.
Mapeia CPFs, CNPJs, datas processuais e valores monetários (SAD v1.0 / RF08).
AuditPDF - CGM-Rio.
"""
import re
import logging
from dataclasses import dataclass
from typing import List, Tuple, Optional, Set
import fitz

from src.utils.formatters import format_cpf, format_cnpj, mask_cpf

logger = logging.getLogger("AuditPDF.AuditNER")

@dataclass
class NEREntity:
    entity_type: str         # "CPF", "CNPJ", "VALOR_BRL", "DATA"
    raw_value: str
    normalized_value: str
    is_valid_mod11: bool
    page_number: int         # 1-based
    bbox: Tuple[float, float, float, float] # (x0, y0, x1, y1) em pontos do PDF

class AuditNER:
    """Extração e validação algorítmica de dados sensíveis e entidades institucionais."""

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

    @classmethod
    def find_entities_in_page(
        cls,
        page: fitz.Page,
        page_number: int = 1,
        allowed_types: Optional[Set[str]] = None,
    ) -> List[NEREntity]:
        """
        Busca e mapeia coordenadas geométricas de todas as entidades reconhecidas na folha.
        """
        text = page.get_text("text")
        entities: List[NEREntity] = []
        active_types = allowed_types if allowed_types is not None else {"CPF", "CNPJ", "VALOR_BRL", "DATA"}

        re_cpf = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
        re_cnpj = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
        re_valor = re.compile(r"R\$\s?[\d\.]+(?:,\d{2})?")
        re_data = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")

        if "CPF" in active_types:
            for m in re_cpf.finditer(text):
                raw = m.group()
                is_valid = cls.validate_cpf_modulo11(raw)
                if not is_valid:
                    continue
                bboxes = page.search_for(raw)
                bbox = tuple(bboxes[0]) if bboxes else (0.0, 0.0, 0.0, 0.0)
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

        if "CNPJ" in active_types:
            for m in re_cnpj.finditer(text):
                raw = m.group()
                is_valid = cls.validate_cnpj_modulo11(raw)
                if not is_valid:
                    continue
                bboxes = page.search_for(raw)
                bbox = tuple(bboxes[0]) if bboxes else (0.0, 0.0, 0.0, 0.0)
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

        if "VALOR_BRL" in active_types:
            for m in re_valor.finditer(text):
                raw = m.group()
                bboxes = page.search_for(raw)
                bbox = tuple(bboxes[0]) if bboxes else (0.0, 0.0, 0.0, 0.0)
                entities.append(
                    NEREntity(
                        entity_type="VALOR_BRL",
                        raw_value=raw,
                        normalized_value=raw.strip(),
                        is_valid_mod11=True,
                        page_number=page_number,
                        bbox=bbox,
                    )
                )

        if "DATA" in active_types:
            for m in re_data.finditer(text):
                raw = m.group()
                bboxes = page.search_for(raw)
                bbox = tuple(bboxes[0]) if bboxes else (0.0, 0.0, 0.0, 0.0)
                entities.append(
                    NEREntity(
                        entity_type="DATA",
                        raw_value=raw,
                        normalized_value=raw.strip(),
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
    ) -> List[NEREntity]:
        """Varre o documento em streaming retornando todas as entidades mapeadas."""
        all_entities = []
        with fitz.open(file_path) as doc:
            page_list = pages or list(range(1, len(doc) + 1))
            for p_num in page_list:
                idx = p_num - 1
                if 0 <= idx < len(doc):
                    page_entities = cls.find_entities_in_page(
                        doc[idx], page_number=p_num, allowed_types=allowed_types
                    )
                    all_entities.extend(page_entities)
        return all_entities
