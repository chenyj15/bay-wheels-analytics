"""Execution-accuracy evaluation of the Text-to-SQL assistant.

For each question in eval/questions.yml the gold SQL and the model's SQL are both run on the
same warehouse and their results compared. Two scores are reported:

* **strict** (headline): same number of columns, same rows. Column order and names are
  ignored; rows compare as a multiset, or in order when the question sets ``ordered: true``.
* **lenient**: the gold columns can be found among the predicted columns with the same rows,
  so an answer that adds a helpful extra column (the reject rate next to the file name) counts.

Values: integers compare exactly, other numbers at 3 significant figures, and a timestamp at
midnight equals the date.
"""

from __future__ import annotations

import itertools
import json
import math
import re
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

DIFFICULTIES = ("easy", "medium", "hard")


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


def _same(g: list[tuple], p: list[tuple], ordered: bool) -> bool:
    return g == p if ordered else Counter(g) == Counter(p)


def results_match(
    gold: pd.DataFrame, pred: pd.DataFrame | None, ordered: bool = False, lenient: bool = False
) -> bool:
    if pred is None or len(gold) != len(pred):
        return False
    k = gold.shape[1]
    if pred.shape[1] == k:
        return _same(_rows(gold), _rows(pred), ordered)
    if not lenient or pred.shape[1] < k:
        return False
    g = _rows(gold)
    return any(
        _same(g, _rows(pred.iloc[:, list(cols)]), ordered)
        for cols in itertools.combinations(range(pred.shape[1]), k)
    )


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
    progress=None,
) -> dict:
    records = []
    for i, q in enumerate(questions, 1):
        gold = guard.execute(con, guard.validate(q["gold_sql"], max_rows=100_000))
        ordered = q.get("ordered", False)
        try:
            ans = agent.ask(q["question"], client=client, con=con, context=context, fewshot=fewshot)
            error, sql, attempts, latency = ans.error, ans.sql, ans.attempts, ans.latency_s
            strict = ans.ok and results_match(gold, ans.result, ordered)
            lenient = ans.ok and results_match(gold, ans.result, ordered, lenient=True)
        except Exception as exc:  # the model endpoint itself failed
            error, sql, attempts, latency = f"{type(exc).__name__}: {exc}", None, 0, 0.0
            strict = lenient = False
        records.append(
            {
                "id": q["id"],
                "difficulty": q["difficulty"],
                "question": q["question"],
                "match": bool(strict),
                "match_lenient": bool(lenient),
                "executed": error is None,
                "attempts": attempts,
                "latency_s": round(latency, 2),
                "error": error,
                "sql": sql,
            }
        )
        if progress is not None:
            progress(i, len(questions), records[-1])

    def acc(rs, key="match"):
        return round(sum(r[key] for r in rs) / len(rs), 3) if rs else None

    latencies = [r["latency_s"] for r in records if r["attempts"]]
    return {
        "label": label,
        "model": client.name,
        "n": len(records),
        "execution_accuracy": acc(records),
        "execution_accuracy_lenient": acc(records, "match_lenient"),
        "by_difficulty": {
            d: acc([r for r in records if r["difficulty"] == d]) for d in DIFFICULTIES
        },
        "executed_rate": round(sum(r["executed"] for r in records) / len(records), 3),
        "repaired": sum(1 for r in records if r["match"] and r["attempts"] > 1),
        "median_latency_s": round(statistics.median(latencies), 2) if latencies else None,
        "records": records,
    }


def report_stem(report: dict) -> str:
    model = re.sub(r"[^a-z0-9.]+", "-", report["model"].split("/")[-1].lower()).strip("-")
    return f"text2sql_{model}_{report['label'] or 'full'}"


def _pct(v) -> str:
    return "" if v is None else f"{v:.1%}"


def write_report(report: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = report_stem(report)
    (out_dir / f"{stem}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    lines = [
        f"# Text-to-SQL evaluation: {report['model']}, {report['label'] or 'full'}",
        "",
        f"{report['n']} questions. Scoring rules: src/bwa/assistant/evaluate.py.",
        "",
        "| metric | value |",
        "|---|---|",
        f"| execution accuracy (strict) | {_pct(report['execution_accuracy'])} |",
        f"| execution accuracy (lenient) | {_pct(report.get('execution_accuracy_lenient'))} |",
        *(
            f"| strict, {d} | {_pct(v)} |"
            for d, v in report["by_difficulty"].items()
            if v is not None
        ),
        f"| query executed | {_pct(report['executed_rate'])} |",
        f"| fixed by the repair round | {report['repaired']} |",
        f"| median latency | {report['median_latency_s']} s |",
        "",
        "| id | difficulty | strict | lenient | attempts | error |",
        "|---|---|---|---|---|---|",
    ]
    for r in report["records"]:
        err = (r["error"] or "").replace("|", "/")[:80]
        lines.append(
            f"| {r['id']} | {r['difficulty']} | {'yes' if r['match'] else 'no'} "
            f"| {'yes' if r.get('match_lenient') else 'no'} | {r['attempts']} | {err} |"
        )
    path = out_dir / f"{stem}.md"
    path.write_text("\n".join(lines) + "\n")
    write_summary(out_dir)
    return path


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion."""
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def mcnemar_exact_p(only_a: int, only_b: int) -> float:
    """Two-sided exact McNemar test on the discordant pairs."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    probs = [math.comb(n, i) / 2**n for i in range(n + 1)]
    observed = probs[only_a]
    return min(1.0, sum(p for p in probs if p <= observed + 1e-12))


def write_summary(out_dir: Path) -> Path:
    """One table across every evaluation run in ``out_dir``, with intervals and paired tests."""
    runs = []
    for p in sorted(out_dir.glob("text2sql_*.json")):
        r = json.loads(p.read_text())
        if "records" in r:
            runs.append(r)

    rows = []
    for r in runs:
        hits = sum(x["match"] for x in r["records"])
        lo, hi = wilson_interval(hits, r["n"])
        rows.append(
            f"| {r['model']} | {r['label'] or 'full'} | {_pct(r['execution_accuracy'])} "
            f"| {lo:.0%}–{hi:.0%} | {_pct(r.get('execution_accuracy_lenient'))} "
            + "".join(f"| {_pct(r['by_difficulty'].get(d))} " for d in DIFFICULTIES)
            + f"| {_pct(r['executed_rate'])} | {r['median_latency_s']} s |"
        )

    pairs = []
    for a, b in itertools.combinations(runs, 2):
        ma = {x["id"]: x["match"] for x in a["records"]}
        mb = {x["id"]: x["match"] for x in b["records"]}
        shared = ma.keys() & mb.keys()
        if not shared:
            continue
        only_a = sum(ma[i] and not mb[i] for i in shared)
        only_b = sum(mb[i] and not ma[i] for i in shared)
        pairs.append(
            f"| {a['model'].split('/')[-1]} {a['label']} | {b['model'].split('/')[-1]} {b['label']} "
            f"| {only_a} | {only_b} | {mcnemar_exact_p(only_a, only_b):.3f} |"
        )

    text = "\n".join(
        [
            "# Text-to-SQL runs",
            "",
            "full = schema docs + worked examples; no_docs = column types only;"
            " no_fewshot = no worked examples. 95% CI is the Wilson interval on strict accuracy.",
            "",
            "| model | config | strict | 95% CI | lenient | easy | medium | hard | executed | latency |",
            "|---|---|---|---|---|---|---|---|---|---|",
            *rows,
            "",
            "## Paired comparisons (strict)",
            "",
            "Questions only A got right, only B got right, and the exact McNemar p-value. With 40",
            "questions, differences of a few questions are not evidence of a real difference.",
            "",
            "| A | B | only A | only B | p |",
            "|---|---|---|---|---|",
            *pairs,
            "",
        ]
    )
    path = out_dir / "TEXT2SQL_RUNS.md"
    path.write_text(text)
    return path
