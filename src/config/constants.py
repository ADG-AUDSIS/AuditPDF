"""
Constantes globais, configurações de hardware e metadados institucionais do AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
from pathlib import Path

# --- Informações Institucionais e da Aplicação ---
APP_NAME = "AuditPDF"
APP_SUBTITLE = "Solução Unificada de Manipulação e Inteligência em PDF"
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

# --- Diretórios da Aplicação (Resolvidos de forma absoluta para resiliência de CWD) ---
BASE_DIR = Path(__file__).resolve().parent.parent.parent
RESOURCES_DIR = BASE_DIR / "resources"
ICONS_DIR = RESOURCES_DIR / "icons"
BRANDING_DIR = RESOURCES_DIR / "branding"
STYLES_DIR = RESOURCES_DIR / "styles"
PACK_CGM_DIR = BASE_DIR / "Pack CGM"
MODELS_DIR = BASE_DIR / "models"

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

# --- Catálogo Oficial das 14 Ferramentas (Conforme Wireframes e SAD v1.0) ---
TOOLS_CATALOG = {
    # 1. Grupo: Recomendado
    "ocr": {
        "id": "ocr",
        "name": "Processamento de OCR",
        "icon": "scan-text",
        "category": "Recomendado",
        "desc": "Realiza o reconhecimento óptico de caracteres (OCR) para tornar o texto pesquisável e converte para PDF/A para preservação digital.",
        "btn_label": "Processar OCR",
    },
    "tables": {
        "id": "tables",
        "name": "Extrair Tabelas",
        "icon": "table",
        "category": "Recomendado",
        "desc": "Identifica automaticamente tabelas em documentos PDF e as extrai para planilhas Excel (.xlsx) calculáveis (=SOMA).",
        "btn_label": "Extrair para Excel",
    },
    "auditner": {
        "id": "auditner",
        "name": "AuditNER & LGPD",
        "icon": "file-search",
        "category": "Recomendado",
        "desc": "Localização automatizada de CPFs e CNPJs validados pelo Módulo 11 da Receita Federal, datas e valores monetários com realce visual.",
        "btn_label": "Inspecionar Entidades",
    },
    "local-ai": {
        "id": "local-ai",
        "name": "IA Local Especialista",
        "icon": "bot",
        "category": "Recomendado",
        "desc": "Transcrição multimodal assistida de manuscritos, notas fiscais degradadas e carimbos via modelo VLM local 100% offline.",
        "btn_label": "Transcrever com IA",
    },

    # 2. Grupo: Edição de Documentos
    "merge": {
        "id": "merge",
        "name": "Juntar PDFs",
        "icon": "combine",
        "category": "Edição de Documentos",
        "desc": "Combine múltiplos arquivos PDF ou imagens em um único documento contínuo e organizado.",
        "btn_label": "Unir Documentos",
    },
    "compare": {
        "id": "compare",
        "name": "Comparar",
        "icon": "git-compare",
        "category": "Edição de Documentos",
        "desc": "Compare duas versões de um documento PDF para identificar alterações de texto, valores ou elementos visuais lado a lado.",
        "btn_label": "Comparar Versões",
    },
    "compress": {
        "id": "compress",
        "name": "Comprimir",
        "icon": "minimize",
        "category": "Edição de Documentos",
        "desc": "Reduza o tamanho do arquivo PDF mantendo a qualidade visual ideal para armazenamento ou anexos no SEI-Rio.",
        "btn_label": "Comprimir PDF",
    },
    "convert": {
        "id": "convert",
        "name": "Converter",
        "icon": "arrow-right-left",
        "category": "Edição de Documentos",
        "desc": "Converta arquivos PDF para formatos editáveis (Word .docx, Texto puro) ou imagens em PDF padronizado.",
        "btn_label": "Converter Arquivo",
    },

    # 3. Grupo: Edição de PDF
    "crop": {
        "id": "crop",
        "name": "Recortar",
        "icon": "crop",
        "category": "Edição de PDF",
        "desc": "Ajuste e recorte as margens de páginas do PDF para eliminar bordas brancas excessivas ou enquadrar o conteúdo útil.",
        "btn_label": "Aplicar Recorte",
    },
    "rotate": {
        "id": "rotate",
        "name": "Girar",
        "icon": "rotate-cw",
        "category": "Edição de PDF",
        "desc": "Rotacione páginas individuais ou em lote para a orientação correta de leitura (retrato ou paisagem).",
        "btn_label": "Girar Páginas",
    },
    "split": {
        "id": "split",
        "name": "Dividir",
        "icon": "split-square-horizontal",
        "category": "Edição de PDF",
        "desc": "Separe autos ou processos extensos em volumes menores por intervalo de folhas, tamanho em MB ou marcadores.",
        "btn_label": "Dividir Volume",
    },
    "redact": {
        "id": "redact",
        "name": "Tarja LGPD",
        "icon": "shield-alert",
        "category": "Edição de PDF",
        "desc": "Aplique tarjamento definitivo (redaction) na camada visual e na camada de OCR para conformidade estrita com a LGPD e LAI.",
        "btn_label": "Aplicar Tarja Definitiva",
    },
    "remove-pages": {
        "id": "remove-pages",
        "name": "Remover Páginas",
        "icon": "file-minus",
        "category": "Edição de PDF",
        "desc": "Exclua páginas específicas, páginas em branco detectadas ou anexos desnecessários mantendo a integridade do restante.",
        "btn_label": "Remover Folhas",
    },
    "visual-adjust": {
        "id": "visual-adjust",
        "name": "Ajuste Visual",
        "icon": "sliders",
        "category": "Edição de PDF",
        "desc": "Otimize a qualidade visual de digitalizações antigas com correção de inclinação (auto-deskew), nitidez e binarização adaptativa.",
        "btn_label": "Otimizar Visualmente",
    },
}

TOOL_GROUPS = [
    ("Recomendado", ["ocr", "tables", "auditner", "local-ai"]),
    ("Edição de Documentos", ["merge", "compare", "compress", "convert"]),
    ("Edição de PDF", ["crop", "rotate", "split", "redact", "remove-pages", "visual-adjust"])
]
