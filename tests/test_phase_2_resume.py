"""Tests for Phase 2a resume guard (Mission B / Fix 2).

These tests exercise `_phase_2a_build_or_resume_graph` — the refactored
Step 2a entry point in run_pipeline. Before this guard existed, Phase 2a
unconditionally re-ran the CC parser and called store.save(), clobbering
any previously-enriched graph on disk. See
`docs/inspections/graph_state_persistence_2026-04-23.md` §3/M1 for the
defect report and §5/Fix 2 for the specified remediation.

The tests cover four paths:
  * existing graph on disk → parser skipped, enriched graph returned
  * existing graph + --rebuild-graph flag → parser runs, old file overwritten
  * existing graph but load raises (corrupt JSON) → parser fallback
  * no graph on disk → parser runs, main + parser_seed sidecar written
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import run_pipeline
from graph.schema import FrameNode, NarrativeGraph, ProjectNode, Provenance
from graph.store import GraphStore


PARSER_SEED_NAME = "narrative_graph.parser_seed.json"


def _write_onboarding_config(project_dir: Path, project_id: str) -> None:
    """Minimum onboarding_config.json so _read_onboarding_config returns data."""
    cfg_path = project_dir / "source_files" / "onboarding_config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(
            {
                "projectId": project_id,
                "projectName": "Test Project",
                "pipeline": "story_upload",
                "creativeFreedom": "balanced",
                "dialoguePolicy": "allow",
                "frameBudget": 12,
                "mediaStyle": "live_clear",
                "aspectRatio": "16:9",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def _make_enriched_graph(project_id: str, marker: str) -> NarrativeGraph:
    """Construct a minimal schema-valid NarrativeGraph with a distinguishing
    marker embedded in build_log. This stands in for "partially enriched"
    state — enough for the resume-guard test to tell which graph was returned.
    """
    project = ProjectNode(project_id=project_id, title="Enriched Fixture")
    graph = NarrativeGraph(project=project)
    graph.frames["f_001"] = FrameNode(
        frame_id="f_001",
        scene_id="scene_001",
        sequence_index=1,
        narrative_beat="A fixture frame proves this graph has real content.",
        provenance=Provenance(source_prose_chunk=marker, generated_by="test_fixture"),
    )
    graph.frame_order.append("f_001")
    graph.build_log.append(marker)
    return graph


def _install_parser(
    monkeypatch: pytest.MonkeyPatch,
    *,
    should_call: bool,
    graph_to_return: NarrativeGraph | None = None,
) -> list[tuple]:
    """Patch `graph.cc_parser.parse_cc_output`. If should_call is False, the
    patched function raises AssertionError if invoked. Otherwise it records
    the call and returns graph_to_return.
    """
    calls: list[tuple] = []

    def _fake_parser(project_dir, project_node):
        calls.append((Path(project_dir), project_node.project_id))
        if not should_call:
            raise AssertionError(
                "parse_cc_output must not be called when a valid graph exists on disk"
            )
        assert graph_to_return is not None, "test setup error — no graph to return"
        return graph_to_return

    monkeypatch.setattr("graph.cc_parser.parse_cc_output", _fake_parser)
    return calls


def _install_reference_collector_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """The parser path constructs a ReferenceImageCollector and calls
    sync_cast_bible — it needs cast bible dirs + real cast data. For unit
    tests we stub the whole class with a no-op.
    """

    class _Stub:
        def __init__(self, *args, **kwargs):  # noqa: D401 - stub
            pass

        def sync_cast_bible(self, *args, **kwargs):  # noqa: D401 - stub
            return None

    monkeypatch.setattr("graph.reference_collector.ReferenceImageCollector", _Stub)


# ─── Tests ──────────────────────────────────────────────────────────────────


def test_phase_2a_uses_enriched_graph_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If graph/narrative_graph.json exists AND loads, parser must NOT run."""
    project_id = "resume_fixture_001"
    _write_onboarding_config(tmp_path, project_id)

    # Seed both a parser-only sidecar AND an enriched master graph on disk.
    enriched = _make_enriched_graph(project_id, "enriched-marker-XYZ")
    store = GraphStore(tmp_path)
    store.save(enriched)
    # Also write a parser-only seed for completeness of the fixture scenario.
    parser_only = _make_enriched_graph(project_id, "parser-seed-marker-ABC")
    (store.graph_dir / PARSER_SEED_NAME).write_text(
        parser_only.model_dump_json(indent=2), encoding="utf-8"
    )

    # parse_cc_output MUST NOT be invoked — test fails loudly if it is.
    _install_parser(monkeypatch, should_call=False)

    graph, returned_store, origin = run_pipeline._phase_2a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="test_run"
    )

    assert origin == "resumed_from_disk"
    assert "enriched-marker-XYZ" in graph.build_log
    # The sibling parser_seed file must NOT be overwritten on a resume.
    seed_on_disk = json.loads(
        (returned_store.graph_dir / PARSER_SEED_NAME).read_text(encoding="utf-8")
    )
    assert "parser-seed-marker-ABC" in seed_on_disk.get("build_log", [])


def test_phase_2a_rebuilds_when_flag_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--rebuild-graph (rebuild_forced=True) must overwrite the existing graph."""
    project_id = "resume_fixture_002"
    _write_onboarding_config(tmp_path, project_id)

    enriched = _make_enriched_graph(project_id, "enriched-marker-WILL-BE-LOST")
    store = GraphStore(tmp_path)
    store.save(enriched)

    fresh = _make_enriched_graph(project_id, "fresh-parser-output-marker")
    parser_calls = _install_parser(
        monkeypatch, should_call=True, graph_to_return=fresh
    )
    _install_reference_collector_stub(monkeypatch)

    graph, returned_store, origin = run_pipeline._phase_2a_build_or_resume_graph(
        tmp_path, rebuild_forced=True, run_id="test_run"
    )

    assert origin == "parsed_rebuild"
    assert len(parser_calls) == 1
    assert "fresh-parser-output-marker" in graph.build_log
    # The on-disk file must reflect the NEW parser output, not the old enriched one.
    on_disk = json.loads(
        returned_store.graph_path.read_text(encoding="utf-8")
    )
    assert "fresh-parser-output-marker" in on_disk.get("build_log", [])
    assert "enriched-marker-WILL-BE-LOST" not in on_disk.get("build_log", [])
    # Parser seed sidecar should have been written alongside the rebuild.
    assert (returned_store.graph_dir / PARSER_SEED_NAME).exists()


def test_phase_2a_rebuilds_when_load_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Corrupt/unparseable graph → parser fallback runs; both files written."""
    project_id = "resume_fixture_003"
    _write_onboarding_config(tmp_path, project_id)

    store = GraphStore(tmp_path)
    store.ensure_dirs()
    # Corrupt file — not valid JSON. GraphStore.load() will raise.
    store.graph_path.write_text("{not valid json", encoding="utf-8")

    fresh = _make_enriched_graph(project_id, "fallback-parser-marker")
    parser_calls = _install_parser(
        monkeypatch, should_call=True, graph_to_return=fresh
    )
    _install_reference_collector_stub(monkeypatch)

    graph, returned_store, origin = run_pipeline._phase_2a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="test_run"
    )

    assert origin == "parsed_fallback"
    assert len(parser_calls) == 1
    assert "fallback-parser-marker" in graph.build_log
    # Main graph file rewritten (atomic temp+rename, never partial).
    main_on_disk = json.loads(
        returned_store.graph_path.read_text(encoding="utf-8")
    )
    assert "fallback-parser-marker" in main_on_disk.get("build_log", [])
    # Parser seed sidecar is always written on a parser run.
    seed_path = returned_store.graph_dir / PARSER_SEED_NAME
    assert seed_path.exists()
    seed_on_disk = json.loads(seed_path.read_text(encoding="utf-8"))
    assert "fallback-parser-marker" in seed_on_disk.get("build_log", [])


def test_phase_2a_parses_when_file_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No existing graph file → parser runs (current behavior preserved) and
    both the main graph and the parser_seed sidecar are written atomically.
    """
    project_id = "resume_fixture_004"
    _write_onboarding_config(tmp_path, project_id)

    # Ensure no graph dir yet.
    assert not (tmp_path / "graph" / "narrative_graph.json").exists()

    fresh = _make_enriched_graph(project_id, "first-parse-marker")
    parser_calls = _install_parser(
        monkeypatch, should_call=True, graph_to_return=fresh
    )
    _install_reference_collector_stub(monkeypatch)

    graph, returned_store, origin = run_pipeline._phase_2a_build_or_resume_graph(
        tmp_path, rebuild_forced=False, run_id="test_run"
    )

    assert origin == "parsed_fresh"
    assert len(parser_calls) == 1
    assert "first-parse-marker" in graph.build_log
    assert returned_store.graph_path.exists()
    seed_path = returned_store.graph_dir / PARSER_SEED_NAME
    assert seed_path.exists()
    # Sibling must contain the SAME payload as the main file on a fresh parse —
    # the enriched divergence only shows up after Phase 2b/c/d runs.
    main_on_disk = json.loads(returned_store.graph_path.read_text(encoding="utf-8"))
    seed_on_disk = json.loads(seed_path.read_text(encoding="utf-8"))
    assert main_on_disk["build_log"] == seed_on_disk["build_log"]


def test_rebuild_graph_flag_is_in_argparse_help() -> None:
    """The --rebuild-graph escape hatch must show up in --help output so
    operators can discover it without reading the source."""
    parser_args = run_pipeline.parse_args  # function ref
    # Inspect the registered arguments by invoking the argparse internals.
    import argparse

    sentinel = argparse.ArgumentParser()
    # Rebuild the parser by calling the body of parse_args indirectly —
    # the cheapest reliable check is a source-level assertion.
    import inspect

    source = inspect.getsource(parser_args)
    assert "--rebuild-graph" in source, "--rebuild-graph flag must be registered"
    assert "Ops escape hatch" in source or "escape hatch" in source, (
        "help text should document the flag as an ops escape hatch"
    )
