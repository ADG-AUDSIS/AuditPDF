"""
Sistema de Design e Temas Institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Baseado nas diretrizes do DESIGN.md e no Guia de Identidade Visual da CGM-Rio.
"""
import logging
from pathlib import Path
from typing import Dict, Any

from PySide6.QtGui import QFontDatabase

from src.config.constants import FONTS_DIR, PACK_CGM_DIR, STYLES_DIR, ICONS_DIR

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

# --- 4. Dicionário Completo de Tokens de Substituição (Legado + Novos Tokens) ---
DESIGN_TOKENS: Dict[str, str] = {
    # Paleta Oficial CGM (Legado @brand-...@ e tokens exatos)
    "@brand-yellow@": "#D6C841",
    "@brand-green@": "#7DCD85",
    "@brand-peach@": "#FFAC81",
    "@brand-orange@": "#FC814A",
    "@brand-blue-gray@": "#AAB9CF",
    "@brand-blue@": "#3D5A80",
    "@brand-charcoal@": "#293241",

    # Superfícies e Fundos
    "@bg-app@": NEUTROS_DERIVADOS["bg_app"],
    "@bg-surface@": "#ffffff",
    "@bg_surface@": "#ffffff",
    "@surface@": "#ffffff",
    "@bg-elevated@": "#f1f5f9",
    "@bg_elevated@": "#f1f5f9",

    # Mapeamento Semântico Institucional
    "@text-primary@": "#293241",
    "$text_primary": "#293241",
    "@text-secondary@": "#3D5A80",
    "$text_secondary": "#3D5A80",
    "@text-muted@": "#64748b",
    "@primary@": "#3D5A80",
    "@primary-hover@": "#334d6d",
    "@primary-pressed@": "#293f59",
    "@primary-soft@": "#eef3f9",
    "@primary-border@": "#c7d5e5",
    "@navy@": "#293241",
    "@navy-hover@": "#1e2530",
    "@orange@": "#FC814A",
    "@orange-soft@": "#fff7ed",
    "@border-subtle@": "#aab9cf",
    "@border_subtle@": "#aab9cf",
    "@border-hover@": "#8b9cb5",
    "@border_hover@": "#8b9cb5",
    "@success@": "#7DCD85",
    "@success-soft@": "#f0fbf2",
    "@success-border@": "#b2e7b8",
    "@warning@": "#D6C841",
    "@warning-soft@": "#fefde8",
    "@warning-border@": "#f3e779",
    "@danger@": "#b42318",
    "@danger-soft@": "#fff1f0",
    "@danger-border@": "#f2c7c4",
    "@danger-hover@": "#ffe2df",
    "@focus-ring@": "#3D5A80",

    # Controles e Rolagem
    "@scroll-thumb@": "#cbd5e1",
    "@scroll-thumb-hover@": "#94a3b8",
    "@control-border@": "#7b8aa0",
    "@control-border-hover@": "#3d5a80",

    # Superfícies Escuras Semânticas e Contraste em Acentos
    "@summary-bg@": "#293241",
    "@summary-box-bg@": "rgba(255, 255, 255, 0.06)",
    "@summary-border@": "rgba(255, 255, 255, 0.10)",
    "@summary-value@": "#ffffff",
    "@summary-label@": "#aab9cf",
    "@toast-bg@": "#293241",
    "@btn-dark-bg@": "#293241",
    "@btn-dark-text@": "#ffffff",
    "@on-accent-dark@": "#293241",
    "@orange-text@": "#c2410c",
    "@status-ok-text@": "#15803d",
    "@status-warn-text@": "#b45309",
    "@danger-text@": "#b91c1c",
    "@chevron-down-icon@": "@icons-dir@/chevron-down.svg",

    # Novos tokens do DESIGN.md com sintaxe @token@
    "@amarelo@": PALETA["amarelo"],
    "@verde@": PALETA["verde"],
    "@salmao@": PALETA["salmao"],
    "@laranja@": PALETA["laranja"],
    "@azul_claro@": PALETA["azul_claro"],
    "@azul-claro@": PALETA["azul_claro"],
    "@azul@": PALETA["azul"],
    "@grafite@": PALETA["grafite"],

    "@white@": NEUTROS_DERIVADOS["white"],
    "@bg_app@": NEUTROS_DERIVADOS["bg_app"],
    "@bg_sunken@": NEUTROS_DERIVADOS["bg_sunken"],
    "@bg-sunken@": NEUTROS_DERIVADOS["bg_sunken"],
    "@border@": NEUTROS_DERIVADOS["border"],
    "@border_strong@": NEUTROS_DERIVADOS["border_strong"],
    "@border-strong@": NEUTROS_DERIVADOS["border_strong"],
    "@text_muted@": NEUTROS_DERIVADOS["text_muted"],
    "@text_disabled@": NEUTROS_DERIVADOS["text_disabled"],
    "@laranja_hover@": NEUTROS_DERIVADOS["laranja_hover"],
    "@laranja-hover@": NEUTROS_DERIVADOS["laranja_hover"],
    "@laranja_pressed@": NEUTROS_DERIVADOS["laranja_pressed"],
    "@laranja-pressed@": NEUTROS_DERIVADOS["laranja_pressed"],
    "@laranja_tint@": NEUTROS_DERIVADOS["laranja_tint"],
    "@laranja-tint@": NEUTROS_DERIVADOS["laranja_tint"],
    "@amarelo_tint@": NEUTROS_DERIVADOS["amarelo_tint"],
    "@amarelo-tint@": NEUTROS_DERIVADOS["amarelo_tint"],
    "@verde_tint@": NEUTROS_DERIVADOS["verde_tint"],
    "@verde-tint@": NEUTROS_DERIVADOS["verde_tint"],
    "@azul_tint@": NEUTROS_DERIVADOS["azul_tint"],
    "@azul-tint@": NEUTROS_DERIVADOS["azul_tint"],
    "@grafite_hover@": NEUTROS_DERIVADOS["grafite_hover"],
    "@radius-card@": "10px",
    "@radius-md@": "10px",
    "@radius-sm@": "6px",

    "@font_body@": TYPOGRAPHY["font_body"],
    "@font_display@": TYPOGRAPHY["font_display"],
    "@font_mono@": TYPOGRAPHY["font_mono"],

    # Variações $token para templates no estilo DESIGN.md seção 11
    "$amarelo": PALETA["amarelo"],
    "$verde": PALETA["verde"],
    "$salmao": PALETA["salmao"],
    "$laranja": PALETA["laranja"],
    "$azul_claro": PALETA["azul_claro"],
    "$azul": PALETA["azul"],
    "$grafite": PALETA["grafite"],
    "$white": NEUTROS_DERIVADOS["white"],
    "$bg_app": NEUTROS_DERIVADOS["bg_app"],
    "$bg_sunken": NEUTROS_DERIVADOS["bg_sunken"],
    "$border": NEUTROS_DERIVADOS["border"],
    "$border_strong": NEUTROS_DERIVADOS["border_strong"],
    "$text_muted": NEUTROS_DERIVADOS["text_muted"],
    "$text_disabled": NEUTROS_DERIVADOS["text_disabled"],
    "$laranja_hover": NEUTROS_DERIVADOS["laranja_hover"],
    "$laranja_pressed": NEUTROS_DERIVADOS["laranja_pressed"],
    "$laranja_tint": NEUTROS_DERIVADOS["laranja_tint"],
    "$amarelo_tint": NEUTROS_DERIVADOS["amarelo_tint"],
    "$verde_tint": NEUTROS_DERIVADOS["verde_tint"],
    "$azul_tint": NEUTROS_DERIVADOS["azul_tint"],
    "$grafite_hover": NEUTROS_DERIVADOS["grafite_hover"],
    "$surface": NEUTROS_DERIVADOS["white"],
    "$text": PALETA["grafite"],
    "$rail_bg": PALETA["grafite"],
}

THEME_TOKENS = DESIGN_TOKENS

DARK_DESIGN_TOKENS: Dict[str, str] = dict(DESIGN_TOKENS)
DARK_DESIGN_TOKENS.update({
    "@bg-app@": "#13161c",
    "@bg_app@": "#13161c",
    "$bg_app": "#13161c",
    "@bg-surface@": "#1c202a",
    "@bg_surface@": "#1c202a",
    "$surface": "#1c202a",
    "@surface@": "#1c202a",
    "@bg-elevated@": "#242936",
    "@bg_elevated@": "#242936",
    "@bg_sunken@": "#0f1117",
    "@bg-sunken@": "#0f1117",
    "$bg_sunken": "#0f1117",
    "@white@": "#1c202a",
    "$white": "#1c202a",
    "@text-primary@": "#f1f5f9",
    "@text-secondary@": "#aab9cf",
    "@text-muted@": "#94a3b8",
    "$text_primary": "#f1f5f9",
    "$text_secondary": "#aab9cf",
    "$text_muted": "#94a3b8",
    "$text": "#f1f5f9",
    "@grafite@": "#f1f5f9",
    "@grafite_hover@": "#e2e8f0",
    "$grafite": "#f1f5f9",
    "$grafite_hover": "#e2e8f0",
    "@azul_claro@": "#242936",
    "@azul-claro@": "#242936",
    "$azul_claro": "#242936",
    "@azul-tint@": "#1e293b",
    "@azul_tint@": "#1e293b",
    "$azul_tint": "#1e293b",
    "@laranja-tint@": "#2e1e16",
    "@laranja_tint@": "#2e1e16",
    "$laranja_tint": "#2e1e16",
    "@primary@": "#4a6fa5",
    "@primary-hover@": "#5b81b8",
    "@primary-pressed@": "#3d5a80",
    "@primary-soft@": "#1e293b",
    "@primary-border@": "#334155",
    "@navy@": "#f1f5f9",
    "@navy-hover@": "#cbd5e1",
    "@border@": "#2c3340",
    "$border": "#2c3340",
    "@border-strong@": "#475569",
    "@border_strong@": "#475569",
    "$border_strong": "#475569",
    "@border-subtle@": "#2c3340",
    "@border_subtle@": "#2c3340",
    "@border-hover@": "#3f495c",
    "@border_hover@": "#3f495c",
    "$rail_bg": "#1e222b",
    "@success-soft@": "#16281c",
    "@success-border@": "#285033",
    "@warning-soft@": "#282613",
    "@warning-border@": "#665c1e",
    "@danger-soft@": "#2e1817",
    "@danger-border@": "#542120",
    "@danger-hover@": "#451a19",
    "@orange-soft@": "#2e1e16",
    "@orange-text@": "#fdba74",
    "@status-ok-text@": "#4ade80",
    "@status-warn-text@": "#fbbf24",
    "@danger-text@": "#f87171",
    "@chevron-down-icon@": "@icons-dir@/chevron-down-light.svg",
    "@summary-bg@": "#131720",
    "@summary-box-bg@": "#1c2230",
    "@summary-border@": "#2c3548",
    "@summary-value@": "#f1f5f9",
    "@summary-label@": "#aab9cf",
    "@toast-bg@": "#1e2533",
    "@btn-dark-bg@": "#3d5a80",
    "@btn-dark-text@": "#ffffff",
    "@on-accent-dark@": "#293241",
    "@scroll-thumb@": "#334155",
    "@scroll-thumb-hover@": "#475569",
    "@control-border@": "#475569",
    "@control-border-hover@": "#64748b",
})


def load_application_fonts() -> Dict[str, Any]:
    """
    Registra as famílias tipográficas institucionais oficiais da CGM-Rio no QFontDatabase.
    Usa QFontDatabase.addApplicationFont para carregar todos os .ttf em FONTS_DIR (exceto GlyphLessFont.ttf).
    Se nenhum carregar, tenta em PACK_CGM_DIR / 'fontes'.
    Confirma com QFontDatabase.families().
    Retorna dicionário com os nomes das famílias e fallbacks.
    """
    count = 0
    if FONTS_DIR.exists():
        for font_file in sorted(FONTS_DIR.glob("**/*.ttf")):
            if font_file.name.lower() == "glyphlessfont.ttf":
                continue
            font_id = QFontDatabase.addApplicationFont(str(font_file))
            if font_id != -1:
                count += 1

    # Fallback para pasta externa legada caso nenhuma fonte de interface seja encontrada em FONTS_DIR
    if count == 0:
        font_root = PACK_CGM_DIR / "fontes"
        if font_root.exists():
            for font_file in sorted(font_root.glob("**/*.ttf")):
                font_id = QFontDatabase.addApplicationFont(str(font_file))
                if font_id != -1:
                    count += 1
        else:
            logger.warning(f"Diretório de fontes não encontrado: {FONTS_DIR} nem {font_root}")

    all_families = QFontDatabase.families()
    logger.info(f"Tipografia CGM carregada com sucesso: {count} variações registradas.")

    return {
        "font_body": TYPOGRAPHY["font_body"],
        "font_display": TYPOGRAPHY["font_display"],
        "font_mono": TYPOGRAPHY["font_mono"],
        "body_family": "Barlow Semi Condensed" if "Barlow Semi Condensed" in all_families else "Segoe UI",
        "display_family": "Hepta Slab" if "Hepta Slab" in all_families else "Georgia",
        "mono_family": "JetBrains Mono" if "JetBrains Mono" in all_families else "Consolas",
        "count": count,
        "families": all_families,
    }


def get_theme_stylesheet(theme_name: str = "light") -> str:
    """
    Carrega resources/styles/theme.qss e resolve seus tokens de design para valores Qt.
    Suporta temas 'light' e 'dark'.
    Substitui @icons-dir@ por ICONS_DIR.as_posix() para caminhos compatíveis.
    Retorna a string do stylesheet.
    """
    qss_path = STYLES_DIR / "theme.qss"
    if qss_path.exists():
        try:
            with open(qss_path, "r", encoding="utf-8") as f:
                stylesheet = f.read()

            tokens = DARK_DESIGN_TOKENS if theme_name == "dark" else DESIGN_TOKENS
            # Ordena por comprimento decrescente para evitar colisão de prefixos em tokens ($border vs $border_strong)
            for token, value in sorted(tokens.items(), key=lambda kv: len(kv[0]), reverse=True):
                stylesheet = stylesheet.replace(token, str(value))

            stylesheet = stylesheet.replace("@icons-dir@", ICONS_DIR.as_posix())
            return stylesheet
        except Exception as e:
            logger.warning(f"Não foi possível carregar theme.qss: {e}")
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
