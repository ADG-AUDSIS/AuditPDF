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
Descoberta de bibliotecas nativas GGML, resolução de backends GPU/CUDA/Vulkan
e cálculo de degradação progressiva de camadas para sessões VLM locais.

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Optional

from src.config.constants import KNOWN_GPU_BACKENDS, VLM_GPU_STEP_DOWN_RATIOS

logger = logging.getLogger("AuditPDF.VLM.Hardware")

_GGML_DEV_TYPE_CPU = 0
_GGML_DEV_TYPE_GPU = 1
_GGML_DEV_TYPE_IGPU = 2
_LLAMA_SPLIT_MODE_NONE = 0
_LLAMA_DEVICE_PATCH_LOCK = threading.RLock()

_BACKEND_ALIAS_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("vulkan", ("vulkan",)),
    ("cuda", ("cuda",)),
    ("rocm", ("rocm", "hipblas", "hip")),
    ("metal", ("metal", "mtl")),
    ("sycl", ("sycl",)),
    ("opencl", ("opencl",)),
)

_CUDA_DLL_DIRS_LOCK = threading.Lock()
_CUDA_DLL_DIRS_REGISTERED = False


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
        for tok in tokens:
            if tok in ("hip", "mtl"):
                if re.search(rf"(?<![a-z]){tok}(?:[0-9]|(?![a-z]))", low):
                    return canonical
            elif tok in low:
                return canonical
    return default


def _resolve_ggml_lib_paths(llama_cpp_mod: Any) -> tuple[Optional[Path], Optional[Path]]:
    """
    Resolve os caminhos das bibliotecas compartilhadas nativas ggml e ggml-base
    de forma multiplataforma (Windows .dll, macOS .dylib, Linux/BSD .so).
    """
    candidate_dirs: list[Path] = []
    pkg_file = getattr(llama_cpp_mod, "__file__", None)
    if pkg_file:
        candidate_dirs.append(Path(pkg_file).resolve().parent / "lib")

    try:
        from src.config.constants import APP_DIR, BUNDLE_DIR
        for root_dir in (BUNDLE_DIR, APP_DIR):
            cand = root_dir / "llama_cpp" / "lib"
            if cand not in candidate_dirs:
                candidate_dirs.append(cand)
    except Exception as exc:
        logger.debug(f"Falha ao consultar APP_DIR/BUNDLE_DIR para ggml: {exc}")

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


def _load_ggml_device_libs(llama_cpp_mod: Any) -> Optional[tuple[Any, Any]]:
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
        except Exception as exc:
            logger.debug(f"llama_backend_init falhou: {exc}")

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
            site_dirs: list[str] = []
            try:
                site_dirs.extend(site.getsitepackages())
            except Exception as exc:
                logger.debug(f"site.getsitepackages indisponível: {exc}")
            try:
                user_site = site.getusersitepackages()
                if user_site and user_site not in site_dirs:
                    site_dirs.append(user_site)
            except Exception as exc:
                logger.debug(f"site.getusersitepackages indisponível: {exc}")
            for base in site_dirs:
                nvidia_root = Path(base) / "nvidia"
                if not nvidia_root.is_dir():
                    continue
                for sub_dir in nvidia_root.iterdir():
                    bin_dir = sub_dir / "bin"
                    if bin_dir.is_dir():
                        try:
                            os.add_dll_directory(str(bin_dir))
                        except Exception as exc:
                            logger.debug(f"Falha ao registrar diretório DLL {bin_dir}: {exc}")
            # Em builds empacotados (PyInstaller), registra também llama_cpp/lib em _internal
            from src.config.constants import APP_DIR, BUNDLE_DIR
            for root_dir in (BUNDLE_DIR, APP_DIR):
                llama_lib_dir = root_dir / "llama_cpp" / "lib"
                if llama_lib_dir.is_dir():
                    try:
                        os.add_dll_directory(str(llama_lib_dir))
                    except Exception as exc:
                        logger.debug(f"Falha ao registrar llama_cpp/lib {llama_lib_dir}: {exc}")
            _CUDA_DLL_DIRS_REGISTERED = True
        except Exception as exc:
            logger.debug(f"Falha ao registrar diretórios CUDA runtime: {exc}")


def _build_step_down_candidates(
    initial_layers: int,
    total_layers: Optional[int],
) -> list[int]:
    """
    Constrói sequência decrescente e sem duplicatas de tentativas de offload GPU
    terminando sempre em 0 (fallback CPU seguro).
    """
    if initial_layers == 0:
        return [0]
    candidates: list[int] = [initial_layers]
    reference = total_layers if initial_layers == -1 else initial_layers
    if reference and reference > 1:
        for ratio in VLM_GPU_STEP_DOWN_RATIOS:
            step = max(1, int(reference * ratio))
            if step != initial_layers and step not in candidates:
                candidates.append(step)
    if 0 not in candidates:
        candidates.append(0)
    return candidates
