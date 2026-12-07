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
Constantes globais, configurações de hardware e metadados institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger("AuditPDF.Constants")

# --- Informações Institucionais e da Aplicação ---
APP_NAME = "AuditPDF"
APP_SUBTITLE = "OCR Inteligente e Análise Documental com IA Local"
APP_VERSION = "1.0.0"
INSTITUTION = "Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)"
SECTOR = "Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)"
BRAND_COLOR_GRAFITE = "#293241"
EXCEL_HEADER_FONT_FAMILY = "Segoe UI"

# --- Limites de Hardware e Recursos do Sistema (Orçamento Adaptativo em Dois Níveis) ---
RAM_HARD_LIMIT_MB = 2048        # Teto de referência para buffers do pipeline (sem pesos VLM)
RAM_SOFT_LIMIT_MB = 1500        # Ponto de disparo preventivo de gc.collect() + store_shrink
SYSTEM_RAM_MAX_USAGE_RATIO = 0.80  # Teto adaptativo global (80% da RAM física com VLM ativo)
VLM_OVERHEAD_RAM_MB = 512       # Overhead estimado de contexto KV e buffers de computação
BATCH_SIZE = 50                 # Fracionamento de documentos volumosos
CHECKPOINT_FREQUENCY = 20       # Gravação em disco a cada 20 páginas processadas
DEFAULT_THUMBNAIL_DPI = 72      # Resolução leve para visualização rápida no grid
HIGH_RES_VIEW_DPI = 150         # Resolução para prancha A4 central
OCR_DPI = 300                   # Resolução padrão de análise de OCR
MAX_RENDER_PIXELS = 25_000_000  # Teto anti-bomb (~75 MB em RGB bruto) por página rasterizada

# --- Diretórios da Aplicação (Suporte transparente a desenvolvimento e executável empacotado PyInstaller) ---
IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else Path(__file__).resolve().parent.parent.parent
)
BUNDLE_DIR = (
    Path(getattr(sys, "_MEIPASS", APP_DIR)).resolve()
    if IS_FROZEN
    else APP_DIR
)
BASE_DIR = APP_DIR
RESOURCES_DIR = (
    (BUNDLE_DIR / "resources")
    if (BUNDLE_DIR / "resources").is_dir()
    else (APP_DIR / "resources")
)
ICONS_DIR = RESOURCES_DIR / "icons"
BRANDING_DIR = RESOURCES_DIR / "branding"
STYLES_DIR = RESOURCES_DIR / "styles"
FONTS_DIR = RESOURCES_DIR / "fonts"
MODELS_DIR = APP_DIR / "models"
BUNDLED_TESSERACT_DIR = (
    (BUNDLE_DIR / "tesseract")
    if (BUNDLE_DIR / "tesseract").is_dir()
    else (APP_DIR / "tesseract")
)

# --- Configurações do OCR Híbrido e VLM Local ---
GLYPHLESS_FONT_PATH = FONTS_DIR / "GlyphLessFont.ttf"
VLM_MIN_FREE_RAM_MB = 5120       # Mínimo de 5 GB livres exigidos para carregar o VLM + mmproj
VLM_CTX = 8192                   # Janela de contexto multimodal para suportar tokens de imagem + saída
VLM_DEFAULT_TEMPERATURE = 0.1
VLM_DEFAULT_THINKING_TEMPERATURE = 0.6
VLM_DEFAULT_TOP_P = 0.9
VLM_DEFAULT_TOP_K = 20
VLM_DEFAULT_MIN_P = 0.05
VLM_DEFAULT_TYPICAL_P = 1.0
VLM_DEFAULT_REPEAT_PENALTY = 1.0
VLM_DEFAULT_PRESENCE_PENALTY = 0.6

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
ROUTER_NUMERIC_WORD_CONF = 80.0  # Limiar individual mínimo para tokens numéricos/monetários longos (>= 4 dígitos)

# --- Diretórios de Persistência e Execução Local (RNF01 / RNF04) ---
def resolve_platform_user_dirs(
    platform_name: Optional[str] = None,
    env: Optional[dict] = None,
    home: Optional[Path] = None,
) -> tuple[Path, Path]:
    """
    Resolve (USER_PROFILE_DIR, TEMP_DIR) conforme o padrão nativo de cada SO:
      - Windows: %APPDATA%\\CGM-Rio\\AuditPDF e %LOCALAPPDATA%\\Temp\\AuditPDF
      - Linux/Unix (XDG): $XDG_DATA_HOME/auditpdf (~/.local/share/auditpdf) e
                          $XDG_CACHE_HOME/auditpdf/tmp (~/.cache/auditpdf/tmp)
    """
    plat = platform_name or sys.platform
    e = env if env is not None else os.environ
    h = home if home is not None else Path.home()

    if plat == "win32":
        profile_dir = Path(e.get("APPDATA") or str(h / "AppData" / "Roaming")) / "CGM-Rio" / "AuditPDF"
        temp_dir = Path(e.get("LOCALAPPDATA") or str(h / "AppData" / "Local")) / "Temp" / "AuditPDF"
    else:
        xdg_data = Path(e.get("XDG_DATA_HOME") or str(h / ".local" / "share"))
        xdg_cache = Path(e.get("XDG_CACHE_HOME") or str(h / ".cache"))
        profile_dir = xdg_data / "auditpdf"
        temp_dir = xdg_cache / "auditpdf" / "tmp"
    return profile_dir, temp_dir


USER_PROFILE_DIR, TEMP_DIR = resolve_platform_user_dirs()
USER_MODELS_DIR = USER_PROFILE_DIR / "models"
DATA_DIR = USER_PROFILE_DIR / "data"
LOGS_DIR = USER_PROFILE_DIR / "logs"
CACHE_DIR = TEMP_DIR / "cache"

def ensure_app_dirs() -> None:
    """Garante a existência dos diretórios locais seguros sob demanda."""
    for _d in (DATA_DIR, LOGS_DIR, TEMP_DIR, CACHE_DIR):
        _d.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "auditpdf_workspace.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
CHECKPOINT_PATH = TEMP_DIR / "checkpoint.json"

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
    "auditner": {
        "id": "auditner",
        "name": "AuditNER & LGPD",
        "icon": "shield-check",
        "category": "Análise Documental",
        "desc": "Validação CPF/CNPJ, detecção de valores monetários e tarjamento digital.",
        "btn_label": "Mapear Entidades e LGPD",
    },
}

SUPPORTED_IMAGE_EXTENSIONS: tuple[str, ...] = (
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"
)


def is_image_file(file_path: Union[str, Path]) -> bool:
    """Retorna True se o caminho possuir extensão de imagem suportada pelo AuditPDF."""
    if not file_path:
        return False
    return Path(file_path).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def get_available_vlm_models() -> list[tuple[str, str]]:
    """
    Retorna dinamicamente os modelos VLM disponíveis em MODELS_DIR (e USER_MODELS_DIR se existir).
    """
    try:
        from src.engines.model_discovery import discover_vlm_models
        found = list(discover_vlm_models(MODELS_DIR))
        seen_names = {Path(rel).name.lower() for _, rel in found}
        try:
            user_dir_distinct = (
                USER_MODELS_DIR.is_dir()
                and USER_MODELS_DIR.resolve() != MODELS_DIR.resolve()
            )
        except OSError:
            user_dir_distinct = False
        if user_dir_distinct:
            for lbl, rel in discover_vlm_models(USER_MODELS_DIR):
                fname = Path(rel).name.lower()
                if fname not in seen_names:
                    found.append((lbl, rel))
                    seen_names.add(fname)
            found.sort(key=lambda item: (0 if "(Sem Visão" not in item[0] else 1, item[0].lower()))
        return found
    except Exception as exc:
        logger.warning("Falha ao descobrir modelos VLM em %s: %s", MODELS_DIR, exc)
        return []


def get_default_vlm_model_path() -> Optional[Path]:
    """Retorna o caminho do primeiro modelo VLM válido descoberto em models/, ou None se vazio."""
    models = get_available_vlm_models()
    if not models:
        return None
    first_rel = models[0][1]
    direct = Path(first_rel)
    if direct.is_file():
        return direct
    cand_base = BASE_DIR / first_rel
    if cand_base.is_file():
        return cand_base
    cand_models = MODELS_DIR / direct.name
    if cand_models.is_file():
        return cand_models
    cand_user = USER_MODELS_DIR / direct.name
    if cand_user.is_file():
        return cand_user
    return cand_base


def resolve_model_path(model_path: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """
    Resolve o caminho absoluto do arquivo GGUF do modelo VLM local.
    Trata caminhos relativos a BASE_DIR ou apenas nomes de arquivo em MODELS_DIR / USER_MODELS_DIR.
    Retorna None quando nenhum modelo for informado e não houver padrão disponível.
    """
    if not model_path or str(model_path).strip() in ("", "."):
        return get_default_vlm_model_path()

    m_path = Path(model_path)
    if m_path.is_file():
        return m_path

    cand_base = BASE_DIR / m_path
    if cand_base.is_file():
        return cand_base

    for search_dir in (MODELS_DIR, USER_MODELS_DIR):
        cand_models = search_dir / m_path.name
        if cand_models.is_file():
            return cand_models
        cand_models_gguf = search_dir / f"{m_path.name}.gguf"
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


def _resolve_tesseract_file(cand: str) -> Optional[str]:
    """Valida se o caminho é um arquivo executável existente ou pasta contendo tesseract."""
    if not cand:
        return None
    if os.path.isfile(cand):
        return cand
    if os.path.isdir(cand):
        exe_names = ("tesseract.exe", "tesseract") if sys.platform == "win32" else ("tesseract", "tesseract.exe")
        for sub in ("", "bin"):
            for exe_name in exe_names:
                exe_cand = os.path.join(cand, sub, exe_name) if sub else os.path.join(cand, exe_name)
                if os.path.isfile(exe_cand):
                    return exe_cand
    return None


def resolve_tesseract_cmd() -> Optional[str]:
    """
    Resolve o caminho absoluto do executável do Tesseract OCR.
    Verifica na seguinte ordem de precedência:
      a) Configuração do usuário em settings.tesseract_cmd_path (se definida e existente);
      b) Variável de ambiente TESSERACT_CMD (se definida e o caminho existir);
      c) Tesseract embutido na distribuição empacotada (BUNDLED_TESSERACT_DIR / APP_DIR/tesseract);
      d) shutil.which("tesseract");
      e) Caminhos padrão do sistema (Windows: Program Files / LOCALAPPDATA; Linux/Unix: /usr/bin, /usr/local/bin).
    Retorna o primeiro executável existente encontrado, ou None.
    """
    try:
        from src.config.settings import settings as _app_settings
        cfg_tess = (getattr(_app_settings, "tesseract_cmd_path", "") or "").strip()
        resolved_cfg = _resolve_tesseract_file(cfg_tess)
        if resolved_cfg:
            return resolved_cfg
    except Exception:
        pass

    env_cmd = (os.environ.get("TESSERACT_CMD") or "").strip()
    resolved_env = _resolve_tesseract_file(env_cmd)
    if resolved_env:
        return resolved_env

    for bundled_dir in (BUNDLED_TESSERACT_DIR, APP_DIR / "tesseract"):
        resolved_bundled = _resolve_tesseract_file(str(bundled_dir))
        if resolved_bundled:
            return resolved_bundled

    which_cmd = shutil.which("tesseract")
    if which_cmd and os.path.isfile(which_cmd):
        return which_cmd

    if sys.platform == "win32":
        candidates = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
        ]
    else:
        candidates = [
            "/usr/bin/tesseract",
            "/usr/local/bin/tesseract",
            "/opt/homebrew/bin/tesseract",
        ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand

    return None


def resolve_tessdata_dir(tesseract_cmd: Optional[str] = None) -> Optional[Path]:
    """
    Resolve o diretório tessdata correspondente ao executável Tesseract ativo,
    priorizando a pasta tessdata vizinha ao binário (essencial para runtime embutido).
    """
    cmd = tesseract_cmd or resolve_tesseract_cmd()
    candidates: list[Path] = []
    if cmd:
        try:
            exe_dir = Path(cmd).resolve().parent
            candidates.append(exe_dir / "tessdata")
            candidates.append(exe_dir.parent / "tessdata")
            candidates.append(exe_dir.parent / "share" / "tessdata")
        except OSError:
            pass
    candidates.extend([
        BUNDLED_TESSERACT_DIR / "tessdata",
        APP_DIR / "tesseract" / "tessdata",
    ])
    if sys.platform != "win32":
        candidates.extend([
            Path("/usr/share/tesseract-ocr/5/tessdata"),
            Path("/usr/share/tesseract-ocr/4.00/tessdata"),
            Path("/usr/share/tessdata"),
        ])
    for td in candidates:
        if td.is_dir() and any(td.glob("*.traineddata")):
            return td
    return None


def configure_tesseract_runtime() -> Optional[str]:
    """
    Sincroniza pytesseract.tesseract_cmd e TESSDATA_PREFIX com o executável Tesseract
    resolvido (garantindo operação zero-config com o runtime embutido e por.traineddata).
    """
    tess_cmd = resolve_tesseract_cmd()
    if not tess_cmd:
        return None
    try:
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = tess_cmd
    except Exception as exc:
        logger.debug("Falha ao configurar pytesseract.tesseract_cmd: %s", exc)

    tessdata_dir = resolve_tessdata_dir(tess_cmd)
    if tessdata_dir is not None:
        current_prefix = (os.environ.get("TESSDATA_PREFIX") or "").strip()
        is_bundled_cmd = False
        try:
            cmd_resolved = Path(tess_cmd).resolve()
            for bdir in (BUNDLED_TESSERACT_DIR, APP_DIR / "tesseract"):
                if bdir.is_dir() and cmd_resolved.is_relative_to(bdir.resolve()):
                    is_bundled_cmd = True
                    break
        except OSError:
            pass
        if is_bundled_cmd or not current_prefix or not Path(current_prefix).is_dir():
            os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)
    return tess_cmd


def resolve_mmproj_path(model_path: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """
    Resolve dinamicamente o projetor multimodal (mmproj) para o modelo especificado.
    Procura no mesmo diretório do modelo (ou em MODELS_DIR) exigindo assinatura GGUF válida.
    Retorna None quando não houver modelo informado e nenhum modelo padrão disponível.
    """
    if not model_path or str(model_path).strip() in ("", "."):
        default_m = get_default_vlm_model_path()
        if not default_m:
            return None
        m_path = default_m
    else:
        m_path = resolve_model_path(model_path) or Path(model_path)

    parent = m_path.parent
    stem = m_path.stem
    if not stem:
        return None

    dirs_to_check = [parent]
    for extra_dir in (MODELS_DIR, USER_MODELS_DIR):
        if extra_dir != parent and extra_dir.is_dir() and extra_dir not in dirs_to_check:
            dirs_to_check.append(extra_dir)

    from src.engines.model_discovery import find_matching_mmproj

    for p_dir in dirs_to_check:
        if not p_dir.is_dir():
            continue
        matched_valid = find_matching_mmproj(m_path, search_dir=p_dir)
        if matched_valid is not None:
            return matched_valid

    target_dir = parent if parent.is_dir() else MODELS_DIR
    return target_dir / f"{stem}-mmproj.gguf"

