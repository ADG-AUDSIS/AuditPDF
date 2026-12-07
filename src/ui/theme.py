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
Sistema de Design e Temas Institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Baseado nas diretrizes do DESIGN.md e no Guia de Identidade Visual da CGM-Rio.
"""
import logging
from typing import Any

from PySide6.QtGui import QFontDatabase

from src.config.constants import FONTS_DIR, ICONS_DIR, STYLES_DIR

logger = logging.getLogger("AuditPDF.Theme")

# --- 1. Paleta Oficial CGM-Rio (DESIGN.md - Seção 3.1) ---
PALETA = {
    "amarelo": "#d6c841",
    "verde": "#7dcd85",
    "salmao": "#ffac81",
    "laranja": "#fc814a",
    "azul_claro": "#aab9cf",
    "azul": "#3d5a80",
    "grafite": "#293241",
}

# --- 2. Neutros e Tons Derivados (DESIGN.md - Seção 3.2) ---
NEUTROS_DERIVADOS = {
    "white": "#ffffff",
    "bg_app": "#f4f6f9",
    "bg_sunken": "#eaeef4",
    "border": "#d9e0ea",
    "border_strong": "#aab9cf",
    "text_muted": "#5b6678",
    "text_disabled": "#8a94a6",
    "laranja_hover": "#ed7038",
    "laranja_pressed": "#d9602b",
    "laranja_tint": "#ffe9de",
    "amarelo_tint": "#f6f1c4",
    "verde_tint": "#e3f5e5",
    "azul_tint": "#e4eaf2",
    "grafite_hover": "#364156",
}

# --- 3. Tipografia Institucional (DESIGN.md - Seção 4) ---
TYPOGRAPHY = {
    "font_body": '"Barlow Semi Condensed", "Segoe UI", sans-serif',
    "font_display": '"Hepta Slab", "Georgia", serif',
    "font_mono": '"JetBrains Mono", "Consolas", "Courier New", monospace',
}

# --- 4. Paleta Semântica de Overlays no Visualizador A4 ---
OVERLAY_PALETTE: dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int, int], str]] = {
    "PROCESSO_SEI": ((214, 200, 65, 75), (180, 165, 30, 180), "SEI"),
    "CPF": ((220, 38, 38, 70), (220, 38, 38, 200), "CPF/LGPD"),
    "CNPJ": ((252, 129, 74, 70), (237, 112, 56, 200), "CNPJ"),
    "VALOR_BRL": ((125, 205, 133, 75), (60, 160, 75, 200), "VALOR"),
    "EMAIL": ((170, 185, 207, 80), (61, 90, 128, 200), "E-MAIL"),
    "TELEFONE": ((255, 172, 129, 75), (217, 96, 43, 200), "TEL"),
    "PESSOA_LGPD": ((220, 38, 38, 55), (220, 38, 38, 170), "PESSOA"),
    "DATA": ((61, 90, 128, 50), (61, 90, 128, 150), "DATA"),
    "TARJA_MANUAL": ((41, 50, 65, 115), (252, 129, 74, 230), "MANUAL"),
}
DEFAULT_OVERLAY_STYLE: tuple[tuple[int, int, int, int], tuple[int, int, int, int], str] = (
    (61, 90, 128, 55),
    (61, 90, 128, 160),
    "AUDIT",
)
USER_HIGHLIGHT_STYLE: tuple[tuple[int, int, int, int], tuple[int, int, int, int]] = (
    (214, 200, 65, 110),
    (180, 165, 30, 210),
)

# --- 5. Dicionário Unificado de Tokens QSS (@token@) ---
DESIGN_TOKENS: dict[str, str] = {
    # Superfícies e Fundos
    "@bg-app@": NEUTROS_DERIVADOS["bg_app"],
    "@bg-surface@": NEUTROS_DERIVADOS["white"],
    "@bg-elevated@": "#f1f5f9",
    "@bg-sunken@": NEUTROS_DERIVADOS["bg_sunken"],

    # Mapeamento Semântico Institucional
    "@text-primary@": PALETA["grafite"],
    "@text-secondary@": PALETA["azul"],
    "@text-muted@": "#64748b",
    "@primary@": PALETA["azul"],
    "@primary-hover@": "#334d6d",
    "@primary-pressed@": "#293f59",
    "@primary-soft@": "#eef3f9",
    "@primary-border@": "#c7d5e5",
    "@navy@": PALETA["grafite"],
    "@navy-hover@": "#1e2530",
    "@orange@": PALETA["laranja"],
    "@orange-soft@": "#fff7ed",
    "@border@": NEUTROS_DERIVADOS["border"],
    "@border-subtle@": PALETA["azul_claro"],
    "@border-strong@": NEUTROS_DERIVADOS["border_strong"],
    "@border_strong@": NEUTROS_DERIVADOS["border_strong"],
    "@border-hover@": "#8b9cb5",
    "@success@": PALETA["verde"],
    "@success-soft@": "#f0fbf2",
    "@success-border@": "#b2e7b8",
    "@warning@": PALETA["amarelo"],
    "@warning-soft@": "#fefde8",
    "@warning-border@": "#f3e779",
    "@danger@": "#b42318",
    "@danger-soft@": "#fff1f0",
    "@danger-border@": "#f2c7c4",
    "@danger-hover@": "#ffe2df",

    # Controles e Rolagem
    "@scroll-thumb@": "#cbd5e1",
    "@scroll-thumb-hover@": "#94a3b8",
    "@control-border@": "#7b8aa0",
    "@control-border-hover@": PALETA["azul"],

    # Superfícies Escuras Semânticas e Contraste em Acentos
    "@summary-bg@": PALETA["grafite"],
    "@summary-box-bg@": "rgba(255, 255, 255, 0.06)",
    "@summary-border@": "rgba(255, 255, 255, 0.10)",
    "@summary-value@": "#ffffff",
    "@summary-label@": PALETA["azul_claro"],
    "@toast-bg@": PALETA["grafite"],
    "@toast-text@": "#ffffff",
    "@btn-dark-bg@": PALETA["grafite"],
    "@btn-dark-text@": "#ffffff",
    "@on-primary@": "#ffffff",
    "@on-accent-dark@": PALETA["grafite"],
    "@badge-rec-bg@": PALETA["laranja"],
    "@badge-rec-text@": PALETA["grafite"],
    "@accent-info@": PALETA["azul"],
    "@orange-text@": "#c2410c",
    "@status-running-text@": PALETA["azul"],
    "@status-ok-text@": "#15803d",
    "@status-warn-text@": "#b45309",
    "@danger-text@": "#b91c1c",
    "@danger-icon@": "#e53e3e",
    "@auditner-icon@": "#d97706",
    "@table-border@": "#e2e8f0",
    "@chevron-down-icon@": "@icons-dir@/chevron-down.svg",

    # Tokens da Paleta Institucional CGM-Rio
    "@amarelo@": PALETA["amarelo"],
    "@verde@": PALETA["verde"],
    "@laranja@": PALETA["laranja"],
    "@azul_claro@": PALETA["azul_claro"],
    "@azul@": PALETA["azul"],
    "@grafite@": PALETA["grafite"],
    "@laranja-hover@": NEUTROS_DERIVADOS["laranja_hover"],
    "@laranja_hover@": NEUTROS_DERIVADOS["laranja_hover"],
    "@laranja-pressed@": NEUTROS_DERIVADOS["laranja_pressed"],
    "@laranja_pressed@": NEUTROS_DERIVADOS["laranja_pressed"],
    "@laranja-tint@": NEUTROS_DERIVADOS["laranja_tint"],
    "@azul-tint@": NEUTROS_DERIVADOS["azul_tint"],
    "@radius-card@": "10px",

    # Tipografia Institucional
    "@font_body@": TYPOGRAPHY["font_body"],
    "@font_display@": TYPOGRAPHY["font_display"],
    "@font_mono@": TYPOGRAPHY["font_mono"],
}

DARK_DESIGN_TOKENS: dict[str, str] = dict(DESIGN_TOKENS)
DARK_DESIGN_TOKENS.update({
    "@bg-app@": "#13161c",
    "@bg-surface@": "#1c202a",
    "@bg-elevated@": "#242936",
    "@bg-sunken@": "#0f1117",
    "@text-primary@": "#f1f5f9",
    "@text-secondary@": "#aab9cf",
    "@text-muted@": "#94a3b8",
    "@grafite@": "#f1f5f9",
    "@azul_claro@": "#242936",
    "@azul-tint@": "#1e293b",
    "@laranja-tint@": "#2e1e16",
    "@primary@": "#4a6fa5",
    "@primary-hover@": "#5b81b8",
    "@primary-pressed@": "#3d5a80",
    "@primary-soft@": "#1e293b",
    "@primary-border@": "#334155",
    "@navy@": "#f1f5f9",
    "@navy-hover@": "#cbd5e1",
    "@border@": "#2c3340",
    "@border-strong@": "#475569",
    "@border_strong@": "#475569",
    "@border-subtle@": "#2c3340",
    "@border-hover@": "#3f495c",
    "@success-soft@": "#16281c",
    "@success-border@": "#285033",
    "@warning-soft@": "#282613",
    "@warning-border@": "#665c1e",
    "@danger-soft@": "#2e1817",
    "@danger-border@": "#542120",
    "@danger-hover@": "#451a19",
    "@orange-soft@": "#2e1e16",
    "@orange-text@": "#fdba74",
    "@accent-info@": "#7da2d4",
    "@status-running-text@": "#7da2d4",
    "@status-ok-text@": "#4ade80",
    "@status-warn-text@": "#fbbf24",
    "@danger-text@": "#f87171",
    "@danger-icon@": "#f87171",
    "@auditner-icon@": "#fbbf24",
    "@table-border@": "#2c3340",
    "@chevron-down-icon@": "@icons-dir@/chevron-down-light.svg",
    "@summary-bg@": "#131720",
    "@summary-box-bg@": "#1c2230",
    "@summary-border@": "#2c3548",
    "@summary-value@": "#f1f5f9",
    "@summary-label@": "#aab9cf",
    "@toast-bg@": "#1e2533",
    "@toast-text@": "#ffffff",
    "@btn-dark-bg@": "#3d5a80",
    "@btn-dark-text@": "#ffffff",
    "@on-primary@": "#ffffff",
    "@on-accent-dark@": "#293241",
    "@badge-rec-bg@": PALETA["laranja"],
    "@badge-rec-text@": "#293241",
    "@scroll-thumb@": "#334155",
    "@scroll-thumb-hover@": "#475569",
    "@control-border@": "#475569",
    "@control-border-hover@": "#64748b",
})


_FONTS_CACHE: dict[str, Any] = {}


def load_application_fonts() -> dict[str, Any]:
    """
    Registra as famílias tipográficas institucionais oficiais da CGM-Rio no QFontDatabase.
    Idempotente: evita re-registrar arquivos .ttf em chamadas subsequentes.
    """
    if _FONTS_CACHE:
        return dict(_FONTS_CACHE)

    count = 0
    if FONTS_DIR.exists():
        for font_file in sorted(FONTS_DIR.glob("**/*.ttf")):
            if font_file.name.lower() == "glyphlessfont.ttf":
                continue
            font_id = QFontDatabase.addApplicationFont(str(font_file))
            if font_id != -1:
                count += 1
    else:
        logger.warning(f"Diretório de fontes não encontrado: {FONTS_DIR}")

    all_families = QFontDatabase.families()
    logger.info(f"Tipografia CGM carregada com sucesso: {count} variações registradas.")

    result = {
        "font_body": TYPOGRAPHY["font_body"],
        "font_display": TYPOGRAPHY["font_display"],
        "font_mono": TYPOGRAPHY["font_mono"],
        "body_family": "Barlow Semi Condensed" if "Barlow Semi Condensed" in all_families else "Segoe UI",
        "display_family": "Hepta Slab" if "Hepta Slab" in all_families else "Georgia",
        "mono_family": "JetBrains Mono" if "JetBrains Mono" in all_families else "Consolas",
        "count": count,
        "families": all_families,
    }
    if count > 0:
        _FONTS_CACHE.update(result)
    return result


def get_theme_tokens(theme_name: str | None = None) -> dict[str, str]:
    """Retorna o dicionário de tokens para o tema informado ('light' ou 'dark')."""
    if theme_name is None:
        try:
            from src.config.settings import settings
            theme_name = getattr(settings, "theme", "light")
        except Exception:
            theme_name = "light"
    norm_theme = "dark" if str(theme_name or "").strip().lower() == "dark" else "light"
    return DARK_DESIGN_TOKENS if norm_theme == "dark" else DESIGN_TOKENS


def get_token(token_name: str, theme_name: str | None = None, default: str = "") -> str:
    """Resolve um token '@nome@' ou 'nome' para sua string de cor/valor no tema ativo."""
    key = token_name if token_name.startswith("@") else f"@{token_name}@"
    return get_theme_tokens(theme_name).get(key, default)


_THEME_STYLESHEET_CACHE: dict[tuple[str, int], str] = {}


def get_theme_stylesheet(theme_name: str = "light") -> str:
    """
    Carrega resources/styles/theme.qss e resolve seus tokens de design para valores Qt.
    Suporta temas 'light' e 'dark' com cache por mtime.
    Substitui @icons-dir@ por ICONS_DIR.as_posix() para caminhos compatíveis.
    Retorna a string do stylesheet.
    """
    norm_theme = "dark" if str(theme_name or "").strip().lower() == "dark" else "light"
    qss_path = STYLES_DIR / "theme.qss"
    if qss_path.exists():
        try:
            mtime_ns = int(qss_path.stat().st_mtime_ns)
            cache_key = (norm_theme, mtime_ns)
            if cache_key in _THEME_STYLESHEET_CACHE:
                return _THEME_STYLESHEET_CACHE[cache_key]

            with open(qss_path, encoding="utf-8") as f:
                stylesheet = f.read()

            tokens = DARK_DESIGN_TOKENS if norm_theme == "dark" else DESIGN_TOKENS
            # Ordena por comprimento decrescente para evitar colisão de prefixos em tokens ($border vs $border_strong)
            for token, value in sorted(tokens.items(), key=lambda kv: len(kv[0]), reverse=True):
                stylesheet = stylesheet.replace(token, str(value))

            stylesheet = stylesheet.replace("@icons-dir@", ICONS_DIR.as_posix())
            _THEME_STYLESHEET_CACHE[cache_key] = stylesheet
            return stylesheet
        except Exception as e:
            logger.warning(f"Não foi possível carregar theme.qss: {e}")
    else:
        logger.warning(f"Arquivo de stylesheet QSS não encontrado: {qss_path}")
    return ""


def apply_theme(theme_name: str = "light") -> None:
    """Aplica o stylesheet do tema selecionado dinamicamente na aplicação Qt ativa."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        ss = get_theme_stylesheet(theme_name)
        if ss:
            app.setStyleSheet(ss)
            logger.info(f"Tema visual '{theme_name}' aplicado com sucesso.")
