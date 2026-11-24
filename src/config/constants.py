"""
Constantes globais, configurações de hardware e metadados institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import shutil
from pathlib import Path
from typing import Optional, Union, List, Tuple

# --- Informações Institucionais e da Aplicação ---
APP_NAME = "AuditPDF"
APP_SUBTITLE = "OCR Inteligente e Análise Documental com IA Local"
APP_VERSION = "1.0.0"
INSTITUTION = "Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)"
SECTOR = "Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)"

# --- Limites de Hardware e Recursos do Sistema (Orçamento Adaptativo em Dois Níveis) ---
RAM_HARD_LIMIT_MB = 2048        # Teto de referência para buffers do pipeline (sem pesos VLM)
RAM_SOFT_LIMIT_MB = 1500        # Ponto de disparo preventivo de gc.collect() + store_shrink
PIPELINE_RAM_SOFT_LIMIT_MB = 1500
PIPELINE_RAM_HARD_LIMIT_MB = 2048
SYSTEM_RAM_MAX_USAGE_RATIO = 0.80  # Teto adaptativo global (80% da RAM física com VLM ativo)
VLM_OVERHEAD_RAM_MB = 512       # Overhead estimado de contexto KV e buffers de computação
BATCH_SIZE = 50                 # Fracionamento de documentos volumosos
CHECKPOINT_FREQUENCY = 20       # Gravação em disco a cada 20 páginas processadas
DEFAULT_THUMBNAIL_DPI = 72      # Resolução leve para visualização rápida no grid
HIGH_RES_VIEW_DPI = 150         # Resolução para prancha A4 central
OCR_DPI = 300                   # Resolução padrão de análise de OCR
MAX_RENDER_PIXELS = 25_000_000  # Teto anti-bomb (~75 MB em RGB bruto) por página rasterizada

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
VLM_MODEL_PATH: Optional[Path] = None  # Resolvido dinamicamente via Auto-Discovery ao final do módulo
VLM_MMPROJ_PATH: Optional[Path] = None
VLM_MIN_FREE_RAM_MB = 5120       # Mínimo de 5 GB livres exigidos para carregar o VLM + mmproj
VLM_CTX = 8192                   # Janela de contexto multimodal para suportar tokens de imagem + saída

# --- Parâmetros de Orçamento Adaptativo de GPU/VRAM (Universal Multi-Vendor) ---
VLM_MIN_REAL_MODEL_MB = 10.0     # Abaixo disso trata-se de placeholder sintético de teste
VLM_GPU_KV_BASE_MB = 650.0       # Estimativa de KV cache + compute buffer para janela de referência (VLM_CTX)
VLM_GPU_KV_MIN_MB = 350.0        # Piso mínimo de reserva para compute buffers da GPU
VLM_GPU_SAFETY_MARGIN_MB = 400.0 # Folga de segurança para driver gráfico / compositor do SO
VLM_GPU_MMPROJ_OVERHEAD_RATIO = 1.15  # Fator de overhead para tensores do projetor visual na VRAM
VLM_GPU_MIN_USABLE_VRAM_MB = 512.0    # VRAM útil mínima para justificar offload parcial
VLM_GPU_FALLBACK_LAYER_ESTIMATE = 32  # Estimativa padrão quando o GGUF não informa block_count
VLM_GPU_MIN_PARTIAL_LAYERS = 4        # Mínimo de camadas em offload parcial
VLM_GPU_STEP_DOWN_RATIOS = (0.65, 0.35)  # Degraus proporcionais em fallback progressivo por OOM
KNOWN_GPU_BACKENDS = ("vulkan", "cuda", "rocm", "metal", "sycl", "opencl")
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
        "name": "OCR Inteligente Híbrido",
        "icon": "scan-text",
        "category": "OCR com IA",
        "desc": "Gera PDF pesquisável combinando geometria do Tesseract com reconhecimento visual do VLM em trechos degradados, manuscritos e carimbos.",
        "btn_label": "Gerar PDF Pesquisável",
    },
    "local-ai": {
        "id": "local-ai",
        "name": "Transcrição com IA",
        "icon": "bot",
        "category": "Análise com IA",
        "desc": "Transcrição multimodal assistida em Markdown de manuscritos, notas fiscais degradadas e despachos via VLM, 100% offline.",
        "btn_label": "Transcrever com IA",
    },
    "tables": {
        "id": "tables",
        "name": "Extrair Tabelas",
        "icon": "table",
        "category": "Análise Documental",
        "desc": "Detecção morfológica Lattice/Stream com valores em float IEEE-754 e fórmula =SOMA().",
        "btn_label": "Extrair Tabelas para Excel",
    },
    "auditner": {
        "id": "auditner",
        "name": "AuditNER & LGPD",
        "icon": "shield-check",
        "category": "Análise Documental",
        "desc": "Validação CPF/CNPJ, detecção de valores monetários e tarjamento digital.",
        "btn_label": "Mapear Entidades e LGPD",
    },
}

TOOL_GROUPS = [
    ("OCR com IA", ["ocr"]),
    ("Análise com IA", ["local-ai"]),
    ("Análise Documental", ["tables", "auditner"]),
]

AVAILABLE_VLM_MODELS: List[Tuple[str, str]] = []

SUPPORTED_IMAGE_EXTENSIONS: Tuple[str, ...] = (
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"
)


def is_image_file(file_path: Union[str, Path]) -> bool:
    """Retorna True se o caminho possuir extensão de imagem suportada pelo AuditPDF."""
    if not file_path:
        return False
    return Path(file_path).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def get_available_vlm_models() -> List[Tuple[str, str]]:
    """Retorna dinamicamente os modelos VLM disponíveis na pasta models/ (Auto-Discovery)."""
    try:
        from src.engines.model_discovery import discover_vlm_models
        return discover_vlm_models(MODELS_DIR)
    except Exception:
        return []


def get_default_vlm_model_path() -> Optional[Path]:
    """Retorna o caminho do primeiro modelo VLM válido descoberto em models/, ou None se vazio."""
    models = get_available_vlm_models()
    if not models:
        return None
    first_rel = models[0][1]
    cand_base = BASE_DIR / first_rel
    if cand_base.is_file():
        return cand_base
    cand_models = MODELS_DIR / Path(first_rel).name
    if cand_models.is_file():
        return cand_models
    return cand_base


def resolve_model_path(model_path: Optional[Union[str, Path]] = None) -> Path:
    """
    Resolve o caminho absoluto do arquivo GGUF do modelo VLM local.
    Trata caminhos relativos a BASE_DIR ou apenas nomes de arquivo em MODELS_DIR.
    """
    if not model_path:
        return get_default_vlm_model_path() or Path("")

    m_path = Path(model_path)
    if m_path.is_file():
        return m_path

    cand_base = BASE_DIR / m_path
    if cand_base.is_file():
        return cand_base

    cand_models = MODELS_DIR / m_path.name
    if cand_models.is_file():
        return cand_models

    cand_models_gguf = MODELS_DIR / f"{m_path.name}.gguf"
    if cand_models_gguf.is_file():
        return cand_models_gguf

    return m_path


def get_model_display_name(model_path: Optional[Union[str, Path]] = None) -> str:
    """Retorna o nome real do modelo VLM para exibição na interface."""
    resolved = resolve_model_path(model_path)
    if resolved and str(resolved) not in ("", ".") and resolved.stem:
        return resolved.stem
    if model_path:
        stem = Path(str(model_path)).stem.strip()
        if stem:
            return stem
    return "VLM Local"


def resolve_tesseract_cmd() -> Optional[str]:
    """
    Resolve o caminho absoluto do executável do Tesseract OCR no sistema operacional.
    Verifica na seguinte ordem de precedência:
      a) Configuração do usuário em settings.tesseract_cmd_path (se definida e existente);
      b) Variável de ambiente TESSERACT_CMD (se definida e o caminho existir);
      c) shutil.which("tesseract");
      d) C:\\Program Files\\Tesseract-OCR\\tesseract.exe;
      e) C:\\Program Files (x86)\\Tesseract-OCR\\tesseract.exe;
      f) str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "Tesseract-OCR" / "tesseract.exe").
    Retorna o primeiro caminho existente encontrado, ou None.
    """
    try:
        from src.config.settings import settings as _app_settings
        cfg_tess = (getattr(_app_settings, "tesseract_cmd_path", "") or "").strip()
        if cfg_tess and os.path.exists(cfg_tess):
            return cfg_tess
    except Exception:
        pass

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


def resolve_mmproj_path(model_path: Optional[Union[str, Path]] = None) -> Path:
    """
    Resolve dinamicamente o projetor multimodal (mmproj) para o modelo especificado.
    Procura no mesmo diretório do modelo (ou em MODELS_DIR):
      1. {stem}-mmproj-BF16.gguf / {stem}-mmproj.gguf / {stem}.mmproj.gguf / mmproj-{stem}.gguf
      2. {stem}*mmproj*.gguf / mmproj*{stem}*.gguf
      3. {prefix}*-mmproj*.gguf / mmproj*{prefix}*.gguf
      4. Caminho esperado ({parent}/{stem}-mmproj.gguf) caso ausente
    """
    if not model_path:
        default_m = get_default_vlm_model_path()
        if not default_m:
            return Path("")
        m_path = default_m
    else:
        m_path = Path(model_path)

    # Se o caminho for relativo ou apenas o nome do arquivo, procura em BASE_DIR ou MODELS_DIR
    if not m_path.is_file():
        if (BASE_DIR / m_path).is_file():
            m_path = BASE_DIR / m_path
        elif (MODELS_DIR / m_path.name).is_file():
            m_path = MODELS_DIR / m_path.name
        elif (MODELS_DIR / f"{m_path.name}.gguf").is_file():
            m_path = MODELS_DIR / f"{m_path.name}.gguf"

    parent = m_path.parent
    stem = m_path.stem
    if not stem:
        return Path("")

    dirs_to_check = [parent]
    if parent != MODELS_DIR and MODELS_DIR.is_dir():
        dirs_to_check.append(MODELS_DIR)

    import glob as _glob
    from src.engines.model_discovery import find_matching_mmproj

    for p_dir in dirs_to_check:
        if not p_dir.is_dir():
            continue
        # 1. Fonte única de verdade com validação GGUF em model_discovery
        matched_valid = find_matching_mmproj(m_path, search_dir=p_dir)
        if matched_valid is not None:
            return matched_valid

        # 2. Fallback por existência de arquivo (para stubs de teste sem header GGUF binário)
        for cand in (
            p_dir / f"{stem}-mmproj-BF16.gguf",
            p_dir / f"{stem}-mmproj-F16.gguf",
            p_dir / f"{stem}-mmproj.gguf",
            p_dir / f"{stem}.mmproj.gguf",
            p_dir / f"mmproj-{stem}.gguf",
        ):
            if cand.is_file():
                return cand

        escaped_stem = _glob.escape(stem)
        try:
            for pattern in (f"{escaped_stem}*mmproj*.gguf", f"mmproj*{escaped_stem}*.gguf"):
                matched = sorted(p_dir.glob(pattern))
                if matched and matched[0].is_file():
                    return matched[0]
            base_prefix = stem.split("-")[0]
            if base_prefix and len(base_prefix) >= 2 and base_prefix != stem:
                escaped_prefix = _glob.escape(base_prefix)
                for pattern in (f"{escaped_prefix}*-mmproj*.gguf", f"mmproj*{escaped_prefix}*.gguf"):
                    matched_prefix = sorted(p_dir.glob(pattern))
                    if matched_prefix and matched_prefix[0].is_file():
                        return matched_prefix[0]
        except Exception:
            pass

    # 3. Retorna o caminho esperado para o modelo específico caso não encontrado
    target_dir = parent if parent.is_dir() else MODELS_DIR
    return target_dir / f"{stem}-mmproj.gguf"


VLM_MODEL_PATH = get_default_vlm_model_path()
VLM_MMPROJ_PATH = resolve_mmproj_path(VLM_MODEL_PATH) if VLM_MODEL_PATH else None

