"""
Motor de comparação de versões de documentos PDF (Comparator).
Detecta alterações textuais e estruturais folha a folha.
AuditPDF - CGM-Rio.
"""
import fitz
import difflib
import logging
from typing import Dict, Any, List

logger = logging.getLogger("AuditPDF.Comparator")

class PDFComparator:
    """Compara duas versões de um processo para auditoria de conformidade."""

    @staticmethod
    def compare_documents(file_path_a: str, file_path_b: str) -> Dict[str, Any]:
        """Gera relatório de discrepâncias entre o arquivo A (original) e o arquivo B (revisado)."""
        doc_a = fitz.open(file_path_a)
        doc_b = fitz.open(file_path_b)

        total_a = len(doc_a)
        total_b = len(doc_b)
        max_pages = max(total_a, total_b)

        differences = []
        matching_pages = 0

        for idx in range(max_pages):
            page_num = idx + 1
            text_a = doc_a[idx].get_text() if idx < total_a else None
            text_b = doc_b[idx].get_text() if idx < total_b else None

            if text_a is None:
                differences.append({
                    "page": page_num,
                    "type": "PAGE_ADDED_IN_B",
                    "details": "Folha inexistente na versão original A."
                })
            elif text_b is None:
                differences.append({
                    "page": page_num,
                    "type": "PAGE_REMOVED_IN_B",
                    "details": "Folha removida na versão revisada B."
                })
            else:
                # Compara conteúdo textual
                matcher = difflib.SequenceMatcher(None, text_a.splitlines(), text_b.splitlines())
                ratio = matcher.ratio()
                if ratio < 0.999:
                    diff_lines = list(difflib.unified_diff(
                        text_a.splitlines(), text_b.splitlines(), lineterm=""
                    ))
                    differences.append({
                        "page": page_num,
                        "type": "TEXT_MODIFIED",
                        "similarity_ratio": round(ratio * 100, 1),
                        "diff_summary": "\n".join(diff_lines[:15]) # Amostra inicial
                    })
                else:
                    matching_pages += 1

        doc_a.close()
        doc_b.close()

        return {
            "total_pages_a": total_a,
            "total_pages_b": total_b,
            "identical_pages_count": matching_pages,
            "modified_pages_count": len(differences),
            "differences": differences
        }
