import duckdb
import os
import sys
from pathlib import Path

# Get the parent directory of src (which is the backend directory)
_backend_dir = Path(__file__).resolve().parent.parent

# Add the backend directory to path to allow imports from src
if str(_backend_dir) not in sys.path:
    sys.path.insert(0, str(_backend_dir))

from src.config import DB_PATH, IIS_MODE
from threading import RLock
from contextlib import contextmanager

LOCK = RLock()


@contextmanager
def get_db_connection():
    """Get a database connection with automatic directory creation.

    DuckDB creates the database file automatically on connect.
    No manual file creation or PRAGMA statements needed.
    """
    with LOCK:
        if IIS_MODE:
            if not DB_PATH.is_file():
                raise FileNotFoundError("The configured DuckDB database is missing.")
        else:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(str(DB_PATH))
        try:
            yield conn
        finally:
            conn.close()


def get_table_names():
    """Return list of table names in the database."""
    with get_db_connection() as conn:
        result = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY table_name"
        ).fetchall()
        return [row[0] for row in result]
