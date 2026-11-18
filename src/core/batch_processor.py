"""
Processador em Lote Resiliente para as 4 Ferramentas do AuditPDF (BatchProcessor).
Permite executar OCR, Transcrição, Extração de Tabelas e AuditNER sobre pastas inteiras.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import re
import time
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable

from src.config.constants import SUPPORTED_IMAGE_EXTENSIONS
from src.engines.pdf_structural import PDFStructuralEngine, PdfAccessStatus
from src.engines.ocr_engine import OCREngine
from src.engines.table_extractor import TableExtractor
from src.engines.excel_exporter import ExcelExporter
from src.engines.audit_ner import AuditNER
from src.engines.local_ai_engine import LocalAIEngine
from src.utils.formatters import format_duration

logger = logging.getLogger("AuditPDF.BatchProcessor")


def natural_sort_key(s: str) -> List[Any]:
    """Chave para ordenação natural alfanumérica (ex: doc2 antes de doc10)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", str(s))]


def scan_pdf_folder(
    folder_path: str,
    include_subfolders: bool = True,
    include_images: bool = True,
) -> List[Path]:
    """Varre a pasta em busca de arquivos PDF e imagens suportadas com ordenação natural."""
    p = Path(folder_path)
    if not p.is_dir():
        return []

    allowed_exts = {".pdf"}
    if include_images:
        allowed_exts.update(SUPPORTED_IMAGE_EXTENSIONS)

    iterator = p.rglob("*") if include_subfolders else p.glob("*")
    found: List[Path] = []
    try:
        for f in iterator:
            if not f.is_file():
                continue
            if f.name.startswith("~$") or f.name.startswith("."):
                continue
            if any(part.startswith(".") for part in f.relative_to(p).parts):
                continue
            if f.suffix.lower() in allowed_exts:
                found.append(f)
    except Exception as e:
        logger.error(f"Erro ao varrer pasta {folder_path}: {e}")

    found.sort(key=lambda x: natural_sort_key(x.name))
    return found


class BatchProcessor:
    """Executa qualquer uma das 4 ferramentas sobre um lote de documentos PDF."""

    @classmethod
    def resolve_output_filepath(
        cls,
        input_file: Path,
        tool_id: str,
        destination_mode: str = "same_folder",  # "same_folder" ou "custom_folder"
        custom_folder: Optional[str] = None,
    ) -> Path:
        """Resolve o caminho de saída com base na ferramenta e preferência do usuário."""
        stem = input_file.stem
        if tool_id == "ocr":
            out_name = f"{stem}_pesquisavel.pdf"
        elif tool_id == "local-ai":
            out_name = f"{stem}_transcricao.md"
        elif tool_id == "tables":
            out_name = f"{stem}_tabelas.xlsx"
        elif tool_id == "auditner":
            out_name = f"{stem}_entidades_lgpd.xlsx"
        else:
            out_name = f"{stem}_processado.pdf"

        if destination_mode == "custom_folder" and custom_folder:
            out_dir = Path(custom_folder)
        else:
            out_dir = input_file.parent

        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir / out_name

    @classmethod
    def process_single_file(
        cls,
        file_path: Path,
        tool_id: str,
        output_file: Path,
        options: Optional[Dict[str, Any]] = None,
        is_cancelled_fn: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """
        Executa a ferramenta selecionada sobre um arquivo individual.
        Retorna dicionário de status: status (OK, SKIPPED, ERROR, PASSWORD), duration_ms, details.
        """
        start_t = time.time()
        opts = options or {}

        # 1. Validação prévia de integridade e senha
        status, details = PDFStructuralEngine.validate_pdf_access(str(file_path))
        if status == PdfAccessStatus.PASSWORD_REQUIRED:
            return {
                "file_path": str(file_path),
                "status": "PASSWORD",
                "details": "Documento protegido por senha de abertura (ignorado no lote).",
                "duration_ms": int((time.time() - start_t) * 1000),
            }
        if status == PdfAccessStatus.CORRUPTED:
            return {
                "file_path": str(file_path),
                "status": "CORRUPTED",
                "details": f"Arquivo corrompido: {details.get('error', 'ilegível')}",
                "duration_ms": int((time.time() - start_t) * 1000),
            }
        if status == PdfAccessStatus.EMPTY_DOCUMENT:
            return {
                "file_path": str(file_path),
                "status": "EMPTY",
                "details": "Documento vazio (0 páginas).",
                "duration_ms": int((time.time() - start_t) * 1000),
            }

        if is_cancelled_fn and is_cancelled_fn():
            return {
                "file_path": str(file_path),
                "status": "CANCELLED",
                "details": "Operação cancelada pelo usuário.",
                "duration_ms": 0,
            }

        # 2. Execução da ferramenta correspondente
        try:
            if tool_id == "ocr":
                from src.config.settings import settings
                is_locked = bool(getattr(settings, "strict_offline_lock", False))
                vlm_adapter = None
                if (not is_locked) and opts.get("ai_engine") == "api" and opts.get("mode") != "fast":
                    from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter
                    from src.config.secrets import get_api_key
                    p_type = opts.get("api_provider")
                    m_name = opts.get("api_model")
                    k_val = opts.get("api_key") or (get_api_key(f"api_key_{p_type}") if p_type else None) or get_api_key() or ""
                    vlm_adapter = ExternalAPIOCRAdapter(
                        provider_type=p_type,
                        model_name=m_name,
                        api_key=k_val,
                    )
                OCREngine.generate_searchable_pdf(
                    input_path=str(file_path),
                    output_path=str(output_file),
                    mode=opts.get("mode", "hybrid"),
                    lang=opts.get("lang", "por"),
                    pdfa=opts.get("pdfa", True),
                    vlm=vlm_adapter,
                )
            elif tool_id == "local-ai":
                from src.config.settings import settings
                is_locked = bool(getattr(settings, "strict_offline_lock", False))
                is_api = (not is_locked) and (
                    opts.get("ai_engine") == "api"
                    or (opts.get("ai_engine") is None and getattr(settings, "ai_engine_type", "local") == "api")
                )
                if is_api:
                    from src.config.secrets import get_api_key
                    from src.engines.providers.api_provider import ExternalAPIProvider
                    import fitz

                    p_type = opts.get("api_provider") or settings.api_provider_type or "gemini"
                    m_name = opts.get("api_model") or settings.api_model_name or "gemini-2.5-flash"
                    key = opts.get("api_key") or get_api_key(f"api_key_{p_type}") or get_api_key() or ""
                    base_url = (
                        opts.get("base_url")
                        or opts.get("api_base_url")
                        or (settings.api_base_url if p_type == getattr(settings, "api_provider_type", "gemini") else None)
                    )
                    prov = ExternalAPIProvider(
                        base_url=base_url,
                        model=m_name,
                        api_key=key,
                        provider_type=p_type,
                    )
                    sections = []
                    with PDFStructuralEngine.open_document_as_pdf(str(file_path)) as doc:
                        for page_idx in range(len(doc)):
                            if is_cancelled_fn and is_cancelled_fn():
                                return {"file_path": str(file_path), "status": "CANCELLED", "details": "Cancelado", "duration_ms": 0}
                            pix = doc[page_idx].get_pixmap(dpi=150)
                            txt = prov.transcribe_page(pix.tobytes("png"))
                            sections.append(f"## Folha {page_idx + 1}\n\n{txt}\n")
                    Path(output_file).write_text("\n---\n\n".join(sections), encoding="utf-8")
                else:
                    LocalAIEngine.transcribe_document(
                        input_path=str(file_path),
                        output_md_path=str(output_file),
                        thinking_mode=opts.get("thinking_mode", True),
                    )
            elif tool_id == "tables":
                table_method = opts.get("method") or opts.get("table_method", "lattice")
                auto_sum = opts.get("add_total_sum") if "add_total_sum" in opts else opts.get("excel_auto_sum", True)
                if hasattr(TableExtractor, "extract_tables_from_pdf") and hasattr(ExcelExporter, "export_tables_to_excel"):
                    tables_result = TableExtractor.extract_tables_from_pdf(
                        pdf_path=str(file_path),
                        method=table_method,
                    )
                    ExcelExporter.export_tables_to_excel(
                        tables_result=tables_result,
                        output_path=str(output_file),
                        auto_sum=auto_sum,
                    )
                else:
                    all_grids = []
                    with PDFStructuralEngine.open_document_as_pdf(str(file_path)) as doc:
                        for page_idx in range(len(doc)):
                            if is_cancelled_fn and is_cancelled_fn():
                                return {"file_path": str(file_path), "status": "CANCELLED", "details": "Cancelado", "duration_ms": 0}
                            all_grids.extend(
                                TableExtractor.extract_tables(
                                    doc[page_idx],
                                    page_number=page_idx + 1,
                                    method=table_method,
                                )
                            )
                    if all_grids:
                        ExcelExporter.export_grids_to_excel(
                            all_grids,
                            str(output_file),
                            add_total_sum_row=auto_sum,
                        )
            elif tool_id == "auditner":
                entities = AuditNER.scan_document(
                    file_path=str(file_path),
                    allowed_types=opts.get("ner_types", ["CPF", "CNPJ", "VALOR", "DATA"]),
                )
                # Exporta entidades para planilha de auditoria
                import openpyxl
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Entidades Mapeadas"
                ws.append(["Tipo", "Valor Detectado", "Página", "Status Validação Módulo 11"])
                for ent in entities:
                    valido = "Válido" if getattr(ent, "is_valid", True) else "Inválido"
                    ws.append([ent.entity_type, ent.text, ent.page_number, valido])
                wb.save(str(output_file))

            duration_ms = int((time.time() - start_t) * 1000)
            return {
                "file_path": str(file_path),
                "output_file": str(output_file),
                "status": "OK",
                "details": f"Concluído com sucesso ({format_duration(duration_ms)}).",
                "duration_ms": duration_ms,
            }
        except Exception as e:
            logger.exception(f"Falha ao processar arquivo no lote: {file_path.name}")
            return {
                "file_path": str(file_path),
                "status": "ERROR",
                "details": str(e),
                "duration_ms": int((time.time() - start_t) * 1000),
            }
