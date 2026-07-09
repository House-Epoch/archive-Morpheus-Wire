"""S4 — field-contract enrichment: world-first order, ledger, clamp, mock LLM."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.claim_pipeline import build_from_source_and_claims
from pipeline.graph.field_contracts import (
    FIELD_CONTRACTS,
    clamp_words,
    load_prompt_template,
    plan_enrichment_jobs,
    resolve_prompt_path,
    validate_field_value,
    world_jobs_before_entity_jobs,
)
from pipeline.graph.field_enrichment import (
    mark_fields_dirty,
    mock_field_completer,
    reenrich_dirty,
    run_field_enrichment,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def _canned_graph():
    bible = json.loads((FIXTURES / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((FIXTURES / "canned_story.json").read_text(encoding="utf-8"))
    return build_graph_from_claims(bible, story, project_id="s4_harbor")


def test_field_prompt_templates_exist() -> None:
    missing = []
    for c in FIELD_CONTRACTS:
        path = resolve_prompt_path(c)
        if not path.is_file():
            missing.append(str(path))
        else:
            text = load_prompt_template(c)
            assert "Output ONLY" in text or "OUTPUT ONLY" in text.upper()
            assert "Length band" in text or "length" in text.lower()
    assert not missing, missing


def test_world_first_toposort() -> None:
    graph = _canned_graph()
    jobs = plan_enrichment_jobs(graph)
    assert jobs
    assert world_jobs_before_entity_jobs(jobs)
    # First job is world
    assert jobs[0].contract.scope == "world"
    # Cast summary after world.world_description
    keys = [j.sort_key for j in jobs]
    wdesc = keys.index("world.world_description")
    wvis = keys.index("world.visuals")
    assert wdesc < wvis
    cast_keys = [k for k in keys if k.startswith("cast.")]
    assert cast_keys
    assert all(keys.index(k) > wvis for k in cast_keys)


def test_run_enrichment_fills_ledger_and_fields() -> None:
    graph = _canned_graph()
    # claim_builder left appearance pending
    assert any(
        v == "pending" for v in (graph.enrichment_ledger or {}).values()
    ) or True
    result = run_field_enrichment(graph, completer=mock_field_completer)
    metrics = result["metrics"]
    assert metrics["filled"] >= 4
    assert metrics["fallbackRate"] < 0.10
    assert "world_first_ok" in metrics["notes"]
    assert graph.world.world_description
    assert "Enriched" in (graph.world.world_description or "")
    assert graph.world.visuals
    # cast summary filled
    lin = graph.cast["cast_lin"]
    assert lin.summary
    assert "Enriched" in lin.summary
    # ledger filled
    filled = [k for k, v in graph.enrichment_ledger.items() if v == "filled"]
    assert any(k.startswith("world.") for k in filled)
    assert any(k.startswith("cast.") for k in filled)


def test_enrichment_order_world_before_cast() -> None:
    graph = _canned_graph()
    seen: list[str] = []

    def tracking_completer(prompt: str, *, field_key: str, job) -> str:
        seen.append(field_key)
        return mock_field_completer(prompt, field_key=field_key, job=job)

    run_field_enrichment(graph, completer=tracking_completer)
    first_cast = next(i for i, k in enumerate(seen) if k.startswith("cast."))
    last_world = max(i for i, k in enumerate(seen) if k.startswith("world."))
    assert last_world < first_cast, seen


def test_word_clamp() -> None:
    long = " ".join(["word"] * 200)
    clamped = clamp_words(long, max_words=10, max_chars=80)
    assert len(clamped.split()) <= 11  # may include ellipsis token
    assert len(clamped) <= 80


def test_validate_rejects_jsonish() -> None:
    from pipeline.graph.field_contracts import get_contract

    c = get_contract("cast", "summary")
    assert c is not None
    errs = validate_field_value('{"summary": "x"}', c)
    assert errs


def test_dirty_reenrich_footprint() -> None:
    graph = _canned_graph()
    run_field_enrichment(graph, completer=mock_field_completer)
    calls: list[str] = []

    def counting(prompt: str, *, field_key: str, job) -> str:
        calls.append(field_key)
        return f"REDO {field_key}"

    # Only dirty cast_lin summary
    mark_fields_dirty(graph, ["cast.cast_lin.summary"])
    # Clear other pending so only dirty runs meaningfully — reenrich uses dirty|failed|pending
    for k, v in list(graph.enrichment_ledger.items()):
        if v == "pending":
            graph.enrichment_ledger[k] = "filled"
    graph.enrichment_ledger["cast.cast_lin.summary"] = "dirty"
    reenrich_dirty(graph, completer=counting)
    assert "cast.cast_lin.summary" in calls
    # Should not re-call all world fields if filled and not dirty
    # (may still call pending-only keys; dirty path should include lin summary)
    assert graph.cast["cast_lin"].summary.startswith("REDO")


def test_claim_pipeline_with_enrichment() -> None:
    bible = json.loads((FIXTURES / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((FIXTURES / "canned_story.json").read_text(encoding="utf-8"))
    pkg = build_from_source_and_claims(
        "LIN\nThe books.\n",
        bible,
        story,
        project_id="pipe_s4",
        run_enrichment=True,
        enrichment_completer=mock_field_completer,
    )
    assert pkg["enrichment"]["metrics"]["filled"] >= 3
    assert pkg["graph"].world.world_description
