"""The graph SDK: read, search, inject, and prove it landed.

The properties here are the ones that failed live today:

* an edit to a field the schema has no home for must fail AT THE EDIT, not be
  accepted and silently discarded (that is how a cast description edit vanished
  while the agent reported success);
* every write returns a read-after-write, so "did it land" is answered by the
  graph rather than by the agent;
* the authored values are never overwritten, so Story Atom re-authoring cannot
  clobber an agent edit and an edit cannot clobber the vendor's output;
* prose finds ids, because the agent is handed names and a guessed id edits the
  wrong node.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.agent.graph_sdk import GraphSDK, GraphSDKError
from pipeline.ensemble.spec import PIPELINE_ENGINE


def _payload() -> dict:
    return {
        "schema_version": 5,
        "project": {
            "project_id": "p",
            "pipeline_engine": PIPELINE_ENGINE,
            "gates": [
                {"name": n, "status": "approved", "revision": 1}
                for n in ("outline", "entity", "references", "script", "timeline", "video")
            ],
        },
        "story": {"story_id": "story_1", "synopsis": "A crew aboard Anvil Nine."},
        "cast": [{"cast_id": "cast_ines", "name": "Ines Varo",
                  "phenotype": {"hair": "cropped"}}],
        "locations": [{"location_id": "loc_rig", "name": "Anvil Nine",
                       "description": "A salvage platform."}],
        "props": [],
        "scenes": [{"scene_id": "scene_1", "title": "Descent", "ordinal": 1}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1,
                   "location_id": "loc_rig"}],
        "frames": [{"frame_id": "f_001", "beat_id": "beat_1", "scene_id": "scene_1",
                    "location_id": "loc_rig", "visible_entity_ids": ["cast_ines"]}],
        "dialogue": [],
        "dirty": [],
        "injects": [],
    }


@pytest.fixture
def sdk(tmp_path: Path) -> GraphSDK:
    (tmp_path / "graph").mkdir(parents=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(_payload()), encoding="utf-8"
    )
    return GraphSDK(tmp_path)


# ── the write contract ──────────────────────────────────────────────────

def test_an_edit_lands_and_reads_back(sdk: GraphSDK) -> None:
    receipt = sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})

    assert receipt.committed is True
    assert receipt.readback["name"] == "Deepwater Sixteen"
    assert sdk.node("entity", "loc_rig")["name"] == "Deepwater Sixteen"


def test_the_authored_value_is_never_overwritten(sdk: GraphSDK) -> None:
    """Story Atom owns the authored node; an inject sits over it."""
    sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})

    authored = next(l for l in sdk.authored().locations if l.location_id == "loc_rig")
    assert authored.name == "Anvil Nine", "the vendor's output must be intact"


def test_an_unwritable_field_fails_at_the_edit(sdk: GraphSDK) -> None:
    """CastNode has no free-text field. This must fail here, not on read.

    Accepting it and discarding it later is exactly how "no field in this
    update is writable on the graph-v5 cast model" became an edit that vanished
    while the agent reported it as done.
    """
    receipt = sdk.edit("entity", "cast_ines", {"backstory": "grew up dockside"})

    assert receipt.committed is False
    assert "backstory" in receipt.rejected
    assert sdk.injects() == [], "a rejected edit must not become an inject"


def test_a_partially_writable_edit_reports_both_halves(sdk: GraphSDK) -> None:
    receipt = sdk.edit("entity", "cast_ines",
                       {"name": "Ines Varo-Kest", "backstory": "dockside"})

    assert receipt.written == {"name": "Ines Varo-Kest"}
    assert "backstory" in receipt.rejected


def test_an_invalid_value_is_refused_before_it_is_stored(sdk: GraphSDK) -> None:
    """A bad value must not poison every later graph load."""
    receipt = sdk.edit("entity", "cast_ines", {"phenotype": "not-a-dict"})

    assert receipt.committed is False
    assert "invalid" in receipt.error
    assert sdk.injects() == []


def test_editing_an_unknown_node_is_refused(sdk: GraphSDK) -> None:
    receipt = sdk.edit("entity", "loc_nope", {"name": "x"})

    assert receipt.committed is False
    assert "no entity node" in receipt.error


def test_dict_fields_merge_rather_than_replace(sdk: GraphSDK) -> None:
    sdk.edit("entity", "cast_ines", {"phenotype": {"appearance": "burn scar, right forearm"}})
    phenotype = sdk.node("entity", "cast_ines")["phenotype"]

    assert phenotype["hair"] == "cropped", "the descriptors beside it must survive"
    assert phenotype["appearance"] == "burn scar, right forearm"


def test_a_later_inject_wins_on_the_same_field(sdk: GraphSDK) -> None:
    sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})
    sdk.edit("entity", "loc_rig", {"name": "Deepwater Seventeen"})

    assert sdk.node("entity", "loc_rig")["name"] == "Deepwater Seventeen"


def test_withdrawing_an_inject_restores_the_authored_value(sdk: GraphSDK) -> None:
    receipt = sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})
    assert sdk.withdraw(receipt.inject_id) is True

    assert sdk.node("entity", "loc_rig")["name"] == "Anvil Nine"
    assert len(sdk.injects(include_withdrawn=True)) == 1, "the record survives"


def test_injects_persist_in_the_graph_file(sdk: GraphSDK) -> None:
    """The project dir is a hydrated cache; only the graph artifact is durable."""
    sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})

    payload = json.loads(sdk.graph_path.read_text(encoding="utf-8"))
    assert len(payload["injects"]) == 1
    assert payload["locations"][0]["name"] == "Anvil Nine"


def test_a_story_node_edit_lands(sdk: GraphSDK) -> None:
    """Story prose is a singleton node, not a list — it must edit too."""
    receipt = sdk.edit("story", "story_1", {"synopsis": "A crew aboard Deepwater Sixteen."})

    assert receipt.committed is True
    assert "Deepwater Sixteen" in sdk.node("story", "story_1")["synopsis"]


# ── search: prose to ids ────────────────────────────────────────────────

def test_search_finds_a_node_by_its_name(sdk: GraphSDK) -> None:
    hits = sdk.search("Anvil")

    assert any(h.target_id == "loc_rig" for h in hits)


def test_search_finds_a_cast_member_by_partial_name(sdk: GraphSDK) -> None:
    """The agent is handed "Captain Ines Varo" for a node named "Ines Varo"."""
    hits = sdk.search("ines varo", kinds=("entity",))

    assert [h.target_id for h in hits] == ["cast_ines"]


def test_search_reflects_injects(sdk: GraphSDK) -> None:
    """Searching the authored graph would find the name the user just changed."""
    sdk.edit("entity", "loc_rig", {"name": "Deepwater Sixteen"})

    assert any(h.target_id == "loc_rig" for h in sdk.search("Deepwater"))
    assert not any(h.target_id == "loc_rig" for h in sdk.search("Anvil"))


def test_search_returns_nothing_for_an_empty_query(sdk: GraphSDK) -> None:
    assert sdk.search("   ") == []


def test_reading_an_unknown_node_raises(sdk: GraphSDK) -> None:
    with pytest.raises(GraphSDKError, match="no entity node"):
        sdk.node("entity", "nope")
