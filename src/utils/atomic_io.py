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
Utilitário de Escrita Atômica Resiliente a Falhas de Energia e Desligamentos Abruptos.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Garante flush + fsync em arquivo temporário antes de os.replace atômico.
"""
import os
import json
import time
import threading
import uuid
import logging
import zlib
from pathlib import Path
from typing import Any

logger = logging.getLogger("AuditPDF.AtomicIO")

_PATH_LOCK_STRIPES = tuple(threading.Lock() for _ in range(128))


def _get_path_lock(target: Path) -> threading.Lock:
    """Retorna lock por caminho normalizado (striping fixo) para serializar os.replace concorrentes."""
    try:
        resolved = str(target.resolve())
    except Exception:
        resolved = os.path.abspath(str(target))
    key = os.path.normcase(resolved)
    stripe_idx = zlib.crc32(key.encode("utf-8", errors="replace")) % len(_PATH_LOCK_STRIPES)
    return _PATH_LOCK_STRIPES[stripe_idx]


def write_bytes_atomic(file_path: Path, data: bytes) -> None:
    """Grava bytes em disco com garantia atômica, thread-safe e fsync no sistema de arquivos."""
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = p.with_name(f".{p.name}.tmp_{os.getpid()}_{uuid.uuid4().hex[:8]}")

    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())

        with _get_path_lock(p):
            for attempt in range(5):
                try:
                    os.replace(str(tmp_path), str(p))
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.01 * (attempt + 1))
    except Exception as e:
        logger.error(f"Falha na escrita atômica em {p}: {e}")
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass
        raise


def write_text_atomic(file_path: Path, text: str, encoding: str = "utf-8") -> None:
    """Grava texto UTF-8 em disco com garantia atômica e fsync."""
    write_bytes_atomic(file_path, text.encode(encoding))


def write_json_atomic(file_path: Path, data: Any, indent: int = 2) -> None:
    """Serializa objeto em JSON e grava atomicamente com indentação."""
    json_text = json.dumps(data, indent=indent, ensure_ascii=False)
    write_text_atomic(file_path, json_text, encoding="utf-8")


def replace_file_atomic(tmp_path: Path, target_path: Path) -> None:
    """Executa fsync no arquivo temporário e substituição atômica em target_path."""
    src = Path(tmp_path)
    dst = Path(target_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "r+b") as f:
        f.flush()
        os.fsync(f.fileno())
    with _get_path_lock(dst):
        for attempt in range(5):
            try:
                os.replace(str(src), str(dst))
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.01 * (attempt + 1))
