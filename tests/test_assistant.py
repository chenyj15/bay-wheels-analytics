from datetime import date

import pandas as pd
import pytest

from bwa import cli
from bwa.assistant import agent, evaluate, llm, schema
from bwa.assistant.llm import FakeClient
from bwa.config import ROOT


class _Tags:
    def __init__(self, names):
        self._names = names

    def raise_for_status(self):
        pass

    def json(self):
        return {"models": [{"name": n} for n in self._names]}


def test_ollama_check_explains_a_missing_model(monkeypatch):
    monkeypatch.setattr(llm.requests, "get", lambda *a, **k: _Tags(["llama3.2:latest"]))
    with pytest.raises(llm.ModelUnavailable, match="ollama pull qwen2.5-coder:7b"):
        llm.OllamaClient().check()
    monkeypatch.setattr(llm.requests, "get", lambda *a, **k: _Tags(["qwen2.5-coder:7b"]))
    llm.OllamaClient().check()


def test_ollama_check_explains_a_stopped_server():
    with pytest.raises(llm.ModelUnavailable, match="not reachable"):
        llm.OllamaClient(base_url="http://127.0.0.1:9").check()


def test_eval_writes_nothing_when_the_model_is_down(warehouse, tmp_path, monkeypatch):
    monkeypatch.setenv("BWA_LLM_BASE_URL", "http://127.0.0.1:9")
    code = cli.main(["eval", "--db", str(warehouse.db), "--out", str(tmp_path), "--limit", "2"])
    assert code == 2
    assert not list(tmp_path.iterdir())


def test_extract_sql_from_code_block_or_bare_text():
    assert agent.extract_sql("Here:\n```sql\nselect 1;\n```\nDone") == "select 1"
    assert agent.extract_sql("SELECT 2") == "SELECT 2"


def test_context_has_tables_docs_and_values(warehouse):
    ctx = schema.build_context(warehouse.con(), manifest_path=warehouse.manifest)
    assert "TABLE core.fact_trip -- One row per valid Bay Wheels trip" in ctx
    assert "[values: casual, member]" in ctx
    assert "raw." not in ctx and "staging." not in ctx
    bare = schema.build_context(warehouse.con(), with_docs=False)
    assert " -- " not in bare


def test_repair_round_fixes_a_bad_query(warehouse):
    client = FakeClient(
        replies=[
            "```sql\nselect count(*) from raw.trips\n```",
            "```sql\nselect count(*) from core.fact_trip\n```",
        ]
    )
    ans = agent.ask("How many trips?", client=client, con=warehouse.con(), context="", fewshot=None)
    assert ans.ok and ans.attempts == 2
    assert int(ans.result.iloc[0, 0]) == warehouse.injected["valid_trips"]
    assert "schema not allowed" in client.calls[1][-1]["content"]


def test_repair_round_lists_the_real_columns(warehouse):
    client = FakeClient(
        replies=[
            "```sql\nselect hour from ops.rebalancing_station_day\n```",
            "```sql\nselect count(*) from ops.rebalancing_station_day\n```",
        ]
    )
    ans = agent.ask("q", client=client, con=warehouse.con(), context="", fewshot=None)
    assert ans.ok and ans.attempts == 2
    repair = client.calls[1][-1]["content"]
    assert "Binder Error" in repair
    assert "ops.rebalancing_station_day: station_id, date_key, date_day" in repair


def test_gives_up_after_max_attempts(warehouse):
    client = FakeClient(replies=["drop table core.fact_trip"] * 2)
    ans = agent.ask("break it", client=client, con=warehouse.con(), context="", fewshot=None)
    assert not ans.ok and ans.attempts == 2 and "UnsafeSQL" in ans.error


def test_fewshot_becomes_prior_turns():
    shots = agent.load_fewshot()
    msgs = agent.build_messages("q?", "ctx", shots)
    assert msgs[0]["role"] == "system" and "ctx" in msgs[0]["content"]
    assert len(msgs) == 2 + 2 * len(shots) and msgs[-1] == {"role": "user", "content": "q?"}


def test_results_match_rules():
    gold = pd.DataFrame({"a": ["x", "y"], "b": [1, 2]})
    assert evaluate.results_match(gold, pd.DataFrame({"b": [2, 1], "a": ["y", "x"]}))
    assert not evaluate.results_match(
        gold, pd.DataFrame({"b": [2, 1], "a": ["y", "x"]}), ordered=True
    )
    assert not evaluate.results_match(gold, pd.DataFrame({"a": ["x", "y"]}))
    assert evaluate.results_match(pd.DataFrame({"v": [45.23]}), pd.DataFrame({"v": [45.2]}))
    assert not evaluate.results_match(pd.DataFrame({"v": [45.23]}), pd.DataFrame({"v": [46.0]}))
    assert evaluate.results_match(pd.DataFrame({"n": [3]}), pd.DataFrame({"n": [3.0]}))
    assert evaluate.results_match(
        pd.DataFrame({"d": [pd.Timestamp("2026-01-05")]}), pd.DataFrame({"d": [date(2026, 1, 5)]})
    )
    extra = pd.DataFrame({"file": ["a.csv"], "rate": [0.02]})
    assert not evaluate.results_match(pd.DataFrame({"f": ["a.csv"]}), extra)
    assert evaluate.results_match(pd.DataFrame({"f": ["a.csv"]}), extra, lenient=True)
    assert not evaluate.results_match(pd.DataFrame({"f": ["b.csv"]}), extra, lenient=True)


def test_interval_and_paired_test():
    lo, hi = evaluate.wilson_interval(23, 40)
    assert round(lo, 3) == 0.422 and round(hi, 3) == 0.715
    assert round(evaluate.mcnemar_exact_p(9, 2), 3) == 0.065
    assert evaluate.mcnemar_exact_p(3, 3) == 1.0


def test_reports_are_named_by_model_and_summarised(tmp_path):
    base = {
        "n": 1,
        "by_difficulty": {"easy": 1.0, "medium": None, "hard": None},
        "executed_rate": 1.0,
        "repaired": 0,
        "median_latency_s": 1.0,
        "records": [],
    }
    for model, label, acc in [
        ("ollama/qwen2.5-coder:3b", "full", 0.5),
        ("ollama/qwen2.5-coder:3b", "no_docs", 0.3),
    ]:
        report = {
            **base,
            "model": model,
            "label": label,
            "execution_accuracy": acc,
            "execution_accuracy_lenient": acc,
        }
        evaluate.write_report(report, tmp_path)
    assert (tmp_path / "text2sql_qwen2.5-coder-3b_full.md").exists()
    summary = (tmp_path / "TEXT2SQL_RUNS.md").read_text()
    assert "| ollama/qwen2.5-coder:3b | full | 50.0% |" in summary
    assert "| ollama/qwen2.5-coder:3b | no_docs | 30.0% |" in summary


def test_eval_with_gold_answers_scores_100(warehouse):
    questions = evaluate.load_questions(ROOT / "eval" / "questions.yml")
    gold = {q["question"]: q["gold_sql"] for q in questions}
    client = FakeClient(fn=lambda m: f"```sql\n{gold[m[-1]['content']]}\n```")
    report = evaluate.run(questions, client=client, con=warehouse.con(), context="", fewshot=None)
    assert report["execution_accuracy"] == 1.0, [
        r["id"] for r in report["records"] if not r["match"]
    ]


def test_eval_reports_wrong_answers(warehouse):
    questions = evaluate.load_questions(ROOT / "eval" / "questions.yml")[:3]
    client = FakeClient(fn=lambda m: "select 42")
    report = evaluate.run(questions, client=client, con=warehouse.con(), context="", fewshot=None)
    assert report["execution_accuracy"] == 0.0 and report["executed_rate"] == 1.0
