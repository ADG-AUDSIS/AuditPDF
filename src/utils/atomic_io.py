"""
Utilitário de Escrita Atômica Resiliente a Falhas de Energia e Desligamentos Abruptos.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Garante flush + fsync em arquivo temporário antes de os.replace atômico.
"""
import os
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("AuditPDF.AtomicIO")


def write_bytes_atomic(file_path: Path, data: bytes) -> None:
    """Grava bytes em disco com garantia atômica e fsync no sistema de arquivos."""
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = p.with_suffix(f"{p.suffix}.tmp_{os.getpid()}")

    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp_path), str(p))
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
