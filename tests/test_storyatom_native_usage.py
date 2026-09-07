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
    load_usage,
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


def _write_agent_usage(
    sandbox: Path,
    call: dict,
    *,
    name: str = "main",
    ticks: int = 123_456_789,
) -> None:
    target = (
        sandbox
        / "agents"
        / f"wave_{call['wave']}"
        / call["role"].split(":", 1)[0]
        / f"{name}.usage.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "agent": call["role"],
                "wave": call["wave"],
                "provider": call["provider"],
                "model": call["model"],
                "response_id": call.get("response_id"),
                "target": call.get("target"),
                "prefix_hash": call.get("prefix_hash"),
                "input_tokens": call["input_tokens"],
                "output_tokens": call["output_tokens"],
                "raw": {
                    "prompt_tokens": call["input_tokens"],
                    "completion_tokens": call["output_tokens"],
                    "total_tokens": call["total_tokens"],
                    "cost_in_usd_ticks": ticks,
                },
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


def test_execution_frontier_keeps_observability_but_rejects_replayed_wave_billing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(
        sandbox,
        [
            {**_call(0), "response_id": "behind-frontier", "wave": "1"},
            {**_call(1), "response_id": "at-frontier", "wave": "3"},
        ],
    )
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    calls, summary = harvest_storyatom_usage(
        project,
        stage="stage1",
        next_sequence=0,
        allowed_waves={"3", "3.2", "3.4", "3.5"},
    )

    assert {call.response_id for call in calls} == {"behind-frontier", "at-frontier"}
    assert recorded == []
    assert summary["frontierViolations"] == [
        {"identity": "behind-frontier", "wave": "1", "role": "beat_agent:0"}
    ]


def test_execution_frontier_violation_makes_mixed_settlement_atomic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(
        sandbox,
        [
            {**_call(0), "response_id": "authorized", "wave": "3"},
            {**_call(1), "response_id": "replayed", "wave": "1"},
        ],
    )
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    _calls, summary = harvest_storyatom_usage(
        project,
        stage="stage1",
        next_sequence=0,
        allowed_waves={"3", "3.2", "3.4", "3.5"},
    )

    assert recorded == []
    assert [item["identity"] for item in summary["frontierViolations"]] == [
        "replayed"
    ]


def test_checkpoint_harvest_skips_cumulative_older_waves_without_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(
        sandbox,
        [
            {**_call(0), "response_id": "historical", "wave": "1"},
            {**_call(1), "response_id": "new-suffix", "wave": "3"},
        ],
    )
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    _calls, summary = harvest_storyatom_usage(
        project,
        stage="stage1",
        next_sequence=0,
        already_response_ids={"historical"},
        allowed_waves={"3", "3.2", "3.4", "3.5"},
    )

    assert summary["frontierViolations"] == []
    assert recorded == ["new-suffix"]


def test_retry_envelopes_are_keyed_by_call_identity_not_reused_sequence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    first = {**_call(0), "response_id": "provider-call-first"}
    second = {**_call(0), "response_id": "provider-call-retry"}
    _write_usage(sandbox, [first])
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda *_args, **_kwargs: None,
    )

    first_calls, _summary = harvest_storyatom_usage(
        project,
        stage="stage4",
        next_sequence=0,
    )
    _write_usage(sandbox, [first, second])
    retry_calls, _summary = harvest_storyatom_usage(
        project,
        stage="stage4",
        next_sequence=0,
        already_response_ids={"provider-call-first"},
    )

    first_path = first_calls[0].output_artifact_path
    retry_path = retry_calls[0].output_artifact_path
    assert first_path != retry_path
    assert (project / first_path).is_file()
    assert (project / retry_path).is_file()


def test_stale_nonempty_aggregate_merges_new_agent_call_for_failure_harvest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    prior = _call(0)
    current = _call(1)
    _write_usage(sandbox, [prior])
    baseline = usage_call_identities(project)
    _write_agent_usage(sandbox, current)
    reconciled = load_usage(project)
    assert reconciled is not None
    assert reconciled["totals"]["total_cost_usd"] == pytest.approx(
        prior["total_cost_usd"] + 123_456_789 / TICKS_PER_USD
    )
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
    assert len(recorded) == 1


def test_agent_rollup_then_aggregate_representation_does_not_rebill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    prior = _call(0)
    _write_usage(sandbox, [])
    _write_agent_usage(sandbox, prior)
    baseline = usage_call_identities(project)
    _write_usage(sandbox, [prior])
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

    assert summary["harvested"] == 0
    assert recorded == []


def test_matching_agent_row_enriches_aggregate_without_duplicate_call(
    tmp_path: Path,
) -> None:
    project, sandbox = _project(tmp_path)
    prior = _call(0)
    _write_usage(sandbox, [prior])
    ticks = 222_333_444
    _write_agent_usage(sandbox, prior, ticks=ticks)

    usage = load_usage(project)

    assert usage is not None
    assert len(usage["calls"]) == 1
    assert usage["calls"][0]["provider_cost_ticks"] == ticks


def test_legacy_aggregate_without_optional_request_fields_merges_agent_receipt(
    tmp_path: Path,
) -> None:
    project, sandbox = _project(tmp_path)
    agent = {
        **_call(0),
        "target": "source_rows_0001_0024",
        "prefix_hash": "durable-prefix",
    }
    aggregate = dict(agent)
    aggregate.pop("target")
    aggregate.pop("prefix_hash")
    _write_usage(sandbox, [aggregate])
    _write_agent_usage(sandbox, agent, ticks=333_444_555)

    usage = load_usage(project)

    assert usage is not None
    assert len(usage["calls"]) == 1
    assert usage["calls"][0]["target"] == "source_rows_0001_0024"
    assert usage["calls"][0]["provider_cost_ticks"] == 333_444_555


def test_fingerprint_matches_when_only_agent_row_has_external_id(
    tmp_path: Path,
) -> None:
    project, sandbox = _project(tmp_path)
    aggregate = _call(0)
    agent = {**aggregate, "response_id": "agent-call"}
    _write_usage(sandbox, [aggregate])
    _write_agent_usage(sandbox, agent)

    usage = load_usage(project)

    assert usage is not None
    assert len(usage["calls"]) == 1
    assert usage["calls"][0]["response_id"] == "agent-call"


def test_distinct_external_ids_never_merge_on_equal_fingerprints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    aggregate = {**_call(0), "response_id": "aggregate-call"}
    agent = {**_call(0), "response_id": "agent-call"}
    _write_usage(sandbox, [aggregate])
    _write_agent_usage(sandbox, agent)
    usage = load_usage(project)
    assert usage is not None
    assert len(usage["calls"]) == 2
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    _calls, summary = harvest_storyatom_usage(
        project,
        stage="stage3",
        next_sequence=0,
    )

    assert summary["harvested"] == 2
    assert set(recorded) == {"aggregate-call", "agent-call"}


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
    # Provider-reported ticks are the charge; the vendor estimate is advisory
    # metadata only (WP-12 Part D, D-11).
    assert captured[0]["estimated_cost_usd"] is None
    assert captured[0]["metadata"]["story_atom_estimate_usd"] == pytest.approx(0.012)


def test_storyatom_billing_uses_valid_fallback_after_malformed_cost_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict] = []
    monkeypatch.setattr(
        "core.usage_tracking.record_token_usage_sync",
        lambda **kwargs: captured.append(kwargs),
    )
    raw = _call(0)
    raw.update(
        {
            "provider_cost_ticks": "not-a-number",
            "cost_in_usd_ticks": 456_789_123,
            "provider_reported_cost_usd": "also-not-a-number",
        }
    )

    _record_storyatom_billing_row(
        raw,
        identity="call-fallback",
        stage="stage3",
        project_id="project-a",
    )

    assert captured[0]["provider_cost_ticks"] == 456_789_123
    assert captured[0]["provider_reported_cost_usd"] == pytest.approx(
        456_789_123 / TICKS_PER_USD
    )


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


@pytest.mark.parametrize('vendor_code', [2, 75, 124, 1])
def test_native_cli_preserves_vendor_failure_class_and_settles_paid_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vendor_code: int,
) -> None:
    from pipeline.storyatom import cli

    project, sandbox = _project(tmp_path)
    recorded = []
    monkeypatch.setattr(cli, '_build_engine', lambda _args: object())

    def failed_stage(_project_dir, _engine):
        _write_usage(sandbox, [_call(0)])
        return StoryAtomRunResult(ok=False, returncode=vendor_code, phases=('5',),
                                  sandbox_dir=sandbox, project_id='sa-a',
                                  stderr_tail='authoring_incomplete: unresolved canonical body ID')

    monkeypatch.setattr(cli, 'run_stage3', failed_stage)
    monkeypatch.setattr('pipeline.storyatom.observability._record_storyatom_billing_row',
                        lambda _raw, *, identity, **_kwargs: recorded.append(identity))
    assert cli.main(['--project-dir', str(project), '--stage', '3', '--engine', 'fixture']) == vendor_code
    assert len(recorded) == 1


def test_stage1_cli_fails_closed_when_execution_frontier_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom import cli

    project, sandbox = _project(tmp_path)
    (sandbox / "graph" / "project_graph.json").write_text(
        '{"nodes": [{"cid": "beat_0001"}]}', encoding="utf-8"
    )
    monkeypatch.setattr(cli, "_build_engine", lambda _args: object())
    def fake_stage1(_project_dir, _engine):
        _write_usage(sandbox, [{**_call(0), "response_id": "unreceipted", "wave": "1"}])
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=("1",),
            sandbox_dir=sandbox,
            project_id="sa-a",
        )

    monkeypatch.setattr(cli, "run_stage1", fake_stage1)

    code = cli.main(
        ["--project-dir", str(project), "--stage", "1", "--engine", "fixture"]
    )

    assert code == 2


def test_stage1_cli_preserves_pre_dispatch_failure_without_frontier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom import cli

    project, sandbox = _project(tmp_path)
    monkeypatch.setattr(cli, "_build_engine", lambda _args: object())
    monkeypatch.setattr(
        cli,
        "run_stage1",
        lambda _project_dir, _engine: StoryAtomRunResult(
            ok=False,
            returncode=9,
            phases=("intake",),
            sandbox_dir=sandbox,
            project_id="sa-a",
        ),
    )

    code = cli.main(
        ["--project-dir", str(project), "--stage", "1", "--engine", "fixture"]
    )

    assert code == 1


def test_stage1_cli_fails_closed_on_execution_frontier_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom import cli
    from pipeline.storyatom.adapter import _write_execution_frontier

    project, sandbox = _project(tmp_path)
    (sandbox / "graph" / "project_graph.json").write_text(
        '{"nodes": [{"cid": "beat_0001"}]}', encoding="utf-8"
    )
    _write_execution_frontier(
        sandbox,
        project_id="sa-a",
        wave_plan=("1", "3"),
        requested_waves=("3",),
    )
    monkeypatch.setattr(cli, "_build_engine", lambda _args: object())

    def fake_stage1(_project_dir, _engine):
        _write_usage(
            sandbox, [{**_call(0), "response_id": "outside-plan", "wave": "9"}]
        )
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=("1",),
            sandbox_dir=sandbox,
            project_id="sa-a",
        )

    monkeypatch.setattr(
        cli,
        "run_stage1",
        fake_stage1,
    )
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda *_args, **_kwargs: pytest.fail("outside-plan wave must not be billed"),
    )

    code = cli.main(
        ["--project-dir", str(project), "--stage", "1", "--engine", "fixture"]
    )

    assert code == 2


def test_stage1_cli_settles_checkpointed_prefix_from_receipted_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom import cli
    from pipeline.storyatom.adapter import _write_execution_frontier

    project, sandbox = _project(tmp_path)
    (sandbox / "graph" / "project_graph.json").write_text(
        '{"nodes": [{"cid": "beat_0001"}]}', encoding="utf-8"
    )
    _write_execution_frontier(
        sandbox,
        project_id="sa-a",
        wave_plan=("1", "3"),
        requested_waves=("3",),
    )
    monkeypatch.setattr(cli, "_build_engine", lambda _args: object())

    def fake_stage1(_project_dir, _engine):
        _write_usage(
            sandbox, [{**_call(0), "response_id": "checkpoint-prefix", "wave": "1"}]
        )
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=("3",),
            sandbox_dir=sandbox,
            project_id="sa-a",
        )

    monkeypatch.setattr(cli, "run_stage1", fake_stage1)
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    code = cli.main(
        ["--project-dir", str(project), "--stage", "1", "--engine", "fixture"]
    )

    assert code == 0
    assert recorded == ["checkpoint-prefix"]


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

def test_storyatom_billing_retains_astra_cache_write_usage(monkeypatch):
    captured=[]
    monkeypatch.setattr('core.usage_tracking.record_token_usage_sync', lambda **kwargs: captured.append(kwargs))
    raw=_call(0)
    raw.update(provider='openai',model='gpt-6-astra',provider_usage={'raw':{'prompt_tokens_details':{'cache_write_tokens':40325}}})
    _record_storyatom_billing_row(raw,identity='astra-eval',stage='stage1',project_id='project-a')
    assert captured[0]['cache_write_tokens']==40325
