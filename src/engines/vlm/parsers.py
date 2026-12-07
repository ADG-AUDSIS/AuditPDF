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
Parsers de saída textual/JSON e sanitizadores HTML/Thinking para respostas de modelos VLM.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Módulo leve sem dependências pesadas (PIL, numpy, PyMuPDF ou SQLite).
"""
import json
import logging
import math
import re
from typing import Any, Optional

from src.engines.ocr.models import BBox, VlmRegion

logger = logging.getLogger("AuditPDF.VLM.Parsers")


def is_portuguese_lang(lang: str = "por") -> bool:
    """Retorna True quando o código de idioma representa Português (pt-BR/por)."""
    code = (lang or "por").strip().lower()
    return code in ("por", "pt", "pt-br", "pt_br", "portuguese", "português", "portugues")


_SUSPECTED_EN_CODESWITCH_WORDS: frozenset[str] = frozenset(
    {
        "completeness",
        "summary",
        "overview",
        "handwritten",
        "signature",
        "stamp",
        "header",
        "footer",
        "invoice",
        "government",
        "municipality",
        "department",
        "assessment",
        "compliance",
        "requirements",
        "therefore",
        "however",
        "regarding",
        "although",
        "whereas",
        "irregularities",
        "construction",
        "taxpayers",
        "property",
    }
)


def detect_suspected_english_codeswitch(text: str, lang: str = "por") -> list[str]:
    """
    Detecta vocábulos comuns em inglês não-técnicos em saídas que deveriam estar
    estritamente em português (apenas para diagnóstico/log, sem alterar o texto).
    """
    if not text or not is_portuguese_lang(lang):
        return []
    found: set[str] = set()
    for raw_tok in text.split():
        cleaned = re.sub(r"^[^\w]+|[^\w]+$", "", raw_tok, flags=re.UNICODE).lower()
        if cleaned in _SUSPECTED_EN_CODESWITCH_WORDS:
            found.add(cleaned)
    return sorted(found)


def get_document_language_spec(lang: str = "por") -> tuple[str, str]:
    """
    Resolve o nome do idioma em inglês (para prompts de sistema) e o marcador
    de trecho ilegível correspondente ao idioma do documento.
    """
    code = (lang or "por").strip().lower()
    if code in ("eng", "en", "english"):
        return ("English", "[illegible]")
    if is_portuguese_lang(code):
        return ("Brazilian Portuguese (pt-BR)", "[ilegível]")
    iso_names = {
        "spa": ("Spanish", "[ilegible]"),
        "es": ("Spanish", "[ilegible]"),
        "fra": ("French", "[illisible]"),
        "fr": ("French", "[illisible]"),
        "deu": ("German", "[unleserlich]"),
        "de": ("German", "[unleserlich]"),
        "ita": ("Italian", "[illeggibile]"),
        "it": ("Italian", "[illeggibile]"),
    }
    if code in iso_names:
        return iso_names[code]
    safe_code = re.sub(r"[^a-z0-9_-]", "", code)[:16] or "unknown"
    return (safe_code, "[illegible]")


def parse_vlm_regions_json(
    raw_response: str,
    image_width: int,
    image_height: int,
) -> list[VlmRegion]:
    """
    Interpreta a saída textual de detecção do VLM e extrai as caixas delimitadoras.
    Converte as coordenadas normalizadas (0 a 1000 padrão Qwen-VL) para pixels reais da imagem.

    Tolerante a cercas Markdown (```json ... ```), texto explicativo antes ou depois
    e variações de estrutura JSON (lista de dicts ou dict com chave 'regions'/'bboxes').

    Retorna lista de instâncias de VlmRegion. Em caso de erro de sintaxe JSON,
    emite aviso de log e retorna lista vazia sem levantar exceções.
    """
    if not raw_response or not raw_response.strip():
        return []

    clean_text = raw_response.strip()
    parsed_data = None

    # 1. Tentativa de parsing direto
    try:
        parsed_data = json.loads(clean_text)
    except Exception:
        pass

    # 2. Tentativa por extração de blocos cercados por ```json ou ```
    if parsed_data is None and "```" in clean_text:
        matches = re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", clean_text, re.IGNORECASE)
        for block in matches:
            try:
                parsed_data = json.loads(block.strip())
                if parsed_data is not None:
                    break
            except Exception:
                continue

    # 3. Tentativa por extração baseada nos delimitadores [ ... ] e { ... }
    if parsed_data is None:
        first_bracket = clean_text.find("[")
        last_bracket = clean_text.rfind("]")
        first_brace = clean_text.find("{")
        last_brace = clean_text.rfind("}")

        candidates = []
        if first_bracket != -1 and last_bracket != -1 and first_bracket < last_bracket:
            candidates.append(clean_text[first_bracket : last_bracket + 1])
        if first_brace != -1 and last_brace != -1 and first_brace < last_brace:
            candidates.append(clean_text[first_brace : last_brace + 1])

        candidates.sort(key=len, reverse=True)
        for cand in candidates:
            try:
                parsed_data = json.loads(cand)
                if parsed_data is not None:
                    break
            except Exception:
                continue

    # 4. Recuperação tolerante caso o array [ seja truncado no fim antes do fechamento ]
    if parsed_data is None:
        first_bracket = clean_text.find("[")
        last_brace = clean_text.rfind("}")
        if first_bracket != -1 and last_brace != -1 and last_brace > first_bracket:
            try:
                cand = clean_text[first_bracket : last_brace + 1] + "]"
                parsed_data = json.loads(cand)
            except Exception:
                pass

    # 5. Recuperação de múltiplos objetos JSON {...} válidos já fechados caso o array tenha sido truncado
    if parsed_data is None:
        recovered = []
        for obj_match in re.finditer(r"\{[^{}]*\}", clean_text):
            try:
                obj = json.loads(obj_match.group(0))
                if isinstance(obj, dict) and ("bbox_2d" in obj or "bbox" in obj):
                    recovered.append(obj)
            except Exception:
                continue
        if recovered:
            parsed_data = recovered

    if parsed_data is None:
        logger.warning(
            "Resposta do VLM não pôde ser interpretada como JSON estruturado (%d caracteres).",
            len(clean_text),
        )
        return []

    items: list[dict[str, Any]] = []
    if isinstance(parsed_data, list):
        items = parsed_data
    elif isinstance(parsed_data, dict):
        for key in ("regions", "bboxes", "items", "boxes", "objects", "results"):
            if key in parsed_data and isinstance(parsed_data[key], list):
                items = parsed_data[key]
                break
        else:
            if "bbox_2d" in parsed_data or "bbox" in parsed_data:
                items = [parsed_data]

    regions: list[VlmRegion] = []
    w_float = float(image_width)
    h_float = float(image_height)

    for item in items:
        if not isinstance(item, dict):
            continue

        raw_bbox = item.get("bbox_2d") or item.get("bbox")
        if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
            continue

        if any(isinstance(v, bool) for v in raw_bbox):
            continue
        try:
            x1, y1, x2, y2 = [float(v) for v in raw_bbox]
        except (ValueError, TypeError):
            continue
        if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
            continue

        max_coord = max(abs(x1), abs(y1), abs(x2), abs(y2))
        has_fraction = any(abs(v - round(v)) > 0.0 for v in (x1, y1, x2, y2))
        if max_coord <= 1.0 and max_coord > 0.0 and has_fraction:
            px0 = x1 * w_float
            py0 = y1 * h_float
            px1 = x2 * w_float
            py1 = y2 * h_float
        elif max_coord <= 1000.0 or (max_coord <= 1050.0 and (max_coord > w_float or max_coord > h_float)):
            cx1 = min(1000.0, max(0.0, x1))
            cy1 = min(1000.0, max(0.0, y1))
            cx2 = min(1000.0, max(0.0, x2))
            cy2 = min(1000.0, max(0.0, y2))
            px0 = (cx1 / 1000.0) * w_float
            py0 = (cy1 / 1000.0) * h_float
            px1 = (cx2 / 1000.0) * w_float
            py1 = (cy2 / 1000.0) * h_float
        else:
            px0 = x1
            py0 = y1
            px1 = x2
            py1 = y2

        px0 = max(0.0, min(w_float, px0))
        py0 = max(0.0, min(h_float, py0))
        px1 = max(0.0, min(w_float, px1))
        py1 = max(0.0, min(h_float, py1))

        min_x = min(px0, px1)
        max_x = max(px0, px1)
        min_y = min(py0, py1)
        max_y = max(py0, py1)

        if (max_x - min_x) < 1.0 or (max_y - min_y) < 1.0:
            continue

        raw_label = str(item.get("label") or item.get("type") or "").strip().lower()
        if any(token in raw_label for token in ("manuscrit", "handwrit", "anota", "cursiv", "note", "despach", "dispatch")):
            norm_label = "manuscrito"
        elif any(token in raw_label for token in ("carimb", "stamp", "selo")):
            norm_label = "carimbo"
        elif any(token in raw_label for token in ("assinat", "signat", "rubric")):
            norm_label = "assinatura"
        else:
            norm_label = "impresso"

        region = VlmRegion(
            bbox=BBox(x0=min_x, y0=min_y, x1=max_x, y1=max_y),
            label=norm_label,
            raw_bbox_norm=(float(x1), float(y1), float(x2), float(y2)),
        )
        regions.append(region)

    return regions


_RE_OPEN_THINK = re.compile(r"<\s*think(?:ing)?\s*>", re.IGNORECASE)
_RE_CLOSE_THINK = re.compile(r"</\s*think(?:ing)?\s*>", re.IGNORECASE)
_RE_FULL_THINK_BLOCK = re.compile(r"<\s*think(?:ing)?\s*>[\s\S]*?</\s*think(?:ing)?\s*>", re.IGNORECASE)
_RE_UNCLOSED_THINK_BLOCK = re.compile(r"<\s*think(?:ing)?\s*>[\s\S]*$", re.IGNORECASE)
_RE_RESIDUAL_THINK_TAG = re.compile(r"</?\s*think(?:ing)?\s*>", re.IGNORECASE)


def _should_enforce_thinking_closure(content: str, thinking_mode: bool, finish_reason: Optional[str]) -> bool:
    """Exige tag de fechamento apenas quando há sinais de raciocínio ou truncamento por limite."""
    if not thinking_mode:
        return False
    if _RE_OPEN_THINK.search(content) or _RE_CLOSE_THINK.search(content):
        return True
    return finish_reason == "length"


def strip_thinking_content(text: str, thinking_mode: bool = False) -> str:
    """
    Remove conteúdo de raciocínio intermediário (<think>...</think>) gerado por modelos VLM.
    Trata casos de fechamento normal, tags residuais e truncamento antes do fechamento de </think>.
    """
    if not text:
        return ""

    if thinking_mode and not _RE_CLOSE_THINK.search(text):
        logger.warning("Inferência interrompida/truncada antes da conclusão do bloco </think>.")
        return ""

    result = text

    had_full_think = bool(_RE_OPEN_THINK.search(result) and _RE_CLOSE_THINK.search(result))
    if had_full_think:
        result = _RE_FULL_THINK_BLOCK.sub("", result)

    if _RE_CLOSE_THINK.search(result):
        if had_full_think:
            # Tag </think> órfã após remoção de bloco completo: remove apenas a tag sem apagar texto válido
            result = _RE_CLOSE_THINK.sub("", result)
        else:
            result = _RE_CLOSE_THINK.split(result)[-1]

    if _RE_OPEN_THINK.search(result):
        logger.warning("Resposta truncada antes do fechamento da tag </think>.")
        result = _RE_UNCLOSED_THINK_BLOCK.sub("", result)

    result = _RE_RESIDUAL_THINK_TAG.sub("", result)
    result = re.sub(
        r"<\|im_end\|>|<\|endoftext\|>|<\|im_start\|>|<\|vision_start\|>|<\|vision_end\|>|<\|image_pad\|>",
        "",
        result,
    )
    result = re.sub(
        r"【(?:document|template|instructions|examples?|example_input|example_output|previous_output|task)_(?:start|end)】",
        "",
        result,
    )
    result = re.sub(r"【task[^】]*】", "", result)

    return result.strip()


def strip_forbidden_crop_tags(text: str) -> str:
    """
    Higieniza tags HTML e marcações estruturadas proibidas em transcrições de recorte (transcribe_crop).
    Converte quebras <br> e fechamentos de linha/bloco em nova linha e expurga tags HTML residuais.
    """
    if not text:
        return ""
    # Converte quebras HTML em quebras de linha reais
    res = re.sub(r"(?i)<br\s*/?>", "\n", text)
    # Remove blocos e tags de abertura/fechamento de figuras e imagens (incluindo </figure>, </img>)
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", res)
    res = re.sub(r"(?i)</?(?:img|figure)\b[^>]*>", "", res)
    # Preserva quebra de linha em fechamentos de linha/bloco antes de remover tags restantes
    res = re.sub(r"(?i)</(?:tr|p|div|li|h[1-6])\b[^>]*>", "\n", res)
    # Remove tags estruturais de tabela e HTML inline preservando o conteúdo textual interno
    res = re.sub(
        r"(?i)</?(?:table|tbody|thead|tfoot|tr|td|th|p|div|span|b|strong|i|em|u|ul|ol|li|font|small|sub|sup|h[1-6])\b[^>]*>",
        " ",
        res,
    )
    # Normaliza espaços horizontais e evita múltiplos espaços adjacentes a quebras de linha
    res = re.sub(r"[ \t]+", " ", res)
    res = re.sub(r"[ \t]*\n[ \t]*", "\n", res)
    res = re.sub(r"\n{3,}", "\n\n", res)
    return res.strip()


def strip_forbidden_doc_tags(text: str) -> str:
    """
    Expurga tags <figure> e <img> (inclusive fechamentos órfãos) proibidas pelas diretrizes da CGM-Rio.
    """
    if not text:
        return ""
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", text)
    res = re.sub(r"(?i)</?(?:img|figure)\b[^>]*>", "", res)
    return res.strip()


def strip_markdown_fences(text: str) -> str:
    """
    Remove cercas de bloco de código markdown (```markdown, ```text, ```)
    presentes no início e término do texto transcrito pelo modelo.
    """
    from src.utils.formatters import unwrap_markdown_fences

    return unwrap_markdown_fences(text, strip_inline_code_blocks=False)


def _extract_choice_text(response: Any) -> tuple[str, Optional[str]]:
    """
    Extrai defensivamente `(content_text, finish_reason)` da resposta JSON/dict do chat completion.
    Tolera respostas malformadas, `choices` vazio, `content=None` ou lista multimodal.
    """
    if not isinstance(response, dict):
        return ("", None)
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        return ("", None)
    choice0 = choices[0]
    if not isinstance(choice0, dict):
        return ("", None)

    finish_reason = choice0.get("finish_reason")
    msg = choice0.get("message")
    raw_content: Any = msg.get("content") if isinstance(msg, dict) else choice0.get("text")

    if isinstance(raw_content, str):
        return (raw_content, finish_reason)
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, str) and item:
                parts.append(item)
            elif isinstance(item, dict):
                txt = item.get("text")
                if txt is None:
                    txt = item.get("content")
                if isinstance(txt, str) and txt:
                    parts.append(txt)
        return ("\n".join(parts), finish_reason)
    if raw_content is None:
        return ("", finish_reason)
    return (str(raw_content), finish_reason)
