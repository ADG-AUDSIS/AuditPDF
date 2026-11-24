"""
Motor de IA Local Especialista Sob Demanda (Tier 2 — llama-cpp / Qwen2.5-VL / Qwen3-VL GGUF).
Opera 100% offline com alocação e desalocação dinâmica de RAM (SAD v1.0 / RF09 / RNF01 / RNF03).
AuditPDF - CGM-Rio.
"""
import os
import gc
import io
import json
import re
import sys
import ctypes
import struct
import base64
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple, Union

import numpy as np
import pymupdf as fitz
from PIL import Image

from src.config.constants import (
    BATCH_SIZE,
    KNOWN_GPU_BACKENDS,
    RAM_HARD_LIMIT_MB,
    VLM_MIN_FREE_RAM_MB,
    VLM_OVERHEAD_RAM_MB,
    VLM_CTX,
    VLM_MIN_REAL_MODEL_MB,
    VLM_GPU_KV_BASE_MB,
    VLM_GPU_KV_MIN_MB,
    VLM_GPU_SAFETY_MARGIN_MB,
    VLM_GPU_MMPROJ_OVERHEAD_RATIO,
    VLM_GPU_MIN_USABLE_VRAM_MB,
    VLM_GPU_FALLBACK_LAYER_ESTIMATE,
    VLM_GPU_MIN_PARTIAL_LAYERS,
    VLM_GPU_STEP_DOWN_RATIOS,
    resolve_model_path,
    resolve_mmproj_path,
)
from src.core.memory_governor import MemoryGovernor
from src.db.repository import get_active_prompt_rules
from src.engines.ocr.models import BBox, VlmRegion
from src.utils.atomic_io import write_text_atomic

logger = logging.getLogger("AuditPDF.LocalAIEngine")


class VLMUnavailableError(RuntimeError):
    """
    Lançada quando a infraestrutura de IA Local (pesos GGUF, projetor multimodal mmproj,
    biblioteca llama_cpp ou memória RAM disponível) não está em condições operacionais.
    """
    pass


# ==============================================================================
# Funções Auxiliares Puras (Prontas para Testes Unitários Sem Modelo Carregado)
# ==============================================================================


def get_document_language_spec(lang: str = "por") -> Tuple[str, str]:
    """
    Resolve o nome do idioma em inglês (para prompts de sistema) e o marcador
    de trecho ilegível correspondente ao idioma do documento ('por' ou 'eng').
    """
    code = (lang or "por").strip().lower()
    if code in ("eng", "en", "english"):
        return ("English", "[illegible]")
    if code in ("por", "pt", "pt-br", "portuguese"):
        return ("Brazilian Portuguese (pt-BR)", "[ilegível]")
    return (code, "[illegible]")


def encode_image_to_data_uri(
    image_input: Union[bytes, np.ndarray, Image.Image],
    max_megapixels: float = 1.0,
) -> Tuple[str, int, int]:
    """
    Codifica imagem para Data URI base64 no formato data:image/png;base64,...
    
    Aceita bytes (PNG/JPEG), numpy.ndarray (RGB ou BGR) ou PIL.Image.Image.
    Redimensiona proporcionalmente mantendo o aspect ratio se width * height
    ultrapassar max_megapixels * 1.000.000, reduzindo o consumo de tokens visuais.
    
    Retorna:
        Tuple[str, int, int]: (data_uri, orig_width, orig_height)
        onde orig_width e orig_height são as dimensões originais da imagem de entrada.
    """
    if isinstance(image_input, bytes):
        pil_img = Image.open(io.BytesIO(image_input))
        pil_img.load()
    elif isinstance(image_input, np.ndarray):
        # Converte matriz numpy (assumindo RGB por padrão ou monocromático)
        if len(image_input.shape) == 2:
            pil_img = Image.fromarray(image_input).convert("RGB")
        elif len(image_input.shape) == 3:
            pil_img = Image.fromarray(image_input)
            if pil_img.mode != "RGB":
                pil_img = pil_img.convert("RGB")
        else:
            raise ValueError(f"Dimensão de matriz de imagem não suportada: {image_input.shape}")
    elif isinstance(image_input, Image.Image):
        pil_img = image_input
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
    else:
        raise TypeError(f"Tipo de entrada não suportado para imagem: {type(image_input)}")

    orig_width, orig_height = pil_img.size

    # Controle de resolução e tokens de visão via redimensionamento LANCZOS
    total_pixels = orig_width * orig_height
    max_pixels = int(max_megapixels * 1_000_000)
    if total_pixels > max_pixels and total_pixels > 0:
        scale = (max_pixels / float(total_pixels)) ** 0.5
        new_w = max(1, int(round(orig_width * scale)))
        new_h = max(1, int(round(orig_height * scale)))
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")
    data_uri = f"data:image/png;base64,{b64_str}"
    return data_uri, orig_width, orig_height


def parse_vlm_regions_json(
    raw_response: str,
    image_width: int,
    image_height: int,
) -> List[VlmRegion]:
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

        # Prioriza o trecho mais abrangente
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
            f"Resposta do VLM não pôde ser interpretada como JSON estruturado: {clean_text[:120]}..."
        )
        return []

    # Extração tolerante da lista de itens
    items: List[Dict[str, Any]] = []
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

    regions: List[VlmRegion] = []
    w_float = float(image_width)
    h_float = float(image_height)

    for item in items:
        if not isinstance(item, dict):
            continue

        raw_bbox = item.get("bbox_2d") or item.get("bbox")
        if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
            continue

        try:
            x1, y1, x2, y2 = [float(v) for v in raw_bbox]
        except (ValueError, TypeError):
            continue

        # Conversão de escala normalizada para coordenadas em pixels da imagem
        max_coord = max(abs(x1), abs(y1), abs(x2), abs(y2))
        if max_coord <= 1.0 and max_coord > 0.0:
            # Escala decimal [0.0, 1.0]
            px0 = x1 * w_float
            py0 = y1 * h_float
            px1 = x2 * w_float
            py1 = y2 * h_float
        elif max_coord <= 1000.0:
            # Padrão nativo Qwen-VL [0, 1000]
            px0 = (x1 / 1000.0) * w_float
            py0 = (y1 / 1000.0) * h_float
            px1 = (x2 / 1000.0) * w_float
            py1 = (y2 / 1000.0) * h_float
        else:
            # Coordenadas já expressas em pixels absolutos
            px0 = x1
            py0 = y1
            px1 = x2
            py1 = y2

        # Clamping aos limites físicos da imagem
        px0 = max(0.0, min(w_float, px0))
        py0 = max(0.0, min(h_float, py0))
        px1 = max(0.0, min(w_float, px1))
        py1 = max(0.0, min(h_float, py1))

        # Garante consistência geométrica onde px0 < px1 e py0 < py1
        min_x = min(px0, px1)
        max_x = max(px0, px1)
        min_y = min(py0, py1)
        max_y = max(py0, py1)

        # Descarta regiões degeneradas sem área válida
        if (max_x - min_x) < 1.0 or (max_y - min_y) < 1.0:
            continue

        # Normalização institucional de labels documentais
        raw_label = str(item.get("label", "")).strip().lower()
        if any(token in raw_label for token in ("manuscrit", "handwrit", "anota", "cursiv")):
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

    # Se thinking_mode está ativo mas nem </think> foi emitido, a geração truncou no pensamento pré-preenchido.
    if thinking_mode and not _RE_CLOSE_THINK.search(text):
        logger.warning("Inferência interrompida/truncada antes da conclusão do bloco </think>.")
        return ""

    result = text

    # Remove blocos completos <think>...</think> (case-insensitive)
    if _RE_OPEN_THINK.search(result) and _RE_CLOSE_THINK.search(result):
        result = _RE_FULL_THINK_BLOCK.sub("", result)

    # Se ainda houver </think> (ex: <think> constava no prompt de inicialização do assistente)
    if _RE_CLOSE_THINK.search(result):
        result = _RE_CLOSE_THINK.split(result)[-1]

    # Se ainda houver <think> aberto sem fechamento (truncamento)
    if _RE_OPEN_THINK.search(result):
        logger.warning("Resposta truncada antes do fechamento da tag </think>.")
        result = _RE_UNCLOSED_THINK_BLOCK.sub("", result)

    # Limpeza de quaisquer tags residuais órfãs, tokens especiais e delimitadores NuExtract
    result = _RE_RESIDUAL_THINK_TAG.sub("", result)
    result = re.sub(r"<\|im_end\|>|<\|endoftext\|>|<\|im_start\|>|<\|vision_start\|>|<\|vision_end\|>|<\|image_pad\|>", "", result)
    result = re.sub(r"【(?:document|template|instructions|examples?|example_input|example_output|previous_output|task)_(?:start|end)】", "", result)
    result = re.sub(r"【task[^】]*】", "", result)

    return result.strip()


def strip_forbidden_crop_tags(text: str) -> str:
    """
    Higieniza tags HTML e marcações estruturadas proibidas em transcrições de recorte (transcribe_crop).
    Converte quebras <br> em nova linha e expurga tags <table>, <figure>, <img>.
    """
    if not text:
        return ""
    # Converte quebras HTML em quebras de linha reais
    res = re.sub(r"(?i)<br\s*/?>", "\n", text)
    # Remove tags de figuras e imagens
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", res)
    res = re.sub(r"(?i)<(?:img|figure)\b[^>]*>", "", res)
    # Remove tags de tabela preservando o conteúdo textual interno
    res = re.sub(r"(?i)</?(?:table|tbody|thead|tfoot|tr|td|th)\b[^>]*>", " ", res)
    # Remove múltiplos espaços horizontais repetidos
    res = re.sub(r"[ \t]+", " ", res)
    return res.strip()


def strip_forbidden_doc_tags(text: str) -> str:
    """
    Expurga tags <figure> e <img> proibidas pelas diretrizes institucionais da CGM-Rio.
    """
    if not text:
        return ""
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", text)
    res = re.sub(r"(?i)<(?:img|figure)\b[^>]*>", "", res)
    return res.strip()


def strip_markdown_fences(text: str) -> str:
    """
    Remove cercas de bloco de código markdown (```markdown, ```text, ```)
    presentes no início e término do texto transcrito pelo modelo.
    """
    from src.utils.formatters import unwrap_markdown_fences

    return unwrap_markdown_fences(text, strip_inline_code_blocks=False)


# Constantes da ABI nativa GGML / GGUF
_GGML_DEV_TYPE_GPU = 1
_GGML_DEV_TYPE_IGPU = 2
_LLAMA_SPLIT_MODE_NONE = 0

_GGUF_TYPE_UINT8 = 0
_GGUF_TYPE_INT8 = 1
_GGUF_TYPE_UINT16 = 2
_GGUF_TYPE_INT16 = 3
_GGUF_TYPE_UINT32 = 4
_GGUF_TYPE_INT32 = 5
_GGUF_TYPE_FLOAT32 = 6
_GGUF_TYPE_BOOL = 7
_GGUF_TYPE_STRING = 8
_GGUF_TYPE_ARRAY = 9
_GGUF_TYPE_UINT64 = 10
_GGUF_TYPE_INT64 = 11
_GGUF_TYPE_FLOAT64 = 12

_GGUF_SCALAR_SIZES: Dict[int, int] = {
    _GGUF_TYPE_UINT8: 1,
    _GGUF_TYPE_INT8: 1,
    _GGUF_TYPE_BOOL: 1,
    _GGUF_TYPE_UINT16: 2,
    _GGUF_TYPE_INT16: 2,
    _GGUF_TYPE_UINT32: 4,
    _GGUF_TYPE_INT32: 4,
    _GGUF_TYPE_FLOAT32: 4,
    _GGUF_TYPE_UINT64: 8,
    _GGUF_TYPE_INT64: 8,
    _GGUF_TYPE_FLOAT64: 8,
}

_BACKEND_ALIAS_MAP: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("vulkan", ("vulkan",)),
    ("cuda", ("cuda",)),
    ("rocm", ("rocm", "hip", "hipblas")),
    ("metal", ("metal",)),
    ("sycl", ("sycl",)),
    ("opencl", ("opencl",)),
)


def format_gpu_backend_label(backend: Optional[str]) -> str:
    """Retorna rótulo padronizado em caixa alta para o backend de GPU (ex.: VULKAN, CUDA, GPU)."""
    norm = str(backend or "").strip().lower()
    if norm in KNOWN_GPU_BACKENDS:
        return norm.upper()
    return "GPU"


def _detect_backend_from_text(text: str, default: str = "gpu") -> str:
    """Inferência de nome canônico de backend a partir de identificador de dispositivo/DLL/sysinfo."""
    low = (text or "").lower()
    for canonical, tokens in _BACKEND_ALIAS_MAP:
        if any(tok in low for tok in tokens):
            return canonical
    return default


def _resolve_ggml_lib_paths(llama_cpp_mod: Any) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Resolve os caminhos das bibliotecas compartilhadas nativas ggml e ggml-base
    de forma multiplataforma (Windows .dll, macOS .dylib, Linux/BSD .so).
    """
    pkg_file = getattr(llama_cpp_mod, "__file__", None)
    if not pkg_file:
        return None, None
    lib_dir = Path(pkg_file).resolve().parent / "lib"
    if not lib_dir.is_dir():
        return None, None

    if sys.platform == "win32":
        ggml_names = ("ggml.dll", "libggml.dll")
        base_names = ("ggml-base.dll", "libggml-base.dll")
    elif sys.platform == "darwin":
        ggml_names = ("libggml.dylib", "ggml.dylib")
        base_names = ("libggml-base.dylib", "ggml-base.dylib")
    else:
        ggml_names = ("libggml.so", "ggml.so")
        base_names = ("libggml-base.so", "ggml-base.so")

    ggml_path = next((lib_dir / n for n in ggml_names if (lib_dir / n).is_file()), None)
    base_path = next((lib_dir / n for n in base_names if (lib_dir / n).is_file()), None)
    return ggml_path, base_path


def _register_cuda_runtime_dll_dirs() -> None:
    """
    Registra diretórios de DLLs do CUDA Runtime instalados via pip (nvidia/*/bin)
    no loader do Windows antes de importar llama_cpp com backend CUDA.
    Operação inofensiva e 100% offline.
    """
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return
    try:
        import site
        site_dirs: List[str] = []
        try:
            site_dirs.extend(site.getsitepackages())
        except Exception:
            pass
        for base in site_dirs:
            nvidia_root = Path(base) / "nvidia"
            if not nvidia_root.is_dir():
                continue
            for sub_dir in nvidia_root.iterdir():
                bin_dir = sub_dir / "bin"
                if bin_dir.is_dir():
                    try:
                        os.add_dll_directory(str(bin_dir))
                    except Exception:
                        pass
    except Exception:
        pass


def _skip_gguf_value(fh: Any, val_type: int) -> bool:
    """Avança o cursor do arquivo sobre um valor GGUF de tipo arbitrário sem alocá-lo em memória."""
    scalar_sz = _GGUF_SCALAR_SIZES.get(val_type)
    if scalar_sz is not None:
        fh.seek(scalar_sz, os.SEEK_CUR)
        return True
    if val_type == _GGUF_TYPE_STRING:
        raw_len = fh.read(8)
        if len(raw_len) < 8:
            return False
        str_len = struct.unpack("<Q", raw_len)[0]
        fh.seek(str_len, os.SEEK_CUR)
        return True
    if val_type == _GGUF_TYPE_ARRAY:
        raw_hdr = fh.read(12)
        if len(raw_hdr) < 12:
            return False
        elem_type, arr_len = struct.unpack("<IQ", raw_hdr)
        elem_scalar_sz = _GGUF_SCALAR_SIZES.get(elem_type)
        if elem_scalar_sz is not None:
            fh.seek(elem_scalar_sz * arr_len, os.SEEK_CUR)
            return True
        for _ in range(arr_len):
            if not _skip_gguf_value(fh, elem_type):
                return False
        return True
    return False


def _read_gguf_int_value(fh: Any, val_type: int) -> Optional[int]:
    """Lê um inteiro positivo de metadado GGUF (u32, i32, u64 ou i64)."""
    if val_type == _GGUF_TYPE_UINT32:
        raw = fh.read(4)
        return struct.unpack("<I", raw)[0] if len(raw) == 4 else None
    if val_type == _GGUF_TYPE_INT32:
        raw = fh.read(4)
        return struct.unpack("<i", raw)[0] if len(raw) == 4 else None
    if val_type == _GGUF_TYPE_UINT64:
        raw = fh.read(8)
        return struct.unpack("<Q", raw)[0] if len(raw) == 8 else None
    if val_type == _GGUF_TYPE_INT64:
        raw = fh.read(8)
        return struct.unpack("<q", raw)[0] if len(raw) == 8 else None
    return None


def read_gguf_layer_count(model_path: Union[str, Path]) -> Optional[int]:
    """
    Lê a quantidade de camadas/blocos (<arch>.block_count) diretamente do cabeçalho
    binário de qualquer arquivo GGUF (v2/v3) percorrendo a tabela KV com seek O(1)
    sobre arrays/strings longos, sem carregar pesos na memória.
    """
    try:
        path = Path(model_path)
        file_size = path.stat().st_size if path.is_file() else 0
        if file_size < 24:
            return None

        # 1. Parsing estrutural conforme especificação GGUF v2/v3
        with open(path, "rb") as f:
            hdr = f.read(24)
            if len(hdr) < 24 or hdr[:4] != b"GGUF":
                return None
            version, _tensor_count, kv_count = struct.unpack("<IQQ", hdr[4:24])
            if version in (2, 3) and 1 <= kv_count <= 4096:
                parsed_ok = True
                for _ in range(kv_count):
                    raw_klen = f.read(8)
                    if len(raw_klen) < 8:
                        parsed_ok = False
                        break
                    klen = struct.unpack("<Q", raw_klen)[0]
                    if klen == 0 or klen > 512:
                        parsed_ok = False
                        break
                    key_bytes = f.read(klen)
                    if len(key_bytes) < klen:
                        parsed_ok = False
                        break
                    raw_vtype = f.read(4)
                    if len(raw_vtype) < 4:
                        parsed_ok = False
                        break
                    vtype = struct.unpack("<I", raw_vtype)[0]
                    if key_bytes.endswith(b".block_count"):
                        val = _read_gguf_int_value(f, vtype)
                        if val is not None and 1 <= val <= 512:
                            return int(val)
                        return None
                    if not _skip_gguf_value(f, vtype):
                        parsed_ok = False
                        break
                if parsed_ok:
                    return None

        # 2. Fallback tolerante para cabeçalhos parciais/compactos (ex.: fixtures sintéticos)
        with open(path, "rb") as f:
            head = f.read(min(file_size, 131072))
        marker = b".block_count"
        idx = head.find(marker)
        if idx == -1:
            return None
        pos = idx + len(marker)
        if pos + 8 > len(head):
            return None
        val_type, val = struct.unpack_from("<II", head, pos)
        if val_type in (_GGUF_TYPE_UINT32, _GGUF_TYPE_INT32) and 1 <= val <= 512:
            return int(val)
        if val_type in (_GGUF_TYPE_UINT64, _GGUF_TYPE_INT64) and pos + 12 <= len(head):
            val64 = struct.unpack_from("<Q", head, pos + 4)[0]
            if 1 <= val64 <= 512:
                return int(val64)
        return None
    except Exception:
        return None


def _build_step_down_candidates(
    initial_layers: int,
    total_layers: Optional[int],
) -> List[int]:
    """
    Constrói sequência decrescente e sem duplicatas de tentativas de offload GPU
    terminando sempre em 0 (fallback CPU seguro).
    """
    if initial_layers == 0:
        return [0]
    candidates: List[int] = [initial_layers]
    reference = total_layers if initial_layers == -1 else initial_layers
    if reference and reference > 1:
        for ratio in VLM_GPU_STEP_DOWN_RATIOS:
            step = max(1, int(reference * ratio))
            if step != initial_layers and step not in candidates:
                candidates.append(step)
    if 0 not in candidates:
        candidates.append(0)
    return candidates


# ==============================================================================
# Sessão Multimodal VLM (Context Manager de Carregamento Único por Job)
# ==============================================================================


class VLMSession:
    """
    Gerenciador de ciclo de vida do modelo VLM local.
    Implementa o protocolo VlmProtocol e Context Manager para assegurar que os pesos
    pesados do modelo sejam carregados uma única vez por lote de páginas e liberados
    incondicionalmente ao término da operação.
    """

    def __init__(
        self,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        acceleration: Optional[str] = None,
        n_ctx: Optional[int] = None,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
        require_available_ram: bool = True,
    ):
        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        self.model_path = resolve_model_path(model_path)
        self.mmproj_path = Path(mmproj_path) if mmproj_path else resolve_mmproj_path(self.model_path)
        if acceleration is None:
            from src.config.settings import settings
            raw_accel = getattr(settings, "vlm_acceleration", "auto") or "auto"
        else:
            raw_accel = acceleration
        norm_accel = str(raw_accel).strip().lower()
        self.acceleration = norm_accel if norm_accel in ("auto", "cpu", "gpu") else "auto"
        if n_ctx is None:
            from src.config.settings import settings
            self.n_ctx = int(getattr(settings, "vlm_ctx_size", VLM_CTX) or VLM_CTX)
        else:
            self.n_ctx = int(n_ctx)
        self.min_free_ram_mb = min_free_ram_mb
        self.require_available_ram = require_available_ram

        self.model: Any = None
        self.chat_handler: Any = None
        self._reserved_mb: float = 0.0
        self.active_gpu_layers: int = 0
        self.active_gpu_backend: str = "cpu"
        self.active_gpu_name: str = ""

    @staticmethod
    def _query_ggml_devices() -> Optional[List[Dict[str, Any]]]:
        """
        Consulta a ABI nativa da biblioteca ggml/ggml-base (Windows/Linux/macOS).
        Retorna:
          - lista de GPUs (discretas e integradas) se a enumeração nativa funcionou;
          - [] se o backend enumerou apenas CPU (nenhuma GPU utilizável);
          - None se ggml nativo não estiver disponível/inspecionável (ex.: mock em testes).
        """
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp

            ggml_path, ggml_base_path = _resolve_ggml_lib_paths(llama_cpp)
            if not ggml_path or not ggml_base_path:
                return None

            if hasattr(llama_cpp, "llama_backend_init"):
                try:
                    llama_cpp.llama_backend_init()
                except Exception:
                    pass

            ggml = ctypes.CDLL(str(ggml_path))
            ggml_base = ctypes.CDLL(str(ggml_base_path))
            if not (hasattr(ggml, "ggml_backend_dev_count") and hasattr(ggml, "ggml_backend_dev_get")):
                return None
            if not (
                hasattr(ggml_base, "ggml_backend_dev_name")
                and hasattr(ggml_base, "ggml_backend_dev_description")
                and hasattr(ggml_base, "ggml_backend_dev_type")
                and hasattr(ggml_base, "ggml_backend_dev_memory")
            ):
                return None

            ggml.ggml_backend_dev_count.restype = ctypes.c_size_t
            ggml.ggml_backend_dev_get.argtypes = [ctypes.c_size_t]
            ggml.ggml_backend_dev_get.restype = ctypes.c_void_p

            ggml_base.ggml_backend_dev_name.argtypes = [ctypes.c_void_p]
            ggml_base.ggml_backend_dev_name.restype = ctypes.c_char_p
            ggml_base.ggml_backend_dev_description.argtypes = [ctypes.c_void_p]
            ggml_base.ggml_backend_dev_description.restype = ctypes.c_char_p
            ggml_base.ggml_backend_dev_type.argtypes = [ctypes.c_void_p]
            ggml_base.ggml_backend_dev_type.restype = ctypes.c_int
            ggml_base.ggml_backend_dev_memory.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_size_t),
                ctypes.POINTER(ctypes.c_size_t),
            ]
            ggml_base.ggml_backend_dev_memory.restype = None

            count = int(ggml.ggml_backend_dev_count())
            if count <= 0:
                return None

            devices: List[Dict[str, Any]] = []
            gpu_idx = 0
            for i in range(count):
                dev = ggml.ggml_backend_dev_get(i)
                if not dev:
                    continue
                dtype = int(ggml_base.ggml_backend_dev_type(dev))
                if dtype not in (_GGML_DEV_TYPE_GPU, _GGML_DEV_TYPE_IGPU):
                    continue
                raw_name = ggml_base.ggml_backend_dev_name(dev) or b""
                raw_desc = ggml_base.ggml_backend_dev_description(dev) or b""
                dev_name = raw_name.decode("utf-8", errors="ignore").strip()
                dev_desc = raw_desc.decode("utf-8", errors="ignore").strip()
                free_b = ctypes.c_size_t(0)
                total_b = ctypes.c_size_t(0)
                ggml_base.ggml_backend_dev_memory(dev, ctypes.byref(free_b), ctypes.byref(total_b))

                devices.append(
                    {
                        "gpu_index": gpu_idx,
                        "ggml_index": i,
                        "name": dev_name,
                        "description": dev_desc or dev_name,
                        "backend": _detect_backend_from_text(dev_name, default="gpu"),
                        "is_discrete": dtype == _GGML_DEV_TYPE_GPU,
                        "dev_type": dtype,
                        "vram_free_mb": round(free_b.value / (1024.0 * 1024.0), 1),
                        "vram_total_mb": round(total_b.value / (1024.0 * 1024.0), 1),
                    }
                )
                gpu_idx += 1
            return devices
        except Exception as exc:
            logger.debug(f"Enumeração nativa de dispositivos ggml indisponível: {exc}")
            return None

    @classmethod
    def detect_gpu_devices(cls) -> List[Dict[str, Any]]:
        """
        Enumera dispositivos de GPU reconhecidos nativamente pela biblioteca ggml
        (Vulkan, CUDA, ROCm, Metal, SYCL), retornando índice, nome, tipo e VRAM livre/total em MB.
        """
        return cls._query_ggml_devices() or []

    @classmethod
    def detect_gpu_backend(cls) -> str:
        """
        Identifica o backend de aceleração GPU compilado no llama-cpp-python instalado
        (ex.: 'vulkan', 'cuda', 'rocm', 'metal', 'sycl' ou 'cpu').
        """
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp

            ggml_devices = cls.detect_gpu_devices()
            if ggml_devices:
                return str(ggml_devices[0].get("backend", "gpu"))

            pkg_file = getattr(llama_cpp, "__file__", None)
            if pkg_file:
                lib_dir = Path(pkg_file).resolve().parent / "lib"
                if lib_dir.is_dir():
                    lib_names = " ".join(p.name.lower() for p in lib_dir.iterdir() if p.is_file())
                    detected = _detect_backend_from_text(lib_names, default="")
                    if detected:
                        return detected

            if hasattr(llama_cpp, "llama_print_system_info"):
                raw_info = llama_cpp.llama_print_system_info()
                info_str = (
                    raw_info.decode("utf-8", errors="ignore")
                    if isinstance(raw_info, (bytes, bytearray))
                    else str(raw_info)
                ).upper()
                for canonical, aliases in _BACKEND_ALIAS_MAP:
                    if any(f"{alias.upper()} = 1" in info_str for alias in aliases):
                        return canonical
            return "cpu"
        except Exception:
            return "cpu"

    @classmethod
    def detect_gpu_support(cls) -> bool:
        """
        Detecta se a biblioteca llama-cpp-python instalada possui suporte ativo a offload via GPU
        e se existe ao menos um dispositivo GPU utilizável no ambiente.
        """
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp
            if hasattr(llama_cpp, "llama_backend_init"):
                try:
                    llama_cpp.llama_backend_init()
                except Exception:
                    pass
            if hasattr(llama_cpp, "llama_supports_gpu_offload"):
                if not bool(llama_cpp.llama_supports_gpu_offload()):
                    return False
                # Se ggml nativo enumerou com sucesso e não encontrou nenhuma GPU (apenas CPU), evita falso positivo
                probed = cls._query_ggml_devices()
                if probed is not None and len(probed) == 0:
                    return False
                return True
            if hasattr(llama_cpp, "llama_print_system_info"):
                raw_info = llama_cpp.llama_print_system_info()
                info_str = (
                    raw_info.decode("utf-8", errors="ignore")
                    if isinstance(raw_info, (bytes, bytearray))
                    else str(raw_info)
                ).upper()
                return any(
                    f"{alias.upper()} = 1" in info_str
                    for _canonical, aliases in _BACKEND_ALIAS_MAP
                    for alias in aliases
                )
            return False
        except Exception:
            return False

    @classmethod
    def get_hardware_diagnostics(cls) -> Dict[str, Any]:
        """
        Consolida diagnóstico completo de GPU física vs backend suportado pelo llama-cpp-python,
        selecionando automaticamente a GPU dedicada de maior VRAM quando houver múltiplas GPUs.
        """
        from src.utils.system_info import detect_gpu_hardware

        gpu_supported = cls.detect_gpu_support()
        backend = cls.detect_gpu_backend() if gpu_supported else "cpu"
        ggml_devices = cls.detect_gpu_devices() if gpu_supported else []
        hw_info = detect_gpu_hardware()

        selected: Optional[Dict[str, Any]] = None
        # O llama.cpp filtra iGPUs quando ha GPUs discretas: main_gpu indexa apenas o conjunto efetivo
        discrete_devices = [d for d in ggml_devices if d.get("is_discrete")]
        effective_pool = discrete_devices if discrete_devices else ggml_devices
        selected_llama_idx = 0
        if effective_pool:
            ranked_pairs = sorted(
                enumerate(effective_pool),
                key=lambda pair: (
                    float(pair[1].get("vram_free_mb", 0.0)),
                    float(pair[1].get("vram_total_mb", 0.0)),
                ),
                reverse=True,
            )
            selected_llama_idx, selected = ranked_pairs[0]
            backend = str(selected.get("backend", backend) or backend)

        selected_name = (
            str(selected.get("description", ""))
            if selected
            else str(hw_info.get("name", ""))
        )
        vram_free_mb = (
            float(selected.get("vram_free_mb", 0.0))
            if selected
            else float(hw_info.get("vram_free_mb", 0.0))
        )
        vram_total_mb = (
            float(selected.get("vram_total_mb", 0.0))
            if selected
            else float(hw_info.get("vram_total_mb", 0.0))
        )

        # Fallback: se Vulkan reportou 0 na VRAM mas nvidia-smi tem dados para a mesma GPU
        if selected and vram_free_mb <= 0.0 and hw_info.get("vram_free_mb", 0.0) > 0.0:
            if selected_name.lower() in str(hw_info.get("name", "")).lower() or str(hw_info.get("name", "")).lower() in selected_name.lower():
                vram_free_mb = float(hw_info.get("vram_free_mb", 0.0))
                vram_total_mb = float(hw_info.get("vram_total_mb", 0.0))

        hardware_gpu_detected = bool(ggml_devices) or bool(hw_info.get("has_gpu"))
        binary_missing_gpu_support = (not gpu_supported) and bool(hw_info.get("has_gpu"))

        return {
            "gpu_supported": gpu_supported,
            "backend": backend,
            "gpu_devices": ggml_devices,
            "multi_gpu_detected": len(effective_pool) > 1,
            "selected_gpu_index": int(selected_llama_idx),
            "selected_gpu_name": selected_name,
            "selected_gpu_is_discrete": bool(selected.get("is_discrete", False)) if selected else bool(hw_info.get("has_discrete_gpu")),
            "vram_free_mb": round(vram_free_mb, 1),
            "vram_total_mb": round(vram_total_mb, 1),
            "hardware_gpu_detected": hardware_gpu_detected,
            "hardware_gpu_name": str(hw_info.get("name", "")),
            "binary_missing_gpu_support": binary_missing_gpu_support,
        }

    @classmethod
    def resolve_effective_acceleration(
        cls,
        acceleration: Optional[str] = None,
    ) -> Tuple[str, int, bool]:
        """
        Resolve o modo efetivo de aceleração ('auto', 'cpu', 'gpu'),
        o valor de n_gpu_layers (-1 para GPU ou 0 para CPU) e a disponibilidade de GPU.
        """
        if acceleration is None:
            from src.config.settings import settings
            raw_accel = getattr(settings, "vlm_acceleration", "auto") or "auto"
        else:
            raw_accel = acceleration
        accel_mode = str(raw_accel).strip().lower()
        if accel_mode not in ("auto", "cpu", "gpu"):
            accel_mode = "auto"

        gpu_supported = cls.detect_gpu_support()
        if accel_mode == "cpu":
            return ("cpu", 0, gpu_supported)
        if accel_mode == "gpu":
            return ("gpu", -1 if gpu_supported else 0, gpu_supported)
        return ("auto", -1 if gpu_supported else 0, gpu_supported)

    @classmethod
    def compute_adaptive_gpu_plan(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        n_ctx: Optional[int] = None,
        acceleration: Optional[str] = None,
        diagnostics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Calcula o plano adaptativo de alocação em GPU (n_gpu_layers, main_gpu, split_mode e
        mmproj_use_gpu) respeitando a VRAM livre real para evitar OOM em GPUs de 4–6 GB.
        """
        accel_mode, base_layers, gpu_supported = cls.resolve_effective_acceleration(acceleration)
        diag = diagnostics if diagnostics is not None else cls.get_hardware_diagnostics()

        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path) if model_path else Path("")
        has_valid_model = bool(m_path and str(m_path) not in ("", ".") and m_path.is_file())
        p_path = (
            Path(mmproj_path)
            if mmproj_path
            else (resolve_mmproj_path(m_path) if has_valid_model else Path(""))
        )
        if n_ctx is None:
            from src.config.settings import settings
            effective_ctx = int(getattr(settings, "vlm_ctx_size", VLM_CTX) or VLM_CTX)
        else:
            effective_ctx = int(n_ctx)

        model_mb = (
            round(m_path.stat().st_size / (1024.0 * 1024.0), 1)
            if has_valid_model
            else 0.0
        )
        mmproj_mb = (
            round(p_path.stat().st_size / (1024.0 * 1024.0), 1)
            if (p_path and str(p_path) not in ("", ".") and p_path.is_file())
            else 0.0
        )
        total_layers = read_gguf_layer_count(m_path) if has_valid_model else None

        if base_layers == 0 or not gpu_supported:
            return {
                "accel_mode": accel_mode,
                "gpu_supported": gpu_supported,
                "backend": "cpu",
                "n_gpu_layers": 0,
                "mmproj_use_gpu": False,
                "main_gpu": 0,
                "split_mode": _LLAMA_SPLIT_MODE_NONE,
                "use_explicit_gpu_selection": False,
                "offload_mode": "cpu",
                "total_layers": total_layers,
                "vram_free_mb": float(diag.get("vram_free_mb", 0.0)),
                "gpu_name": str(diag.get("selected_gpu_name", "")),
                "step_down_candidates": [0],
            }

        vram_free_mb = float(diag.get("vram_free_mb", 0.0) or 0.0)
        main_gpu = int(diag.get("selected_gpu_index", 0) or 0)
        multi_gpu = bool(diag.get("multi_gpu_detected", False))
        backend = str(diag.get("backend", "gpu") or "gpu")
        gpu_name = str(diag.get("selected_gpu_name", "") or "")

        # Placeholders sintéticos de teste ou ambientes sem telemetria de VRAM preservam offload total (-1 -> 0)
        if model_mb < VLM_MIN_REAL_MODEL_MB or vram_free_mb <= 0.0:
            return {
                "accel_mode": accel_mode,
                "gpu_supported": True,
                "backend": backend,
                "n_gpu_layers": -1,
                "mmproj_use_gpu": True,
                "main_gpu": main_gpu,
                "split_mode": _LLAMA_SPLIT_MODE_NONE,
                "use_explicit_gpu_selection": multi_gpu,
                "offload_mode": "full",
                "total_layers": total_layers,
                "vram_free_mb": vram_free_mb,
                "gpu_name": gpu_name,
                "step_down_candidates": [-1, 0],
            }

        # Orçamento proporcional à janela de contexto configurada (VLM_CTX como referência)
        kv_overhead_mb = max(
            float(VLM_GPU_KV_MIN_MB),
            (effective_ctx / float(VLM_CTX)) * float(VLM_GPU_KV_BASE_MB),
        )
        safety_margin_mb = float(VLM_GPU_SAFETY_MARGIN_MB)
        mmproj_vram_mb = mmproj_mb * float(VLM_GPU_MMPROJ_OVERHEAD_RATIO)

        full_with_mmproj_mb = model_mb + mmproj_vram_mb + kv_overhead_mb + safety_margin_mb
        full_llm_only_mb = model_mb + kv_overhead_mb + safety_margin_mb

        if vram_free_mb >= full_with_mmproj_mb:
            n_gpu_layers = -1
            mmproj_use_gpu = True
            offload_mode = "full"
            step_candidates = _build_step_down_candidates(-1, total_layers)
        elif vram_free_mb >= full_llm_only_mb:
            # Mantém todas as camadas do LLM na GPU e o projetor visual na CPU para evitar OOM
            n_gpu_layers = -1
            mmproj_use_gpu = False
            offload_mode = "full"
            step_candidates = _build_step_down_candidates(-1, total_layers)
        else:
            # Offload parcial adaptativo proporcional à VRAM livre disponível
            mmproj_use_gpu = False
            usable_vram_mb = max(0.0, vram_free_mb - kv_overhead_mb - safety_margin_mb)
            estimated_layers = total_layers or VLM_GPU_FALLBACK_LAYER_ESTIMATE
            if usable_vram_mb < float(VLM_GPU_MIN_USABLE_VRAM_MB):
                n_gpu_layers = 0
                offload_mode = "cpu"
                step_candidates = [0]
            else:
                ratio = min(0.95, usable_vram_mb / max(1.0, model_mb))
                n_gpu_layers = max(
                    VLM_GPU_MIN_PARTIAL_LAYERS,
                    min(estimated_layers - 1, int(estimated_layers * ratio)),
                )
                offload_mode = "partial"
                step_candidates = _build_step_down_candidates(n_gpu_layers, total_layers)

        return {
            "accel_mode": accel_mode,
            "gpu_supported": True,
            "backend": backend,
            "n_gpu_layers": n_gpu_layers,
            "mmproj_use_gpu": mmproj_use_gpu,
            "main_gpu": main_gpu,
            "split_mode": _LLAMA_SPLIT_MODE_NONE,
            "use_explicit_gpu_selection": multi_gpu,
            "offload_mode": offload_mode,
            "total_layers": total_layers,
            "vram_free_mb": vram_free_mb,
            "gpu_name": gpu_name,
            "step_down_candidates": step_candidates,
        }

    @staticmethod
    def estimate_model_ram_mb(
        model_path: Path,
        mmproj_path: Path,
        default_min_mb: float = VLM_MIN_FREE_RAM_MB,
    ) -> float:
        """
        Estima dinamicamente a RAM mínima livre necessária a partir do tamanho real
        dos arquivos GGUF em disco + overhead de KV cache e tensores de visão.
        Preserva `default_min_mb` caso os arquivos sejam ausentes ou placeholders de teste (< 10 MB).
        """
        try:
            if model_path.is_file() and mmproj_path.is_file():
                total_bytes = model_path.stat().st_size + mmproj_path.stat().st_size
                if total_bytes > 10 * 1024 * 1024:
                    files_mb = total_bytes / (1024.0 * 1024.0)
                    return round(files_mb * 1.20 + float(VLM_OVERHEAD_RAM_MB), 1)
        except Exception:
            pass
        return float(default_min_mb)

    @classmethod
    def check_availability(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
        acceleration: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Verifica a prontidão da estação de trabalho para execução do motor VLM local.
        Retorna dicionário estruturado para consumo pela interface gráfica e pelo orquestrador.
        """
        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path)
        has_valid_model_path = bool(m_path and str(m_path) not in ("", "."))
        p_path = Path(mmproj_path) if mmproj_path else (resolve_mmproj_path(m_path) if has_valid_model_path else Path(""))
        model_exists = has_valid_model_path and m_path.is_file()
        mmproj_exists = bool(p_path and str(p_path) not in ("", ".")) and p_path.is_file()
        free_ram_mb = MemoryGovernor.get_available_system_ram_mb()

        diag = cls.get_hardware_diagnostics()
        plan = cls.compute_adaptive_gpu_plan(
            model_path=m_path if model_exists else None,
            mmproj_path=p_path if mmproj_exists else None,
            acceleration=acceleration,
            diagnostics=diag,
        )
        accel_mode = str(plan["accel_mode"])
        n_gpu_layers = int(plan["n_gpu_layers"])
        gpu_supported = bool(plan["gpu_supported"])
        effective_device = "gpu" if n_gpu_layers != 0 else "cpu"

        effective_min_ram = (
            cls.estimate_model_ram_mb(m_path, p_path, min_free_ram_mb)
            if float(min_free_ram_mb) == float(VLM_MIN_FREE_RAM_MB)
            else float(min_free_ram_mb)
        )

        llama_installed = False
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp  # noqa: F401
            llama_installed = True
        except ImportError:
            pass

        common_hw = {
            "model_exists": model_exists,
            "mmproj_exists": mmproj_exists,
            "free_ram_mb": free_ram_mb,
            "required_ram_mb": effective_min_ram,
            "gpu_supported": gpu_supported,
            "gpu_backend": diag.get("backend", "cpu"),
            "gpu_name": diag.get("selected_gpu_name") or diag.get("hardware_gpu_name") or "",
            "vram_free_mb": diag.get("vram_free_mb", 0.0),
            "vram_total_mb": diag.get("vram_total_mb", 0.0),
            "hardware_gpu_detected": diag.get("hardware_gpu_detected", False),
            "binary_missing_gpu_support": diag.get("binary_missing_gpu_support", False),
            "acceleration": accel_mode,
            "effective_device": effective_device,
            "n_gpu_layers": n_gpu_layers,
            "offload_mode": plan.get("offload_mode", "cpu"),
        }

        if not llama_installed:
            return {
                "available": False,
                **common_hw,
                "reason": "Biblioteca llama_cpp não está instalada no ambiente.",
            }

        if not model_exists or not mmproj_exists:
            if not has_valid_model_path:
                reason = "Nenhum modelo VLM (.gguf) localizado na pasta models/."
            else:
                missing = []
                if not model_exists:
                    missing.append(f"modelo ({m_path.name})")
                if not mmproj_exists:
                    missing.append(f"projetor visual ({p_path.name})")
                reason = f"Arquivos GGUF ausentes: {', '.join(missing)}."
            return {
                "available": False,
                **common_hw,
                "reason": reason,
            }

        if free_ram_mb < effective_min_ram:
            return {
                "available": False,
                **common_hw,
                "reason": f"Memória RAM livre insuficiente ({free_ram_mb:.0f} MB < {effective_min_ram:.0f} MB).",
            }

        return {
            "available": True,
            **common_hw,
            "reason": "Pronto para inferência multimodal.",
        }

    def _build_chat_handler(self, use_gpu: bool) -> Any:
        """Instancia o handler multimodal (MTMDChatHandler com fallback para Qwen25VLChatHandler)."""
        try:
            from llama_cpp.llama_chat_format import MTMDChatHandler
            try:
                handler = MTMDChatHandler(
                    clip_model_path=str(self.mmproj_path),
                    verbose=False,
                    use_gpu=use_gpu,
                )
            except TypeError:
                handler = MTMDChatHandler(clip_model_path=str(self.mmproj_path), verbose=False)
            logger.info(f"ChatHandler MTMDChatHandler instanciado com sucesso (use_gpu={use_gpu}).")
            return handler
        except Exception as exc_mtmd:
            try:
                from llama_cpp.llama_chat_format import Qwen25VLChatHandler
                handler = Qwen25VLChatHandler(clip_model_path=str(self.mmproj_path), verbose=False)
                handler.use_gpu = bool(use_gpu)
                logger.info("ChatHandler Qwen25VLChatHandler (fallback) instanciado com sucesso.")
                return handler
            except Exception as exc_qwen:
                logger.error(f"Falha ao carregar projetor multimodal: {exc_mtmd} | {exc_qwen}")
                raise VLMUnavailableError(
                    f"Falha ao instanciar handler multimodal para {self.mmproj_path}: {exc_mtmd}"
                ) from exc_qwen

    def _load_llama_with_step_down(self, plan: Dict[str, Any]) -> Tuple[Any, int]:
        """
        Carrega a instância Llama seguindo os degraus do plano adaptativo de VRAM.
        Em caso de falha de alocação na GPU, reduz progressivamente n_gpu_layers até CPU (0),
        recriando o projetor visual em CPU quando necessário.
        """
        from llama_cpp import Llama

        mmproj_use_gpu = bool(plan["mmproj_use_gpu"])
        main_gpu = int(plan.get("main_gpu", 0))
        split_mode = int(plan.get("split_mode", _LLAMA_SPLIT_MODE_NONE))
        use_explicit_gpu = bool(plan.get("use_explicit_gpu_selection", False))
        n_gpu_layers = int(plan["n_gpu_layers"])
        step_candidates: List[int] = list(
            plan.get("step_down_candidates") or ([n_gpu_layers, 0] if n_gpu_layers != 0 else [0])
        )
        threads = min(8, os.cpu_count() or 4)

        handler = self._build_chat_handler(mmproj_use_gpu)
        self.chat_handler = handler

        last_err: Optional[Exception] = None
        for idx_try, cand_layers in enumerate(step_candidates):
            if cand_layers == 0 and idx_try > 0 and mmproj_use_gpu:
                mmproj_use_gpu = False
                self.chat_handler = None
                gc.collect()
                handler = self._build_chat_handler(False)
                self.chat_handler = handler

            llama_kwargs: Dict[str, Any] = {
                "model_path": str(self.model_path),
                "chat_handler": handler,
                "n_ctx": self.n_ctx,
                "n_threads": threads,
                "n_gpu_layers": cand_layers,
                "use_mmap": True,
                "verbose": False,
            }
            if cand_layers != 0 and use_explicit_gpu:
                llama_kwargs["main_gpu"] = main_gpu
                llama_kwargs["split_mode"] = split_mode

            try:
                model = Llama(**llama_kwargs)
                return model, cand_layers
            except Exception as load_err:
                last_err = load_err
                if cand_layers != 0 and idx_try + 1 < len(step_candidates):
                    next_layers = step_candidates[idx_try + 1]
                    logger.warning(
                        f"Falha ao inicializar VLM com GPU (n_gpu_layers={cand_layers}): {load_err}. "
                        f"Tentando próximo nível de offload (n_gpu_layers={next_layers})..."
                    )
                    gc.collect()
                else:
                    raise

        raise last_err if last_err is not None else RuntimeError("Falha desconhecida ao carregar Llama.")

    def __enter__(self) -> "VLMSession":
        """
        Carrega o modelo GGUF e o projetor mmproj na memória, medindo o delta RSS
        e registrando a reserva no MemoryGovernor.
        """
        # 1. Validação da presença do llama-cpp
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp  # noqa: F401
        except ImportError as e:
            raise VLMUnavailableError("Biblioteca llama_cpp não está instalada no ambiente.") from e

        # 2. Validação da presença dos binários de pesos
        if (
            not self.model_path
            or str(self.model_path) in ("", ".")
            or not self.model_path.is_file()
            or not self.mmproj_path
            or str(self.mmproj_path) in ("", ".")
            or not self.mmproj_path.is_file()
        ):
            raise VLMUnavailableError(
                f"Pesos do modelo VLM ({self.model_path}) ou projetor multimodal ({self.mmproj_path}) não encontrados."
            )

        # 3. Validação adaptativa de RAM livre no sistema conforme tamanho do GGUF
        free_ram = MemoryGovernor.get_available_system_ram_mb()
        effective_min_ram = (
            self.estimate_model_ram_mb(self.model_path, self.mmproj_path, self.min_free_ram_mb)
            if float(self.min_free_ram_mb) == float(VLM_MIN_FREE_RAM_MB)
            else float(self.min_free_ram_mb)
        )
        if self.require_available_ram and free_ram < effective_min_ram:
            raise VLMUnavailableError(
                f"Memória RAM livre insuficiente ({free_ram:.0f} MB < {effective_min_ram:.0f} MB)."
            )

        # 4. Medição de consumo de memória pré-carregamento
        rss_before = MemoryGovernor.get_current_rss_mb()

        # 5. Planejamento adaptativo de aceleração GPU/CPU (ANTES de instanciar o projetor visual)
        plan = self.compute_adaptive_gpu_plan(
            model_path=self.model_path,
            mmproj_path=self.mmproj_path,
            n_ctx=self.n_ctx,
            acceleration=self.acceleration,
        )
        accel_mode = str(plan["accel_mode"])
        n_gpu_layers = int(plan["n_gpu_layers"])
        gpu_ok = bool(plan["gpu_supported"])
        backend = str(plan.get("backend", "cpu"))
        gpu_name = str(plan.get("gpu_name", ""))

        if n_gpu_layers != 0:
            logger.info(
                f"Aceleração GPU ativada para VLM (backend={backend}, gpu={gpu_name or 'padrão'}, "
                f"main_gpu={plan.get('main_gpu', 0)}, modo={accel_mode}, offload={plan.get('offload_mode')}, "
                f"n_gpu_layers={n_gpu_layers}, mmproj_use_gpu={plan.get('mmproj_use_gpu')})."
            )
        else:
            if accel_mode == "gpu" and not gpu_ok:
                logger.warning("Modo GPU selecionado, porém offload de GPU indisponível no ambiente; executando em CPU (n_gpu_layers = 0).")
            else:
                logger.info(f"Executando VLM via CPU (modo={accel_mode}, n_gpu_layers = 0).")

        # 6. Carga do ChatHandler e da instância Llama com step-down progressivo
        try:
            self.model, loaded_layers = self._load_llama_with_step_down(plan)
            self.active_gpu_layers = loaded_layers
            self.active_gpu_backend = backend if loaded_layers != 0 else "cpu"
            self.active_gpu_name = gpu_name if loaded_layers != 0 else ""
        except VLMUnavailableError:
            self.close()
            raise
        except Exception as err:
            self.close()
            raise VLMUnavailableError(f"Erro ao instanciar Llama: {err}") from err

        # 8. Cálculo de consumo RSS alocado e reserva realista (cobrindo mmap tardio + KV cache)
        rss_after = MemoryGovernor.get_current_rss_mb()
        delta_mb = max(0.0, rss_after - rss_before)
        files_mb = 0.0
        try:
            total_bytes = self.model_path.stat().st_size + self.mmproj_path.stat().st_size
            if total_bytes > 10 * 1024 * 1024:
                files_mb = total_bytes / (1024.0 * 1024.0)
        except Exception:
            files_mb = 0.0
        reserved_mb = round(max(delta_mb, files_mb), 1)
        self._reserved_mb = reserved_mb
        MemoryGovernor.reserve_model_mb(reserved_mb)
        logger.info(f"Sessão VLM pronta para inferência. RAM reservada: {reserved_mb:.1f} MB.")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Encerra a sessão e descarrega tensores incondicionalmente."""
        self.close()

    def close(self) -> None:
        """Libera deterministicamente tensores C/VRAM (Llama + mtmd_free) e cancela reserva no MemoryGovernor."""
        model_ref = self.model
        handler_ref = self.chat_handler
        self.model = None
        self.chat_handler = None

        if model_ref is not None:
            logger.info("Encerrando sessão VLM e liberando memória...")
            close_fn = getattr(model_ref, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception as exc_close:
                    logger.debug(f"Falha ao fechar instância Llama em VLMSession.close(): {exc_close}")

        if handler_ref is not None:
            handler_close = getattr(handler_ref, "close", None)
            if callable(handler_close):
                try:
                    handler_close()
                except Exception as exc_h:
                    logger.debug(f"Falha ao fechar chat_handler em VLMSession.close(): {exc_h}")

        MemoryGovernor.release_model()
        self._reserved_mb = 0.0
        gc.collect()

    def create_chat_completion(
        self,
        messages: List[Dict[str, Any]],
        max_tokens: int = 512,
        temperature: float = 0.0,
        thinking_mode: bool = False,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Executa inferência compatível com chat_handler e create_chat_completion.
        Configura enable_thinking e temperature=0.6 quando thinking_mode for solicitado.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        for msg in messages or []:
            content_parts = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(content_parts, list):
                for part in content_parts:
                    if isinstance(part, dict) and part.get("type") == "image_url":
                        img_obj = part.get("image_url")
                        img_url = img_obj.get("url", "") if isinstance(img_obj, dict) else str(img_obj or "")
                        if not str(img_url).startswith("data:image/"):
                            raise ValueError("image_url em sessão VLM local deve usar exclusivamente esquema data:image/ (operação 100% offline).")

        if thinking_mode:
            if temperature == 0.0:
                temperature = 0.6
            kwargs["enable_thinking"] = True
            kwargs["thinking_mode"] = True
        else:
            kwargs.setdefault("enable_thinking", False)
            kwargs.setdefault("thinking_mode", False)

        if self.chat_handler is not None:
            try:
                return self.chat_handler(
                    llama=self.model,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    **kwargs,
                )
            except TypeError:
                filtered_kwargs = {
                    k: v for k, v in kwargs.items()
                    if k not in ("enable_thinking", "thinking_mode")
                }
                try:
                    return self.chat_handler(
                        llama=self.model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        **filtered_kwargs,
                    )
                except TypeError:
                    return self.chat_handler(
                        llama=self.model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )

        try:
            return self.model.create_chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                **kwargs,
            )
        except TypeError:
            filtered_kwargs = {
                k: v for k, v in kwargs.items()
                if k not in ("enable_thinking", "thinking_mode")
            }
            try:
                return self.model.create_chat_completion(
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    **filtered_kwargs,
                )
            except TypeError:
                return self.model.create_chat_completion(
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )

    def locate_regions(self, image_rgb: Any) -> List[VlmRegion]:
        """
        Localiza caixas delimitadoras e classifica regiões de interesse na imagem da página inteira.
        Solicita saída JSON com coordenadas normalizadas [0, 1000] e converte para pixels originais.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, orig_w, orig_h = encode_image_to_data_uri(image_rgb, max_megapixels=1.0)

        system_prompt = (
            "You are a visual document layout detector for public audit files. "
            "Locate ONLY handwritten notes, stamps, and signatures on this page. "
            "Identify up to 10 main regions. "
            "Respond strictly with a JSON array in the format: "
            '[{"bbox_2d": [x1, y1, x2, y2], "label": "handwriting|stamp|signature"}] '
            "where x1, y1, x2, y2 are normalized coordinates from 0 to 1000. Do not include any explanatory text."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=256,
            temperature=0.0,
            thinking_mode=False,
        )
        content = response["choices"][0]["message"].get("content", "")
        cleaned = strip_thinking_content(content, thinking_mode=False)
        return parse_vlm_regions_json(cleaned, orig_w, orig_h)

    def transcribe_crop(
        self,
        crop_rgb: Any,
        tesseract_hint: str = "",
        label: str = "impresso",
        rules_prompt: str = "",
        thinking_mode: bool = False,
        lang: str = "por",
    ) -> str:
        """
        Transcreve com alta precisão o texto visível em um recorte de imagem.
        Utiliza instruções em inglês com regra explícita de preservação do idioma do documento.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, _, _ = encode_image_to_data_uri(crop_rgb, max_megapixels=0.6)
        lang_name, illegible_marker = get_document_language_spec(lang)

        system_parts = [
            "You are a specialist document OCR engine for public audit records.",
            (
                f"Language rule: The document is written in {lang_name}. "
                f"Transcribe verbatim in {lang_name}, preserving original spelling, accents, "
                "numbers, currency values, and line breaks. Do NOT translate any text."
            ),
        ]
        if label in ("manuscrito", "handwriting"):
            system_parts.append(
                "Transcribe with extreme accuracy the handwritten cursive or block text visible in this crop "
                "(administrative dispatches, marginal notes, dates, or values), keeping all legible words and original line breaks."
            )
        elif label in ("assinatura", "signature"):
            system_parts.append(
                "Transcribe any legible name, identified rubric, or handwritten text associated with this signature, preserving line breaks."
            )
        else:
            system_parts.append(
                f"Transcribe the exact visible text in this document region ({label}), "
                "faithfully preserving numbers, values, punctuation, and line breaks."
            )

        system_parts.append(
            "Do NOT emit HTML tags (such as <table>, <tr>, <td>, <br>, <figure>, <img>) or Markdown code blocks. "
            "Return ONLY the raw transcribed text."
        )
        system_parts.append(
            f"If a word is completely illegible, write {illegible_marker}. Do not add comments, greetings, or explanations."
        )

        # Suprime tesseract_hint quando label in ("manuscrito", "assinatura") para evitar ancoragem em ruído do OCR
        if tesseract_hint and tesseract_hint.strip() and label not in ("manuscrito", "assinatura", "handwriting", "signature"):
            system_parts.append(
                f"Preliminary optical OCR draft (may contain character errors; fix only what differs from the image):\n{tesseract_hint.strip()}"
            )
        if rules_prompt and rules_prompt.strip():
            system_parts.append(rules_prompt.strip())

        full_system_prompt = "\n\n".join(system_parts)

        # Cálculo de janela de resposta proporcional ao tamanho do rascunho e dimensões do recorte
        crop_pixels = 0
        if hasattr(crop_rgb, "shape") and len(crop_rgb.shape) >= 2:
            crop_pixels = int(crop_rgb.shape[0]) * int(crop_rgb.shape[1])
        elif hasattr(crop_rgb, "size"):
            crop_pixels = int(crop_rgb.size[0]) * int(crop_rgb.size[1])

        tokens_hint = len(tesseract_hint.split()) * 3 if tesseract_hint else 128

        if label == "manuscrito" or crop_pixels > 150_000:
            base_tokens = 768
        elif thinking_mode:
            base_tokens = 512
        else:
            base_tokens = 256

        if thinking_mode:
            max_tokens = max(base_tokens, min(2048, tokens_hint + 512))
            temp = 0.6
        else:
            max_tokens = max(base_tokens, min(1024, max(tokens_hint * 2, base_tokens)))
            temp = 0.0

        messages = [
            {"role": "system", "content": full_system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temp,
            thinking_mode=thinking_mode,
        )
        choice0 = response["choices"][0]
        content = choice0["message"].get("content", "")
        enforce_think = _should_enforce_thinking_closure(content, thinking_mode, choice0.get("finish_reason"))
        cleaned = strip_thinking_content(content, thinking_mode=enforce_think)
        # Se thinking_mode truncou dentro de <think> retornando vazio, tenta uma vez sem thinking
        if enforce_think and not cleaned:
            logger.info("Transcrição em thinking_mode truncou antes de </think>; repetindo com thinking_mode=False.")
            retry_max_tokens = max(base_tokens, min(1024, max(tokens_hint * 2, base_tokens)))
            retry_resp = self.create_chat_completion(
                messages=messages,
                max_tokens=retry_max_tokens,
                temperature=0.0,
                thinking_mode=False,
            )
            retry_content = retry_resp["choices"][0]["message"].get("content", "")
            cleaned = strip_thinking_content(retry_content, thinking_mode=False)
        sanitized = strip_forbidden_crop_tags(strip_markdown_fences(cleaned))
        return sanitized.strip()


# ==============================================================================
# Fachada LocalAIEngine (Compatibilidade Retroativa e Transcrição em Massa)
# ==============================================================================


class LocalAIEngine:
    """Inferência multimodal local com descarregamento imediato de memória."""

    _model_instance = None
    _current_model_path: Optional[str] = None
    _session_instance: Optional[VLMSession] = None

    @classmethod
    def is_model_available(cls, model_path: Optional[Union[str, Path]] = None) -> bool:
        """Verifica se o arquivo de pesos quantizados GGUF existe localmente."""
        m_path = resolve_model_path(model_path)
        return m_path.is_file()

    @classmethod
    def load_model(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        acceleration: Optional[str] = None,
    ) -> Any:
        """Carrega o modelo GGUF sob demanda mantendo compatibilidade retroativa."""
        m_path = resolve_model_path(model_path)
        if not cls.is_model_available(m_path):
            raise FileNotFoundError(
                f"Pesos do modelo VLM não encontrados em {m_path}. Por favor, disponibilize o arquivo GGUF."
            )

        if cls._session_instance is not None and cls._current_model_path == str(m_path):
            if acceleration is None or cls._session_instance.acceleration == str(acceleration).strip().lower():
                return cls._session_instance.model

        cls.unload_model()
        session = VLMSession(model_path=m_path, acceleration=acceleration, require_available_ram=False)
        session.__enter__()
        cls._session_instance = session
        cls._model_instance = session.model
        cls._current_model_path = str(m_path)
        return cls._model_instance

    @classmethod
    def unload_model(cls) -> None:
        """Libera os ponteiros C da memória e força coleta de lixo (Retorna RAM a < 400 MB)."""
        if cls._session_instance is not None:
            logger.info("Descarregando modelo VLM via VLMSession e liberando tensores...")
            cls._session_instance.close()
            cls._session_instance = None
        cls._model_instance = None
        cls._current_model_path = None
        MemoryGovernor.release_model()
        gc.collect()
        new_ram = MemoryGovernor.get_current_rss_mb()
        logger.info(f"Memória após descarregamento do VLM: {new_ram} MB")

    @classmethod
    def transcribe_with_rules(
        cls,
        image_bytes: bytes,
        custom_prompt: str = "",
        model_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        lang: str = "por",
        acceleration: Optional[str] = None,
    ) -> str:
        """
        Executa transcrição semântica aplicando as diretrizes institucionais do repositório.
        Envia imagem real via Data URI base64 e garante liberação de memória em bloco finally.
        """
        lang_name, _ = get_document_language_spec(lang)
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or f"Transcribe the full content of this document page with maximum accuracy in {lang_name}."

        full_system_prompt = (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe all text verbatim in {lang_name} without translating headings, terms, stamps, or notes.\n"
            "Follow these official transcription guidelines strictly:\n"
            f"{system_instructions}\n\n"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe textual content and tables directly in clean Markdown.\n\n"
            f"Task instruction: {user_content}"
        )

        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path)
        mmproj_path = resolve_mmproj_path(m_path) if str(m_path) not in ("", ".") else Path("")

        # Se o binário do modelo ou do projetor não estiverem presentes
        if (
            str(m_path) in ("", ".")
            or not m_path.is_file()
            or str(mmproj_path) in ("", ".")
            or not Path(mmproj_path).is_file()
        ):
            target_hint = "pasta `models/`" if str(m_path) in ("", ".") else f"`{m_path}` e `{mmproj_path}`"
            raise VLMUnavailableError(
                f"Pesos do modelo VLM (.gguf + mmproj) não localizados em {target_hint}."
            )

        try:
            with VLMSession(
                model_path=m_path,
                mmproj_path=mmproj_path,
                acceleration=acceleration,
                require_available_ram=True,
            ) as session:
                data_uri, _, _ = encode_image_to_data_uri(image_bytes, max_megapixels=1.0)
                messages = [
                    {"role": "system", "content": full_system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": data_uri}},
                        ],
                    },
                ]
                temp = 0.6 if thinking_mode else 0.1
                max_tokens = 2048 if thinking_mode else 1024
                response = session.create_chat_completion(
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temp,
                    thinking_mode=thinking_mode,
                )
                choice0 = response["choices"][0]
                output_text = choice0["message"].get("content", "")
                enforce_think = _should_enforce_thinking_closure(
                    output_text, thinking_mode, choice0.get("finish_reason")
                )
                cleaned = strip_thinking_content(output_text, thinking_mode=enforce_think)
                sanitized = strip_forbidden_doc_tags(strip_markdown_fences(cleaned))
                return sanitized.strip()
        finally:
            cls.unload_model()

    @classmethod
    def transcribe_document(
        cls,
        input_path: Union[str, Path],
        output_md_path: Optional[Union[str, Path]] = None,
        custom_prompt: str = "",
        pages: Optional[List[int]] = None,
        worker: Any = None,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        lang: str = "por",
        acceleration: Optional[str] = None,
    ) -> str:
        """
        Transcreve um documento completo mantendo uma única VLMSession aberta durante todo o job.
        Suporta controle cooperativo via worker (is_cancelled, check_pause, emit_progress).
        Salva o resultado consolidado em Markdown caso output_md_path seja fornecido.
        """
        input_file = Path(input_path)
        if not input_file.is_file():
            raise FileNotFoundError(f"Arquivo de documento não encontrado: {input_path}")

        lang_name, _ = get_document_language_spec(lang)
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or f"Transcribe the full content of this document page with maximum accuracy in {lang_name}."

        full_system_prompt = (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe all text verbatim in {lang_name} without translating headings, terms, stamps, or notes.\n"
            "Faithfully transcribe numbers, dates, stamps, and signatures following these official guidelines:\n"
            f"{system_instructions}\n\n"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe textual content and tables directly in clean Markdown.\n\n"
            f"Task instruction: {user_content}"
        )

        from src.engines.pdf_structural import PDFStructuralEngine

        doc = PDFStructuralEngine.open_document_as_pdf(str(input_file))
        total_pages = len(doc)

        # Seleciona páginas alvo (1-indexed)
        if pages:
            target_pages = [p for p in pages if 1 <= p <= total_pages]
        else:
            target_pages = list(range(1, total_pages + 1))

        transcribed_sections: List[str] = []

        try:
            with VLMSession(
                model_path=model_path,
                mmproj_path=mmproj_path,
                acceleration=acceleration,
                require_available_ram=True,
            ) as session:
                for idx, page_num in enumerate(target_pages):
                    # Verificação de interrupção ou pausa solicitada pelo usuário
                    if worker is not None:
                        if getattr(worker, "is_cancelled", False):
                            logger.info("Processamento de documento interrompido pelo usuário.")
                            break
                        check_pause = getattr(worker, "check_pause", None)
                        if callable(check_pause):
                            check_pause()
                        emit_progress = getattr(worker, "emit_progress", None)
                        if callable(emit_progress):
                            emit_progress(
                                idx + 1,
                                len(target_pages),
                                f"Transcrevendo página {page_num}/{total_pages} com VLM local...",
                            )

                    # Renderização segura da página em até 150 DPI (protegido contra páginas gigantes)
                    from src.engines.ocr.preprocess import clamp_safe_dpi

                    page = doc.load_page(page_num - 1)
                    safe_dpi = clamp_safe_dpi(page.rect, 150)
                    pix = page.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
                    page_png_bytes = pix.tobytes("png")

                    data_uri, _, _ = encode_image_to_data_uri(page_png_bytes, max_megapixels=1.0)
                    messages = [
                        {"role": "system", "content": full_system_prompt},
                        {
                            "role": "user",
                            "content": [
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        },
                    ]

                    temp = 0.6 if thinking_mode else 0.0
                    max_tokens = 2048 if thinking_mode else 1536

                    response = session.create_chat_completion(
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temp,
                        thinking_mode=thinking_mode,
                    )
                    choice0 = response["choices"][0]
                    page_raw = choice0["message"].get("content", "")
                    enforce_think = _should_enforce_thinking_closure(
                        page_raw, thinking_mode, choice0.get("finish_reason")
                    )
                    cleaned = strip_thinking_content(page_raw, thinking_mode=enforce_think)
                    page_text = strip_forbidden_doc_tags(strip_markdown_fences(cleaned)).strip()
                    transcribed_sections.append(f"## Página {page_num}\n\n{page_text}")
                    if (idx + 1) % BATCH_SIZE == 0:
                        MemoryGovernor.enforce_clean_cycle()
        finally:
            doc.close()
            MemoryGovernor.enforce_clean_cycle()

        if worker is not None and getattr(worker, "is_cancelled", False):
            return ""

        final_markdown = "\n\n---\n\n".join(transcribed_sections)

        if output_md_path:
            out_p = Path(output_md_path)
            write_text_atomic(out_p, final_markdown)
            logger.info(f"Transcrição de documento consolidada salva em: {output_md_path}")

        return final_markdown
