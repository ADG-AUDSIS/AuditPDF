"""
Módulo de Descoberta Automática de Modelos VLM Locais (Auto-Discovery).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Detecta modelos GGUF e projetores multimodais (mmproj) adicionados à pasta models/.
"""
import os
import logging
from pathlib import Path
from typing import List, Tuple, Dict, Optional, Any

from src.config.constants import MODELS_DIR

logger = logging.getLogger("AuditPDF.ModelDiscovery")

GGUF_MAGIC = b"GGUF"


def is_valid_gguf(file_path: Path) -> bool:
    """Verifica se o arquivo existe e possui o cabeçalho binário oficial GGUF."""
    try:
        if not file_path.is_file() or file_path.stat().st_size < 4:
            return False
        with open(file_path, "rb") as f:
            header = f.read(4)
            return header == GGUF_MAGIC
    except Exception as e:
        logger.debug(f"Falha ao validar cabeçalho GGUF de {file_path}: {e}")
        return False


def find_matching_mmproj(model_path: Path, search_dir: Optional[Path] = None) -> Optional[Path]:
    """
    Localiza o projetor multimodal correspondente para um modelo base GGUF.
    Padrões aceitos:
      1. {stem}-mmproj*.gguf
      2. {stem}*-mmproj*.gguf
      3. {prefix}*-mmproj*.gguf (ex: NuExtract3... -> NuExtract3*-mmproj*.gguf)
    """
    p_dir = search_dir or model_path.parent
    if not p_dir.is_dir():
        return None

    stem = model_path.stem
    stem_lower = stem.lower()

    # 1. Busca direta por stem exato
    direct_candidates = [
        p_dir / f"{stem}-mmproj-BF16.gguf",
        p_dir / f"{stem}-mmproj.gguf",
        p_dir / f"{stem}.mmproj.gguf",
    ]
    for cand in direct_candidates:
        if is_valid_gguf(cand):
            return cand

    # 2. Busca por glob com stem
    try:
        matched = sorted(p_dir.glob(f"{stem}*-mmproj*.gguf"))
        for m in matched:
            if is_valid_gguf(m):
                return m
    except Exception:
        pass

    # 3. Busca por prefixo antes do primeiro hífen (ex: NuExtract3 ou 4B)
    prefix = stem.split("-")[0]
    if prefix and prefix != stem:
        try:
            matched_prefix = sorted(p_dir.glob(f"{prefix}*-mmproj*.gguf"))
            for m in matched_prefix:
                if is_valid_gguf(m):
                    return m
        except Exception:
            pass

    return None


def get_model_pretty_label(model_name: str, has_mmproj: bool) -> str:
    """Gera um nome amigável para exibição nos componentes gráficos."""
    name_lower = model_name.lower()
    suffix = "" if has_mmproj else " (Sem Visão / mmproj ausente)"

    if "nuextract3" in name_lower:
        return f"NuExtract3 Q5_K_M (Oficial CGM-Rio){suffix}"
    if "4b" in name_lower or "qwen" in name_lower:
        return f"Qwen3-VL 4B (Alternativo){suffix}"
    if "ministral" in name_lower:
        return f"Ministral Local{suffix}"
    if "llama" in name_lower:
        return f"Llama Vision Local{suffix}"

    clean_name = model_name.replace(".gguf", "").replace("-", " ").title()
    return f"{clean_name} (Personalizado){suffix}"


def discover_vlm_models(models_dir: Optional[Path] = None) -> List[Tuple[str, str]]:
    """
    Varre a pasta models/ e retorna lista de tuplas (Label de Exibição, Caminho Relativo ou Absoluto).
    Qualquer arquivo .gguf colocado pelo usuário que não seja um mmproj é catalogado.
    """
    target_dir = models_dir or MODELS_DIR
    discovered: List[Tuple[str, str]] = []

    if not target_dir.is_dir():
        logger.warning(f"Diretório de modelos não localizado: {target_dir}")
        return [
            ("NuExtract3 Q5_K_M (Recomendado)", "models/NuExtract3-Q5_K_M.gguf"),
            ("Qwen3-VL 4B (Alternativo)", "models/4B.gguf"),
        ]

    # Lista todos os arquivos .gguf
    gguf_files = sorted(target_dir.glob("*.gguf"))

    for f_path in gguf_files:
        name_lower = f_path.name.lower()
        # Ignora arquivos que são explicitamente projetores de visão
        if "mmproj" in name_lower:
            continue

        if not is_valid_gguf(f_path):
            logger.debug(f"Arquivo ignorado por não ser GGUF válido: {f_path.name}")
            continue

        mmproj = find_matching_mmproj(f_path, target_dir)
        has_mmproj = mmproj is not None

        label = get_model_pretty_label(f_path.name, has_mmproj)
        rel_path = f"models/{f_path.name}"
        discovered.append((label, rel_path))

    # Se nenhum foi encontrado (ex: pasta models/ vazia), provê os nomes de referência
    if not discovered:
        discovered = [
            ("NuExtract3 Q5_K_M (Recomendado)", "models/NuExtract3-Q5_K_M.gguf"),
            ("Qwen3-VL 4B (Alternativo)", "models/4B.gguf"),
        ]
    else:
        # Garante NuExtract3 no topo se presente
        discovered.sort(key=lambda item: 0 if "nuextract3" in item[0].lower() else 1)

    logger.info(f"Modelos VLM descobertos em {target_dir}: {[d[0] for d in discovered]}")
    return discovered
