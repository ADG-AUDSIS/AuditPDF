"""
Gerenciamento de checkpoints incrementais em JSON para tolerância a falhas (RNF05).
AuditPDF - CGM-Rio.
"""
import json
import logging
import os
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime, timezone

from src.config.constants import CHECKPOINT_PATH

logger = logging.getLogger("AuditPDF.Checkpoint")

class CheckpointManager:
    """Gerencia gravação atômica e recuperação de progresso de lotes."""

    @staticmethod
    def save_checkpoint(
        job_id: int,
        session_hash: str,
        total_pages: int,
        last_completed_page: int,
        batch_size: int,
        output_partial_file: str,
    ) -> None:
        """Grava checkpoint atômico em disco."""
        data = {
            "checkpoint_version": "1.0",
            "job_id": job_id,
            "session_hash": session_hash,
            "total_pages": total_pages,
            "last_completed_page": last_completed_page,
            "batch_size": batch_size,
            "output_partial_file": str(output_partial_file),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
        try:
            CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
            # Escrita atômica: salva em .tmp e renomeia
            tmp_path = CHECKPOINT_PATH.with_suffix(".tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, CHECKPOINT_PATH)
            logger.info(f"Checkpoint gravado com sucesso: folha {last_completed_page}/{total_pages}")
        except Exception as e:
            logger.error(f"Erro ao salvar checkpoint: {e}")

    @staticmethod
    def load_checkpoint() -> Optional[Dict[str, Any]]:
        """Lê o checkpoint atual se existir."""
        if not CHECKPOINT_PATH.exists():
            return None
        try:
            with open(CHECKPOINT_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data
        except Exception as e:
            logger.error(f"Falha ao carregar checkpoint: {e}")
            return None

    @staticmethod
    def clear_checkpoint() -> None:
        """Remove o checkpoint após a conclusão bem-sucedida do job."""
        try:
            if CHECKPOINT_PATH.exists():
                CHECKPOINT_PATH.unlink()
                logger.info("Arquivo de checkpoint descartado após sucesso.")
        except Exception as e:
            logger.warning(f"Erro ao remover checkpoint: {e}")
