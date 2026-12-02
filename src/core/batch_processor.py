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
Processador em Lote Resiliente para as 3 Ferramentas do AuditPDF (BatchProcessor).
Permite executar OCR, Transcrição e AuditNER sobre pastas inteiras.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
import re
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Optional

from src.config.constants import BATCH_SIZE, SUPPORTED_IMAGE_EXTENSIONS
from src.core.memory_governor import MemoryGovernor
from src.engines.audit_ner import AuditNER
from src.engines.local_ai_engine import LocalAIEngine
from src.engines.ocr_engine import OCREngine
from src.engines.pdf_structural import PdfAccessStatus, PDFStructuralEngine
from src.utils.atomic_io import write_text_atomic
from src.utils.formatters import format_duration

logger = logging.getLogger("AuditPDF.BatchProcessor")


def natural_sort_key(s: str) -> list[Any]:
    """Chave para ordenação natural alfanumérica (ex: doc2 antes de doc10)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", str(s))]


def scan_pdf_folder(
    folder_path: str,
    include_subfolders: bool = True,
    include_images: bool = True,
) -> list[Path]:
    """Varre a pasta em busca de arquivos PDF e imagens suportadas com ordenação natural."""
    p = Path(folder_path)
    if not p.is_dir():
        return []

    allowed_exts = {".pdf"}
    if include_images:
        allowed_exts.update(SUPPORTED_IMAGE_EXTENSIONS)

    iterator = p.rglob("*") if include_subfolders else p.glob("*")
    found: list[Path] = []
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

    found.sort(key=lambda x: (natural_sort_key(x.name), natural_sort_key(str(x.relative_to(p)))))
    return found


class _BatchWorkerAdapter:
    """Adaptador leve de worker para propagar cancelamento de lote aos motores."""

    def __init__(self, is_cancelled_fn: Optional[Callable[[], bool]] = None):
        self._is_cancelled_fn = is_cancelled_fn

    @property
    def is_cancelled(self) -> bool:
        return bool(self._is_cancelled_fn and self._is_cancelled_fn())

    def check_pause(self) -> None:
        return

    def emit_progress(self, current: int, total: int, message: str = "") -> None:
        return

    def emit_finished(self, success: bool, output_msg: str = "") -> None:
        return


class BatchProcessor:
    """Executa qualquer uma das 3 ferramentas oficiais sobre um lote de documentos PDF."""

    @staticmethod
    def _log_batch_audit(
        file_path: Path,
        tool_id: str,
        status: str,
        duration_ms: int,
        details: str,
        pages_affected: int = 0,
    ) -> None:
        """Registra resultado do processamento em lote na trilha de auditoria SQLite (RNF06)."""
        try:
            from src.db.repository import record_audit_log
            from src.utils.hasher import compute_file_sha256

            file_hash = ""
            if file_path.is_file():
                try:
                    file_hash = compute_file_sha256(str(file_path))
                except Exception:
                    file_hash = ""
            record_audit_log(
                action=f"BATCH_{str(tool_id).upper()}",
                file_name=file_path.name,
                file_hash=file_hash,
                pages_affected=max(0, int(pages_affected)),
                duration_ms=max(0, int(duration_ms)),
                status=status,
                details=details,
            )
        except Exception as exc_audit:
            logger.debug(f"Aviso ao registrar auditoria do lote ({file_path.name}): {exc_audit}")

    @classmethod
    def resolve_output_filepath(
        cls,
        input_file: Path,
        tool_id: str,
        destination_mode: str = "same_folder",  # "same_folder" ou "custom_folder"
        custom_folder: Optional[str] = None,
        root_folder: Optional[Path] = None,
    ) -> Path:
        """Resolve o caminho de saída com base na ferramenta e preferência do usuário."""
        stem = input_file.stem
        if tool_id == "ocr":
            out_name = f"{stem}_pesquisavel.pdf"
        elif tool_id == "local-ai":
            out_name = f"{stem}_transcricao.md"
        elif tool_id == "auditner":
            out_name = f"{stem}_entidades_lgpd.xlsx"
        else:
            out_name = f"{stem}_processado.pdf"

        if destination_mode == "custom_folder" and custom_folder:
            out_dir = Path(custom_folder)
            if root_folder is not None:
                try:
                    rel_parent = input_file.resolve().parent.relative_to(Path(root_folder).resolve())
                    if str(rel_parent) not in ("", "."):
                        out_dir = out_dir / rel_parent
                except ValueError:
                    pass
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
        options: Optional[dict[str, Any]] = None,
        is_cancelled_fn: Optional[Callable[[], bool]] = None,
    ) -> dict[str, Any]:
        """
        Executa a ferramenta selecionada sobre um arquivo individual.
        Retorna dicionário de status: status (OK, SKIPPED, ERROR, PASSWORD), duration_ms, details.
        """
        start_t = time.monotonic()
        opts = options or {}

        # 1. Validação prévia de integridade e senha
        status, details = PDFStructuralEngine.validate_pdf_access(str(file_path))
        if status == PdfAccessStatus.PASSWORD_REQUIRED:
            dur = int((time.monotonic() - start_t) * 1000)
            msg = "Documento protegido por senha de abertura (ignorado no lote)."
            cls._log_batch_audit(file_path, tool_id, "PASSWORD", dur, msg)
            return {
                "file_path": str(file_path),
                "status": "PASSWORD",
                "details": msg,
                "duration_ms": dur,
            }
        if status == PdfAccessStatus.CORRUPTED:
            dur = int((time.monotonic() - start_t) * 1000)
            msg = f"Arquivo corrompido: {details.get('error', 'ilegível')}"
            cls._log_batch_audit(file_path, tool_id, "CORRUPTED", dur, msg)
            return {
                "file_path": str(file_path),
                "status": "CORRUPTED",
                "details": msg,
                "duration_ms": dur,
            }
        if status == PdfAccessStatus.EMPTY_DOCUMENT:
            dur = int((time.monotonic() - start_t) * 1000)
            msg = "Documento vazio (0 páginas)."
            cls._log_batch_audit(file_path, tool_id, "EMPTY", dur, msg)
            return {
                "file_path": str(file_path),
                "status": "EMPTY",
                "details": msg,
                "duration_ms": dur,
            }

        if is_cancelled_fn and is_cancelled_fn():
            return {
                "file_path": str(file_path),
                "status": "CANCELLED",
                "details": "Operação cancelada pelo usuário.",
                "duration_ms": 0,
            }

        # 2. Execução da ferramenta correspondente
        batch_worker = _BatchWorkerAdapter(is_cancelled_fn)
        try:
            if tool_id == "ocr":
                from src.config.settings import settings
                is_locked = bool(getattr(settings, "strict_offline_lock", True))
                vlm_adapter = None
                if (not is_locked) and opts.get("ai_engine") == "api" and opts.get("mode") != "fast":
                    from src.config.secrets import get_api_key
                    from src.engines.ocr.external_vlm_adapter import ExternalAPIOCRAdapter
                    p_type = opts.get("api_provider") or getattr(settings, "api_provider_type", "gemini")
                    m_name = opts.get("api_model")
                    b_url = (
                        opts.get("base_url")
                        or opts.get("api_base_url")
                        or (settings.api_base_url if p_type == getattr(settings, "api_provider_type", "gemini") else None)
                    )
                    k_val = opts.get("api_key") or (get_api_key(f"api_key_{p_type}") if p_type else None) or ""
                    vlm_adapter = ExternalAPIOCRAdapter(
                        provider_type=p_type,
                        model_name=m_name,
                        base_url=b_url,
                        api_key=k_val,
                    )
                OCREngine.generate_searchable_pdf(
                    input_path=str(file_path),
                    output_path=str(output_file),
                    mode=opts.get("mode", getattr(settings, "ocr_mode", "hybrid")),
                    lang=opts.get("lang", getattr(settings, "ocr_language", "por")),
                    auto_deskew=opts.get("auto_deskew", getattr(settings, "auto_deskew_default", True)),
                    remove_blank=opts.get("remove_blank", opts.get("remove_blank_pages", getattr(settings, "remove_blank_pages_default", False))),
                    thinking_mode=opts.get("thinking_mode", getattr(settings, "thinking_mode_default", True)),
                    pdfa=opts.get("pdfa", True),
                    acceleration=opts.get("acceleration") or getattr(settings, "vlm_acceleration", "auto"),
                    vlm=vlm_adapter,
                    worker=batch_worker,
                )
            elif tool_id == "local-ai":
                from src.config.settings import settings
                is_locked = bool(getattr(settings, "strict_offline_lock", True))
                is_api = (not is_locked) and (opts.get("ai_engine") == "api")
                if is_api:
                    import pymupdf as fitz

                    from src.config.secrets import get_api_key
                    from src.db.repository import compile_prompt_rules_text
                    from src.engines.providers.api_provider import ExternalAPIProvider

                    p_type = opts.get("api_provider") or settings.api_provider_type or "gemini"
                    m_name = opts.get("api_model") or settings.api_model_name or "gemini-2.5-flash"
                    key = opts.get("api_key") or get_api_key(f"api_key_{p_type}") or ""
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
                        timeout_seconds=opts.get("api_timeout_seconds", getattr(settings, "api_timeout_seconds", 60)),
                    )
                    from src.engines.ocr.preprocess import clamp_safe_dpi

                    rules_prompt = compile_prompt_rules_text(opts.get("active_rules"), bullet_with_title=True)
                    sections = []
                    with PDFStructuralEngine.open_document_as_pdf(str(file_path)) as doc:
                        for page_idx in range(len(doc)):
                            if is_cancelled_fn and is_cancelled_fn():
                                return {"file_path": str(file_path), "status": "CANCELLED", "details": "Cancelado", "duration_ms": 0}
                            pg = doc[page_idx]
                            safe_dpi = clamp_safe_dpi(pg.rect, 150)
                            pix = pg.get_pixmap(dpi=safe_dpi, colorspace=fitz.csRGB, alpha=False)
                            txt = prov.transcribe_page(
                                pix.tobytes("png"),
                                rules_prompt=rules_prompt,
                                thinking_mode=opts.get("thinking_mode", getattr(settings, "thinking_mode_default", True)),
                                lang=opts.get("lang", getattr(settings, "ocr_language", "por")),
                            )
                            sections.append(f"## Folha {page_idx + 1}\n\n{txt}\n")
                            if (page_idx + 1) % BATCH_SIZE == 0:
                                MemoryGovernor.enforce_clean_cycle()
                    write_text_atomic(Path(output_file), "\n---\n\n".join(sections), encoding="utf-8")
                else:
                    LocalAIEngine.transcribe_document(
                        input_path=str(file_path),
                        output_md_path=str(output_file),
                        thinking_mode=opts.get("thinking_mode", True),
                        lang=opts.get("lang", getattr(settings, "ocr_language", "por")),
                        acceleration=opts.get("acceleration") or getattr(settings, "vlm_acceleration", "auto"),
                        active_rules=opts.get("active_rules"),
                        worker=batch_worker,
                    )
            elif tool_id == "auditner":
                raw_types = opts.get("ner_types")
                if raw_types is None:
                    raw_types = ["CPF", "CNPJ", "VALOR_BRL", "DATA"]
                allowed_types = {
                    ("VALOR_BRL" if t == "VALOR" else t) for t in raw_types
                }
                entities = AuditNER.scan_document(
                    file_path=str(file_path),
                    allowed_types=allowed_types,
                    worker=batch_worker,
                )
                if is_cancelled_fn and is_cancelled_fn():
                    return {"file_path": str(file_path), "status": "CANCELLED", "details": "Cancelado", "duration_ms": 0}
                AuditNER.export_entities_to_excel(entities, str(output_file))
            else:
                dur = int((time.monotonic() - start_t) * 1000)
                msg = f"Ferramenta desconhecida: {tool_id}"
                cls._log_batch_audit(file_path, tool_id, "ERROR", dur, msg)
                return {
                    "file_path": str(file_path),
                    "status": "ERROR",
                    "details": msg,
                    "duration_ms": dur,
                }

            if is_cancelled_fn and is_cancelled_fn():
                return {"file_path": str(file_path), "status": "CANCELLED", "details": "Cancelado", "duration_ms": 0}

            duration_ms = int((time.monotonic() - start_t) * 1000)
            pages_count = int(details.get("page_count", 0) or 0) if isinstance(details, dict) else 0
            extra_note = ""
            ocr_status = getattr(batch_worker, "ocr_status", None)
            if isinstance(ocr_status, dict) and ocr_status.get("fallback_triggered"):
                eff = ocr_status.get("effective_mode", "fast")
                extra_note = f" [Fallback para {eff}]"
            ok_msg = f"Concluído com sucesso ({format_duration(duration_ms)}).{extra_note}"
            cls._log_batch_audit(file_path, tool_id, "SUCCESS", duration_ms, ok_msg, pages_affected=pages_count)
            return {
                "file_path": str(file_path),
                "output_file": str(output_file),
                "status": "OK",
                "details": ok_msg,
                "duration_ms": duration_ms,
            }
        except Exception as e:
            try:
                from src.engines.providers.api_provider import sanitize_error_message
            except Exception:
                def sanitize_error_message(msg, secret=""):
                    return str(msg or "")
            raw_secret = str(opts.get("api_key") or "")
            safe_tb = sanitize_error_message(traceback.format_exc(), raw_secret)
            safe_err = sanitize_error_message(str(e), raw_secret)
            logger.error("Falha ao processar arquivo no lote (%s): %s\n%s", file_path.name, safe_err, safe_tb)
            dur = int((time.monotonic() - start_t) * 1000)
            cls._log_batch_audit(file_path, tool_id, "ERROR", dur, safe_err)
            return {
                "file_path": str(file_path),
                "status": "ERROR",
                "details": safe_err,
                "duration_ms": dur,
            }
        finally:
            MemoryGovernor.enforce_clean_cycle()
