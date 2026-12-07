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
# Download opcional de modelos VLM offline (NuExtract3 / Qwen3.5-4B) — Linux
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

URL_QWEN_BASE="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-UD-Q4_K_XL.gguf"
URL_QWEN_MMPROJ="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/mmproj-BF16.gguf"
FILE_QWEN_BASE="Qwen3.5-4B-UD-Q4_K_XL.gguf"
FILE_QWEN_MMPROJ="Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf"
SHA256_QWEN_BASE="b252c5610a42ca82d20fe2a12813e9d069eed89292907e26c783eeb0bc961bc7"
SHA256_QWEN_MMPROJ="302b92d565080b9cc0281186979ae75a7429ec23d14f6f7607a035539b21f3a6"

FORCE_DOWNLOAD="${AUDITPDF_FORCE_DOWNLOAD:-0}"

compute_sha256() {
    local filepath="$1"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "${filepath}" | awk '{print tolower($1)}'
        return 0
    fi
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "${filepath}" | awk '{print tolower($1)}'
        return 0
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 -c 'import hashlib, sys; h=hashlib.sha256(); f=open(sys.argv[1],"rb"); [h.update(c) for c in iter(lambda: f.read(1048576), b"")]; f.close(); print(h.hexdigest().lower())' "${filepath}"
        return 0
    fi
    return 1
}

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
    if [[ -n "${expected_sha}" ]]; then
        local actual_sha
        if ! actual_sha="$(compute_sha256 "${filepath}")" || [[ -z "${actual_sha}" ]]; then
            echo "[ERRO] Nenhuma ferramenta SHA-256 (sha256sum, shasum ou python3) encontrada para validar ${filepath}." >&2
            return 1
        fi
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

download_qwen35() {
    download_file "${URL_QWEN_BASE}" "${MODELS_DIR}/${FILE_QWEN_BASE}" "${SHA256_QWEN_BASE}"
    download_file "${URL_QWEN_MMPROJ}" "${MODELS_DIR}/${FILE_QWEN_MMPROJ}" "${SHA256_QWEN_MMPROJ}"
}

if ! command -v curl >/dev/null 2>&1; then
    echo "[ERRO] curl não encontrado. Instale com: sudo apt-get install curl" >&2
    exit 1
fi

WANT_NUEXTRACT=0
WANT_QWEN=0

for arg in "$@"; do
    case "${arg}" in
        --force) FORCE_DOWNLOAD="1" ;;
        --nuextract3) WANT_NUEXTRACT=1 ;;
        --qwen3.5-4b|--qwen3.5) WANT_QWEN=1 ;;
        -h|--help)
            echo "Uso: $0 [--nuextract3] [--qwen3.5-4b] [--force]"
            exit 0
            ;;
        *)
            echo "[ERRO] Opção desconhecida: ${arg}" >&2
            echo "Uso: $0 [--nuextract3] [--qwen3.5-4b] [--force]" >&2
            exit 1
            ;;
    esac
done

if [[ "${WANT_NUEXTRACT}" == "1" || "${WANT_QWEN}" == "1" ]]; then
    [[ "${WANT_NUEXTRACT}" == "1" ]] && download_nuextract3
    [[ "${WANT_QWEN}" == "1" ]] && download_qwen35
    echo ""
    echo "[OK] Concluído! Reinicie o AuditPDF ou clique em 'Atualizar Pasta models/' em Configurações."
    exit 0
fi

echo "================================================================="
echo " AuditPDF — Download Opcional de Modelos VLM Offline (GGUF)"
echo " Pasta de destino: ${MODELS_DIR}"
echo "================================================================="
echo "  1) NuExtract3 Q5_K_M + Visão (Recomendado p/ Transcrição e Thinking Mode — ~3,6 GB)"
echo "  2) Qwen3.5-4B UD-Q4_K_XL + Visão (Recomendado p/ OCR Inteligente — ~3,4 GB)"
echo "  3) Ambos os modelos (~7,0 GB)"
echo "  0) Cancelar"
echo ""
read -r -p "Escolha uma opção [1]: " choice
choice="${choice:-1}"

case "${choice}" in
    1) download_nuextract3 ;;
    2) download_qwen35 ;;
    3) download_nuextract3; download_qwen35 ;;
    0) echo "Cancelado."; exit 0 ;;
    *) echo "Opção inválida." >&2; exit 1 ;;
esac

echo ""
echo "[OK] Concluído! Reinicie o AuditPDF ou clique em 'Atualizar Pasta models/' em Configurações."
