"""Smoke + unit tests for pipeline.ripple_protocol.

Replaces the legacy tests/test_phase2_rep_layer.py.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest


def test_module_imports():
    """All public ripple_protocol modules import without side effects."""
    from pipeline.ripple_protocol import (
        coordinator,
        workers,
        aggregator,
        blocking,
        coordination_state,
        sensitivities,
        token_budget,
        trace,
        graph_writer,
        runtime,
    )
    assert hasattr(coordinator, "ROUND_SCHEDULE")
    assert hasattr(workers, "run_worker")
    assert hasattr(runtime, "run_ripple_protocol")
    assert hasattr(graph_writer, "apply_decisions")


def test_blocking_consensus_unanimous():
    """When every frame agrees, consensus is the agreed value, 0 breakaways."""
    from pipeline.ripple_protocol.blocking import compute_blocking_consensus

    decisions = [
        {"cast_id": "cast_a", "frame_id": f"f_{i:03d}",
         "blocking_preferences": {
             "preferred_screen_position": "frame_left",
             "preferred_facing_direction": "forward",
             "relational_position": ["left_of:cast_b"],
             "confidence": 0.8,
         }}
        for i in range(1, 4)
    ]
    scene_id_by_frame = {f"f_{i:03d}": "scene_01" for i in range(1, 4)}
    result = compute_blocking_consensus(decisions, scene_id_by_frame=scene_id_by_frame)
    key = "cast_a@scene_01"
    assert key in result
    bc = result[key]
    assert bc.consensus_screen_position == "frame_left"
    assert bc.member_frame_count == 3
    assert len(bc.breakaway_frames) == 0


def test_token_budget_records_cached_tokens():
    """TokenBudget.record accepts cached_tokens + reports cache_hit_rate."""
    from pipeline.ripple_protocol.token_budget import TokenBudget

    b = TokenBudget(cap=10_000)
    b.record(1000, 100, label="worker_x", cached_tokens=400)
    b.record(2000, 200, label="worker_x", cached_tokens=1000)
    assert b.prompt_tokens == 3000
    assert b.completion_tokens == 300
    assert b.cached_tokens == 1400
    assert round(b.cache_hit_rate, 3) == round(1400 / 3000, 3)
    summary = b.to_dict()
    assert summary["cached_tokens"] == 1400
    assert "cache_hit_rate" in summary


@pytest.fixture
def seed_fixture(tmp_path) -> Path:
    """Minimal 1-cast / 1-frame fixture that loads via GraphStore."""
    from pipeline.graph.store import GraphStore

    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    graph = {
        "schema_version": 3,
        "project": {"project_id": "test_project", "title": "test"},
        "world": {"era": "contemporary 2020s", "culture": "American"},
        "visual": {},
        "cast": {"cast_alpha": {"cast_id": "cast_alpha", "name": "Alpha", "identity": {"era": "contemporary 2020s"}}},
        "locations": {},
        "sublocations": {},
        "props": {},
        "beats": {},
        "scenes": {},
        "frames": {},
        "dialogue": {},
        "cast_prompt_nodes": {},
        "location_prompt_nodes": {},
        "prop_prompt_nodes": {},
        "beat_prompt_nodes": {},
        "frame_prompt_nodes": {},
        "storyboard_grids": {},
        "cast_frame_states": {},
        "prop_frame_states": {},
        "location_frame_states": {},
        "edges": [],
        "frame_order": [],
        "beat_order": [],
        "scene_order": [],
        "dialogue_order": [],
        "seeded_domains": {},
        "frame_completeness": {},
        "total_tokens_used": 0,
        "build_log": [],
    }
    (graph_dir / "narrative_graph.json").write_text(json.dumps(graph))
    # Verify load
    store = GraphStore(tmp_path)
    store.load()
    return tmp_path


def test_runtime_skips_when_graph_missing(tmp_path):
    """run_ripple_protocol logs + returns when graph isn't on disk."""
    from pipeline.ripple_protocol.runtime import run_ripple_protocol

    logs = []
    def _log(msg): logs.append(("log", msg))
    def _ok(msg): logs.append(("ok", msg))
    def _warn(msg): logs.append(("warn", msg))

    asyncio.run(run_ripple_protocol(
        tmp_path,
        api_key="DUMMY",
        world_lock={},
        log=_log,
        log_ok=_ok,
        log_warn=_warn,
    ))

    # Should warn about missing graph and return without raising
    warn_msgs = [m for level, m in logs if level == "warn"]
    assert any("narrative_graph.json not found" in m for m in warn_msgs), warn_msgs


def test_frame_report_renderer_lives_in_production(tmp_path):
    from pipeline.ripple_protocol.frame_report import render_report

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "run_summary.json").write_text(
        json.dumps(
            {
                "start_ts": "2026-01-01T00:00:00Z",
                "end_ts": "2026-01-01T00:00:01Z",
                "dry_run": True,
                "rounds_completed": 1,
                "workers_run": ["frame_position_rep"],
                "total_decisions": 1,
                "total_sensitivities": 0,
                "total_findings": 0,
                "budget": {"total": 0, "cap": 1, "remaining": 1},
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "narrative_graph.json").write_text(
        json.dumps(
            {
                "project": {"project_id": "test_project", "title": "test"},
                "cast": {"cast_alpha": {"cast_id": "cast_alpha", "name": "Alpha"}},
                "frames": {
                    "f_001": {
                        "frame_id": "f_001",
                        "scene_id": "scene_01",
                        "sequence_index": 1,
                        "location_id": "loc_room",
                        "cast_visible": [
                            {
                                "cast_id": "cast_alpha",
                                "position": "frame_left",
                                "body_facing": "body_facing_forward",
                                "eye_direction": "toward camera",
                                "interaction_document": "waiting at the table",
                                "media_path": "cast/variants/cast_alpha_base.png",
                            }
                        ],
                        "shot_description": "medium shot at table height",
                    }
                },
                "frame_order": ["f_001"],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "theta_history.json").write_text(json.dumps([{"round_index": 1}]), encoding="utf-8")

    out_path = render_report(run_dir, seed_dir=tmp_path)

    assert out_path.exists()
    report_text = (run_dir / "frame_report.md").read_text(encoding="utf-8")
    assert "Frame `f_001`" in report_text
    assert "body_facing_forward" in report_text


def test_graph_writer_apply_entity_decision(seed_fixture):
    """apply_decisions writes Entity-REP identity fields with provenance."""
    from pipeline.graph.store import GraphStore
    from pipeline.ripple_protocol.graph_writer import apply_decisions

    store = GraphStore(seed_fixture)
    graph = store.load()

    decisions = {
        1: {
            "entity_rep": [{
                "cast_id": "cast_alpha",
                "identity": {
                    "age_descriptor": "early 30s",
                    "gender": "neutral",
                    "build": "athletic",
                },
            }],
        },
    }
    counts = apply_decisions(graph, decisions)
    assert counts.get("entity_rep", 0) >= 3

    cast = graph.cast["cast_alpha"]
    assert cast.identity.age_descriptor == "early 30s"
    assert cast.identity.gender == "neutral"
    assert cast.identity.build == "athletic"
    # provenance stamp captured the writer on the parent CastNode
    fp = cast.field_provenance
    matching = [v for k, v in fp.items() if k.startswith("identity.")]
    assert matching, "expected identity.* provenance stamps on CastNode"
    assert any(
        "ripple_protocol:entity_rep:r1" in (v.written_by or "")
        for v in matching
    )
