from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom.adapter import StoryAtomRunResult
from pipeline.storyatom.observability import (
    TICKS_PER_USD,
    _record_storyatom_billing_row,
    harvest_storyatom_usage,
    usage_call_identities,
)
from workers.supabase_pipeline_worker import (
    _storyatom_usage_success_contract_issues,
)


def _project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project-a"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectId": "sa-a", "projectScope": "film"}),
        encoding="utf-8",
    )
    sandbox = project / "story_atom" / "sa-a"
    (sandbox / "graph").mkdir(parents=True)
    return project, sandbox


def _call(index: int, *, ticks: int | None = None) -> dict:
    row = {
        "role": f"beat_agent:{index}",
        "wave": "5",
        "provider": "xai",
        "model": "grok-4.3",
        "input_tokens": 100 + index,
        "output_tokens": 20 + index,
        "reasoning_tokens": 3,
        "cache_hit_tokens": 10,
        "total_tokens": 123 + (2 * index),
        "total_cost_usd": 0.012 + index / 1000,
    }
    if ticks is not None:
        row["provider_cost_ticks"] = ticks
        row["provider_reported_cost_usd"] = ticks / TICKS_PER_USD
    return row


def _write_usage(sandbox: Path, calls: list[dict]) -> None:
    (sandbox / "usage.json").write_text(
        json.dumps(
            {
                "format": "storyatom.usage/v4",
                "calls": calls,
                "totals": {"calls": len(calls)},
            }
        ),
        encoding="utf-8",
    )


def test_cumulative_usage_harvest_bills_only_the_invocation_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    prior = [_call(0), _call(1)]
    _write_usage(sandbox, prior)
    baseline = usage_call_identities(project)
    _write_usage(sandbox, [*prior, _call(2)])
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    _calls, summary = harvest_storyatom_usage(
        project,
        stage="stage3",
        next_sequence=0,
        already_response_ids=baseline,
    )

    assert summary["harvested"] == 1
    assert summary["skipped"] == 2
    assert recorded == [next(iter(usage_call_identities(project) - baseline))]


def test_storyatom_billing_preserves_provider_reported_ticks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict] = []
    monkeypatch.setattr(
        "core.usage_tracking.record_token_usage_sync",
        lambda **kwargs: captured.append(kwargs),
    )
    ticks = 123_456_789

    _record_storyatom_billing_row(
        _call(0, ticks=ticks),
        identity="call-1",
        stage="stage3",
        project_id="project-a",
    )

    assert captured[0]["provider_cost_ticks"] == ticks
    assert captured[0]["provider_reported_cost_usd"] == pytest.approx(
        ticks / TICKS_PER_USD
    )
    assert captured[0]["estimated_cost_usd"] == pytest.approx(0.012)


def test_native_storyatom_cli_harvests_usage_after_authoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom import cli

    project, sandbox = _project(tmp_path)
    graph = sandbox / "graph" / "project_graph.json"
    graph.write_text('{"nodes": [{"cid": "beat_0001"}]}', encoding="utf-8")
    recorded: list[str] = []
    monkeypatch.setattr(cli, "_build_engine", lambda _args: object())

    def fake_stage(_project_dir, _engine):
        _write_usage(sandbox, [_call(0)])
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=("5",),
            sandbox_dir=sandbox,
            project_id="sa-a",
        )

    monkeypatch.setattr(cli, "run_stage3", fake_stage)
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    code = cli.main(
        ["--project-dir", str(project), "--stage", "3", "--engine", "fixture"]
    )

    assert code == 0
    assert len(recorded) == 1


@pytest.mark.asyncio
async def test_worker_usage_contract_fails_closed_on_missing_rows() -> None:
    class Persistence:
        async def list_usage_unit_costs(self, _usage_job_id):
            return [
                {"metadata": {"source": "storyatom_harvest"}},
                {"metadata": {"source": "replicate"}},
            ]

    issues = await _storyatom_usage_success_contract_issues(
        Persistence(), SimpleNamespace(id="usage-1"), 2
    )

    assert issues and "only 1 durable billing row" in issues[0]


@pytest.mark.asyncio
async def test_worker_usage_contract_accepts_every_attributed_row() -> None:
    class Persistence:
        async def list_usage_unit_costs(self, _usage_job_id):
            return [
                {"metadata": {"source": "storyatom_harvest"}},
                {"metadata": {"source": "storyatom_harvest"}},
            ]

    assert await _storyatom_usage_success_contract_issues(
        Persistence(), SimpleNamespace(id="usage-1"), 2
    ) == []
