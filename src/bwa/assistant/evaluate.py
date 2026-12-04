"""Execution-accuracy evaluation of the Text-to-SQL assistant.

For each question in eval/questions.yml the gold SQL and the model's SQL are both run on the
same warehouse and their results compared:

* column order and names are ignored; the number of columns must match
* rows are compared as a multiset, or in order when the question sets ``ordered: true``
* integers compare exactly; other numbers at 3 significant figures; a timestamp at midnight
  equals the date
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from bwa.assistant import agent, guard
from bwa.assistant.llm import ChatClient


def _norm(value):
    if value is None or value is pd.NaT:
        return ("null",)
    if isinstance(value, (bool, np.bool_)):
        return ("bool", bool(value))
    if isinstance(value, (int, np.integer)):
        return ("num", int(value))
    if isinstance(value, (float, np.floating, Decimal)):
        f = float(value)
        if math.isnan(f):
            return ("null",)
        if f.is_integer():
            return ("num", int(f))
        return ("num", float(f"{f:.3g}"))
    if isinstance(value, (pd.Timestamp, datetime)):
        ts = pd.Timestamp(value)
        if ts == ts.normalize():
            return ("text", ts.date().isoformat())
        return ("text", ts.isoformat())
    if isinstance(value, date):
        return ("text", value.isoformat())
    return ("text", str(value).strip())


def _rows(df: pd.DataFrame) -> list[tuple]:
    return [
        tuple(sorted((_norm(v) for v in row), key=repr))
        for row in df.astype(object).itertuples(index=False, name=None)
    ]


def results_match(gold: pd.DataFrame, pred: pd.DataFrame | None, ordered: bool = False) -> bool:
    if pred is None or gold.shape[1] != pred.shape[1] or len(gold) != len(pred):
        return False
    g, p = _rows(gold), _rows(pred)
    return g == p if ordered else Counter(g) == Counter(p)


def load_questions(path: Path) -> list[dict]:
    items = yaml.safe_load(path.read_text())
    ids = [q["id"] for q in items]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate question ids")
    return items


def run(
    questions: list[dict],
    *,
    client: ChatClient,
    con,
    context: str,
    fewshot: list[dict] | None,
    label: str = "",
) -> dict:
    records = []
    for q in questions:
        gold = guard.execute(con, guard.validate(q["gold_sql"], max_rows=100_000))
        try:
            ans = agent.ask(q["question"], client=client, con=con, context=context, fewshot=fewshot)
            error, sql, attempts, latency = ans.error, ans.sql, ans.attempts, ans.latency_s
            match = ans.ok and results_match(gold, ans.result, q.get("ordered", False))
        except Exception as exc:  # the model endpoint itself failed
            error, sql, attempts, latency, match = (
                f"{type(exc).__name__}: {exc}",
                None,
                0,
                0.0,
                False,
            )
        records.append(
            {
                "id": q["id"],
                "difficulty": q["difficulty"],
                "question": q["question"],
                "match": bool(match),
                "executed": error is None,
                "attempts": attempts,
                "latency_s": round(latency, 2),
                "error": error,
                "sql": sql,
            }
        )

    def acc(rs):
        return round(sum(r["match"] for r in rs) / len(rs), 3) if rs else None

    latencies = [r["latency_s"] for r in records if r["attempts"]]
    return {
        "label": label,
        "model": client.name,
        "n": len(records),
        "execution_accuracy": acc(records),
        "by_difficulty": {
            d: acc([r for r in records if r["difficulty"] == d]) for d in ("easy", "medium", "hard")
        },
        "executed_rate": round(sum(r["executed"] for r in records) / len(records), 3),
        "repaired": sum(1 for r in records if r["match"] and r["attempts"] > 1),
        "median_latency_s": round(statistics.median(latencies), 2) if latencies else None,
        "records": records,
    }


def write_report(report: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"text2sql_{report['label']}" if report["label"] else "text2sql"
    (out_dir / f"{stem}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    lines = [
        f"# Text-to-SQL evaluation: {report['label'] or 'default'}",
        "",
        f"Model `{report['model']}`, {report['n']} questions.",
        "",
        "| metric | value |",
        "|---|---|",
        f"| execution accuracy | {report['execution_accuracy']:.1%} |",
        *(
            f"| accuracy ({d}) | {v:.1%} |"
            for d, v in report["by_difficulty"].items()
            if v is not None
        ),
        f"| query executed | {report['executed_rate']:.1%} |",
        f"| fixed by the repair round | {report['repaired']} |",
        f"| median latency | {report['median_latency_s']} s |",
        "",
        "| id | difficulty | match | attempts | error |",
        "|---|---|---|---|---|",
    ]
    for r in report["records"]:
        err = (r["error"] or "").replace("|", "/")[:80]
        lines.append(
            f"| {r['id']} | {r['difficulty']} | {'yes' if r['match'] else 'no'} "
            f"| {r['attempts']} | {err} |"
        )
    path = out_dir / f"{stem}.md"
    path.write_text("\n".join(lines) + "\n")
    return path
