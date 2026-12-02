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
# Download opcional de modelos VLM offline (NuExtract3 / Qwen3-VL-4B) — Linux
# Renomeia automaticamente o projetor mmproj conforme esperado pelo AuditPDF.
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_MODELS_DIR="${APP_DIR}/models"
if [[ ! -w "${APP_DIR}" ]]; then
    DEFAULT_MODELS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/auditpdf/models"
fi
MODELS_DIR="${AUDITPDF_MODELS_DIR:-${DEFAULT_MODELS_DIR}}"

URL_NUEXTRACT_BASE="https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/NuExtract3-Q5_K_M.gguf"
URL_NUEXTRACT_MMPROJ="https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/mmproj-NuExtract3-BF16.gguf"
FILE_NUEXTRACT_BASE="NuExtract3-Q5_K_M.gguf"
FILE_NUEXTRACT_MMPROJ="NuExtract3-Q5_K_M-mmproj-BF16.gguf"
SHA256_NUEXTRACT_BASE="1e6792f3402347785eb54e965255329e96204233b4bbf717c67a99f267736383"
SHA256_NUEXTRACT_MMPROJ="9a506ce43544691f4f56f1533768f43e1887ef69b8cd74b2e7a46c4d9a155a01"

URL_QWEN_BASE="https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/resolve/main/Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf"
URL_QWEN_MMPROJ="https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/resolve/main/mmproj-BF16.gguf"
FILE_QWEN_BASE="Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf"
FILE_QWEN_MMPROJ="Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-BF16.gguf"
SHA256_QWEN_BASE="2512dbc59dfdabfee5e2652d735a7ac54ef65827f6e3211baa4bdfd922e0193b"
SHA256_QWEN_MMPROJ="2a8b818a3b1bfcaa35b736ffd588da1d0c614088651548038a0423f6533fd149"

FORCE_DOWNLOAD="${AUDITPDF_FORCE_DOWNLOAD:-0}"

verify_gguf_integrity() {
    local filepath="$1"
    local expected_sha="$2"
    if [[ ! -s "${filepath}" ]]; then
        return 1
    fi
    local magic
    magic="$(head -c 4 "${filepath}" 2>/dev/null || true)"
    if [[ "${magic}" != "GGUF" ]]; then
        echo "[AVISO] Cabeçalho GGUF inválido em: ${filepath}" >&2
        return 1
    fi
    if [[ -n "${expected_sha}" ]] && command -v sha256sum >/dev/null 2>&1; then
        local actual_sha
        actual_sha="$(sha256sum "${filepath}" | awk '{print tolower($1)}')"
        if [[ "${actual_sha}" != "${expected_sha,,}" ]]; then
            echo "[ERRO] SHA-256 divergente em ${filepath}: esperado ${expected_sha}, obtido ${actual_sha}" >&2
            return 1
        fi
    fi
    return 0
}

download_file() {
    local url="$1"
    local dest="$2"
    local expected_sha="${3:-}"
    mkdir -p "$(dirname "${dest}")"
    if [[ "${FORCE_DOWNLOAD}" != "1" && -f "${dest}" ]]; then
        if verify_gguf_integrity "${dest}" "${expected_sha}"; then
            echo "[OK] Já existe e foi validado (SHA-256/GGUF): ${dest}"
            return 0
        fi
        echo "[AVISO] Arquivo existente corrompido ou incompleto; baixando novamente: ${dest}"
    fi
    echo " -> Baixando $(basename "${dest}")..."
    curl -L -C - --fail --progress-bar -o "${dest}.part" "${url}"
    if ! verify_gguf_integrity "${dest}.part" "${expected_sha}"; then
        echo "[ERRO] Falha na verificação de integridade (SHA-256/GGUF) de ${dest}.part" >&2
        rm -f "${dest}.part"
        exit 1
    fi
    mv -f "${dest}.part" "${dest}"
    echo "[OK] Validado e salvo em: ${dest}"
}

download_nuextract3() {
    download_file "${URL_NUEXTRACT_BASE}" "${MODELS_DIR}/${FILE_NUEXTRACT_BASE}" "${SHA256_NUEXTRACT_BASE}"
    download_file "${URL_NUEXTRACT_MMPROJ}" "${MODELS_DIR}/${FILE_NUEXTRACT_MMPROJ}" "${SHA256_NUEXTRACT_MMPROJ}"
}

download_qwen3_vl() {
    download_file "${URL_QWEN_BASE}" "${MODELS_DIR}/${FILE_QWEN_BASE}" "${SHA256_QWEN_BASE}"
    download_file "${URL_QWEN_MMPROJ}" "${MODELS_DIR}/${FILE_QWEN_MMPROJ}" "${SHA256_QWEN_MMPROJ}"
}

if ! command -v curl >/dev/null 2>&1; then
    echo "[ERRO] curl não encontrado. Instale com: sudo apt-get install curl" >&2
    exit 1
fi

for arg in "$@"; do
    case "${arg}" in
        --force) FORCE_DOWNLOAD="1" ;;
    esac
done

for arg in "$@"; do
    case "${arg}" in
        --nuextract3) download_nuextract3; exit 0 ;;
        --qwen3-vl) download_qwen3_vl; exit 0 ;;
    esac
done

echo "================================================================="
echo " AuditPDF — Download Opcional de Modelos VLM Offline (GGUF)"
echo " Pasta de destino: ${MODELS_DIR}"
echo "================================================================="
echo "  1) NuExtract3 Q5_K_M + Visão (Recomendado — ~3,6 GB)"
echo "  2) Qwen3-VL-4B Q5_K_M + Visão (Alternativo — ~3,5 GB)"
echo "  3) Ambos os modelos (~7,1 GB)"
echo "  0) Cancelar"
echo ""
read -r -p "Escolha uma opção [1]: " choice
choice="${choice:-1}"

case "${choice}" in
    1) download_nuextract3 ;;
    2) download_qwen3_vl ;;
    3) download_nuextract3; download_qwen3_vl ;;
    0) echo "Cancelado."; exit 0 ;;
    *) echo "Opção inválida." >&2; exit 1 ;;
esac

echo ""
echo "[OK] Concluído! Reinicie o AuditPDF ou clique em 'Recarregar Modelos' em Configurações."
