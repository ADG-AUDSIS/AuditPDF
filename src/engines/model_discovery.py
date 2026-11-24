"""
Módulo de Descoberta Automática de Modelos VLM Locais (Auto-Discovery).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Detecta modelos GGUF e projetores multimodais (mmproj) adicionados à pasta models/.
"""
import glob
import os
import re
import logging
from pathlib import Path
from typing import List, Tuple, Dict, Optional, Any

from src.config.constants import MODELS_DIR

logger = logging.getLogger("AuditPDF.ModelDiscovery")

GGUF_MAGIC = b"GGUF"

# Cache de descoberta indexado pelo caminho resolvido do diretório -> (snapshot, lista_descoberta)
_DISCOVERY_CACHE: Dict[str, Tuple[Tuple[Tuple[str, int, int], ...], List[Tuple[str, str]]]] = {}
_LAST_LOGGED_MODELS: Dict[str, Tuple[str, ...]] = {}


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
        p_dir / f"{stem}-mmproj-F16.gguf",
        p_dir / f"{stem}-mmproj.gguf",
        p_dir / f"{stem}.mmproj.gguf",
        p_dir / f"mmproj-{stem}.gguf",
    ]
    for cand in direct_candidates:
        if is_valid_gguf(cand):
            return cand

    # 2. Busca por glob com stem escapado (suporta nomes de modelos com '[' ou ']')
    escaped_stem = glob.escape(stem)
    try:
        for pattern in (
            f"{escaped_stem}*-mmproj*.gguf",
            f"{escaped_stem}*mmproj*.gguf",
            f"mmproj*{escaped_stem}*.gguf",
        ):
            matched = sorted(p_dir.glob(pattern))
            for m in matched:
                if is_valid_gguf(m):
                    return m
    except Exception:
        pass

    # 3. Busca por base stem removendo apenas sufixo de quantização/precisão
    base_stem = re.sub(
        r"(?:[-_](?:U?Q\d+[A-Z0-9_]*|IQ\d+[A-Z0-9_]*|BF16|F16|F32|FP16|GGUF))+$",
        "",
        stem,
        flags=re.IGNORECASE,
    )
    if base_stem and len(base_stem) >= 2 and base_stem != stem:
        escaped_base = glob.escape(base_stem)
        try:
            for pattern in (
                f"{escaped_base}-mmproj*.gguf",
                f"{escaped_base}_mmproj*.gguf",
                f"{escaped_base}.mmproj*.gguf",
                f"mmproj-{escaped_base}*.gguf",
                f"mmproj_{escaped_base}*.gguf",
            ):
                matched_base = sorted(p_dir.glob(pattern))
                for m in matched_base:
                    if is_valid_gguf(m):
                        return m
        except Exception:
            pass

    return None


def get_model_pretty_label(model_name: str, has_mmproj: bool) -> str:
    """Gera o nome de exibição nos componentes gráficos a partir do nome real do arquivo."""
    suffix = "" if has_mmproj else " (Sem Visão / mmproj ausente)"
    stem = Path(model_name).stem.strip() or "VLM Local"
    return f"{stem}{suffix}"


def _dir_snapshot(gguf_files: List[Path]) -> Tuple[Tuple[str, int, int], ...]:
    """Captura assinatura leve (nome, tamanho, mtime_ns) dos arquivos .gguf sem abrir conteúdo."""
    items: List[Tuple[str, int, int]] = []
    for p in gguf_files:
        try:
            st = p.stat()
            items.append((p.name, int(st.st_size), int(st.st_mtime_ns)))
        except OSError:
            items.append((p.name, -1, -1))
    return tuple(items)


def discover_vlm_models(
    models_dir: Optional[Path] = None,
    force_refresh: bool = False,
) -> List[Tuple[str, str]]:
    """
    Varre a pasta models/ e retorna lista de tuplas (Label de Exibição, Caminho Relativo).
    Qualquer arquivo .gguf válido colocado pelo usuário que não seja um mmproj é catalogado.
    Utiliza cache leve baseado em metadados de diretório para evitar re-leitura e logs repetidos.
    """
    target_dir = models_dir or MODELS_DIR
    try:
        cache_key = str(target_dir.resolve())
    except OSError:
        cache_key = str(target_dir)

    if not target_dir.is_dir():
        if _LAST_LOGGED_MODELS.get(cache_key) != ("__missing__",):
            _LAST_LOGGED_MODELS[cache_key] = ("__missing__",)
            logger.warning(f"Diretório de modelos não localizado: {target_dir}")
        _DISCOVERY_CACHE.pop(cache_key, None)
        return []

    # Lista todos os arquivos .gguf e verifica assinatura antes de abrir cabeçalhos binários
    gguf_files = sorted(target_dir.glob("*.gguf"))
    snapshot = _dir_snapshot(gguf_files)

    if not force_refresh and cache_key in _DISCOVERY_CACHE:
        cached_snapshot, cached_list = _DISCOVERY_CACHE[cache_key]
        if cached_snapshot == snapshot:
            return list(cached_list)

    discovered: List[Tuple[str, str]] = []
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

    # Prioriza modelos completos (com projetor multimodal) e ordena pelo nome real
    discovered.sort(key=lambda item: (0 if "(Sem Visão" not in item[0] else 1, item[0].lower()))

    _DISCOVERY_CACHE[cache_key] = (snapshot, list(discovered))
    labels_tuple = tuple(d[0] for d in discovered)
    if _LAST_LOGGED_MODELS.get(cache_key) != labels_tuple:
        _LAST_LOGGED_MODELS[cache_key] = labels_tuple
        logger.info(f"Modelos VLM descobertos em {target_dir}: {list(labels_tuple)}")
    else:
        logger.debug(f"Modelos VLM descobertos em {target_dir} (inalterado): {list(labels_tuple)}")
    return discovered
