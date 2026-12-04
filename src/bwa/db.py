"""Read-only warehouse connections.

DuckDB refuses to open the same file twice in one process with different settings, so every
reader in this package (results, dashboard, assistant) goes through this one function.
"""

from __future__ import annotations

from pathlib import Path

import duckdb


def open_readonly(db: Path) -> duckdb.DuckDBPyConnection:
    """Read-only connection that cannot touch files, the network or extensions."""
    return duckdb.connect(str(db), read_only=True, config={"enable_external_access": False})
