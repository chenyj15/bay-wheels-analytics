"""Static checks on model-written SQL, and a locked-down way to run it.

Defence in depth, because the SQL comes from a language model:

1. Parse with sqlglot (DuckDB dialect). Exactly one statement, and it must be a query.
2. No DDL/DML/session statements anywhere in the tree.
3. Every table reference is schema-qualified into an allowed schema, or names a CTE.
   Table functions (read_csv, range, duckdb_tables(), ...) and file paths are rejected.
4. A LIMIT is added when the outer query has none.
5. Execution uses a read-only connection with external access disabled and a timeout.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable

import duckdb
import pandas as pd
import sqlglot
from sqlglot import exp

from bwa.config import ASSISTANT_SCHEMAS
from bwa.db import open_readonly  # noqa: F401  (re-exported for callers of the guard)

_FORBIDDEN = tuple(
    getattr(exp, name)
    for name in (
        "Insert",
        "Update",
        "Delete",
        "Merge",
        "Create",
        "Drop",
        "Alter",
        "Command",
        "Copy",
        "Pragma",
        "Set",
        "Use",
        "Attach",
        "Detach",
        "Transaction",
        "Commit",
        "Rollback",
        "Describe",
        "Install",
        "Grant",
        "Summarize",
    )
    if hasattr(exp, name)
)
_FORBIDDEN_FUNCTION_PREFIXES = ("read_", "glob", "sniff_", "parquet_", "getenv", "query")


class UnsafeSQL(ValueError):
    """The SQL failed a static check and was not executed."""


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def validate(
    sql: str, allowed_schemas: Iterable[str] = ASSISTANT_SCHEMAS, max_rows: int = 1000
) -> str:
    """Return a safe, LIMIT-ed version of ``sql`` or raise UnsafeSQL."""
    allowed = {s.lower() for s in allowed_schemas}
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQL(f"could not parse SQL: {exc}") from exc
    if len(statements) != 1:
        raise UnsafeSQL(f"expected exactly one statement, got {len(statements)}")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL(f"only SELECT queries are allowed, got {type(tree).__name__}")

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise UnsafeSQL(f"statement type not allowed: {type(node).__name__}")
        if isinstance(node, exp.Func) and _function_name(node).startswith(
            _FORBIDDEN_FUNCTION_PREFIXES
        ):
            raise UnsafeSQL(f"function not allowed: {_function_name(node)}")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSQL(f"table functions are not allowed: {table.sql(dialect='duckdb')}")
        if table.catalog:
            raise UnsafeSQL(f"catalog-qualified names are not allowed: {table.sql()}")
        schema = table.db.lower()
        if not schema:
            if table.name.lower() in cte_names:
                continue
            raise UnsafeSQL(f"table must be schema-qualified: {table.name}")
        if schema not in allowed:
            raise UnsafeSQL(f"schema not allowed: {schema} (allowed: {', '.join(sorted(allowed))})")

    if tree.args.get("limit") is None:
        tree = tree.limit(max_rows)
    return tree.sql(dialect="duckdb")


def execute(con: duckdb.DuckDBPyConnection, sql: str, timeout_s: float = 20.0) -> pd.DataFrame:
    """Run already-validated SQL, interrupting it after ``timeout_s`` seconds."""
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        return con.execute(sql).df()
    except duckdb.InterruptException as exc:
        raise TimeoutError(f"query exceeded {timeout_s:.0f}s") from exc
    finally:
        timer.cancel()
