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
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger("AuditPDF.AtomicIO")

_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: Dict[str, threading.Lock] = {}


def _get_path_lock(target: Path) -> threading.Lock:
    """Retorna lock por caminho de destino para serializar os.replace concorrentes no Windows."""
    key = str(target.resolve()) if target.parent.exists() else str(target)
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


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
