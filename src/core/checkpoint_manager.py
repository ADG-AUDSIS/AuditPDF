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
Gerenciamento de checkpoints incrementais atômicos para tolerância a falhas (RNF05).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Permite retomada transparente após quedas de energia, cancelamentos ou reinicialização.
"""
import json
import logging
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional

from src.config.constants import CHECKPOINT_PATH, TEMP_DIR
from src.utils.atomic_io import write_json_atomic

logger = logging.getLogger("AuditPDF.Checkpoint")

JOBS_DIR = TEMP_DIR / "jobs"


class CheckpointManager:
    """Gerencia gravação atômica, diretórios de jobs e recuperação de progresso."""

    @classmethod
    def get_job_dir(cls, input_hash: str, create: bool = True) -> Path:
        """Retorna o diretório isolado para o job com base no hash sanitizado do documento."""
        clean_hash = re.sub(r"[^a-zA-Z0-9_-]", "", str(input_hash or ""))[:16]
        h = clean_hash or "unnamed_job"
        base_dir = JOBS_DIR.resolve()
        d = (JOBS_DIR / f"job_{h}").resolve()
        if not d.is_relative_to(base_dir):
            raise ValueError(f"Caminho de job inválido fora de JOBS_DIR: {input_hash}")
        if create:
            d.mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def save_job_state(
        cls,
        input_path: str,
        input_hash: str,
        output_path: str,
        total_pages: int,
        completed_pages: list[int],
        partial_pdf_path: str,
        options: Optional[dict[str, Any]] = None,
        tool: str = "ocr",
        inserted_pages: Optional[list[int]] = None,
        markdown_pages: Optional[list[str]] = None,
    ) -> bool:
        """Grava estado atômico de job com lista real de páginas processadas."""
        try:
            job_dir = cls.get_job_dir(input_hash)
            state_file = job_dir / "state.json"

            safe_options = {
                k: v
                for k, v in (options or {}).items()
                if not any(s in str(k).lower() for s in ("api_key", "password", "token", "secret"))
            }

            data = {
                "version": "2.0",
                "tool": tool,
                "input_path": str(input_path),
                "input_hash": str(input_hash),
                "output_path": str(output_path),
                "total_pages": total_pages,
                "completed_pages": list(completed_pages),
                "inserted_pages": list(inserted_pages) if inserted_pages is not None else list(completed_pages),
                "markdown_pages": list(markdown_pages) if markdown_pages is not None else [],
                "last_completed_page": max(completed_pages) if completed_pages else 0,
                "partial_pdf_path": str(partial_pdf_path),
                "options": safe_options,
                "updated_at_utc": datetime.now(UTC).isoformat(),
            }

            write_json_atomic(state_file, data)
            logger.info(
                f"Estado do job gravado: {len(completed_pages)}/{total_pages} folhas concluídas."
            )
            return True
        except Exception as e:
            logger.error(f"Erro ao gravar estado do job: {e}")
            return False

    @classmethod
    def find_resumable_job(
        cls, input_path: str, input_hash: str
    ) -> Optional[dict[str, Any]]:
        """Busca se há um processamento pendente/interrompido para o mesmo documento."""
        if not input_hash:
            return None
        try:
            job_dir = cls.get_job_dir(input_hash, create=False)
        except ValueError:
            return None
        state_file = job_dir / "state.json"

        if not state_file.is_file():
            return None

        try:
            with open(state_file, encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, dict):
                return None

            # Valida integridade do checkpoint
            if data.get("input_hash") != input_hash:
                return None

            saved_input = str(data.get("input_path") or "")
            if input_path and saved_input and Path(saved_input).name != Path(input_path).name:
                return None

            raw_partial = data.get("partial_pdf_path")
            if not isinstance(raw_partial, str) or not raw_partial.strip():
                return None
            partial_pdf = Path(raw_partial).resolve()
            if not partial_pdf.is_relative_to(job_dir.resolve()):
                return None
            if not partial_pdf.is_file() or partial_pdf.stat().st_size == 0:
                return None

            completed = data.get("completed_pages")
            total = data.get("total_pages", 0)
            if (
                not isinstance(completed, list)
                or isinstance(total, bool)
                or not isinstance(total, int)
                or total <= 0
                or not all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in completed)
            ):
                return None
            if not completed or len(completed) >= total:
                return None

            return data
        except Exception as e:
            logger.warning(f"Falha ao inspecionar checkpoint pendente: {e}")
            return None

    @classmethod
    def clear_job(cls, input_hash: str) -> None:
        """Remove o diretório do job após a conclusão definitiva com sucesso."""
        if not input_hash:
            return
        try:
            job_dir = cls.get_job_dir(input_hash, create=False)
        except ValueError:
            return
        if job_dir.exists():
            try:
                shutil.rmtree(job_dir, ignore_errors=False)
                logger.info(f"Diretório de job descartado após conclusão: {job_dir.name}")
            except Exception as e:
                logger.debug(f"Aviso ao remover diretório de job: {e}")

    # --- Métodos de compatibilidade retroativa v1 ---
    @staticmethod
    def save_checkpoint(
        job_id: int,
        session_hash: str,
        total_pages: int,
        last_completed_page: int,
        batch_size: int,
        output_partial_file: str,
    ) -> bool:
        """Compatibilidade v1 (legado): Grava checkpoint legado em CHECKPOINT_PATH."""
        data = {
            "checkpoint_version": "1.0",
            "job_id": job_id,
            "session_hash": session_hash,
            "total_pages": total_pages,
            "last_completed_page": last_completed_page,
            "batch_size": batch_size,
            "output_partial_file": str(output_partial_file),
            "timestamp_utc": datetime.now(UTC).isoformat(),
        }
        try:
            write_json_atomic(CHECKPOINT_PATH, data)
            return True
        except Exception as e:
            logger.error(f"Erro ao salvar checkpoint v1: {e}")
            return False

    @staticmethod
    def load_checkpoint() -> Optional[dict[str, Any]]:
        """Compatibilidade v1: Lê checkpoint legado."""
        if not CHECKPOINT_PATH.exists():
            return None
        try:
            with open(CHECKPOINT_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    @staticmethod
    def clear_checkpoint() -> None:
        """Compatibilidade v1: Remove checkpoint legado."""
        try:
            if CHECKPOINT_PATH.exists():
                CHECKPOINT_PATH.unlink()
        except Exception as exc:
            logger.debug(f"Não foi possível remover checkpoint legado: {exc}")
