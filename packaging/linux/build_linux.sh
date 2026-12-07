#!/usr/bin/env bash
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

# =============================================================================
# Pipeline de Build Linux (.tar.xz portátil) — AuditPDF (CGM-Rio)
# Gera: dist/installer/AuditPDF-v<versao>-bin-Ubuntu-x64.tar.xz
# Inclui: Python + PySide6 + PyMuPDF + OpenCV + llama-cpp + Tesseract 5 (por/eng/osd)
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "${PYTHON_BIN}" ]]; then
    if [[ -x "${REPO_ROOT}/.venv-linux/bin/python" ]]; then
        PYTHON_BIN="${REPO_ROOT}/.venv-linux/bin/python"
    elif [[ -x "${REPO_ROOT}/.venv/bin/python" ]]; then
        PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
    else
        PYTHON_BIN="$(command -v python3)"
    fi
fi

APP_VERSION="$("${PYTHON_BIN}" -c "from src.config.constants import APP_VERSION; print(APP_VERSION)")"
ARCH_LABEL="${ARCH_LABEL:-x64}"
DISTRO_LABEL="${DISTRO_LABEL:-Ubuntu}"
ARCHIVE_BASENAME="AuditPDF-v${APP_VERSION}-bin-${DISTRO_LABEL}-${ARCH_LABEL}"

echo "================================================================="
echo " AuditPDF v${APP_VERSION} — Build de Release Linux (.tar.xz)"
echo " Python: ${PYTHON_BIN}"
echo " Saída:  dist/installer/${ARCHIVE_BASENAME}.tar.xz"
echo "================================================================="

# -----------------------------------------------------------------------------
# Etapa 1: Preparar runtime portátil do Tesseract OCR 5 + tessdata (por/eng/osd)
# -----------------------------------------------------------------------------
echo ""
echo "[1/4] Preparando runtime portátil do Tesseract OCR 5 (por/eng/osd)..."
TESS_BIN="$(command -v tesseract || true)"
if [[ -z "${TESS_BIN}" ]]; then
    echo "[ERRO] tesseract não encontrado. Instale: sudo apt-get install tesseract-ocr tesseract-ocr-por tesseract-ocr-eng" >&2
    exit 1
fi

TESSDATA_SRC=""
for cand in \
    "/usr/share/tesseract-ocr/5/tessdata" \
    "/usr/share/tesseract-ocr/4.00/tessdata" \
    "/usr/share/tessdata"; do
    if [[ -f "${cand}/por.traineddata" ]]; then
        TESSDATA_SRC="${cand}"
        break
    fi
done

if [[ -z "${TESSDATA_SRC}" ]]; then
    echo "[ERRO] Diretório tessdata com por.traineddata não localizado." >&2
    exit 1
fi

TESS_STAGE="${REPO_ROOT}/build/tesseract_runtime"
rm -rf "${TESS_STAGE}"
mkdir -p "${TESS_STAGE}/lib" "${TESS_STAGE}/tessdata"

cp -L "${TESS_BIN}" "${TESS_STAGE}/tesseract"
chmod +x "${TESS_STAGE}/tesseract"

for lang_file in por.traineddata eng.traineddata osd.traineddata; do
    if [[ ! -f "${TESSDATA_SRC}/${lang_file}" ]]; then
        echo "[ERRO] Idioma obrigatório ausente: ${TESSDATA_SRC}/${lang_file}" >&2
        exit 1
    fi
    cp -L "${TESSDATA_SRC}/${lang_file}" "${TESS_STAGE}/tessdata/${lang_file}"
done

# Coleta apenas bibliotecas compartilhadas específicas necessárias ao Tesseract/Leptonica,
# gravando cada biblioteca pelo seu SONAME exato ($1 do ldd) e preservando libs base do host.
EXCLUDE_SO_REGEX='^(ld-linux|linux-vdso|libc\.so|libm\.so|libdl\.so|librt\.so|libpthread\.so|libresolv\.so|libgcc_s\.so|libstdc\+\+\.so|libz\.so|libuuid\.so|libexpat\.so|libGL|libEGL|libvulkan|libdrm|libX11|libxcb|libwayland|libfontconfig|libfreetype)'
while IFS='|' read -r soname so_path; do
    [[ -z "${soname}" || -z "${so_path}" || ! -f "${so_path}" ]] && continue
    if [[ "${soname}" =~ ${EXCLUDE_SO_REGEX} ]]; then
        continue
    fi
    cp -L "${so_path}" "${TESS_STAGE}/lib/${soname}"
done < <(ldd "${TESS_BIN}" | awk '/=> \// {print $1 "|" $3}')

if command -v patchelf >/dev/null 2>&1; then
    patchelf --set-rpath '$ORIGIN/lib' "${TESS_STAGE}/tesseract"
    for lib_f in "${TESS_STAGE}/lib/"*.so*; do
        [[ -f "${lib_f}" ]] && patchelf --set-rpath '$ORIGIN' "${lib_f}" || true
    done
    echo "[OK] RPATH configurado via patchelf (\$ORIGIN/lib) no Tesseract embutido."
else
    echo "[AVISO] patchelf não instalado; tesseract usará bibliotecas do sistema se ausentes."
fi

TESS_MB="$(du -sm "${TESS_STAGE}" | awk '{print $1}')"
echo "[OK] Runtime Tesseract preparado em build/tesseract_runtime (${TESS_MB} MB)"

# -----------------------------------------------------------------------------
# Etapa 2: Compilar executável portátil via PyInstaller (--onedir)
# -----------------------------------------------------------------------------
echo ""
echo "[2/4] Executando PyInstaller (packaging/auditpdf.spec)..."
DIST_APP_DIR="${REPO_ROOT}/dist/AuditPDF"
rm -rf "${DIST_APP_DIR}"
"${PYTHON_BIN}" -m PyInstaller --noconfirm --clean "${REPO_ROOT}/packaging/auditpdf.spec"

chmod +x "${DIST_APP_DIR}/AuditPDF"
chmod +x "${DIST_APP_DIR}/_internal/tesseract/tesseract"

# -----------------------------------------------------------------------------
# Etapa 3: Verificar integridade dos artefatos empacotados
# -----------------------------------------------------------------------------
echo ""
echo "[3/4] Verificando artefatos críticos em dist/AuditPDF/..."
REQUIRED_FILES=(
    "AuditPDF"
    "_internal/tesseract/tesseract"
    "_internal/tesseract/tessdata/por.traineddata"
    "_internal/tesseract/tessdata/eng.traineddata"
    "_internal/tesseract/tessdata/osd.traineddata"
    "_internal/resources/fonts/GlyphLessFont.ttf"
    "_internal/resources/styles/theme.qss"
    "_internal/resources/branding/auditpdf_diamond.svg"
)
for rel in "${REQUIRED_FILES[@]}"; do
    if [[ ! -f "${DIST_APP_DIR}/${rel}" ]]; then
        echo "[ERRO] Artefato obrigatório ausente: ${DIST_APP_DIR}/${rel}" >&2
        exit 1
    fi
done
if "${PYTHON_BIN}" -c "import llama_cpp" >/dev/null 2>&1; then
    if ! find "${DIST_APP_DIR}/_internal" -maxdepth 4 -name "libllama.so*" | grep -q .; then
        echo "[ERRO] llama-cpp-python está instalado no ambiente, mas libllama.so* não foi empacotada em _internal/." >&2
        exit 1
    fi
    echo "[OK] Bibliotecas nativas do llama-cpp (libllama.so*) verificadas em _internal/."
fi
echo "[OK] Todos os artefatos críticos verificados."

# -----------------------------------------------------------------------------
# Etapa 4: Montar pacote portátil e compactar em .tar.xz
# -----------------------------------------------------------------------------
echo ""
echo "[4/4] Gerando pacote portátil dist/installer/${ARCHIVE_BASENAME}.tar.xz..."
STAGE_PARENT="${REPO_ROOT}/build/linux_release"
STAGE_DIR="${STAGE_PARENT}/${ARCHIVE_BASENAME}"
rm -rf "${STAGE_PARENT}"
mkdir -p "${STAGE_DIR}/models"

cp -a "${DIST_APP_DIR}/." "${STAGE_DIR}/"
cp "${REPO_ROOT}/LICENSE" "${STAGE_DIR}/LICENSE"
cp "${REPO_ROOT}/THIRD_PARTY_NOTICES.md" "${STAGE_DIR}/THIRD_PARTY_NOTICES.md"
cp "${REPO_ROOT}/models/README.md" "${STAGE_DIR}/models/README.md"
cp "${SCRIPT_DIR}/instalar-atalho.sh" "${STAGE_DIR}/instalar-atalho.sh"
cp "${SCRIPT_DIR}/baixar-modelos-ia.sh" "${STAGE_DIR}/baixar-modelos-ia.sh"
chmod +x "${STAGE_DIR}/instalar-atalho.sh" "${STAGE_DIR}/baixar-modelos-ia.sh"

cat > "${STAGE_DIR}/README_LINUX.txt" <<'EOF'
AuditPDF — Versão Portátil Linux (CGM-Rio)
==========================================

Como executar (zero configuração):
  ./AuditPDF

O que já vem embutido neste pacote:
  - Python, PySide6 (Qt6), PyMuPDF, OpenCV e llama-cpp (CPU + GPU Vulkan)
  - Tesseract OCR 5 com idiomas Português (por), Inglês (eng) e OSD

Scripts opcionais incluídos (não exigem sudo):
  1. Criar atalho no Menu de Aplicativos:
       ./instalar-atalho.sh
     (Para remover o atalho: ./instalar-atalho.sh --uninstall)

  2. Baixar modelos de IA Local (VLM offline — NuExtract3 ou Qwen3.5-4B):
       ./baixar-modelos-ia.sh
     Ou copie arquivos .gguf + -mmproj*.gguf manualmente para a pasta ./models/
     (ou para ~/.local/share/auditpdf/models/).

Requisitos gráficos e de sistema no desktop Linux:
  - Distribuição Linux x86_64 com glibc 2.39+ (Ubuntu 24.04 LTS, Linux Mint 22, Pop!_OS 24.04 ou equivalentes).
  - Sessão X11 ou Wayland com bibliotecas padrão do desktop (libxcb-cursor0 / libegl1).
  - Em ambientes sem aceleração Vulkan, o AuditPDF alterna automaticamente para CPU.

Licença e Avisos Legais:
  - Este software é licenciado sob a GNU Affero General Public License v3 ou posterior (AGPL-3.0-or-later).
  - Consulte o texto integral em ./LICENSE e os avisos de terceiros em ./THIRD_PARTY_NOTICES.md.
EOF

mkdir -p "${REPO_ROOT}/dist/installer"
OUT_ARCHIVE="${REPO_ROOT}/dist/installer/${ARCHIVE_BASENAME}.tar.xz"
rm -f "${OUT_ARCHIVE}"
XZ_OPT="-T0 -6" tar -C "${STAGE_PARENT}" -cJf "${OUT_ARCHIVE}" "${ARCHIVE_BASENAME}"

OUT_MB="$(du -m "${OUT_ARCHIVE}" | awk '{print $1}')"
SHA256_VAL="$(sha256sum "${OUT_ARCHIVE}" | awk '{print $1}')"
echo ""
echo "================================================================="
echo " BUILD LINUX CONCLUÍDO COM SUCESSO!"
echo " Arquivo: dist/installer/${ARCHIVE_BASENAME}.tar.xz (${OUT_MB} MB)"
echo " SHA256:  ${SHA256_VAL}"
echo "================================================================="
