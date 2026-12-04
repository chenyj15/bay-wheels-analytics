from collections import Counter
from pathlib import Path

import pytest

from bwa.assistant import agent, evaluate, guard
from bwa.config import ROOT

QUESTIONS = evaluate.load_questions(ROOT / "eval" / "questions.yml")


def test_set_shape():
    assert len(QUESTIONS) == 40
    assert Counter(q["difficulty"] for q in QUESTIONS) == {"easy": 15, "medium": 16, "hard": 9}


def test_no_overlap_with_fewshot_examples():
    shots = {s["question"].strip().lower() for s in agent.load_fewshot()}
    assert not shots & {q["question"].strip().lower() for q in QUESTIONS}


@pytest.mark.parametrize("q", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_gold_sql_passes_the_guard_and_returns_rows(q, warehouse):
    df = guard.execute(warehouse.con(), guard.validate(q["gold_sql"], max_rows=100_000))
    assert len(df) > 0
    assert not df.isna().all(axis=None)


def test_questions_file_is_where_the_cli_expects_it():
    assert Path(ROOT / "eval" / "questions.yml").exists()
