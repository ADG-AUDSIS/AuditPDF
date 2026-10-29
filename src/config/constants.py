"""
Constantes globais, configurações de hardware e metadados institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import shutil
from pathlib import Path
from typing import Optional

# --- Informações Institucionais e da Aplicação ---
APP_NAME = "AuditPDF"
APP_SUBTITLE = "OCR Inteligente e Análise Documental com IA Local"
APP_VERSION = "1.0.0"
INSTITUTION = "Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)"
SECTOR = "Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)"

# --- Limites de Hardware e Recursos do Sistema (SAD v1.0 / RNF03 / RF06) ---
RAM_HARD_LIMIT_MB = 2048        # 2,0 GB teto institucional inegociável
RAM_SOFT_LIMIT_MB = 1500        # Ponto de disparo preventivo de gc.collect()
BATCH_SIZE = 50                 # Fracionamento de documentos volumosos
CHECKPOINT_FREQUENCY = 20       # Gravação em disco a cada 20 páginas processadas
DEFAULT_THUMBNAIL_DPI = 72      # Resolução leve para visualização rápida no grid
HIGH_RES_VIEW_DPI = 150         # Resolução para prancha A4 central
OCR_DPI = 300                   # Resolução padrão de análise de OCR

# --- Diretórios da Aplicação (Resolvidos de forma absoluta para resiliência de CWD) ---
BASE_DIR = Path(__file__).resolve().parent.parent.parent
RESOURCES_DIR = BASE_DIR / "resources"
ICONS_DIR = RESOURCES_DIR / "icons"
BRANDING_DIR = RESOURCES_DIR / "branding"
STYLES_DIR = RESOURCES_DIR / "styles"
FONTS_DIR = RESOURCES_DIR / "fonts"
PACK_CGM_DIR = BASE_DIR / "Pack CGM"
MODELS_DIR = BASE_DIR / "models"

# --- Configurações do OCR Híbrido e VLM Local ---
GLYPHLESS_FONT_PATH = FONTS_DIR / "GlyphLessFont.ttf"
VLM_MODEL_PATH = MODELS_DIR / "4B.gguf"
VLM_MMPROJ_PATH = MODELS_DIR / "4B-mmproj.gguf"
VLM_MIN_FREE_RAM_MB = 5120       # Mínimo de 5 GB livres exigidos para carregar o VLM 4B + mmproj
VLM_CTX = 8192                   # Janela de contexto multimodal para suportar tokens de imagem + saída
ROUTER_BLOCK_CONF = 80.0         # Limiar de confiança média do bloco abaixo do qual o bloco é enviado ao VLM
ROUTER_LOW_WORD_CONF = 60.0      # Limiar de confiança individual de palavra considerada incerta
ROUTER_LOW_WORD_RATIO = 0.15     # Proporção máxima de palavras incertas antes de enviar o bloco ao VLM

# --- Diretórios de Persistência e Execução Local (RNF01 / RNF04) ---
USER_PROFILE_DIR = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "CGM-Rio" / "AuditPDF"
DATA_DIR = USER_PROFILE_DIR / "data"
LOGS_DIR = USER_PROFILE_DIR / "logs"
TEMP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Temp" / "AuditPDF"
CACHE_DIR = TEMP_DIR / "cache"

# Garante a existência dos diretórios locais seguros
for _d in (DATA_DIR, LOGS_DIR, TEMP_DIR, CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "auditpdf_workspace.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
CHECKPOINT_PATH = TEMP_DIR / "checkpoint.json"

# --- Paleta de Cores Oficial CGM-Rio e Design System ---
COLOR_CGM_NAVY = "#293241"
COLOR_CGM_NAVY_HOVER = "#1e2530"
COLOR_CGM_BLUE = "#3d5a80"
COLOR_CGM_LIGHT_BLUE = "#aab9cf"
COLOR_CGM_ORANGE = "#fc814a"
COLOR_CGM_LIGHT_ORANGE = "#ffac81"
COLOR_CGM_GREEN = "#7dcd85"
COLOR_CGM_YELLOW = "#d6c841"
COLOR_BG_MAIN = "#f8fafc"
COLOR_BG_SIDEBAR = "#ffffff"
COLOR_BORDER = "#e2e8f0"
COLOR_BORDER_HOVER = "#cbd5e1"
COLOR_TEXT_MAIN = "#293241"
COLOR_TEXT_MUTED = "#64748b"
COLOR_TEXT_SUBTLE = "#94a3b8"

# --- Catálogo Oficial de Ferramentas ---
TOOLS_CATALOG = {
    "ocr": {
        "id": "ocr",
        "name": "OCR Inteligente (IA Local)",
        "icon": "scan-text",
        "category": "OCR com IA",
        "desc": "Gera PDF pesquisável combinando geometria do Tesseract com reconhecimento visual Qwen3-VL em trechos degradados, manuscritos e carimbos.",
        "btn_label": "Gerar PDF Pesquisável",
    },
    "local-ai": {
        "id": "local-ai",
        "name": "Transcrição com IA",
        "icon": "bot",
        "category": "Análise com IA",
        "desc": "Transcrição multimodal assistida em Markdown de manuscritos, notas fiscais degradadas e despachos via modelo VLM local 100% offline.",
        "btn_label": "Transcrever com IA",
    },
}

TOOL_GROUPS = [
    ("OCR com IA", ["ocr"]),
    ("Análise com IA", ["local-ai"]),
]


def resolve_tesseract_cmd() -> Optional[str]:
    """
    Resolve o caminho absoluto do executável do Tesseract OCR no sistema operacional.
    Verifica na seguinte ordem de precedência:
      a) Variável de ambiente TESSERACT_CMD (se definida e o caminho existir);
      b) shutil.which("tesseract");
      c) C:\\Program Files\\Tesseract-OCR\\tesseract.exe;
      d) C:\\Program Files (x86)\\Tesseract-OCR\\tesseract.exe;
      e) str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "Tesseract-OCR" / "tesseract.exe").
    Retorna o primeiro caminho existente encontrado, ou None.
    """
    env_cmd = os.environ.get("TESSERACT_CMD")
    if env_cmd and os.path.exists(env_cmd):
        return env_cmd

    which_cmd = shutil.which("tesseract")
    if which_cmd and os.path.exists(which_cmd):
        return which_cmd

    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
    ]
    for cand in candidates:
        if os.path.exists(cand):
            return cand

    return None

