"""
Funções utilitárias puras de suporte à janela principal (MainWindow).
AuditPDF - CGM-Rio.
"""
from pathlib import Path
from typing import Any, Dict


def resolve_output_path(
    current_file_path: str,
    options: Dict[str, Any],
    default_filename: str,
    default_ext: str,
) -> str:
    """Resolve o caminho de saída para arquivos gerados pelas ferramentas."""
    custom_out = (options.get("output_path") or "").strip()
    if custom_out:
        out_p = Path(custom_out)
        if (out_p.exists() and out_p.is_dir()) or custom_out.endswith(("/", "\\")):
            out_p = out_p / default_filename
        elif out_p.suffix.lower() != default_ext.lower():
            out_p = Path(f"{custom_out}{default_ext}")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        return str(out_p)
    p = Path(current_file_path)
    return str(p.parent / default_filename)
