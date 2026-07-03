"""Content-fingerprint staleness for the Phase-3 graph (G2, refinement review 2026-07-01).

Production repro (2026-07-02): re-running Phase-1 skeleton authoring on a
project that already had a persisted graph made Phase 3 hard-fail with
"manifest.md declares 125 //:Frames block(s) but graph has 171 frame(s)" —
the stale graph was resumed (mtime staleness defeated by hydration/asset-sync
touching narrative_graph.json) and even the forced rebuild re-ingested the
previous manifest's stage-2 creative_output.md frame contracts.

These tests cover the fix's three layers:
  1. the pure resume/rebuild decision (`manifest_fingerprint_decision`),
  2. the stale-artifact set-aside helpers,
  3. the build wrapper wiring (`_phase_3a_build_or_resume_graph`) and the
     stale stage-2 prose parse guard (`_parse_with_stale_stage2_guard`).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pipeline.phases.phase_3_graph as phase_3_graph_module
from pipeline.phase3_graph_staleness import (
    GRAPH_SOURCE_FINGERPRINT_FILENAME,
    discard_stale_overlays,
    graph_source_fingerprint_path,
    manifest_fingerprint_decision,
    manifest_sha256,
    read_graph_source_fingerprint,
    set_aside_stale_graph,
    stage2_prose_would_override,
    write_graph_source_fingerprint,
)
from pipeline.phases.phase_3_graph import (
    _parse_with_stale_stage2_guard,
    _phase_3a_build_or_resume_graph,
)


# ── helpers ──────────────────────────────────────────────────────────────────


def _write_manifest(project_dir: Path, frame_count: int, salt: str = "") -> Path:
    creative = project_dir / "creative_output"
    creative.mkdir(parents=True, exist_ok=True)
    blocks = []
    for index in range(1, frame_count + 1):
        blocks.append(f"//:Frames\n/:frame_id = f_{index:03d}\n/:summary = beat {index}{salt}\n")
    manifest = creative / "manifest.md"
    manifest.write_text("//:World\n/:era = 1980s\n\n" + "\n".join(blocks), encoding="utf-8")
    return manifest


def _write_graph_file(project_dir: Path, frame_count: int) -> Path:
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    graph_path = graph_dir / "narrative_graph.json"
    graph_path.write_text(
        json.dumps({"frames": {f"f_{i:03d}": {} for i in range(1, frame_count + 1)}}),
        encoding="utf-8",
    )
    return graph_path


def _fake_graph(frame_count: int) -> SimpleNamespace:
    return SimpleNamespace(frames={f"f_{i:03d}": object() for i in range(1, frame_count + 1)})


class _FakeStore:
    def __init__(self) -> None:
        self.saved: list[Any] = []

    def save(self, graph: Any) -> None:
        self.saved.append(graph)


def _stub_builder(monkeypatch, *, graph: Any, origin: str):
    """Replace the real phase3_graph_builder entrypoint; capture its kwargs."""
    calls: list[dict[str, Any]] = []
    store = _FakeStore()

    def fake_build(project_dir, *, rebuild_forced, run_id, context):
        calls.append(
            {
                "project_dir": Path(project_dir),
                "rebuild_forced": rebuild_forced,
                "run_id": run_id,
                "context": context,
            }
        )
        return graph, store, origin

    monkeypatch.setattr(
        phase_3_graph_module._phase3_graph_builder,
        "phase_3a_build_or_resume_graph",
        fake_build,
    )
    return calls, store


# ── 1. pure decision function ────────────────────────────────────────────────


def test_decision_no_graph_at_all_builds(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)

    decision = manifest_fingerprint_decision(tmp_path)

    assert decision.action == "build"
    assert decision.reason == "no_graph"
    assert decision.current_sha256 == manifest_sha256(tmp_path)


def test_decision_missing_fingerprint_with_existing_graph_rebuilds(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)
    _write_graph_file(tmp_path, 3)

    decision = manifest_fingerprint_decision(tmp_path)

    assert decision.action == "rebuild"
    assert decision.reason == "fingerprint_missing"
    assert decision.recorded_sha256 == ""
    assert decision.current_sha256 == manifest_sha256(tmp_path)


def test_decision_matching_fingerprint_allows_resume(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)
    _write_graph_file(tmp_path, 2)
    write_graph_source_fingerprint(tmp_path, frame_count=2)

    decision = manifest_fingerprint_decision(tmp_path)

    assert decision.action == "resume"
    assert decision.reason == "fingerprint_match"
    assert decision.recorded_sha256 == decision.current_sha256 == manifest_sha256(tmp_path)


def test_decision_mismatched_fingerprint_rebuilds(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 3)
    _write_graph_file(tmp_path, 3)
    write_graph_source_fingerprint(tmp_path, frame_count=3)
    old_sha = manifest_sha256(tmp_path)
    _write_manifest(tmp_path, 2, salt=" re-authored")  # skeleton re-run rewrites manifest.md

    decision = manifest_fingerprint_decision(tmp_path)

    assert decision.action == "rebuild"
    assert decision.reason == "fingerprint_mismatch"
    assert decision.recorded_sha256 == old_sha
    assert decision.current_sha256 == manifest_sha256(tmp_path)
    assert decision.recorded_sha256 != decision.current_sha256


def test_decision_without_manifest_keeps_legacy_resume_behavior(tmp_path: Path) -> None:
    _write_graph_file(tmp_path, 2)

    decision = manifest_fingerprint_decision(tmp_path)

    assert decision.action == "resume"
    assert decision.reason == "no_manifest"


# ── 2. sidecar + set-aside helpers ───────────────────────────────────────────


def test_fingerprint_write_and_read_round_trip(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)

    path = write_graph_source_fingerprint(tmp_path, frame_count=2)

    assert path == graph_source_fingerprint_path(tmp_path)
    assert path is not None and path.name == GRAPH_SOURCE_FINGERPRINT_FILENAME
    recorded = read_graph_source_fingerprint(tmp_path)
    assert recorded is not None
    assert recorded["manifest_sha256"] == manifest_sha256(tmp_path)
    assert recorded["frame_count"] == 2
    assert recorded["built_at"]


def test_fingerprint_write_skipped_without_manifest(tmp_path: Path) -> None:
    assert write_graph_source_fingerprint(tmp_path, frame_count=2) is None
    assert not graph_source_fingerprint_path(tmp_path).exists()


def test_set_aside_stale_graph_copies_and_keeps_only_newest(tmp_path: Path) -> None:
    graph_path = _write_graph_file(tmp_path, 3)
    original_bytes = graph_path.read_bytes()

    first = set_aside_stale_graph(tmp_path)
    assert first is not None and first.exists()
    # COPY semantics: the live file must survive so the rebuild path can still
    # snapshot entity media from it before overwriting (phase3_media_snapshot).
    assert graph_path.exists()
    assert first.read_bytes() == original_bytes

    second = set_aside_stale_graph(tmp_path)
    assert second is not None and second.exists()
    stale_files = sorted(graph_path.parent.glob("narrative_graph.stale.*.json"))
    assert stale_files == [second]  # keep one, delete older


def test_set_aside_stale_graph_without_graph_is_noop(tmp_path: Path) -> None:
    assert set_aside_stale_graph(tmp_path) is None


def test_discard_stale_overlays_removes_only_overlay_files(tmp_path: Path) -> None:
    graph_path = _write_graph_file(tmp_path, 1)
    overlay_a = graph_path.parent / "overlay_agent_a.json"
    overlay_b = graph_path.parent / "overlay_agent_b.json"
    overlay_a.write_text("{}", encoding="utf-8")
    overlay_b.write_text("{}", encoding="utf-8")

    removed = discard_stale_overlays(tmp_path)

    assert removed == ["overlay_agent_a.json", "overlay_agent_b.json"]
    assert not overlay_a.exists() and not overlay_b.exists()
    assert graph_path.exists()


def test_stage2_prose_sniff_matches_parser_markers(tmp_path: Path) -> None:
    creative = tmp_path / "creative_output"
    creative.mkdir(parents=True)
    prose = creative / "creative_output.md"

    assert stage2_prose_would_override(tmp_path) is False  # absent file
    prose.write_text("plain projection text with no markers", encoding="utf-8")
    assert stage2_prose_would_override(tmp_path) is False
    prose.write_text("///FRAME_CONTRACT: beat_id=b_001 | local_frame=1", encoding="utf-8")
    assert stage2_prose_would_override(tmp_path) is True
    prose.write_text("header: phase2_node_rep output", encoding="utf-8")
    assert stage2_prose_would_override(tmp_path) is True


# ── 3. stale stage-2 prose parse guard ───────────────────────────────────────


def _guard_parse_factory(stage2_frames: int, manifest_frames: int):
    calls: list[bool] = []

    def fake_parse(project_dir, project_node, *, use_stage2_prose: bool = True):
        calls.append(use_stage2_prose)
        return _fake_graph(stage2_frames if use_stage2_prose else manifest_frames)

    return fake_parse, calls


def test_parse_guard_reparses_without_stale_stage2_prose(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)
    (tmp_path / "creative_output" / "creative_output.md").write_text(
        "///FRAME_CONTRACT: beat_id=b_001 | local_frame=1\n" * 5, encoding="utf-8"
    )
    fake_parse, calls = _guard_parse_factory(stage2_frames=5, manifest_frames=2)

    parsed = _parse_with_stale_stage2_guard(fake_parse, tmp_path, SimpleNamespace())

    assert calls == [True, False]
    assert len(parsed.frames) == 2  # manifest projection wins


def test_parse_guard_keeps_single_parse_when_counts_agree(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)
    (tmp_path / "creative_output" / "creative_output.md").write_text(
        "///FRAME_CONTRACT: beat_id=b_001 | local_frame=1\n" * 2, encoding="utf-8"
    )
    fake_parse, calls = _guard_parse_factory(stage2_frames=2, manifest_frames=2)

    parsed = _parse_with_stale_stage2_guard(fake_parse, tmp_path, SimpleNamespace())

    assert calls == [True]
    assert len(parsed.frames) == 2


def test_parse_guard_leaves_mismatch_to_gate_when_no_stage2_override(tmp_path: Path) -> None:
    _write_manifest(tmp_path, 2)  # no creative_output.md at all
    fake_parse, calls = _guard_parse_factory(stage2_frames=5, manifest_frames=2)

    parsed = _parse_with_stale_stage2_guard(fake_parse, tmp_path, SimpleNamespace())

    assert calls == [True]  # nothing to strip; the simplified-contract gate decides
    assert len(parsed.frames) == 5


# ── 4. build wrapper wiring ──────────────────────────────────────────────────


def test_wrapper_rebuilds_and_sets_aside_on_mismatched_fingerprint(tmp_path: Path, monkeypatch) -> None:
    _write_manifest(tmp_path, 3)
    graph_path = _write_graph_file(tmp_path, 3)
    write_graph_source_fingerprint(tmp_path, frame_count=3)
    (graph_path.parent / "overlay_agent_a.json").write_text("{}", encoding="utf-8")
    _write_manifest(tmp_path, 2, salt=" re-authored")

    rebuilt = _fake_graph(2)
    calls, _store = _stub_builder(monkeypatch, graph=rebuilt, origin="parsed_rebuild")

    graph, _result_store, origin = _phase_3a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="run_fp_1"
    )

    assert graph is rebuilt and origin == "parsed_rebuild"
    assert calls and calls[0]["rebuild_forced"] is True  # fingerprint forced the rebuild
    stale_files = sorted(graph_path.parent.glob("narrative_graph.stale.*.json"))
    assert len(stale_files) == 1  # stale graph set aside (exactly one kept)
    assert not list(graph_path.parent.glob("overlay_*.json"))  # overlays cannot merge back
    recorded = read_graph_source_fingerprint(tmp_path)
    assert recorded is not None
    assert recorded["manifest_sha256"] == manifest_sha256(tmp_path)  # re-recorded for NEW manifest
    assert recorded["frame_count"] == 2


def test_wrapper_rebuilds_on_missing_fingerprint_with_existing_graph(tmp_path: Path, monkeypatch) -> None:
    _write_manifest(tmp_path, 2)
    graph_path = _write_graph_file(tmp_path, 3)  # stale count, no fingerprint sidecar

    rebuilt = _fake_graph(2)
    calls, _store = _stub_builder(monkeypatch, graph=rebuilt, origin="parsed_rebuild")

    _graph, _result_store, _origin = _phase_3a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="run_fp_2"
    )

    assert calls and calls[0]["rebuild_forced"] is True
    assert len(list(graph_path.parent.glob("narrative_graph.stale.*.json"))) == 1
    recorded = read_graph_source_fingerprint(tmp_path)
    assert recorded is not None and recorded["frame_count"] == 2


def test_wrapper_matching_fingerprint_keeps_resume_path_untouched(tmp_path: Path, monkeypatch) -> None:
    _write_manifest(tmp_path, 2)
    graph_path = _write_graph_file(tmp_path, 2)
    write_graph_source_fingerprint(tmp_path, frame_count=2)
    fingerprint_before = graph_source_fingerprint_path(tmp_path).read_bytes()
    overlay = graph_path.parent / "overlay_agent_a.json"
    overlay.write_text("{}", encoding="utf-8")

    resumed = _fake_graph(2)
    calls, _store = _stub_builder(monkeypatch, graph=resumed, origin="resumed_from_disk")

    graph, _result_store, origin = _phase_3a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="run_fp_3"
    )

    assert graph is resumed and origin == "resumed_from_disk"
    assert calls and calls[0]["rebuild_forced"] is False  # hot resume path unchanged
    assert not list(graph_path.parent.glob("narrative_graph.stale.*.json"))
    assert overlay.exists()  # nothing discarded on the resume path
    # Resume performs zero fingerprint writes.
    assert graph_source_fingerprint_path(tmp_path).read_bytes() == fingerprint_before


def test_wrapper_builds_fresh_project_and_records_fingerprint(tmp_path: Path, monkeypatch) -> None:
    _write_manifest(tmp_path, 2)  # no graph file at all

    built = _fake_graph(2)
    calls, _store = _stub_builder(monkeypatch, graph=built, origin="parsed_fresh")

    _graph, _result_store, origin = _phase_3a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="run_fp_4"
    )

    assert origin == "parsed_fresh"
    assert calls and calls[0]["rebuild_forced"] is False  # no forced flag needed to build
    assert not list((tmp_path / "graph").glob("narrative_graph.stale.*.json"))
    recorded = read_graph_source_fingerprint(tmp_path)
    assert recorded is not None
    assert recorded["manifest_sha256"] == manifest_sha256(tmp_path)


def test_wrapper_explicit_rebuild_flag_still_wins_on_matching_fingerprint(tmp_path: Path, monkeypatch) -> None:
    _write_manifest(tmp_path, 2)
    _write_graph_file(tmp_path, 2)
    write_graph_source_fingerprint(tmp_path, frame_count=2)

    rebuilt = _fake_graph(2)
    calls, _store = _stub_builder(monkeypatch, graph=rebuilt, origin="parsed_rebuild")

    _graph, _result_store, _origin = _phase_3a_build_or_resume_graph(
        tmp_path, rebuild_forced=True, run_id="run_fp_5"
    )

    # A matching fingerprint must never SUPPRESS an explicitly requested rebuild.
    assert calls and calls[0]["rebuild_forced"] is True
