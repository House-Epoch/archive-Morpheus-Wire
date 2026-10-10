import json

import pytest

from pipeline.media.higgsfield_budget import HiggsfieldBudgetGuard


def test_quote_ledger_persists_and_refuses_duplicate_only(tmp_path):
    path = tmp_path / "budget.json"
    guard = HiggsfieldBudgetGuard(path, 1.0)
    guard.pre_submit(job_key="cast", quote=0.5)
    guard.record(job_key="cast", model="text2image_soul_v2", quote=0.5, result={"id": "j1"})
    assert json.loads(path.read_text(encoding="utf-8"))["charged"] == 0.5
    with pytest.raises(RuntimeError, match="Duplicate"):
        guard.pre_submit(job_key="cast", quote=0.1)
    guard.pre_submit(job_key="video", quote=1000.0)


def test_quote_ledger_retains_historical_cap_for_reporting(tmp_path):
    guard = HiggsfieldBudgetGuard(tmp_path / "budget.json", 1.0)
    guard.record(job_key="one", model="a", quote=1.0, result={"id": "j1"})
    assert guard.charged == 1.0
