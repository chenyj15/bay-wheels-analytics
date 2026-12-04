import json
import os

import pytest
from streamlit.testing.v1 import AppTest

from bwa import results
from bwa.config import ROOT


def test_results_files(warehouse, tmp_path):
    results.run(warehouse.db, tmp_path)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["valid_trips"] == warehouse.injected["valid_trips"]
    assert summary["backtest_shortfall_reduction_pct"] > 0
    text = (tmp_path / "RESULTS.md").read_text()
    for heading in ("## Coverage", "## Rain effect", "## Backtest"):
        assert heading in text
    assert (tmp_path / "backtest.csv").exists()


@pytest.mark.parametrize(
    "page", ["Overview", "Demand", "Rebalancing", "Backtest", "Data quality", "Ask the data"]
)
def test_dashboard_pages_render(warehouse, page, monkeypatch):
    monkeypatch.setenv("BWA_DB", str(warehouse.db))
    monkeypatch.setenv("BWA_LLM_BASE_URL", "http://127.0.0.1:9")  # nothing listens there
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=60).run()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, [e.value for e in at.exception]
    if page == "Ask the data":
        at.text_input[0].set_value("How many trips?").run()
        assert not at.exception
        assert any("Could not reach the model" in e.value for e in at.error)
    assert os.environ["BWA_DB"] == str(warehouse.db)
