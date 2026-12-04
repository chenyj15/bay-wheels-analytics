"""Schema context for the prompt: tables, columns, types, dbt descriptions, sample values."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from bwa.config import ASSISTANT_SCHEMAS, DBT_DIR

MAX_LISTED_VALUES = 12


def dbt_descriptions(manifest_path: Path | None = None) -> dict[str, dict]:
    """{'core.fact_trip': {'description': ..., 'columns': {col: description}}} from dbt."""
    path = manifest_path or DBT_DIR / "target" / "manifest.json"
    if not path.exists():
        return {}
    manifest = json.loads(path.read_text())
    out: dict[str, dict] = {}
    for node in manifest.get("nodes", {}).values():
        if node.get("resource_type") != "model":
            continue
        key = f"{node['schema']}.{node.get('alias') or node['name']}".lower()
        out[key] = {
            "description": " ".join((node.get("description") or "").split()),
            "columns": {
                name.lower(): " ".join((col.get("description") or "").split())
                for name, col in node.get("columns", {}).items()
            },
        }
    return out


def build_context(
    con: duckdb.DuckDBPyConnection,
    *,
    with_docs: bool = True,
    manifest_path: Path | None = None,
    schemas: frozenset[str] = ASSISTANT_SCHEMAS,
) -> str:
    """Compact text description of every table the assistant may query."""
    docs = dbt_descriptions(manifest_path) if with_docs else {}
    placeholders = ", ".join("?" for _ in schemas)
    cols = con.execute(
        f"""select table_schema, table_name, column_name, data_type
            from information_schema.columns
            where table_schema in ({placeholders})
            order by table_schema, table_name, ordinal_position""",
        sorted(schemas),
    ).fetchall()

    tables: dict[str, list[tuple[str, str]]] = {}
    for schema, table, column, dtype in cols:
        tables.setdefault(f"{schema}.{table}", []).append((column, dtype))

    lines: list[str] = []
    for fq, columns in tables.items():
        doc = docs.get(fq.lower(), {})
        header = f"TABLE {fq}"
        if doc.get("description"):
            header += f" -- {doc['description']}"
        lines.append(header)
        for column, dtype in columns:
            line = f"  {column} {dtype}"
            note = doc.get("columns", {}).get(column.lower(), "")
            if with_docs and dtype == "VARCHAR":
                values = _small_domain(con, fq, column)
                if values:
                    note = (note + " " if note else "") + f"[values: {', '.join(values)}]"
            if note:
                line += f" -- {note}"
            lines.append(line)
        lines.append("")
    return "\n".join(lines).strip()


def _small_domain(con: duckdb.DuckDBPyConnection, table: str, column: str) -> list[str] | None:
    rows = con.execute(
        f'select distinct "{column}" from {table} where "{column}" is not null '
        f"order by 1 limit {MAX_LISTED_VALUES + 1}"
    ).fetchall()
    if not rows or len(rows) > MAX_LISTED_VALUES:
        return None
    return [str(r[0]) for r in rows]
