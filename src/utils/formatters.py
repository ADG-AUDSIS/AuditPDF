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
Formatadores contábeis, tratamento de moedas brasileiras e máscaras fiscais.
AuditPDF - CGM-Rio.
"""
import math
import re
from typing import Any, Optional, Union


def parse_brazilian_currency_to_float(raw_text: str) -> Optional[float]:
    """
    Converte representações contábeis brasileiras em float puro IEEE-754.
    Exemplos tratados:
      'R$ 1.234,56' -> 1234.56
      '1.234.567,89' -> 1234567.89
      '(500,00)' -> -500.00 (convenção contábil de número negativo)
      '- R$ 350,20' -> -350.20
      'R$ 0,00' -> 0.0
    Retorna None se o texto não for um número/valor válido.
    """
    if not raw_text or not isinstance(raw_text, str):
        return None

    cleaned = raw_text.strip()
    if not cleaned:
        return None

    # Detecta notação contábil de parênteses para números negativos: (1.234,56) ou (R$ 1.200,50)
    is_negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()

    # Sinal antes do símbolo monetário: '- R$ 350,20', '−350,20' ou '+ 150,00'
    if cleaned and cleaned[0] in ("-", "−", "+"):
        is_negative = cleaned[0] in ("-", "−")
        cleaned = cleaned[1:].strip()

    # Remove prefixo monetário oficial apenas no início (evita remover 'r'/'s' arbitrários de '100 s' ou 'R. 123')
    cleaned = re.sub(r"^(?:R\$|RS)\s*", "", cleaned, flags=re.IGNORECASE).strip()

    # Sinal após o símbolo monetário: 'R$ -350,20', 'R$ −350,20' ou 'R$ +150,00'
    if cleaned and cleaned[0] in ("-", "−", "+"):
        is_negative = cleaned[0] in ("-", "−")
        cleaned = cleaned[1:].strip()

    # Remove eventual sufixo monetário ao final (ex.: '1.234,56 R$')
    cleaned = re.sub(r"\s*(?:R\$|RS)$", "", cleaned, flags=re.IGNORECASE).strip()

    # Remove apenas espaços internos entre dígitos/separadores
    cleaned = re.sub(r"\s+", "", cleaned)

    # Verifica se contém apenas dígitos e separadores, com ao menos um dígito (rejeita '123−456', '100 s', 'R. 123')
    if not re.match(r"^[\d\.,]+$", cleaned) or not any(ch.isdigit() for ch in cleaned):
        return None
    if ".." in cleaned or ",," in cleaned or ".," in cleaned or ",." in cleaned:
        return None
    if cleaned[0] in (".", ",") or cleaned[-1] in (".", ","):
        return None

    # Normalização padrão Brasil: remove pontos de milhar e troca vírgula decimal por ponto
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            if not re.fullmatch(r"\d{1,3}(?:\.\d{3})*,\d+", cleaned):
                return None
            # Padrão BR: 1.234,56 -> 1234.56
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            if not re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d+", cleaned):
                return None
            # Padrão US: 1,234.56 -> 1234.56
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned and "." not in cleaned:
        parts = cleaned.split(",")
        if any(p == "" for p in parts):
            return None
        if len(parts) > 2:
            if (
                parts[0] == "0"
                or not (1 <= len(parts[0]) <= 3)
                or not all(len(p) == 3 for p in parts[1:-1])
                or len(parts[-1]) not in (2, 3)
            ):
                return None
            if len(parts[-1]) == 3:
                cleaned = "".join(parts)
            else:
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
        else:
            cleaned = cleaned.replace(",", ".")
    elif "." in cleaned and "," not in cleaned:
        parts = cleaned.split(".")
        if any(p == "" for p in parts):
            return None
        if len(parts) == 2:
            # '1.500' -> milhar (1500.0); '0.500', '00.500' e '1234.500' -> fração decimal
            if (
                len(parts[-1]) == 3
                and 1 <= len(parts[0]) <= 3
                and not parts[0].startswith("0")
            ):
                cleaned = "".join(parts)
        elif len(parts) > 2:
            if (
                parts[0] == "0"
                or not (1 <= len(parts[0]) <= 3)
                or not all(len(p) == 3 for p in parts[1:-1])
                or len(parts[-1]) not in (2, 3)
            ):
                return None
            if len(parts[-1]) == 3:
                cleaned = "".join(parts)
            else:
                cleaned = "".join(parts[:-1]) + "." + parts[-1]

    try:
        val = float(cleaned)
        if not math.isfinite(val):
            return None
        if val == 0.0:
            return 0.0
        return -val if is_negative else val
    except ValueError:
        return None

def mask_cpf(cpf: Optional[str]) -> str:
    """Aplica máscara LGPD em CPF (padrão CGU/Transparência): ***.456.789-** (falha fechado se incompleto)."""
    if not cpf:
        return "***"
    nums = re.sub(r"\D", "", str(cpf))
    if len(nums) == 11:
        return f"***.{nums[3:6]}.{nums[6:9]}-**"
    return "***"

def format_cpf(cpf: Optional[str]) -> str:
    """Formata CPF padrão: 123.456.789-01."""
    if not cpf:
        return ""
    nums = re.sub(r"\D", "", str(cpf))
    if len(nums) == 11:
        return f"{nums[:3]}.{nums[3:6]}.{nums[6:9]}-{nums[9:]}"
    return str(cpf)

def format_cnpj(cnpj: Optional[str]) -> str:
    """Formata CNPJ padrão: 12.345.678/0001-90."""
    if not cnpj:
        return ""
    nums = re.sub(r"\D", "", str(cnpj))
    if len(nums) == 14:
        return f"{nums[:2]}.{nums[2:5]}.{nums[5:8]}/{nums[8:12]}-{nums[12:]}"
    return str(cnpj)


def format_duration(duration_ms: Optional[Union[int, float]]) -> str:
    """
    Formata uma duração em milissegundos para segundos (s) ou minutos (min),
    nunca exibindo 'ms'.
    """
    if duration_ms is None:
        return "0.00 s"
    try:
        ms_val = float(duration_ms)
    except (TypeError, ValueError):
        return "0.00 s"
    if not math.isfinite(ms_val) or ms_val <= 0:
        return "0.00 s"
    seconds = ms_val / 1000.0
    if seconds < 10.0:
        return f"{seconds:.2f} s"
    if seconds < 59.95:
        return f"{seconds:.1f} s"
    total_seconds = int(round(seconds))
    minutes, rem_seconds = divmod(total_seconds, 60)
    if minutes < 60:
        return f"{minutes} min" if rem_seconds == 0 else f"{minutes} min {rem_seconds:02d} s"
    hours, rem_minutes = divmod(minutes, 60)
    if rem_seconds == 0:
        return f"{hours} h {rem_minutes:02d} min"
    return f"{hours} h {rem_minutes:02d} min {rem_seconds:02d} s"


_EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
_EXCEL_FORMULA_TRIGGERS = ("=", "+", "-", "@")


def sanitize_excel_text(value: Any) -> str:
    """
    Neutraliza Formula Injection (CWE-1236) em células textuais de planilhas Excel.
    Preserva o texto visível prefixando um apóstrofo (') quando o conteúdo inicia com
    caracteres interpretáveis como fórmula (=, +, -, @, TAB, CR, LF), inclusive após espaços Unicode.
    """
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    if text[0] in _EXCEL_FORMULA_PREFIXES or text.lstrip()[:1] in _EXCEL_FORMULA_TRIGGERS:
        return "'" + text
    return text


PII_ENTITY_TYPES = frozenset({"CPF", "CNPJ", "EMAIL", "TELEFONE", "PESSOA_LGPD", "TARJA_MANUAL"})


def mask_pii_value(entity_type: str, value: str) -> str:
    """
    Aplica máscara LGPD consistente sobre valores de entidades sensíveis (PII),
    mantendo entidades contábeis/processuais (VALOR_BRL, DATA, PROCESSO_SEI) íntegras.
    """
    etype = (entity_type or "").upper().strip()
    if etype == "TARJA_MANUAL":
        return "Região tarjada manualmente"
    if not value:
        return ""
    if etype == "CPF":
        return mask_cpf(value)
    if etype == "CNPJ":
        nums = re.sub(r"\D", "", value)
        if len(nums) == 14:
            return f"{nums[:2]}.***.***/****-{nums[-2:]}"
        return "***"
    if etype == "EMAIL":
        s = value.strip()
        if "@" in s:
            local, domain = s.split("@", 1)
            prefix = local[0] if local else "*"
            return f"{prefix}***@{domain}"
        return "***"
    if etype == "TELEFONE":
        nums = re.sub(r"\D", "", value)
        if len(nums) >= 4:
            return f"***-{nums[-2:]}"
        return "***"
    if etype == "PESSOA_LGPD":
        parts = [p for p in value.strip().split() if p]
        if not parts:
            return "***"
        return " ".join(f"{p[0]}***" for p in parts)
    return value


_RE_OUTER_OPEN_FENCE = re.compile(r"^```[a-zA-Z0-9_+-]*(?:[ \t]*\r?\n|[ \t]+|$)")
_RE_OUTER_CLOSE_FENCE = re.compile(r"(?:\r?\n)?[ \t]*```[ \t]*$")
_RE_INLINE_CODE_SNIPPET = re.compile(r"```[^\n`]*```")


def unwrap_markdown_fences(text: str, strip_inline_code_blocks: bool = False) -> str:
    """
    Remove delimitadores externos de cercas Markdown (```markdown, ```text, ```) preservando
    integralmente o conteúdo transcrito pelo VLM e cercas internas legítimas.

    Quando `strip_inline_code_blocks=True` e há texto fora de cercas na mesma linha
    (ex.: 'Despacho ```codigo``` Rio'), remove apenas o bloco inline embutido.
    """
    if not text:
        return ""

    cleaned = text.strip()
    if not cleaned:
        return ""

    # 1. Caso o texto inteiro esteja envolvido em uma única cerca na mesma linha: ```conteúdo```
    if (
        "\n" not in cleaned
        and cleaned.startswith("```")
        and cleaned.endswith("```")
        and len(cleaned) >= 6
        and cleaned.count("```") == 2
    ):
        inner = cleaned[3:-3]
        inner = re.sub(r"^[a-zA-Z0-9_+-]+[ \t]+", "", inner)
        return inner.strip()

    # 2. Remove apenas cercas externas envolventes sem destruir blocos internos balanceados
    if "```" in cleaned:
        had_outer_open = bool(cleaned.startswith("```"))
        if had_outer_open:
            cleaned = _RE_OUTER_OPEN_FENCE.sub("", cleaned, count=1)

        if _RE_OUTER_CLOSE_FENCE.search(cleaned) and (had_outer_open or (cleaned.count("```") % 2 == 1)):
            # Remove fechamento final se havia abertura externa ou se restou cerca desbalanceada
            cleaned = _RE_OUTER_CLOSE_FENCE.sub("", cleaned, count=1)

        # 3. Opcionalmente descarta blocos inline embutidos no meio de prosa
        if strip_inline_code_blocks and "```" in cleaned:
            cleaned = _RE_INLINE_CODE_SNIPPET.sub(" ", cleaned)
            if cleaned.count("```") % 2 == 1:
                cleaned = cleaned.replace("```", "")

    return cleaned.strip()
