#!/usr/bin/env bash
# =============================================================================
# Cria ou remove o atalho do AuditPDF no Menu de Aplicativos Linux (sem sudo)
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
DESKTOP_FILE="${DESKTOP_DIR}/auditpdf.desktop"
ICON_FILE="${ICON_DIR}/auditpdf.svg"

if [[ "${1:-}" == "--uninstall" || "${1:-}" == "-u" ]]; then
    rm -f "${DESKTOP_FILE}" "${ICON_FILE}"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${DESKTOP_DIR}" >/dev/null 2>&1 || true
    echo "[OK] Atalho do AuditPDF removido do menu de aplicativos."
    exit 0
fi

if [[ ! -x "${APP_DIR}/AuditPDF" ]]; then
    echo "[ERRO] Executável '${APP_DIR}/AuditPDF' não encontrado." >&2
    exit 1
fi

mkdir -p "${DESKTOP_DIR}" "${ICON_DIR}"
if [[ -f "${APP_DIR}/_internal/resources/branding/auditpdf_diamond.svg" ]]; then
    cp "${APP_DIR}/_internal/resources/branding/auditpdf_diamond.svg" "${ICON_FILE}"
fi

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=AuditPDF
GenericName=OCR Inteligente e Análise Documental
Comment=OCR híbrido offline, transcrição com IA local e auditoria LGPD (CGM-Rio)
Exec="${APP_DIR}/AuditPDF" %f
Path=${APP_DIR}
Icon=auditpdf
Terminal=false
Categories=Office;Utility;
MimeType=application/pdf;
StartupWMClass=AuditPDF
EOF

chmod +x "${DESKTOP_FILE}"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${DESKTOP_DIR}" >/dev/null 2>&1 || true

echo "[OK] Atalho criado em: ${DESKTOP_FILE}"
echo "     Agora você pode abrir o AuditPDF pelo Menu de Aplicativos."
