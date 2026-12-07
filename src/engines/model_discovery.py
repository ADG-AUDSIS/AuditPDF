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
Módulo de Descoberta Automática de Modelos VLM Locais (Auto-Discovery).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Detecta modelos GGUF e projetores multimodais (mmproj) adicionados à pasta models/.
"""
import logging
import os
import re
import struct
import threading
from pathlib import Path
from typing import Optional, Union

import src.config.constants as _constants

logger = logging.getLogger("AuditPDF.ModelDiscovery")

GGUF_MAGIC = b"GGUF"

# Lock e cache de descoberta indexado pelo caminho normalizado do diretório -> (snapshot, lista_descoberta)
_DISCOVERY_LOCK = threading.RLock()
_DISCOVERY_CACHE: dict[str, tuple[tuple[tuple[str, int, int], ...], list[tuple[str, str]]]] = {}
_LAST_LOGGED_MODELS: dict[str, tuple[str, ...]] = {}


def is_valid_gguf(file_path: Union[Path, str]) -> bool:
    """Verifica se o arquivo existe, possui cabeçalho GGUF e versão estrutural válida (1..3)."""
    try:
        p = Path(file_path)
        if not p.is_file():
            return False
        fsize = p.stat().st_size
        if fsize < 4:
            return False
        with open(p, "rb") as f:
            header = f.read(min(8, fsize))
            if header[:4] != GGUF_MAGIC:
                return False
            if len(header) >= 8 and fsize >= 24:
                version = struct.unpack("<I", header[4:8])[0]
                if version not in (0, 1, 2, 3):
                    return False
            return True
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

    # 2. Busca case-insensitive por stem completo no diretório
    try:
        gguf_candidates = sorted(
            (p for p in p_dir.iterdir() if p.is_file() and p.suffix.lower() == ".gguf" and "mmproj" in p.name.lower()),
            key=lambda p: p.name.lower(),
        )
    except Exception as exc:
        logger.debug("Falha ao listar candidatos mmproj em %s: %s", p_dir, exc)
        gguf_candidates = []

    for m in gguf_candidates:
        if stem_lower in m.stem.lower() and is_valid_gguf(m):
            return m

    # 3. Busca por base stem removendo apenas sufixo de quantização/precisão (inclui prefixo UD-)
    base_stem = re.sub(
        r"(?:[-_](?:UD[-_])?(?:U?Q\d+[A-Z0-9_]*|IQ\d+[A-Z0-9_]*|BF16|F16|F32|FP16|GGUF))+$",
        "",
        stem,
        flags=re.IGNORECASE,
    )
    if base_stem and len(base_stem) >= 2 and base_stem.lower() != stem_lower:
        base_lower = base_stem.lower()
        for m in gguf_candidates:
            m_low = m.stem.lower()
            if (
                m_low.startswith(f"{base_lower}-")
                or m_low.startswith(f"{base_lower}_")
                or m_low.startswith(f"{base_lower}.")
                or m_low.startswith(f"mmproj-{base_lower}")
                or m_low.startswith(f"mmproj_{base_lower}")
            ) and is_valid_gguf(m):
                return m

    return None


def get_model_pretty_label(model_name: str, has_mmproj: bool) -> str:
    """Gera o nome de exibição nos componentes gráficos a partir do nome real do arquivo."""
    suffix = "" if has_mmproj else " (Sem Visão / mmproj ausente)"
    stem = Path(model_name).stem.strip() or "VLM Local"
    return f"{stem}{suffix}"


def _dir_snapshot(gguf_files: list[Path]) -> tuple[tuple[str, int, int], ...]:
    """Captura assinatura leve (nome, tamanho, mtime_ns) dos arquivos .gguf sem abrir conteúdo."""
    items: list[tuple[str, int, int]] = []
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
) -> list[tuple[str, str]]:
    """
    Varre a pasta models/ e retorna lista de tuplas (Label de Exibição, Caminho Relativo).
    Qualquer arquivo .gguf válido colocado pelo usuário que não seja um mmproj é catalogado.
    Utiliza cache leve baseado em metadados de diretório para evitar re-leitura e logs repetidos.
    """
    target_dir = models_dir or _constants.MODELS_DIR
    try:
        cache_key = os.path.normcase(str(target_dir.resolve()))
    except OSError:
        cache_key = os.path.normcase(str(target_dir))

    with _DISCOVERY_LOCK:
        if not target_dir.is_dir():
            if _LAST_LOGGED_MODELS.get(cache_key) != ("__missing__",):
                _LAST_LOGGED_MODELS[cache_key] = ("__missing__",)
                logger.warning(f"Diretório de modelos não localizado: {target_dir}")
            _DISCOVERY_CACHE.pop(cache_key, None)
            return []

        # Lista todos os arquivos .gguf (case-insensitive) e verifica assinatura antes de abrir cabeçalhos
        try:
            gguf_files = sorted(
                (p for p in target_dir.iterdir() if p.is_file() and p.suffix.lower() == ".gguf"),
                key=lambda p: p.name.lower(),
            )
        except OSError as exc_dir:
            logger.warning(f"Erro ao listar diretório de modelos {target_dir}: {exc_dir}")
            return []
        snapshot = _dir_snapshot(gguf_files)

        if not force_refresh and cache_key in _DISCOVERY_CACHE:
            cached_snapshot, cached_list = _DISCOVERY_CACHE[cache_key]
            if cached_snapshot == snapshot:
                return list(cached_list)

        discovered: list[tuple[str, str]] = []
        base_resolved = _constants.BASE_DIR.resolve()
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
            try:
                resolved_f = f_path.resolve()
                rel_path = (
                    resolved_f.relative_to(base_resolved).as_posix()
                    if resolved_f.is_relative_to(base_resolved)
                    else str(resolved_f)
                )
            except Exception:
                rel_path = str(f_path)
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
