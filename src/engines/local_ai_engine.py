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
Motor de IA Local Especialista Sob Demanda (Tier 2 — llama-cpp / NuExtract3 / Qwen3.5-4B GGUF).
Opera 100% offline com alocação e desalocação dinâmica de RAM (SAD v1.0 / RF09 / RNF01 / RNF03).
AuditPDF - CGM-Rio.
"""
import os
import gc
import io
import sys
import ctypes
import inspect
import base64
import logging
import threading
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple, Union

import numpy as np
import pymupdf as fitz
from PIL import Image

from src.config.constants import (
    BATCH_SIZE,
    KNOWN_GPU_BACKENDS,
    SYSTEM_RAM_MAX_USAGE_RATIO,
    VLM_MIN_FREE_RAM_MB,
    VLM_OVERHEAD_RAM_MB,
    VLM_CTX,
    VLM_DEFAULT_TEMPERATURE,
    VLM_DEFAULT_THINKING_TEMPERATURE,
    VLM_DEFAULT_TOP_P,
    VLM_DEFAULT_TOP_K,
    VLM_DEFAULT_MIN_P,
    VLM_DEFAULT_TYPICAL_P,
    VLM_DEFAULT_REPEAT_PENALTY,
    VLM_DEFAULT_PRESENCE_PENALTY,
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
from src.db.repository import compile_prompt_rules_text, get_active_prompt_rules
from src.engines.ocr.models import VlmRegion
from src.engines.vlm.parsers import (
    _RE_CLOSE_THINK,
    _RE_FULL_THINK_BLOCK,
    _RE_OPEN_THINK,
    _RE_RESIDUAL_THINK_TAG,
    _RE_UNCLOSED_THINK_BLOCK,
    _extract_choice_text,
    _should_enforce_thinking_closure,
    get_document_language_spec,
    parse_vlm_regions_json,
    strip_forbidden_crop_tags,
    strip_forbidden_doc_tags,
    strip_markdown_fences,
    strip_thinking_content,
)
from src.engines.vlm.gguf_header import (
    _GGUF_SCALAR_SIZES,
    _GGUF_TYPE_ARRAY,
    _GGUF_TYPE_BOOL,
    _GGUF_TYPE_FLOAT32,
    _GGUF_TYPE_FLOAT64,
    _GGUF_TYPE_INT16,
    _GGUF_TYPE_INT32,
    _GGUF_TYPE_INT64,
    _GGUF_TYPE_INT8,
    _GGUF_TYPE_STRING,
    _GGUF_TYPE_UINT16,
    _GGUF_TYPE_UINT32,
    _GGUF_TYPE_UINT64,
    _GGUF_TYPE_UINT8,
    _read_gguf_int_value,
    _skip_gguf_value,
    read_gguf_layer_count,
)
from src.utils.atomic_io import write_text_atomic

logger = logging.getLogger("AuditPDF.LocalAIEngine")


class VLMUnavailableError(RuntimeError):
    """
    Lançada quando a infraestrutura de IA Local (pesos GGUF, projetor multimodal mmproj,
    biblioteca llama_cpp ou memória RAM disponível) não está em condições operacionais.
    """
    pass


# ==============================================================================
# Funções Auxiliares Puras (Re-exportadas de src/engines/vlm/ + Processamento de Imagem)
# ==============================================================================


def encode_image_to_data_uri(
    image_input: Union[bytes, np.ndarray, Image.Image],
    max_megapixels: float = 1.0,
) -> Tuple[str, int, int]:
    """
    Codifica imagem para Data URI base64 no formato data:image/png;base64,...
    
    Aceita bytes (PNG/JPEG), numpy.ndarray (RGB ou monocromático) ou PIL.Image.Image.
    Redimensiona proporcionalmente mantendo o aspect ratio se width * height
    ultrapassar max_megapixels * 1.000.000, reduzindo o consumo de tokens visuais.
    
    Retorna:
        Tuple[str, int, int]: (data_uri, orig_width, orig_height)
        onde orig_width e orig_height são as dimensões originais da imagem de entrada.
    """
    import math

    if not math.isfinite(float(max_megapixels)) or float(max_megapixels) <= 0.0:
        raise ValueError(f"max_megapixels inválido: {max_megapixels}")

    Image.MAX_IMAGE_PIXELS = 50_000_000

    def _to_rgb_white_bg(im: Image.Image) -> Image.Image:
        if im.mode in ("RGBA", "LA", "PA") or (
            im.mode == "P" and "transparency" in im.info
        ):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        return im if im.mode == "RGB" else im.convert("RGB")

    if isinstance(image_input, bytes):
        if not image_input:
            raise ValueError("Imagem em bytes vazia.")
        pil_img = Image.open(io.BytesIO(image_input))
        w_chk, h_chk = pil_img.size
        if (w_chk * h_chk) > 50_000_000:
            raise ValueError(f"Imagem excede limite seguro de 50 MPx: {w_chk}x{h_chk}")
        pil_img.load()
        pil_img = _to_rgb_white_bg(pil_img)
    elif isinstance(image_input, np.ndarray):
        if image_input.size == 0:
            raise ValueError("Matriz de imagem vazia.")
        arr = image_input
        if arr.dtype != np.uint8:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
        if arr.ndim == 3 and arr.shape[2] == 1:
            arr = arr[:, :, 0]
        if arr.ndim == 2:
            pil_img = Image.fromarray(arr).convert("RGB")
        elif arr.ndim == 3 and arr.shape[2] in (3, 4):
            pil_img = _to_rgb_white_bg(Image.fromarray(arr))
        else:
            raise ValueError(f"Dimensão de matriz de imagem não suportada: {image_input.shape}")
    elif isinstance(image_input, Image.Image):
        pil_img = _to_rgb_white_bg(image_input)
    else:
        raise TypeError(f"Tipo de entrada não suportado para imagem: {type(image_input)}")

    orig_width, orig_height = pil_img.size

    # Controle de resolução e tokens de visão via redimensionamento LANCZOS
    total_pixels = orig_width * orig_height
    max_pixels = max(1, int(float(max_megapixels) * 1_000_000))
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


# Constantes da ABI nativa GGML
_GGML_DEV_TYPE_CPU = 0
_GGML_DEV_TYPE_GPU = 1
_GGML_DEV_TYPE_IGPU = 2
_LLAMA_SPLIT_MODE_NONE = 0
_LLAMA_DEVICE_PATCH_LOCK = threading.Lock()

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
    candidate_dirs: List[Path] = []
    pkg_file = getattr(llama_cpp_mod, "__file__", None)
    if pkg_file:
        candidate_dirs.append(Path(pkg_file).resolve().parent / "lib")

    try:
        from src.config.constants import APP_DIR, BUNDLE_DIR
        for root_dir in (BUNDLE_DIR, APP_DIR):
            cand = root_dir / "llama_cpp" / "lib"
            if cand not in candidate_dirs:
                candidate_dirs.append(cand)
    except Exception:
        pass

    if sys.platform == "win32":
        ggml_names = ("ggml.dll", "libggml.dll")
        base_names = ("ggml-base.dll", "libggml-base.dll")
    elif sys.platform == "darwin":
        ggml_names = ("libggml.dylib", "ggml.dylib")
        base_names = ("libggml-base.dylib", "ggml-base.dylib")
    else:
        ggml_names = ("libggml.so", "ggml.so")
        base_names = ("libggml-base.so", "ggml-base.so")

    for lib_dir in candidate_dirs:
        if not lib_dir.is_dir():
            continue
        ggml_path = next((lib_dir / n for n in ggml_names if (lib_dir / n).is_file()), None)
        base_path = next((lib_dir / n for n in base_names if (lib_dir / n).is_file()), None)
        if sys.platform not in ("win32", "darwin"):
            if ggml_path is None:
                ggml_path = next(iter(sorted(p for p in lib_dir.glob("libggml.so.*") if p.is_file())), None)
            if base_path is None:
                base_path = next(iter(sorted(p for p in lib_dir.glob("libggml-base.so.*") if p.is_file())), None)
        if ggml_path and base_path:
            return ggml_path, base_path
    return None, None


def _load_ggml_device_libs(llama_cpp_mod: Any) -> Optional[Tuple[Any, Any]]:
    """
    Carrega ggml e ggml-base com as assinaturas mínimas de consulta de dispositivos.
    Retorna `(ggml, ggml_base)` ou `None` quando o binário nativo não está disponível.
    """
    ggml_path, ggml_base_path = _resolve_ggml_lib_paths(llama_cpp_mod)
    if not ggml_path or not ggml_base_path:
        return None

    if hasattr(llama_cpp_mod, "llama_backend_init"):
        try:
            llama_cpp_mod.llama_backend_init()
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
    return ggml, ggml_base


def _get_ggml_cpu_device_ptrs(llama_cpp_mod: Any) -> List[int]:
    """Retorna os ponteiros nativos ggml_backend_dev_t exclusivos de CPU (dev_type == 0)."""
    try:
        libs = _load_ggml_device_libs(llama_cpp_mod)
        if not libs:
            return []
        ggml, ggml_base = libs
        count = int(ggml.ggml_backend_dev_count())
        cpu_ptrs: List[int] = []
        for i in range(count):
            dev = ggml.ggml_backend_dev_get(i)
            if dev and int(ggml_base.ggml_backend_dev_type(dev)) == _GGML_DEV_TYPE_CPU:
                cpu_ptrs.append(int(dev))
        return cpu_ptrs
    except Exception as exc:
        logger.debug(f"Falha ao obter dispositivos CPU nativos ggml: {exc}")
        return []


@contextmanager
def _strict_cpu_devices_context(llama_cpp_mod: Any, enabled: bool = True):
    """
    Restringe temporariamente `llama_model_default_params().devices` aos dispositivos
    exclusivos de CPU na GGML (evitando que llama_prepare_model_devices anexe Vulkan/CUDA/etc.
    e aloque buffers *_Host ou realize graph splits na GPU quando em modo Somente CPU).
    """
    if not enabled:
        yield None
        return

    target_mod = getattr(llama_cpp_mod, "llama_cpp", None)
    if target_mod is None or not hasattr(target_mod, "llama_model_default_params"):
        target_mod = llama_cpp_mod if hasattr(llama_cpp_mod, "llama_model_default_params") else None
    if target_mod is None:
        yield None
        return

    cpu_ptrs = _get_ggml_cpu_device_ptrs(llama_cpp_mod)
    if not cpu_ptrs:
        yield None
        return

    cpu_arr = (ctypes.c_void_p * (len(cpu_ptrs) + 1))(*cpu_ptrs, None)
    cpu_arr_ptr = ctypes.cast(cpu_arr, ctypes.c_void_p)
    with _LLAMA_DEVICE_PATCH_LOCK:
        orig_fn = target_mod.llama_model_default_params

        def _cpu_only_model_params():
            params = orig_fn()
            params.devices = cpu_arr_ptr
            return params

        target_mod.llama_model_default_params = _cpu_only_model_params
        try:
            yield cpu_arr
        finally:
            target_mod.llama_model_default_params = orig_fn


def _filter_supported_llama_kwargs(llama_cls: Any, kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """Filtra argumentos opcionais (ex.: op_offload/offload_kqv) conforme assinatura de Llama.__init__."""
    try:
        sig = inspect.signature(llama_cls.__init__)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            return kwargs
        supported = set(sig.parameters.keys())
        return {k: v for k, v in kwargs.items() if k in supported}
    except Exception:
        return kwargs


_CUDA_DLL_DIRS_LOCK = threading.Lock()
_CUDA_DLL_DIRS_REGISTERED = False


def _register_cuda_runtime_dll_dirs() -> None:
    """
    Registra diretórios de DLLs do CUDA Runtime instalados via pip (nvidia/*/bin)
    no loader do Windows antes de importar llama_cpp com backend CUDA.
    Operação idempotente, thread-safe e 100% offline.
    """
    global _CUDA_DLL_DIRS_REGISTERED
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return
    with _CUDA_DLL_DIRS_LOCK:
        if _CUDA_DLL_DIRS_REGISTERED:
            return
        try:
            import site
            site_dirs: List[str] = []
            try:
                site_dirs.extend(site.getsitepackages())
            except Exception:
                pass
            try:
                user_site = site.getusersitepackages()
                if user_site and user_site not in site_dirs:
                    site_dirs.append(user_site)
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
            # Em builds empacotados (PyInstaller), registra também llama_cpp/lib em _internal
            from src.config.constants import APP_DIR, BUNDLE_DIR
            for root_dir in (BUNDLE_DIR, APP_DIR):
                llama_lib_dir = root_dir / "llama_cpp" / "lib"
                if llama_lib_dir.is_dir():
                    try:
                        os.add_dll_directory(str(llama_lib_dir))
                    except Exception:
                        pass
            _CUDA_DLL_DIRS_REGISTERED = True
        except Exception:
            pass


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
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        top_k: Optional[int] = None,
        min_p: Optional[float] = None,
        typical_p: Optional[float] = None,
        repeat_penalty: Optional[float] = None,
        presence_penalty: Optional[float] = None,
    ):
        from src.config.settings import settings

        if not model_path:
            model_path = getattr(settings, "selected_model_path", "") or None
        self.model_path = resolve_model_path(model_path)
        self.mmproj_path = Path(mmproj_path) if mmproj_path else (resolve_mmproj_path(self.model_path) if self.model_path else None)
        if acceleration is None:
            raw_accel = getattr(settings, "vlm_acceleration", "auto") or "auto"
        else:
            raw_accel = acceleration
        norm_accel = str(raw_accel).strip().lower()
        self.acceleration = norm_accel if norm_accel in ("auto", "cpu", "gpu") else "auto"
        if n_ctx is None:
            raw_ctx = int(getattr(settings, "vlm_ctx_size", VLM_CTX) or VLM_CTX)
        else:
            raw_ctx = int(n_ctx)
        self.n_ctx = max(2048, raw_ctx)
        self.min_free_ram_mb = min_free_ram_mb
        self.require_available_ram = require_available_ram

        def _resolve_sampling(explicit: Any, attr_name: str, default_val: Any, cast_fn: Any) -> Any:
            if explicit is not None:
                return cast_fn(explicit)
            val = getattr(settings, attr_name, default_val)
            return cast_fn(default_val if val is None else val)

        self.temperature: float = _resolve_sampling(temperature, "vlm_temperature", VLM_DEFAULT_TEMPERATURE, float)
        self.top_p: float = _resolve_sampling(top_p, "vlm_top_p", VLM_DEFAULT_TOP_P, float)
        self.top_k: int = _resolve_sampling(top_k, "vlm_top_k", VLM_DEFAULT_TOP_K, int)
        self.min_p: float = _resolve_sampling(min_p, "vlm_min_p", VLM_DEFAULT_MIN_P, float)
        self.typical_p: float = _resolve_sampling(typical_p, "vlm_typical_p", VLM_DEFAULT_TYPICAL_P, float)
        self.repeat_penalty: float = _resolve_sampling(repeat_penalty, "vlm_repeat_penalty", VLM_DEFAULT_REPEAT_PENALTY, float)
        self.presence_penalty: float = _resolve_sampling(presence_penalty, "vlm_presence_penalty", VLM_DEFAULT_PRESENCE_PENALTY, float)

        self.model: Any = None
        self.chat_handler: Any = None
        self._cpu_devices_array: Any = None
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

            libs = _load_ggml_device_libs(llama_cpp)
            if not libs:
                return None
            ggml, ggml_base = libs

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
        gpu_supported: Optional[bool] = None,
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

        eff_gpu_supported = cls.detect_gpu_support() if gpu_supported is None else bool(gpu_supported)
        if accel_mode == "cpu":
            return ("cpu", 0, eff_gpu_supported)
        if accel_mode == "gpu":
            return ("gpu", -1 if eff_gpu_supported else 0, eff_gpu_supported)
        return ("auto", -1 if eff_gpu_supported else 0, eff_gpu_supported)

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
        diag = diagnostics if diagnostics is not None else cls.get_hardware_diagnostics()
        accel_mode, base_layers, gpu_supported = cls.resolve_effective_acceleration(
            acceleration,
            gpu_supported=(bool(diag.get("gpu_supported")) if "gpu_supported" in diag else None),
        )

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
            raw_ctx = int(getattr(settings, "vlm_ctx_size", VLM_CTX) or VLM_CTX)
        else:
            raw_ctx = int(n_ctx)
        effective_ctx = max(2048, raw_ctx)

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

        # Placeholders sintéticos de teste ou ambientes sem telemetria de VRAM preservam offload total com step-down completo
        if model_mb < VLM_MIN_REAL_MODEL_MB or vram_free_mb <= 0.0:
            fallback_steps = (
                _build_step_down_candidates(-1, total_layers)
                if model_mb >= VLM_MIN_REAL_MODEL_MB
                else [-1, 0]
            )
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
                "step_down_candidates": fallback_steps,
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
        n_ctx: int = VLM_CTX,
    ) -> float:
        """
        Estima dinamicamente a RAM mínima livre necessária a partir do tamanho real
        dos arquivos GGUF em disco + overhead de KV cache proporcional a `n_ctx`.
        Preserva `default_min_mb` como piso caso os arquivos sejam ausentes ou placeholders (< 10 MB).
        """
        try:
            if model_path.is_file() and mmproj_path.is_file():
                total_bytes = model_path.stat().st_size + mmproj_path.stat().st_size
                if total_bytes > 10 * 1024 * 1024:
                    files_mb = total_bytes / (1024.0 * 1024.0)
                    ctx_factor = max(1.0, float(n_ctx) / float(max(1, VLM_CTX)))
                    est = files_mb * 1.20 + float(VLM_OVERHEAD_RAM_MB) * ctx_factor
                    return max(float(default_min_mb), round(est, 1))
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

    @staticmethod
    def _enforce_cpu_mtmd_context(handler: Any) -> None:
        """
        Garante que `mtmd_context_params.use_gpu` permaneça False mesmo em fallbacks
        como Qwen25VLChatHandler, que fixa `ctx_params.use_gpu = True` internamente.
        """
        orig_init = getattr(handler, "_init_mtmd_context", None)
        mtmd_cpp = getattr(handler, "_mtmd_cpp", None)
        if not callable(orig_init) or mtmd_cpp is None or not hasattr(mtmd_cpp, "mtmd_context_params_default"):
            return

        def _wrapped_init_mtmd_context(llama_model: Any):
            with _LLAMA_DEVICE_PATCH_LOCK:
                orig_default = mtmd_cpp.mtmd_context_params_default

                def _cpu_mtmd_params():
                    params = orig_default()
                    params.use_gpu = False
                    if hasattr(params, "device"):
                        params.device = None
                    return params

                mtmd_cpp.mtmd_context_params_default = _cpu_mtmd_params
                try:
                    return orig_init(llama_model)
                finally:
                    mtmd_cpp.mtmd_context_params_default = orig_default

        handler._init_mtmd_context = _wrapped_init_mtmd_context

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
                if hasattr(handler, "use_gpu") or not use_gpu:
                    handler.use_gpu = bool(use_gpu)
            if not use_gpu:
                self._enforce_cpu_mtmd_context(handler)
            logger.info(f"ChatHandler MTMDChatHandler instanciado com sucesso (use_gpu={use_gpu}).")
            return handler
        except Exception as exc_mtmd:
            try:
                from llama_cpp.llama_chat_format import Qwen25VLChatHandler
                handler = Qwen25VLChatHandler(clip_model_path=str(self.mmproj_path), verbose=False)
                handler.use_gpu = bool(use_gpu)
                if not use_gpu:
                    self._enforce_cpu_mtmd_context(handler)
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
        import llama_cpp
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
            if cand_layers == 0:
                # Impede que llama.cpp mantenha offload de KQV/ops ou anexe GPU via devices=NULL
                llama_kwargs["split_mode"] = _LLAMA_SPLIT_MODE_NONE
                llama_kwargs["offload_kqv"] = False
                llama_kwargs["op_offload"] = False
            elif use_explicit_gpu:
                llama_kwargs["main_gpu"] = main_gpu
                llama_kwargs["split_mode"] = split_mode

            llama_kwargs = _filter_supported_llama_kwargs(Llama, llama_kwargs)

            try:
                with _strict_cpu_devices_context(llama_cpp, enabled=(cand_layers == 0)) as cpu_arr:
                    if cpu_arr is not None:
                        self._cpu_devices_array = cpu_arr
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
        if self.model is not None or self.chat_handler is not None:
            self.close()

        # 1. Validação da presença do llama-cpp
        try:
            _register_cuda_runtime_dll_dirs()
            import llama_cpp  # noqa: F401
        except ImportError as e:
            raise VLMUnavailableError("Biblioteca llama_cpp não está instalada no ambiente.") from e

        # 2. Validação da presença e integridade GGUF dos binários de pesos distintos
        from src.engines.model_discovery import is_valid_gguf

        if (
            not self.model_path
            or str(self.model_path) in ("", ".")
            or not is_valid_gguf(self.model_path)
            or not self.mmproj_path
            or str(self.mmproj_path) in ("", ".")
            or not is_valid_gguf(self.mmproj_path)
            or self.model_path.resolve() == self.mmproj_path.resolve()
        ):
            raise VLMUnavailableError(
                f"Pesos do modelo VLM ({self.model_path}) ou projetor multimodal ({self.mmproj_path}) inválidos ou ausentes."
            )

        # 3. Validação adaptativa de RAM livre no sistema e limite físico de 80%
        free_ram = MemoryGovernor.get_available_system_ram_mb()
        total_ram = MemoryGovernor.get_system_total_ram_mb()
        effective_min_ram = (
            self.estimate_model_ram_mb(
                self.model_path,
                self.mmproj_path,
                self.min_free_ram_mb,
                n_ctx=self.n_ctx,
            )
            if float(self.min_free_ram_mb) == float(VLM_MIN_FREE_RAM_MB)
            else float(self.min_free_ram_mb)
        )
        if self.require_available_ram and free_ram < effective_min_ram:
            raise VLMUnavailableError(
                f"Memória RAM livre insuficiente ({free_ram:.0f} MB < {effective_min_ram:.0f} MB)."
            )
        if (
            self.require_available_ram
            and total_ram > 0
            and effective_min_ram > (total_ram * SYSTEM_RAM_MAX_USAGE_RATIO)
        ):
            raise VLMUnavailableError(
                f"Orçamento estimado ({effective_min_ram:.0f} MB) excede 80% da RAM física ({total_ram:.0f} MB)."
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

        # 7. Cálculo de consumo RSS alocado e reserva realista (cobrindo mmap tardio + KV cache)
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
            mtmd_ctx = getattr(handler_ref, "_mtmd_ctx", None) or getattr(handler_ref, "mtmd_ctx", None)
            handler_close = getattr(handler_ref, "close", None)
            if callable(handler_close):
                try:
                    handler_close()
                except Exception as exc_h:
                    logger.debug(f"Falha ao fechar chat_handler em VLMSession.close(): {exc_h}")
            elif mtmd_ctx is not None:
                mtmd_cpp = getattr(handler_ref, "_mtmd_cpp", None)
                mtmd_free = getattr(mtmd_cpp, "mtmd_free", None) if mtmd_cpp is not None else None
                if callable(mtmd_free):
                    try:
                        mtmd_free(mtmd_ctx)
                    except Exception:
                        pass

        if self._reserved_mb > 0.0:
            MemoryGovernor.release_model()
        self._cpu_devices_array = None
        self._reserved_mb = 0.0
        gc.collect()

    def create_chat_completion(
        self,
        messages: List[Dict[str, Any]],
        max_tokens: int = 512,
        temperature: Optional[float] = None,
        thinking_mode: bool = False,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Executa inferência compatível com chat_handler e create_chat_completion.
        Aplica os parâmetros de sampling configurados (sobrescrevendo defaults ocultos do handler)
        e eleva temperaturas <= 0.1 para VLM_DEFAULT_THINKING_TEMPERATURE quando thinking_mode=True.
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

        resolved_temp = float(self.temperature if temperature is None else temperature)
        if thinking_mode:
            if resolved_temp <= 0.1:
                resolved_temp = float(VLM_DEFAULT_THINKING_TEMPERATURE)
            kwargs["enable_thinking"] = True
            kwargs["thinking_mode"] = True
        else:
            kwargs.setdefault("enable_thinking", False)
            kwargs.setdefault("thinking_mode", False)

        kwargs.setdefault("top_p", self.top_p)
        kwargs.setdefault("top_k", self.top_k)
        kwargs.setdefault("min_p", self.min_p)
        kwargs.setdefault("typical_p", self.typical_p)
        kwargs.setdefault("repeat_penalty", self.repeat_penalty)
        kwargs.setdefault("presence_penalty", self.presence_penalty)

        if self.chat_handler is not None:
            filtered_kwargs = self._filter_supported_kwargs(self.chat_handler, kwargs)
            return self.chat_handler(
                llama=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=resolved_temp,
                **filtered_kwargs,
            )

        filtered_kwargs = self._filter_supported_kwargs(self.model.create_chat_completion, kwargs)
        return self.model.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=resolved_temp,
            **filtered_kwargs,
        )

    @staticmethod
    def _filter_supported_kwargs(callable_obj: Any, candidate_kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """Filtra kwargs aceitos via inspect.signature para evitar fallback amplo por TypeError."""
        if not candidate_kwargs:
            return {}
        try:
            sig = inspect.signature(callable_obj)
        except (ValueError, TypeError) as exc:
            logger.debug(f"Assinatura indisponível para {callable_obj}; mantendo kwargs sem filtragem: {exc}")
            return dict(candidate_kwargs)

        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return dict(candidate_kwargs)

        accepted: Dict[str, Any] = {}
        omitted: List[str] = []
        for k, v in candidate_kwargs.items():
            param = params.get(k)
            if param is not None and param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ):
                accepted[k] = v
            else:
                omitted.append(k)
        if omitted:
            logger.debug(
                f"Parâmetros não suportados por {getattr(callable_obj, '__name__', callable_obj)} omitidos: {omitted}"
            )
        return accepted

    def locate_regions(self, image_rgb: Any) -> List[VlmRegion]:
        """
        Localiza caixas delimitadoras e classifica regiões de interesse na imagem da página inteira.
        Solicita saída JSON com coordenadas normalizadas [0, 1000] agrupadas em macro-regiões
        e converte para pixels originais.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, orig_w, orig_h = encode_image_to_data_uri(image_rgb, max_megapixels=1.0)

        system_prompt = (
            "You are a visual document layout detector for public audit files. "
            "Locate ONLY handwritten notes, stamps, and signatures on this page. "
            "Group contiguous handwritten lines or paragraphs into single encompassing macro-regions "
            "(identify up to 6 main macro-regions, including full margins of every stroke). "
            "Respond strictly with a JSON array in the format: "
            '[{"bbox_2d": [x1, y1, x2, y2], "label": "handwriting|stamp|signature"}] '
            "where x1, y1, x2, y2 are normalized coordinates from 0 to 1000. Do not include any explanatory text."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Locate all handwritten notes, stamps, and signatures on this page and return the JSON array.",
                    },
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=512,
            temperature=0.0,
            thinking_mode=False,
            repeat_penalty=1.0,
        )
        content, _ = _extract_choice_text(response)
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
        Transcreve com alta precisão o texto visível em um recorte de imagem (ou página inteira).
        Utiliza instruções em inglês com regra explícita de preservação integral do texto no idioma do documento.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        crop_pixels = 0
        if hasattr(crop_rgb, "shape") and len(crop_rgb.shape) >= 2:
            crop_pixels = int(crop_rgb.shape[0]) * int(crop_rgb.shape[1])
        elif hasattr(crop_rgb, "size"):
            crop_pixels = int(crop_rgb.size[0]) * int(crop_rgb.size[1])

        eff_max_mp = 1.8 if (label in ("manuscrito", "handwriting", "pagina_completa", "full_page") or crop_pixels > 300_000) else 1.0
        data_uri, _, _ = encode_image_to_data_uri(crop_rgb, max_megapixels=eff_max_mp)
        lang_name, illegible_marker = get_document_language_spec(lang)

        system_parts = [
            "You are a specialist document OCR engine for public audit records.",
            (
                f"Language rule: The document is written in {lang_name}. "
                f"Transcribe verbatim in {lang_name}, preserving original spelling, accents, "
                "numbers, percentages, fractions, parentheses, currency values, and line breaks. "
                "Do NOT translate, summarize, or paraphrase any text."
            ),
            (
                "Do NOT emit HTML tags (such as <table>, <tr>, <td>, <br>, <figure>, <img>) or Markdown code blocks. "
                "Return ONLY the raw transcribed text."
            ),
            f"If a word is completely illegible, write {illegible_marker}. Do not add comments, greetings, or explanations.",
        ]

        if label in ("pagina_completa", "full_page"):
            user_instruction = (
                f"Transcribe all visible text on this document page in {lang_name} from top to bottom "
                "(printed text, headers, stamps, tables, and handwritten notes), preserving original spelling, "
                "accents, numbers, percentages, and line breaks."
            )
        elif label in ("manuscrito", "handwriting"):
            user_instruction = (
                f"Transcribe with extreme accuracy every handwritten cursive or block word visible in this image "
                f"in {lang_name} from the first line to the last line (administrative dispatches, marginal notes, "
                "dates, percentages, symbols, and values), preserving original line breaks."
            )
        elif label in ("assinatura", "signature"):
            user_instruction = (
                f"Transcribe any legible name, identified rubric, or handwritten text associated with this signature "
                f"in {lang_name}, preserving line breaks."
            )
        elif label in ("carimbo", "stamp"):
            user_instruction = (
                f"Transcribe the exact visible text of this institutional stamp ({label}) in {lang_name} "
                "from start to finish, preserving numbers, dates, punctuation, and line breaks."
            )
        else:
            user_instruction = (
                f"Transcribe the exact visible text in this document region ({label}) in {lang_name} "
                "from start to finish, faithfully preserving numbers, values, symbols, punctuation, and line breaks."
            )

        # Suprime tesseract_hint quando for manuscrito/assinatura/carimbo/página completa ou quando o rascunho parecer ruído fragmentado
        clean_hint = (tesseract_hint or "").strip()
        hint_tokens = clean_hint.split()
        hint_looks_noisy = bool(
            hint_tokens
            and len(hint_tokens) >= 2
            and (sum(len(t.strip(".,;:!?()-|/\\")) for t in hint_tokens) / float(len(hint_tokens))) < 2.3
        )
        if (
            clean_hint
            and label not in ("manuscrito", "assinatura", "carimbo", "pagina_completa", "handwriting", "signature", "stamp", "full_page")
            and not hint_looks_noisy
        ):
            system_parts.append(
                f"Preliminary optical OCR draft (may contain character errors; fix only what differs from the image):\n{clean_hint}"
            )
        if rules_prompt and rules_prompt.strip():
            system_parts.append(rules_prompt.strip())

        full_system_prompt = "\n\n".join(system_parts)

        # Cálculo de janela de resposta proporcional ao tamanho do rascunho e dimensões do recorte/página
        tokens_hint = len(hint_tokens) * 3 if hint_tokens else 128

        if crop_pixels > 600_000 or label in ("pagina_completa", "full_page"):
            base_tokens = 1536
        elif label in ("manuscrito", "handwriting") or crop_pixels > 150_000:
            base_tokens = 768
        elif thinking_mode:
            base_tokens = 512
        else:
            base_tokens = 256

        cap_non_thinking = 1536 if crop_pixels > 600_000 else 1024
        cap_thinking = 2560 if crop_pixels > 600_000 else 2048

        max_ctx_tokens = max(128, int(getattr(self, "n_ctx", VLM_CTX) or VLM_CTX) // 2)
        if thinking_mode:
            max_tokens = min(max_ctx_tokens, max(base_tokens, min(cap_thinking, tokens_hint + 512)))
        else:
            max_tokens = min(max_ctx_tokens, max(base_tokens, min(cap_non_thinking, max(tokens_hint * 2, base_tokens))))

        messages = [
            {"role": "system", "content": full_system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_instruction},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=None,
            thinking_mode=thinking_mode,
        )
        content, finish_reason = _extract_choice_text(response)
        enforce_think = _should_enforce_thinking_closure(content, thinking_mode, finish_reason)
        cleaned = strip_thinking_content(content, thinking_mode=enforce_think)
        # Se thinking_mode truncou dentro de <think> retornando vazio, tenta uma vez sem thinking
        if enforce_think and not cleaned:
            logger.info("Transcrição em thinking_mode truncou antes de </think>; repetindo com thinking_mode=False.")
            retry_max_tokens = min(max_ctx_tokens, max(base_tokens, min(1024, max(tokens_hint * 2, base_tokens))))
            retry_resp = self.create_chat_completion(
                messages=messages,
                max_tokens=retry_max_tokens,
                temperature=None,
                thinking_mode=False,
            )
            retry_content, _ = _extract_choice_text(retry_resp)
            cleaned = strip_thinking_content(retry_content, thinking_mode=False)
        sanitized = strip_forbidden_crop_tags(strip_markdown_fences(cleaned))
        return sanitized.strip()


# ==============================================================================
# Helper Unificado de Transcrição de Página Completa (Markdown)
# ==============================================================================


def run_vlm_page_markdown(
    vlm_session: Any,
    image_bytes: bytes,
    system_prompt: str,
    user_task: str,
    thinking_mode: bool = False,
    max_megapixels: float = 1.8,
    max_tokens_cap: int = 2048,
) -> str:
    """Executa transcrição de página em Markdown com temperatura, n_ctx e retry sem thinking unificados."""
    from src.config.settings import settings

    data_uri, _, _ = encode_image_to_data_uri(image_bytes, max_megapixels=max_megapixels)
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_task},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        },
    ]

    session_temp = getattr(vlm_session, "temperature", None)
    raw_temp = (
        session_temp
        if session_temp is not None
        else getattr(settings, "vlm_temperature", VLM_DEFAULT_TEMPERATURE)
    )
    base_temp = float(VLM_DEFAULT_TEMPERATURE if raw_temp is None else raw_temp)
    resolved_temp = (
        float(VLM_DEFAULT_THINKING_TEMPERATURE)
        if (thinking_mode and base_temp <= 0.1)
        else base_temp
    )

    session_ctx = int(getattr(vlm_session, "n_ctx", VLM_CTX) or VLM_CTX)
    max_ctx_tokens = max(128, session_ctx // 2)
    max_tokens = min(int(max_tokens_cap), max_ctx_tokens)

    response = vlm_session.create_chat_completion(
        messages=messages,
        max_tokens=max_tokens,
        temperature=resolved_temp,
        thinking_mode=thinking_mode,
    )
    output_text, finish_reason = _extract_choice_text(response)
    enforce_think = _should_enforce_thinking_closure(
        output_text, thinking_mode, finish_reason
    )
    cleaned = strip_thinking_content(output_text, thinking_mode=enforce_think)
    if thinking_mode and enforce_think and not cleaned.strip():
        logger.info("Transcrição Markdown em thinking_mode truncou antes de </think>; repetindo com thinking_mode=False.")
        retry_temp = float(VLM_DEFAULT_TEMPERATURE if raw_temp is None else raw_temp)
        retry_cap = min(max_ctx_tokens, 1536)
        retry_resp = vlm_session.create_chat_completion(
            messages=messages,
            max_tokens=retry_cap,
            temperature=retry_temp,
            thinking_mode=False,
        )
        retry_text, _ = _extract_choice_text(retry_resp)
        cleaned = strip_thinking_content(retry_text, thinking_mode=False)

    sanitized = strip_forbidden_doc_tags(strip_markdown_fences(cleaned))
    return sanitized.strip()


# ==============================================================================
# Fachada LocalAIEngine (Compatibilidade Retroativa e Transcrição em Massa)
# ==============================================================================


class LocalAIEngine:
    """Inferência multimodal local com descarregamento imediato de memória."""

    _lock = threading.RLock()
    _model_instance = None
    _current_model_path: Optional[str] = None
    _session_instance: Optional[VLMSession] = None

    @classmethod
    def is_model_available(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        require_mmproj: bool = True,
    ) -> bool:
        """Verifica se os pesos GGUF (e opcionalmente o projetor mmproj) existem e são GGUF válidos."""
        m_path = resolve_model_path(model_path)
        if m_path is None or str(m_path) in ("", ".") or not m_path.is_file():
            return False
        from src.engines.model_discovery import is_valid_gguf
        if not is_valid_gguf(m_path):
            return False
        if not require_mmproj:
            return True
        p_path = resolve_mmproj_path(m_path)
        if p_path is None or str(p_path) in ("", ".") or not p_path.is_file():
            return False
        if not is_valid_gguf(p_path):
            return False
        try:
            return m_path.resolve() != p_path.resolve()
        except OSError:
            return str(m_path) != str(p_path)

    @classmethod
    def load_model(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        acceleration: Optional[str] = None,
    ) -> Any:
        """
        Carrega o modelo GGUF sob demanda mantendo compatibilidade retroativa.
        Obsoleto: prefira `with VLMSession(...) as session:` para inferência multimodal.
        """
        warnings.warn(
            "LocalAIEngine.load_model() está obsoleto; prefira `with VLMSession(...)`.",
            DeprecationWarning,
            stacklevel=2,
        )
        m_path = resolve_model_path(model_path)
        if m_path is None or str(m_path) in ("", ".") or not cls.is_model_available(m_path, require_mmproj=False):
            raise FileNotFoundError(
                f"Pesos do modelo VLM não encontrados em {m_path}. Por favor, disponibilize o arquivo GGUF."
            )

        if acceleration is None:
            from src.config.settings import settings
            desired_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        else:
            desired_accel = str(acceleration).strip().lower()
        if desired_accel not in ("auto", "cpu", "gpu"):
            desired_accel = "auto"

        with cls._lock:
            if cls._session_instance is not None and cls._current_model_path == str(m_path):
                if cls._session_instance.acceleration == desired_accel:
                    return cls._session_instance.model

            cls.unload_model()
            is_real_model = m_path.stat().st_size > 10 * 1024 * 1024
            session = VLMSession(model_path=m_path, acceleration=acceleration, require_available_ram=is_real_model)
            session.__enter__()
            cls._session_instance = session
            cls._model_instance = session.model
            cls._current_model_path = str(m_path)
            return cls._model_instance

    @classmethod
    def unload_model(cls) -> None:
        """Libera os ponteiros C da memória, encerra a sessão VLM e força coleta de lixo."""
        with cls._lock:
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

    @staticmethod
    def _build_rules_system_prompt(
        lang: str = "por",
        custom_prompt: str = "",
        active_rules: Optional[List[str]] = None,
    ) -> str:
        """Compila o system prompt institucional com as diretrizes da CGM-Rio e instrução da tarefa."""
        lang_name, _ = get_document_language_spec(lang)
        system_instructions = compile_prompt_rules_text(active_rules, bullet_with_title=True)
        user_content = (
            (custom_prompt or "").strip()
            or f"Transcribe the full content of this document page with maximum accuracy in {lang_name}."
        )
        guidelines_block = (
            f"Follow these official transcription guidelines strictly:\n{system_instructions}\n\n"
            if system_instructions
            else ""
        )
        return (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe all text verbatim in {lang_name} without translating headings, terms, stamps, or notes.\n"
            f"{guidelines_block}"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe textual content and tables directly in clean Markdown.\n\n"
            f"Task instruction: {user_content}"
        )

    @classmethod
    def transcribe_with_rules(
        cls,
        image_bytes: bytes,
        custom_prompt: str = "",
        model_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        lang: str = "por",
        acceleration: Optional[str] = None,
        active_rules: Optional[List[str]] = None,
    ) -> str:
        """
        Executa transcrição semântica aplicando as diretrizes institucionais do repositório.
        Envia imagem real via Data URI base64 e garante liberação de memória em bloco finally.
        """
        full_system_prompt = cls._build_rules_system_prompt(
            lang=lang,
            custom_prompt=custom_prompt,
            active_rules=active_rules,
        )

        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path)
        mmproj_path = resolve_mmproj_path(m_path) if (m_path is not None and str(m_path) not in ("", ".")) else None

        # Se o binário do modelo ou do projetor não estiverem presentes
        if (
            m_path is None
            or str(m_path) in ("", ".")
            or not m_path.is_file()
            or mmproj_path is None
            or str(mmproj_path) in ("", ".")
            or not Path(mmproj_path).is_file()
        ):
            target_hint = "pasta `models/`" if (m_path is None or str(m_path) in ("", ".")) else f"`{m_path}` e `{mmproj_path}`"
            raise VLMUnavailableError(
                f"Pesos do modelo VLM (.gguf + mmproj) não localizados em {target_hint}."
            )

        try:
            lang_name, _ = get_document_language_spec(lang)
            user_task = (
                (custom_prompt or "").strip()
                or f"Transcribe the full content of this document page with maximum accuracy in {lang_name} using clean Markdown."
            )
            with VLMSession(
                model_path=m_path,
                mmproj_path=mmproj_path,
                acceleration=acceleration,
                require_available_ram=True,
            ) as session:
                return run_vlm_page_markdown(
                    vlm_session=session,
                    image_bytes=image_bytes,
                    system_prompt=full_system_prompt,
                    user_task=user_task,
                    thinking_mode=thinking_mode,
                    max_megapixels=1.8,
                    max_tokens_cap=2048 if thinking_mode else 1024,
                )
        finally:
            gc.collect()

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
        active_rules: Optional[List[str]] = None,
    ) -> str:
        """
        Transcreve um documento completo mantendo uma única VLMSession aberta durante todo o job.
        Suporta controle cooperativo via worker (is_cancelled, check_pause, emit_progress).
        Salva o resultado consolidado em Markdown caso output_md_path seja fornecido.
        """
        input_file = Path(input_path)
        if not input_file.is_file():
            raise FileNotFoundError(f"Arquivo de documento não encontrado: {input_path}")

        full_system_prompt = cls._build_rules_system_prompt(
            lang=lang,
            custom_prompt=custom_prompt,
            active_rules=active_rules,
        )

        from src.engines.pdf_structural import PDFStructuralEngine

        doc = PDFStructuralEngine.open_document_as_pdf(str(input_file))
        total_pages = len(doc)

        # Seleciona páginas alvo (1-indexed)
        if pages is not None:
            target_pages = [p for p in pages if 1 <= p <= total_pages]
        else:
            target_pages = list(range(1, total_pages + 1))

        if not target_pages:
            try:
                doc.close()
            finally:
                MemoryGovernor.enforce_clean_cycle()
            return ""

        transcribed_sections: List[str] = []
        lang_name, _ = get_document_language_spec(lang)
        user_task = (
            (custom_prompt or "").strip()
            or f"Transcribe the full content of this document page with maximum accuracy in {lang_name} using clean Markdown."
        )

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
                    del pix

                    page_text = run_vlm_page_markdown(
                        vlm_session=session,
                        image_bytes=page_png_bytes,
                        system_prompt=full_system_prompt,
                        user_task=user_task,
                        thinking_mode=thinking_mode,
                        max_megapixels=1.8,
                        max_tokens_cap=2048 if thinking_mode else 1536,
                    )
                    del page_png_bytes
                    transcribed_sections.append(f"## Página {page_num}\n\n{page_text}")
                    MemoryGovernor.check_and_reclaim()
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
