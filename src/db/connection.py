"""
Gerenciamento de conexões com o banco SQLite local em modo WAL de alta performance.
AuditPDF - CGM-Rio.
"""
import sqlite3
import threading
from typing import Generator
from contextlib import contextmanager

from src.config.constants import DB_PATH

_thread_local = threading.local()
_schema_lock = threading.Lock()
_initialized_db_paths = set()

def configure_pragmas(conn: sqlite3.Connection) -> None:
    """Configura PRAGMAs de alto rendimento para concorrência e integridade sem locks."""
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA synchronous = NORMAL;")
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA temp_store = MEMORY;")
    cursor.execute("PRAGMA cache_size = -32000;")  # 32 MB de cache em RAM
    cursor.execute("PRAGMA busy_timeout = 30000;") # 30 segundos antes de timeout
    cursor.close()

def _ensure_schema_initialized(conn: sqlite3.Connection, db_path_str: str) -> None:
    """Garante criação idempotente do esquema DDL na primeira conexão ao banco."""
    if db_path_str in _initialized_db_paths:
        return
    with _schema_lock:
        if db_path_str in _initialized_db_paths:
            return
        from src.db.schema import SCHEMA_SQL
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        _initialized_db_paths.add(db_path_str)

def get_connection() -> sqlite3.Connection:
    """Retorna ou cria uma conexão SQLite dedicada à thread atual."""
    if not hasattr(_thread_local, "connection") or _thread_local.connection is None:
        db_str = str(DB_PATH)
        conn = sqlite3.connect(
            db_str,
            timeout=30.0,
            check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        configure_pragmas(conn)
        _ensure_schema_initialized(conn, db_str)
        _thread_local.connection = conn
    return _thread_local.connection

@contextmanager
def get_db_cursor() -> Generator[sqlite3.Cursor, None, None]:
    """Context manager para operações transacionais seguras."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()

def close_connection() -> None:
    """Encerra a conexão SQLite associada à thread atual de forma limpa."""
    conn = getattr(_thread_local, "connection", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        _thread_local.connection = None
