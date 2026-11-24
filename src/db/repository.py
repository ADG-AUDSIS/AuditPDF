"""
Repositório de acesso a dados (CRUD) e trilha de auditoria imutável (RNF06).
AuditPDF - CGM-Rio.
"""
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from src.db.connection import get_db_cursor

def utc_now_iso() -> str:
    """Retorna timestamp UTC no padrão ISO-8601."""
    return datetime.now(timezone.utc).isoformat()

# --- Sessões e Páginas ---

def create_session(file_path: str, original_hash: str, page_count: int, file_size_bytes: int) -> int:
    """Registra uma nova sessão de documento."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO sessions (file_path, original_hash, page_count, file_size_bytes, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?)
            """,
            (file_path, original_hash, page_count, file_size_bytes, utc_now_iso(), utc_now_iso())
        )
        return cursor.lastrowid # type: ignore

def update_session_status(session_id: int, status: str) -> None:
    """Atualiza status da sessão (ex: ACTIVE, ARCHIVED)."""
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE sessions SET status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now_iso(), session_id)
        )

def get_session(session_id: int) -> Optional[Dict[str, Any]]:
    """Recupera detalhes de uma sessão por ID."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_recent_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    """Consulta as sessões mais recentes da base de dados."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in cursor.fetchall()]

def get_session_metrics() -> Dict[str, Any]:
    """Consulta contagem de sessões e somatório de páginas."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*), COALESCE(SUM(page_count), 0) FROM sessions")
        row = cursor.fetchone()
        session_count = row[0] if row else 0
        total_pages = row[1] if row else 0
        return {
            "session_count": session_count,
            "total_pages": total_pages,
            "count": session_count,
            "pages": total_pages,
            "documents_count": session_count,
            "pages_count": total_pages,
        }

def save_pages_metadata(session_id: int, pages: List[Dict[str, Any]]) -> None:
    """Persiste ou substitui metadados estruturais das páginas da sessão em lote (executemany)."""
    rows = [
        (
            session_id,
            p["page_number"],
            p.get("original_index", p["page_number"] - 1),
            p.get("rotation", 0),
            1 if p.get("is_blank", False) else 0,
            1 if p.get("is_deleted", False) else 0,
            p.get("thumbnail_path", ""),
            p.get("extracted_text", None),
        )
        for p in pages
    ]
    with get_db_cursor() as cursor:
        cursor.execute("DELETE FROM pages WHERE session_id = ?", (session_id,))
        if rows:
            cursor.executemany(
                """
                INSERT INTO pages (session_id, page_number, original_index, rotation, is_blank, is_deleted, thumbnail_path, extracted_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )


def save_ner_entities(session_id: int, entities: List[Any], mask_pii: bool = True) -> None:
    """
    Persiste em lote (executemany) as entidades mapeadas pelo AuditNER vinculadas às páginas da sessão.
    Por padrão (mask_pii=True), aplica máscara LGPD em dados pessoais sensíveis antes de gravar no SQLite.
    """
    from src.utils.formatters import PII_ENTITY_TYPES, mask_pii_value

    with get_db_cursor() as cursor:
        cursor.execute("SELECT id, page_number FROM pages WHERE session_id = ?", (session_id,))
        page_id_map = {int(r["page_number"]): int(r["id"]) for r in cursor.fetchall()}
        if not page_id_map:
            return

        cursor.execute(
            "DELETE FROM ner_entities WHERE page_id IN (SELECT id FROM pages WHERE session_id = ?)",
            (session_id,),
        )
        rows = []
        for ent in entities:
            page_id = page_id_map.get(int(getattr(ent, "page_number", 0)))
            if page_id is None:
                continue
            bbox = getattr(ent, "bbox", (0.0, 0.0, 0.0, 0.0))
            bbox_coords = f"({bbox[0]:.1f}, {bbox[1]:.1f}, {bbox[2]:.1f}, {bbox[3]:.1f})"
            ent_type = str(getattr(ent, "entity_type", ""))
            raw_val = str(getattr(ent, "raw_value", ""))
            norm_val = str(getattr(ent, "normalized_value", ""))
            if mask_pii and ent_type in PII_ENTITY_TYPES:
                raw_val = mask_pii_value(ent_type, raw_val)
                norm_val = mask_pii_value(ent_type, norm_val)
            rows.append(
                (
                    page_id,
                    ent_type,
                    raw_val,
                    norm_val,
                    1 if getattr(ent, "is_valid_mod11", False) else 0,
                    bbox_coords,
                )
            )
        if rows:
            cursor.executemany(
                """
                INSERT INTO ner_entities (page_id, entity_type, raw_value, normalized_value, is_valid_mod11, bbox_coords)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

def get_session_pages(session_id: int) -> List[Dict[str, Any]]:
    """Retorna todas as páginas de uma sessão ordenadas."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM pages WHERE session_id = ? ORDER BY page_number ASC", (session_id,))
        return [dict(r) for r in cursor.fetchall()]

# --- Jobs e Controle de Lotes ---

def create_job(session_id: int, job_type: str, total_pages: int) -> int:
    """Registra uma nova tarefa assíncrona de processamento."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO jobs (session_id, job_type, status, total_pages, processed_pages, checkpoint_page, started_at)
            VALUES (?, ?, 'RUNNING', ?, 0, 0, ?)
            """,
            (session_id, job_type, total_pages, utc_now_iso())
        )
        return cursor.lastrowid # type: ignore

def update_job_progress(job_id: int, processed_pages: int, checkpoint_page: int) -> None:
    """Atualiza o progresso e o ponto de checkpoint de um job."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            UPDATE jobs 
            SET processed_pages = ?, checkpoint_page = ? 
            WHERE id = ?
            """,
            (processed_pages, checkpoint_page, job_id)
        )

def complete_job(job_id: int, status: str = "COMPLETED", error_details: Optional[str] = None) -> None:
    """Finaliza um job com status (COMPLETED, FAILED, CANCELLED)."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            UPDATE jobs 
            SET status = ?, completed_at = ?, error_details = ?
            WHERE id = ?
            """,
            (status, utc_now_iso(), error_details, job_id)
        )

# --- Trilha de Auditoria Imutável (RNF06) ---

def record_audit_log(
    action: str,
    file_name: str,
    file_hash: str,
    pages_affected: int,
    duration_ms: int,
    status: str,
    details: str = "",
    job_id: Optional[int] = None
) -> None:
    """Insere registro estritamente sequencial na trilha de auditoria da CGM-Rio."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO audit_logs (job_id, action, file_name, file_hash, pages_affected, duration_ms, status, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, action, file_name, file_hash, pages_affected, duration_ms, status, details, utc_now_iso())
        )

def get_recent_audit_logs(limit: int = 50) -> List[Dict[str, Any]]:
    """Consulta os registros mais recentes da trilha de auditoria."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in cursor.fetchall()]

# --- Catálogo de Prompts e Regras ---

def get_active_prompt_rules() -> List[Dict[str, Any]]:
    """Retorna as diretrizes de IA marcadas como ativas."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM prompt_rules WHERE is_active = 1 ORDER BY id ASC")
        return [dict(r) for r in cursor.fetchall()]

def get_all_prompt_rules() -> List[Dict[str, Any]]:
    """Retorna todas as diretrizes (padrão e personalizadas)."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM prompt_rules ORDER BY is_builtin DESC, id ASC")
        return [dict(r) for r in cursor.fetchall()]

def toggle_prompt_rule(rule_id: int, is_active: bool) -> None:
    """Ativa ou desativa uma regra de prompt."""
    with get_db_cursor() as cursor:
        cursor.execute("UPDATE prompt_rules SET is_active = ? WHERE id = ?", (1 if is_active else 0, rule_id))
