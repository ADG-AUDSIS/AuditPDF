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
Esquema relacional DDL e índices do banco local auditpdf_workspace.db.
Conforme especificação formal da Seção 8 do SAD v1.0 (CGM-Rio).
"""
import logging
import sqlite3

logger = logging.getLogger("AuditPDF.DBSchema")

SCHEMA_VERSION = 1

SCHEMA_SQL = """
-- 1. Sessões de Documentos
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL,
    original_hash TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    status TEXT DEFAULT 'ACTIVE',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 2. Metadados de Páginas
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    original_index INTEGER NOT NULL,
    rotation INTEGER DEFAULT 0,
    is_blank INTEGER DEFAULT 0,
    is_deleted INTEGER DEFAULT 0,
    thumbnail_path TEXT DEFAULT '',
    extracted_text TEXT DEFAULT NULL,
    UNIQUE(session_id, page_number)
);

-- 3. Controle de Jobs e Lotes Assíncronos
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    total_pages INTEGER NOT NULL,
    processed_pages INTEGER DEFAULT 0,
    checkpoint_page INTEGER DEFAULT 0,
    error_details TEXT DEFAULT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT DEFAULT NULL
);

-- 4. Grades Morfológicas de Tabelas
CREATE TABLE IF NOT EXISTS table_grids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    table_index INTEGER NOT NULL,
    row_count INTEGER NOT NULL,
    col_count INTEGER NOT NULL,
    bbox_coords TEXT NOT NULL
);

-- 5. Células de Tabelas com Tipagem Numérica IEEE-754
CREATE TABLE IF NOT EXISTS table_cells (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grid_id INTEGER NOT NULL REFERENCES table_grids(id) ON DELETE CASCADE,
    row_idx INTEGER NOT NULL,
    col_idx INTEGER NOT NULL,
    rowspan INTEGER DEFAULT 1,
    colspan INTEGER DEFAULT 1,
    raw_text TEXT NOT NULL,
    numeric_value REAL DEFAULT NULL,
    number_format TEXT DEFAULT NULL
);

-- 6. Entidades Mapeadas (AuditNER)
CREATE TABLE IF NOT EXISTS ner_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL,
    raw_value TEXT NOT NULL,
    normalized_value TEXT NOT NULL,
    is_valid_mod11 INTEGER DEFAULT 0,
    bbox_coords TEXT NOT NULL
);

-- 7. Catálogo de Prompts e Diretrizes de IA
CREATE TABLE IF NOT EXISTS prompt_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    is_builtin INTEGER DEFAULT 1,
    is_active INTEGER DEFAULT 1
);

-- 8. Trilha de Auditoria Imutável Local (RNF06)
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES jobs(id),
    action TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    pages_affected INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    status TEXT NOT NULL,
    details TEXT DEFAULT '',
    timestamp TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is immutable');
END;

-- Índices de Alta Performance (SAD 8.3)
CREATE INDEX IF NOT EXISTS idx_pages_session_id ON pages(session_id);
CREATE INDEX IF NOT EXISTS idx_pages_number ON pages(session_id, page_number);
CREATE INDEX IF NOT EXISTS idx_jobs_session ON jobs(session_id);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_table_grids_page_id ON table_grids(page_id);
CREATE INDEX IF NOT EXISTS idx_table_cells_grid_id ON table_cells(grid_id);
CREATE INDEX IF NOT EXISTS idx_ner_page_id ON ner_entities(page_id);
CREATE INDEX IF NOT EXISTS idx_ner_type ON ner_entities(entity_type);
CREATE INDEX IF NOT EXISTS idx_audit_logs_job_id ON audit_logs(job_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_logs_hash ON audit_logs(file_hash);
"""


def apply_schema_and_migrations(conn: sqlite3.Connection) -> None:
    """Aplica o esquema DDL e executa migrações idempotentes baseadas em PRAGMA user_version."""
    cur = conn.cursor()
    try:
        cur.execute("PRAGMA user_version;")
        row = cur.fetchone()
        current_version = int(row[0]) if row else 0
    finally:
        cur.close()

    conn.executescript(SCHEMA_SQL)

    if current_version < 1:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                DELETE FROM pages
                WHERE id NOT IN (
                    SELECT MAX(id) FROM pages GROUP BY session_id, page_number
                )
                """
            )
            cur.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_pages_session_page_unique ON pages(session_id, page_number);"
            )
            cur.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
        finally:
            cur.close()
        conn.commit()


def initialize_database() -> None:
    """Cria tabelas, índices e migrações de esquema fora de transação ativa."""
    from src.db.connection import get_connection
    conn = get_connection()
    apply_schema_and_migrations(conn)
    logger.info("Esquema do banco de dados AuditPDF inicializado com sucesso.")
