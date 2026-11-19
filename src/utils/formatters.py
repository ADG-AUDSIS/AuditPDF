"""
Formatadores contábeis, tratamento de moedas brasileiras e máscaras fiscais.
AuditPDF - CGM-Rio.
"""
import re
from typing import Optional, Tuple, Union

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

    # Detecta notação contábil de parênteses para números negativos: (1.234,56)
    is_negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()
    elif cleaned.startswith("-") or "−" in cleaned:
        is_negative = True
        cleaned = cleaned.replace("-", "").replace("−", "").strip()

    # Remove símbolos de moeda e caracteres não numéricos exceto separadores
    cleaned = re.sub(r"[R\$r\$sS\s]", "", cleaned)

    # Verifica se contém apenas dígitos e separadores, com ao menos um dígito
    if not re.match(r"^[\d\.,]+$", cleaned) or not any(ch.isdigit() for ch in cleaned):
        return None

    # Normalização padrão Brasil: remove pontos de milhar e troca vírgula decimal por ponto
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            # Padrão BR: 1.234,56 -> 1234.56
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # Padrão US: 1,234.56 -> 1234.56
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned and "." not in cleaned:
        parts = cleaned.split(",")
        if len(parts) > 2:
            if len(parts[-1]) == 3:
                cleaned = "".join(parts)
            else:
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
        else:
            cleaned = cleaned.replace(",", ".")
    elif "." in cleaned and "," not in cleaned:
        parts = cleaned.split(".")
        if len(parts[-1]) == 3 and len(parts) > 1:
            cleaned = "".join(parts)
        elif len(parts) > 2:
            cleaned = "".join(parts[:-1]) + "." + parts[-1]
    
    try:
        val = float(cleaned)
        return -val if is_negative else val
    except ValueError:
        return None

def format_float_to_brazilian_currency(value: float, include_symbol: bool = True) -> str:
    """Formata um float no padrão financeiro oficial brasileiro: R$ 1.234,56."""
    if value is None:
        return ""
    is_negative = value < 0
    abs_val = abs(value)
    
    formatted = f"{abs_val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    prefix = "- " if is_negative else ""
    symbol = "R$ " if include_symbol else ""
    return f"{prefix}{symbol}{formatted}"

def mask_cpf(cpf: str) -> str:
    """Aplica máscara LGPD em CPF: 123.***.***-45."""
    nums = re.sub(r"\D", "", cpf)
    if len(nums) == 11:
        return f"{nums[:3]}.***.***-{nums[-2:]}"
    return cpf

def format_cpf(cpf: str) -> str:
    """Formata CPF padrão: 123.456.789-01."""
    nums = re.sub(r"\D", "", cpf)
    if len(nums) == 11:
        return f"{nums[:3]}.{nums[3:6]}.{nums[6:9]}-{nums[9:]}"
    return cpf

def format_cnpj(cnpj: str) -> str:
    """Formata CNPJ padrão: 12.345.678/0001-90."""
    nums = re.sub(r"\D", "", cnpj)
    if len(nums) == 14:
        return f"{nums[:2]}.{nums[2:5]}.{nums[5:8]}/{nums[8:12]}-{nums[12:]}"
    return cnpj


def format_duration(duration_ms: Optional[Union[int, float]]) -> str:
    """
    Formata uma duração em milissegundos para segundos (s) ou minutos (min),
    nunca exibindo 'ms'.
    """
    if duration_ms is None or duration_ms <= 0:
        return "0.00 s"
    seconds = float(duration_ms) / 1000.0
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
