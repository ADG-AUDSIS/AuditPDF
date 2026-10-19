"""
Cálculo de hash criptográfico SHA-256 para integridade documental (RNF06).
AuditPDF - CGM-Rio.
"""
import hashlib
from pathlib import Path

def compute_file_sha256(file_path: str, chunk_size: int = 65536) -> str:
    """Calcula o hash SHA-256 de um arquivo em streaming sem carregá-lo todo em RAM."""
    p = Path(file_path)
    if not p.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()
