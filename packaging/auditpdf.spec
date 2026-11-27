# -*- mode: python ; coding: utf-8 -*-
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
Receita oficial PyInstaller (--onedir) multiplataforma (Windows e Linux) para o AuditPDF — CGM-Rio.
Gera dist/AuditPDF/AuditPDF(.exe) com Tesseract 5 (por/eng/osd) e llama-cpp-python (CPU + GPU Vulkan) embutidos.
"""
import importlib.util
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

IS_WIN = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")

ROOT = Path(SPECPATH).resolve().parent
TESS_STAGE_DIR = ROOT / "build" / "tesseract_runtime"
ICON_FILE = ROOT / "resources" / "branding" / "auditpdf.ico"

# 1. Ativos estáticos da aplicação (exclui resources/wheels para não inflar o pacote)
datas = [
    (str(ROOT / "resources" / "branding"), "resources/branding"),
    (str(ROOT / "resources" / "fonts"), "resources/fonts"),
    (str(ROOT / "resources" / "icons"), "resources/icons"),
    (str(ROOT / "resources" / "styles"), "resources/styles"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
]

# 2. Runtime mínimo do Tesseract OCR 5 + tessdata (por, eng, osd)
if TESS_STAGE_DIR.is_dir():
    for fpath in TESS_STAGE_DIR.rglob("*"):
        if fpath.is_file():
            rel_parent = fpath.parent.relative_to(TESS_STAGE_DIR)
            dest = str(Path("tesseract") / rel_parent).replace("\\", "/")
            datas.append((str(fpath), dest))
else:
    raise FileNotFoundError(
        f"Diretório de staging do Tesseract não encontrado: {TESS_STAGE_DIR}. "
        "Execute packaging/build_release.ps1 (Windows) ou packaging/linux/build_linux.sh (Linux)."
    )

# 3. Bibliotecas nativas do llama-cpp-python (.dll no Windows, .so* no Linux, .dylib no macOS)
binaries = []
try:
    import llama_cpp

    llama_lib_dir = Path(llama_cpp.__file__).resolve().parent / "lib"
    if llama_lib_dir.is_dir():
        if IS_WIN:
            lib_files = sorted(llama_lib_dir.glob("*.dll"))
        elif IS_LINUX:
            lib_files = sorted(p for p in llama_lib_dir.glob("*.so*") if p.is_file())
        else:
            lib_files = sorted(p for p in llama_lib_dir.glob("*.dylib") if p.is_file())
        for lib_file in lib_files:
            binaries.append((str(lib_file), "llama_cpp/lib"))
except Exception as exc:
    print(f"[AVISO] llama_cpp não localizado no ambiente de build: {exc}")

hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtNetwork",
    "pydantic_settings",
    "dotenv",
    "llama_cpp",
    "llama_cpp.llama_chat_format",
    "llama_cpp.mtmd_cpp",
    "jinja2",
    "markupsafe",
    "diskcache",
    "openpyxl",
    "pytesseract",
    "cv2",
    "PIL",
    "psutil",
    "pymupdf",
]

if IS_WIN:
    hiddenimports += [
        "keyring.backends.Windows",
        "win32ctypes",
        "win32ctypes.core",
        "win32ctypes.core.ctypes",
        "win32ctypes.pywin32",
        "win32ctypes.pywin32.win32cred",
        "win32ctypes.pywin32.pywintypes",
    ]
    hiddenimports += collect_submodules("win32ctypes")
elif IS_LINUX:
    for _opt_mod in (
        "keyring.backends.SecretService",
        "keyring.backends.kwallet",
        "secretstorage",
        "jeepney",
    ):
        if importlib.util.find_spec(_opt_mod) is not None:
            hiddenimports.append(_opt_mod)

excludes = [
    # Módulos Qt pesados não utilizados
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtSpatialAudio",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtWebSockets",
    "PySide6.QtOpenGLWidgets",
    # Bibliotecas de dev / não usadas
    "tkinter",
    "pytest",
    "pydoc",
    "doctest",
    "onnxruntime",
    "pymupdf_layout",
    "pymupdf4llm",
    "docx",
    "matplotlib",
    "scipy",
    "IPython",
    "notebook",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# Filtro final de segurança contra DLLs/artefatos Qt não usados e arquivos .lib
_DROP_SUBSTRINGS = (
    "qt6webengine",
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6multimedia",
    "qt63d",
    "qt6designer",
    "qt6charts",
    "qt6graphs",
    "qt6virtualkeyboard",
    "qt6shadertools",
    "qt6webchannel",
    "qt6positioning",
    "qt6location",
    "qt6sensors",
    "qt6sql",
    "qt6test",
    "qt6bluetooth",
    "qt6remoteobjects",
    "qt6texttospeech",
    "qt6httpserver",
    "qt6opcua",
    "qt6scxml",
    "qt6statemachine",
    "qt6spatialaudio",
    "qtwebengineprocess",
)


def _keep_entry(entry) -> bool:
    name_low = str(entry[0]).lower().replace("\\", "/")
    if name_low.endswith(".lib") or name_low.endswith(".pdb"):
        return False
    if any(tok in name_low for tok in _DROP_SUBSTRINGS):
        return False
    return True


a.binaries = [b for b in a.binaries if _keep_entry(b)]
a.datas = [d for d in a.datas if _keep_entry(d)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AuditPDF",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_FILE) if (IS_WIN and ICON_FILE.is_file()) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AuditPDF",
)
