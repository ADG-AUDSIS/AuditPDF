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
Inspeção de recursos locais de hardware e diagnóstico de conformidade.
AuditPDF - CGM-Rio.
"""
import copy
import ctypes.util
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("AuditPDF.SystemInfo")

_GPU_CACHE_LOCK = threading.Lock()
_GPU_HARDWARE_CACHE: Optional[dict[str, Any]] = None
_GPU_CACHE_TS: float = 0.0
_GPU_CACHE_TTL_SEC: float = 15.0
_VIRTUAL_ADAPTER_TOKENS: tuple[str, ...] = (
    "microsoft basic",
    "remote display",
    "virtual display",
    "parsec",
    "llvmpipe",
    "software rasterizer",
)
_GPU_VENDOR_RULES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("nvidia", ("nvidia", "geforce", "quadro", "tesla", "rtx", "gtx"), ()),
    ("amd", ("amd", "radeon", "ati"), ("rx ", "pro ", "firepro", "instinct", "vega", "navi")),
    ("intel", ("intel",), ("arc",)),
    ("apple", ("apple",), ()),
)


def _subprocess_no_window_kwargs() -> dict[str, Any]:
    """Retorna flags para ocultar janela de console em subprocessos no Windows."""
    if sys.platform == "win32":
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": creation_flags}
    return {}


def is_vulkan_runtime_present() -> bool:
    """
    Verifica de forma multiplataforma se o carregador de runtime Vulkan está presente no SO
    (vulkan-1.dll no Windows, libvulkan.so.1 no Linux ou libMoltenVK/libvulkan no macOS).
    """
    if sys.platform == "win32":
        sys_root = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        for subdir in ("System32", "SysWOW64"):
            if (sys_root / subdir / "vulkan-1.dll").is_file():
                return True
        return bool(ctypes.util.find_library("vulkan-1"))

    if ctypes.util.find_library("vulkan") or ctypes.util.find_library("MoltenVK"):
        return True
    for lib_dir in (
        Path("/usr/lib/x86_64-linux-gnu"),
        Path("/usr/lib/aarch64-linux-gnu"),
        Path("/usr/lib64"),
        Path("/usr/lib"),
        Path("/usr/local/lib"),
    ):
        if (lib_dir / "libvulkan.so.1").is_file() or (lib_dir / "libvulkan.dylib").is_file():
            return True
    return False


def _classify_gpu_adapter(name: str) -> Optional[tuple[str, bool]]:
    """
    Classifica o fabricante e se o adaptador é dedicado (discrete) a partir do nome.
    Retorna None para adaptadores virtuais/software sem aceleração real.
    """
    low = name.strip().lower()
    if not low or any(tok in low for tok in _VIRTUAL_ADAPTER_TOKENS):
        return None
    for vendor, match_tokens, discrete_tokens in _GPU_VENDOR_RULES:
        matched = any(
            (bool(re.search(r"\bati\b", low)) if tok == "ati" else (tok in low))
            for tok in match_tokens
        )
        if matched:
            if vendor == "nvidia":
                return vendor, True
            if vendor == "apple":
                return vendor, False
            if vendor == "amd":
                is_apu = (
                    "radeon(tm) graphics" in low
                    or "amd radeon graphics" in low
                    or bool(re.search(r"\bvega\s*(?:[1-9]|1[01])\b", low))
                    or bool(re.search(r"\bradeon\s*(?:6[168]0|7[468]0|8[689]0)m\b", low))
                    or "rx vega 8" in low
                    or "rx vega 10" in low
                    or "rx vega 11" in low
                )
                is_discrete = (not is_apu) and (
                    ("graphics" not in low) or any(dt in low for dt in discrete_tokens)
                )
                return vendor, is_discrete
            return vendor, any(dt in low for dt in discrete_tokens)
    return "other", False


def _probe_nvidia_smi() -> list[dict[str, Any]]:
    """Consulta GPUs NVIDIA via nvidia-smi sem realizar conexões de rede."""
    nvidia_smi = None
    if sys.platform == "win32":
        sys32_cand = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        if sys32_cand.is_file():
            nvidia_smi = str(sys32_cand)
    if not nvidia_smi:
        nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return []

    try:
        proc = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,compute_cap,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            **_subprocess_no_window_kwargs(),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []

        gpus: list[dict[str, Any]] = []
        for raw_line in proc.stdout.strip().splitlines():
            parts = [p.strip() for p in raw_line.split(",")]
            if len(parts) < 4:
                continue
            name, raw_cap = parts[0], parts[1]
            compute_cap = raw_cap if re.fullmatch(r"\d+(?:\.\d+)?", raw_cap) else ""
            try:
                vram_total = float(parts[2])
            except ValueError:
                vram_total = 0.0
            try:
                vram_free = float(parts[3])
            except ValueError:
                vram_free = 0.0
            gpus.append(
                {
                    "name": name,
                    "vendor": "nvidia",
                    "is_discrete": True,
                    "compute_cap": compute_cap,
                    "vram_total_mb": round(vram_total, 1),
                    "vram_free_mb": round(vram_free, 1),
                }
            )
        return gpus
    except Exception as exc:
        logger.debug(f"Falha ao consultar nvidia-smi: {exc}")
        return []


def _probe_windows_video_controllers() -> list[dict[str, Any]]:
    """Lista adaptadores gráficos locais no Windows via CIM (PowerShell) como fallback multi-vendor."""
    if sys.platform != "win32":
        return []
    sysroot = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    sys_ps = sysroot / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    ps_exe = str(sys_ps) if sys_ps.is_file() else (shutil.which("powershell") or shutil.which("pwsh"))
    if not ps_exe:
        return []
    try:
        cmd = (
            "$regMap = @{}; "
            "Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}\\00*' -ErrorAction SilentlyContinue | "
            "ForEach-Object { "
            "$qw = $_.'HardwareInformation.qwMemorySize'; "
            "$val = 0.0; "
            "if ($qw -is [byte[]] -and $qw.Length -ge 8) { $val = [double][BitConverter]::ToUInt64($qw, 0) } "
            "elseif ($qw -is [byte[]] -and $qw.Length -ge 4) { $val = [double][BitConverter]::ToUInt32($qw, 0) } "
            "elseif ($qw) { try { $val = [double]$qw } catch { $val = 0.0 } }; "
            "$desc = if ($_.'DriverDesc') { $_.'DriverDesc' } else { $_.'HardwareInformation.AdapterString' }; "
            "if ($desc -and $val -gt 0) { "
            "$k = ([string]$desc).Trim().ToLowerInvariant(); "
            "if (-not $regMap.ContainsKey($k) -or $val -gt [double]$regMap[$k]) { $regMap[$k] = $val } "
            "} "
            "}; "
            "Get-CimInstance Win32_VideoController | "
            "ForEach-Object { "
            "$n = ([string]$_.Name).Trim(); $nk = $n.ToLowerInvariant(); "
            "$ram = [double]($_.AdapterRAM); "
            "if ($regMap.ContainsKey($nk) -and $regMap[$nk] -gt $ram) { $ram = $regMap[$nk] }; "
            "\"$n|$ram\" "
            "}"
        )
        proc = subprocess.run(
            [ps_exe, "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
            **_subprocess_no_window_kwargs(),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []

        gpus: list[dict[str, Any]] = []
        for raw_line in proc.stdout.strip().splitlines():
            if "|" not in raw_line:
                continue
            name, raw_ram = raw_line.split("|", 1)
            name = name.strip()
            classified = _classify_gpu_adapter(name)
            if classified is None:
                continue
            vendor, is_discrete = classified
            try:
                ram_bytes = float(raw_ram.strip()) if raw_ram.strip() else 0.0
                vram_total_mb = round(ram_bytes / (1024.0 * 1024.0), 1) if ram_bytes > 0 else 0.0
            except ValueError:
                vram_total_mb = 0.0
            gpus.append(
                {
                    "name": name,
                    "vendor": vendor,
                    "is_discrete": is_discrete,
                    "compute_cap": "",
                    "vram_total_mb": vram_total_mb,
                    "vram_free_mb": 0.0,
                }
            )
        return gpus
    except Exception as exc:
        logger.debug(f"Falha ao consultar Win32_VideoController: {exc}")
        return []


def _probe_unix_gpus() -> list[dict[str, Any]]:
    """Fallback multi-vendor para Linux (lspci) e macOS (system_profiler)."""
    if sys.platform == "win32":
        return []
    gpus: list[dict[str, Any]] = []
    try:
        if sys.platform == "darwin":
            sp = shutil.which("system_profiler")
            if not sp:
                return []
            proc = subprocess.run([sp, "SPDisplaysDataType"], capture_output=True, text=True, timeout=3, check=False)
            for line in proc.stdout.splitlines():
                if "Chipset Model:" in line:
                    name = line.split(":", 1)[1].strip()
                    classified = _classify_gpu_adapter(name)
                    if classified:
                        vendor, is_discrete = classified
                        gpus.append(
                            {
                                "name": name,
                                "vendor": vendor,
                                "is_discrete": is_discrete,
                                "compute_cap": "",
                                "vram_total_mb": 0.0,
                                "vram_free_mb": 0.0,
                            }
                        )
        else:
            lspci = shutil.which("lspci")
            if not lspci:
                return []
            proc = subprocess.run([lspci], capture_output=True, text=True, timeout=3, check=False)
            for line in proc.stdout.splitlines():
                low = line.lower()
                if "vga compatible controller" in low or "3d controller" in low or "display controller" in low:
                    name = line.split(":", 2)[-1].strip()
                    classified = _classify_gpu_adapter(name)
                    if classified:
                        vendor, is_discrete = classified
                        gpus.append(
                            {
                                "name": name,
                                "vendor": vendor,
                                "is_discrete": is_discrete,
                                "compute_cap": "",
                                "vram_total_mb": 0.0,
                                "vram_free_mb": 0.0,
                            }
                        )
    except Exception as exc:
        logger.debug(f"Falha ao consultar GPUs Unix: {exc}")
    return gpus


def detect_gpu_hardware(force_refresh: bool = False) -> dict[str, Any]:
    """
    Detecta GPUs físicas presentes na estação local (100% offline, multiplataforma).
    Prioriza GPU dedicada (NVIDIA, AMD ou Intel Arc) sobre gráficos integrados.
    """
    global _GPU_HARDWARE_CACHE, _GPU_CACHE_TS
    now = time.monotonic()
    with _GPU_CACHE_LOCK:
        if (
            _GPU_HARDWARE_CACHE is not None
            and not force_refresh
            and (now - _GPU_CACHE_TS) <= _GPU_CACHE_TTL_SEC
        ):
            return copy.deepcopy(_GPU_HARDWARE_CACHE)

    vulkan_present = is_vulkan_runtime_present()
    gpus = _probe_nvidia_smi()
    if not gpus:
        gpus = _probe_windows_video_controllers() if sys.platform == "win32" else _probe_unix_gpus()

    primary: Optional[dict[str, Any]] = None
    if gpus:
        ranked = sorted(
            gpus,
            key=lambda g: (1 if g.get("is_discrete") else 0, float(g.get("vram_total_mb", 0.0))),
            reverse=True,
        )
        primary = ranked[0]

    info: dict[str, Any] = {
        "has_gpu": bool(primary is not None),
        "has_discrete_gpu": bool(any(g.get("is_discrete") for g in gpus)),
        "vendor": str(primary.get("vendor", "none")) if primary else "none",
        "name": str(primary.get("name", "")) if primary else "",
        "compute_cap": str(primary.get("compute_cap", "")) if primary else "",
        "vram_total_mb": float(primary.get("vram_total_mb", 0.0)) if primary else 0.0,
        "vram_free_mb": float(primary.get("vram_free_mb", 0.0)) if primary else 0.0,
        "vulkan_dll_present": vulkan_present,
        "gpus": gpus,
    }
    with _GPU_CACHE_LOCK:
        _GPU_HARDWARE_CACHE = copy.deepcopy(info)
        _GPU_CACHE_TS = time.monotonic()
    return info
