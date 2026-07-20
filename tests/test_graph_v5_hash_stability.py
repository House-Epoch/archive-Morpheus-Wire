"""Frozen-graph hash stability: serialized graph-v5 checkpoints must keep verifying.

The fixture is a frozen phase-5 graph-v5 checkpoint (historically produced by
the retired deterministic testbed lane) serialized by the models as they stood
when multi-scope onboarding landed. The 'graph content hash' check reloads a
stored checkpoint, restamps it, and compares hashes — so ANY model change that alters
``model_dump`` output for previously stored graphs (for example adding a new
defaulted field, which pydantic includes in dumps) breaks every existing
project. That is why ``ProjectNode`` keeps a scalar ``scope`` and the full
multi-scope list lives only in onboarding_config: a measured ``scopes`` field
with a default changed the restamped hash of exactly this fixture.
"""
from __future__ import annotations

from pathlib import Path

from pipeline.graph.v5.models import NarrativeGraphV5, ProjectNode, stamp_content_hash

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"


def test_frozen_smoke_graph_loads_and_content_hash_verifies_after_restamp() -> None:
    graph = NarrativeGraphV5.model_validate_json(FIXTURE.read_text(encoding="utf-8"))

    restamped = stamp_content_hash(graph)

    assert graph.content_hash, "fixture must carry a stored content hash"
    assert restamped.content_hash == graph.content_hash
    assert restamped.authoring_hash == graph.authoring_hash


def test_project_node_keeps_scalar_scope_only() -> None:
    # Decision record (Tranche 2): the multi-scope list is execution-time
    # config, not graph schema. Growing the model instead requires a real
    # migration that keeps the fixture test above green.
    assert "scope" in ProjectNode.model_fields
    assert "scopes" not in ProjectNode.model_fields
