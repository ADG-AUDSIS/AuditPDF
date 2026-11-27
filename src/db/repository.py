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
Repositório de acesso a dados (CRUD) e trilha de auditoria imutável (RNF06).
AuditPDF - CGM-Rio.
"""
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Sequence
from src.db.connection import get_db_cursor

def utc_now_iso() -> str:
    """Retorna timestamp UTC no padrão ISO-8601."""
    return datetime.now(timezone.utc).isoformat()

# --- Sessões e Páginas ---

def create_session(file_path: str, original_hash: str, page_count: int, file_size_bytes: int) -> int:
    """Registra uma nova sessão de documento."""
    now = utc_now_iso()
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO sessions (file_path, original_hash, page_count, file_size_bytes, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?)
            """,
            (file_path, original_hash, page_count, file_size_bytes, now, now)
        )
        return cursor.lastrowid # type: ignore

def get_session(session_id: int) -> Optional[Dict[str, Any]]:
    """Recupera detalhes de uma sessão por ID."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_recent_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    """Consulta as sessões mais recentes da base de dados."""
    safe_limit = max(1, min(int(limit), 1000))
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (safe_limit,))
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
        }

def save_pages_metadata(session_id: int, pages: List[Dict[str, Any]]) -> None:
    """Persiste ou atualiza metadados estruturais das páginas preservando IDs e FKs vinculadas."""
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, page_number FROM pages WHERE session_id = ?",
            (session_id,),
        )
        existing_by_num = {int(r["page_number"]): int(r["id"]) for r in cursor.fetchall()}

        incoming_nums = set()
        updates = []
        inserts = []
        for p in pages:
            p_num = int(p["page_number"])
            incoming_nums.add(p_num)
            orig_idx = int(p.get("original_index", p_num - 1))
            rot = int(p.get("rotation", 0))
            is_blank = 1 if p.get("is_blank", False) else 0
            is_deleted = 1 if p.get("is_deleted", False) else 0
            thumb = p.get("thumbnail_path", "")
            ext_txt = p.get("extracted_text", None)
            existing_id = existing_by_num.get(p_num)
            if existing_id is not None:
                updates.append((orig_idx, rot, is_blank, is_deleted, thumb, ext_txt, existing_id))
            else:
                inserts.append((session_id, p_num, orig_idx, rot, is_blank, is_deleted, thumb, ext_txt))

        stale_nums = [num for num in existing_by_num if num not in incoming_nums]
        if stale_nums:
            placeholders = ",".join("?" for _ in stale_nums)
            cursor.execute(
                f"DELETE FROM pages WHERE session_id = ? AND page_number IN ({placeholders})",
                (session_id, *stale_nums),
            )
        if updates:
            cursor.executemany(
                """
                UPDATE pages
                SET original_index = ?, rotation = ?, is_blank = ?, is_deleted = ?, thumbnail_path = ?, extracted_text = ?
                WHERE id = ?
                """,
                updates,
            )
        if inserts:
            cursor.executemany(
                """
                INSERT INTO pages (session_id, page_number, original_index, rotation, is_blank, is_deleted, thumbnail_path, extracted_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                inserts,
            )


def save_ner_entities(session_id: int, entities: List[Any], mask_pii: bool = True) -> None:
    """
    Persiste em lote (executemany) as entidades mapeadas pelo AuditNER vinculadas às páginas da sessão.
    Por padrão (mask_pii=True), aplica máscara LGPD em dados pessoais sensíveis antes de gravar no SQLite.
    """
    import math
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
            raw_bbox = getattr(ent, "bbox", (0.0, 0.0, 0.0, 0.0))
            try:
                coords = [float(raw_bbox[i]) for i in range(4)]
                if not all(math.isfinite(c) for c in coords):
                    coords = [0.0, 0.0, 0.0, 0.0]
            except Exception:
                coords = [0.0, 0.0, 0.0, 0.0]
            bbox_coords = f"({coords[0]:.1f}, {coords[1]:.1f}, {coords[2]:.1f}, {coords[3]:.1f})"
            ent_type = str(getattr(ent, "entity_type", "")).strip()
            ent_type_norm = ent_type.upper()
            raw_val = str(getattr(ent, "raw_value", ""))
            norm_val = str(getattr(ent, "normalized_value", ""))
            if mask_pii and ent_type_norm in PII_ENTITY_TYPES:
                raw_val = mask_pii_value(ent_type_norm, raw_val)
                norm_val = mask_pii_value(ent_type_norm, norm_val)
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
    try:
        from src.engines.providers.api_provider import sanitize_error_message
    except Exception:
        sanitize_error_message = lambda msg, secret="": str(msg or "")

    safe_details = sanitize_error_message(str(details or ""))
    safe_pages = max(0, int(pages_affected))
    safe_duration = max(0, int(duration_ms))

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO audit_logs (job_id, action, file_name, file_hash, pages_affected, duration_ms, status, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, action, file_name, file_hash, safe_pages, safe_duration, status, safe_details, utc_now_iso())
        )

def get_recent_audit_logs(limit: int = 50) -> List[Dict[str, Any]]:
    """Consulta os registros mais recentes da trilha de auditoria."""
    safe_limit = max(1, min(int(limit), 1000))
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (safe_limit,))
        return [dict(r) for r in cursor.fetchall()]

# --- Catálogo de Prompts e Regras ---

def get_active_prompt_rules(builtin_only: bool = False) -> List[Dict[str, Any]]:
    """Retorna as diretrizes de IA marcadas como ativas."""
    with get_db_cursor() as cursor:
        if builtin_only:
            cursor.execute("SELECT * FROM prompt_rules WHERE is_active = 1 AND is_builtin = 1 ORDER BY id ASC")
        else:
            cursor.execute("SELECT * FROM prompt_rules WHERE is_active = 1 ORDER BY id ASC")
        return [dict(r) for r in cursor.fetchall()]

def get_all_prompt_rules(builtin_only: bool = False) -> List[Dict[str, Any]]:
    """Retorna as diretrizes cadastradas (por padrão todas; opcionalmente apenas as 8 oficiais)."""
    with get_db_cursor() as cursor:
        if builtin_only:
            cursor.execute("SELECT * FROM prompt_rules WHERE is_builtin = 1 ORDER BY id ASC")
        else:
            cursor.execute("SELECT * FROM prompt_rules ORDER BY is_builtin DESC, id ASC")
        return [dict(r) for r in cursor.fetchall()]

def toggle_prompt_rule(rule_id: int, is_active: bool) -> None:
    """Ativa ou desativa uma regra de prompt."""
    with get_db_cursor() as cursor:
        cursor.execute("UPDATE prompt_rules SET is_active = ? WHERE id = ?", (1 if is_active else 0, rule_id))

def compile_prompt_rules_text(
    active_rule_codes: Optional[Sequence[str]] = None,
    *,
    bullet_with_title: bool = True,
    builtin_only: bool = False,
) -> str:
    """Compila o texto de instruções das diretrizes ativas (ou filtradas por códigos explícitos)."""
    if active_rule_codes is None:
        rules = get_active_prompt_rules(builtin_only=builtin_only)
    else:
        allowed = set(active_rule_codes)
        rules = [r for r in get_all_prompt_rules(builtin_only=builtin_only) if r.get("code") in allowed]

    lines: List[str] = []
    for r in rules:
        body = str(r.get("system_prompt") or r.get("description") or r.get("instruction") or "").strip()
        if not body:
            continue
        title = str(r.get("title") or "").strip()
        if bullet_with_title and title:
            lines.append(f"- {title}: {body}")
        else:
            lines.append(body)
    return "\n".join(lines)
