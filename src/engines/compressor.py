"""
Motor de compressão e otimização de PDFs para envio ao SEI-Rio.
AuditPDF - CGM-Rio.
"""
import os
import uuid
import fitz
import logging
from pathlib import Path

logger = logging.getLogger("AuditPDF.Compressor")

class PDFCompressor:
    """Otimização estrutural e redução de peso em MB para o padrão SEI."""

    @staticmethod
    def compress_pdf(
        input_path: str,
        output_path: str,
        quality_level: str = "balanced", # "light", "balanced", "strong"
    ) -> float:
        """
        Otimiza o arquivo PDF com eliminação de objetos órfãos e recompressão de fluxos.
        Utiliza escrita atômica para evitar bloqueios de arquivo no Windows NTFS.
        Retorna a porcentagem de redução de tamanho.
        """
        in_p = Path(input_path)
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp_p = out_p.parent / f".tmp_comp_{uuid.uuid4().hex}.pdf"

        original_size = in_p.stat().st_size
        garbage_level = 4 if quality_level in ("balanced", "strong") else 3

        with fitz.open(input_path) as doc:
            doc.save(
                str(tmp_p),
                garbage=garbage_level,
                deflate=True,
                clean=True,
                deflate_images=True,
                deflate_fonts=True,
            )

        os.replace(str(tmp_p), str(out_p))

        new_size = out_p.stat().st_size
        reduction = max(0.0, round((1.0 - (new_size / original_size)) * 100, 1)) if original_size > 0 else 0.0
        logger.info(f"Compressão de {in_p.name}: {original_size // 1024} KB -> {new_size // 1024} KB ({reduction}% menor)")
        return reduction
