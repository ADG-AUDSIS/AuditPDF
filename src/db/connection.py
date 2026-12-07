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
Gerenciamento de conexões com o banco SQLite local em modo WAL de alta performance.
AuditPDF - CGM-Rio.
"""
import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from src.config.constants import DB_PATH

logger = logging.getLogger("AuditPDF.DB")

_thread_local = threading.local()
_schema_lock = threading.Lock()
_conn_lock = threading.Lock()
_all_connections: dict[sqlite3.Connection, int] = {}
_initialized_db_paths = set()

def configure_pragmas(conn: sqlite3.Connection) -> None:
    """Configura PRAGMAs de alto rendimento para concorrência e integridade sem locks."""
    cache_kb = -32000 if threading.current_thread() is threading.main_thread() else -4000
    cursor = conn.cursor()
    cursor.execute("PRAGMA busy_timeout = 30000;")  # Define timeout antes do journal_mode WAL
    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA synchronous = NORMAL;")
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA temp_store = MEMORY;")
    cursor.execute(f"PRAGMA cache_size = {cache_kb};")
    cursor.close()

def _ensure_schema_initialized(conn: sqlite3.Connection, db_path_str: str, force: bool = False) -> None:
    """Garante criação idempotente do esquema DDL e migrações na primeira conexão ao banco."""
    if not force and db_path_str != ":memory:" and db_path_str in _initialized_db_paths:
        return
    with _schema_lock:
        if not force and db_path_str != ":memory:" and db_path_str in _initialized_db_paths:
            return
        from src.db.schema import apply_schema_and_migrations
        apply_schema_and_migrations(conn)
        if db_path_str != ":memory:":
            _initialized_db_paths.add(db_path_str)


def get_connection() -> sqlite3.Connection:
    """Retorna ou cria uma conexão SQLite dedicada à thread atual."""
    db_str = str(DB_PATH)
    existing = getattr(_thread_local, "connection", None)
    cached_path = getattr(_thread_local, "db_path", None)
    db_missing = db_str != ":memory:" and not Path(db_str).is_file()

    if existing is not None and (cached_path != db_str or db_missing):
        close_connection()
        existing = None

    if existing is None:
        existed_before = db_str != ":memory:" and Path(db_str).is_file()
        if db_str != ":memory:":
            Path(db_str).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            db_str,
            timeout=30.0,
        )
        try:
            conn.row_factory = sqlite3.Row
            configure_pragmas(conn)
            _ensure_schema_initialized(conn, db_str, force=(not existed_before or db_str == ":memory:"))
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise
        with _conn_lock:
            _all_connections[conn] = threading.get_ident()
        _thread_local.connection = conn
        _thread_local.db_path = db_str
        _thread_local.tx_depth = 0
    return _thread_local.connection


@contextmanager
def get_db_cursor() -> Generator[sqlite3.Cursor, None, None]:
    """Context manager para operações transacionais seguras (com suporte a aninhamento via SAVEPOINT)."""
    conn = get_connection()
    depth = int(getattr(_thread_local, "tx_depth", 0))
    cursor = conn.cursor()
    sp_name = f"sp_{depth}" if depth > 0 else None
    if sp_name is not None:
        cursor.execute(f"SAVEPOINT {sp_name};")
    _thread_local.tx_depth = depth + 1
    try:
        yield cursor
        if sp_name is not None:
            cursor.execute(f"RELEASE SAVEPOINT {sp_name};")
        else:
            conn.commit()
    except Exception:
        if sp_name is not None:
            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT {sp_name};")
                cursor.execute(f"RELEASE SAVEPOINT {sp_name};")
            except Exception:
                pass
        else:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        _thread_local.tx_depth = depth
        cursor.close()


def close_connection() -> None:
    """Encerra a conexão SQLite associada à thread atual de forma limpa."""
    conn = getattr(_thread_local, "connection", None)
    if conn is not None:
        with _conn_lock:
            _all_connections.pop(conn, None)
        try:
            conn.close()
        except Exception as exc:
            logger.debug(f"Falha ao fechar conexão SQLite da thread: {exc}")
        _thread_local.connection = None
        _thread_local.db_path = None
        _thread_local.tx_depth = 0


def close_all_connections() -> None:
    """Encerra conexões SQLite da thread atual e descarta referências órfãs de threads já finalizadas."""
    cur_tid = threading.get_ident()
    alive_tids = {t.ident for t in threading.enumerate() if t.ident is not None}
    with _conn_lock:
        items = list(_all_connections.items())
        for conn, tid in items:
            if tid == cur_tid or tid not in alive_tids:
                _all_connections.pop(conn, None)

    for conn, tid in items:
        if tid != cur_tid:
            if tid not in alive_tids:
                logger.debug("Descartada referência órfã de conexão SQLite da thread encerrada %s.", tid)
            else:
                logger.debug("Conexão SQLite pertencente à thread %s mantida para fechamento na própria thread.", tid)
            continue
        try:
            conn.close()
        except Exception as exc:
            logger.debug(f"Falha ao fechar conexão SQLite: {exc}")
    _thread_local.connection = None
    _thread_local.db_path = None
    _thread_local.tx_depth = 0
