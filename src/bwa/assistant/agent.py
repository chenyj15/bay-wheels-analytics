"""Question -> SQL -> guarded execution, with one repair round on failure."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from importlib import resources

import duckdb
import pandas as pd
import sqlglot
import yaml
from sqlglot import exp

from bwa.assistant import guard
from bwa.assistant.llm import ChatClient, Message
from bwa.config import ASSISTANT_SCHEMAS

SYSTEM_RULES = """You write DuckDB SQL for a Bay Wheels bike-share warehouse.
Reply with exactly one SQL query in a ```sql code block and nothing else.

Rules:
- Use only the tables and columns listed below, always schema-qualified (e.g. core.fact_trip).
- One read-only SELECT; CTEs are fine. No DDL, DML, PRAGMA or file functions.
- To label stations, join core.dim_station on station_id with is_current = true, unless the
  question is about historical names.
- Weekday vs weekend: core.dim_date.day_type ('weekday' or 'weekend_holiday').
  Day of week: iso_day_of_week, 1 = Monday ... 7 = Sunday.
- DuckDB dialect: format dates with strftime(ts, '%Y-%m'); truncate with date_trunc('month', ts).
  MySQL functions such as date_format do not exist.
- Check each table's grain before using it. Tables ending in _day have no hour column; for
  hour-of-day questions use ops.fct_station_hour.hour or core.fact_trip.start_hour.
- Percentages are 0-100. Round only when the question asks for it.
- Return only the columns the question asks for, in a sensible order."""

CODE_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def load_fewshot() -> list[dict[str, str]]:
    text = resources.files("bwa.assistant").joinpath("fewshot.yml").read_text()
    return yaml.safe_load(text)


def build_messages(
    question: str, context: str, fewshot: list[dict[str, str]] | None
) -> list[Message]:
    messages: list[Message] = [
        {"role": "system", "content": f"{SYSTEM_RULES}\n\nSchema:\n{context}"}
    ]
    for ex in fewshot or []:
        messages.append({"role": "user", "content": ex["question"]})
        messages.append({"role": "assistant", "content": f"```sql\n{ex['sql'].strip()}\n```"})
    messages.append({"role": "user", "content": question})
    return messages


def extract_sql(text: str) -> str:
    match = CODE_BLOCK.search(text)
    sql = match.group(1) if match else text
    return sql.strip().rstrip(";").strip()


@dataclass
class Answer:
    question: str
    sql: str | None = None
    result: pd.DataFrame | None = None
    error: str | None = None
    attempts: int = 0
    latency_s: float = 0.0
    transcript: list[Message] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.error is None and self.result is not None


def ask(
    question: str,
    *,
    client: ChatClient,
    con: duckdb.DuckDBPyConnection,
    context: str,
    fewshot: list[dict[str, str]] | None = None,
    max_attempts: int = 2,
    max_rows: int = 1000,
    timeout_s: float = 20.0,
) -> Answer:
    messages = build_messages(question, context, fewshot)
    answer = Answer(question=question)
    started = time.perf_counter()
    for attempt in range(1, max_attempts + 1):
        answer.attempts = attempt
        reply = client.complete(messages)
        sql = extract_sql(reply)
        try:
            safe = guard.validate(sql, max_rows=max_rows)
            answer.sql = safe
            answer.result = guard.execute(con, safe, timeout_s=timeout_s)
            answer.error = None
            break
        except (guard.UnsafeSQL, duckdb.Error, TimeoutError) as exc:
            answer.sql = sql
            answer.error = " | ".join(
                line.strip() for line in f"{type(exc).__name__}: {exc}".splitlines() if line.strip()
            )[:800]
            hint = columns_of_referenced_tables(con, sql)
            messages = messages + [
                {"role": "assistant", "content": reply},
                {
                    "role": "user",
                    "content": f"That query failed with: {answer.error}\n"
                    + (f"Columns of the tables it used:\n{hint}\n" if hint else "")
                    + "Return a corrected query in a ```sql block.",
                },
            ]
    answer.latency_s = time.perf_counter() - started
    answer.transcript = messages
    return answer


def columns_of_referenced_tables(con: duckdb.DuckDBPyConnection, sql: str) -> str:
    """For the repair round: the real column list of each allowed table the failed SQL used.
    Small models often pick the right table and then invent a column."""
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return ""
    lines = []
    for fq in sorted({f"{t.db}.{t.name}".lower() for t in tree.find_all(exp.Table) if t.db}):
        schema_name, table = fq.split(".", 1)
        if schema_name not in ASSISTANT_SCHEMAS:
            continue
        cols = con.execute(
            """select column_name from information_schema.columns
               where table_schema = ? and table_name = ? order by ordinal_position""",
            [schema_name, table],
        ).fetchall()
        lines.append(f"{fq}: {', '.join(c[0] for c in cols)}" if cols else f"{fq}: (no such table)")
    return "\n".join(lines)
