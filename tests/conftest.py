"""Shared fixture: the synthetic sample, loaded and built once per test session."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pytest

from bwa import load, sample
from bwa.config import DBT_DIR
from bwa.db import open_readonly


def dbt_build(db: Path, target_dir: Path, *extra: str) -> subprocess.CompletedProcess:
    exe = shutil.which("dbt") or str(Path(sys.executable).with_name("dbt"))
    env = {**os.environ, "BWA_DB": str(db)}
    cmd = [
        exe,
        "build",
        "--project-dir",
        str(DBT_DIR),
        "--profiles-dir",
        str(DBT_DIR),
        "--target-path",
        str(target_dir / "target"),
        "--log-path",
        str(target_dir / "logs"),
        *extra,
    ]
    return subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)


@dataclass
class Warehouse:
    db: Path
    data_dir: Path
    manifest: Path
    injected: dict

    def con(self) -> duckdb.DuckDBPyConnection:
        return open_readonly(self.db)


@pytest.fixture(scope="session")
def warehouse(tmp_path_factory) -> Warehouse:
    root = tmp_path_factory.mktemp("bwa")
    data_dir, db = root / "sample", root / "warehouse.duckdb"
    injected = sample.generate(data_dir)
    load.load_dir(data_dir, db)
    proc = dbt_build(db, root)
    assert proc.returncode == 0, proc.stdout[-4000:]
    assert json.loads((data_dir / "_injected.json").read_text()) == injected
    return Warehouse(db, data_dir, root / "target" / "manifest.json", injected)
