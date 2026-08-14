"""One identity fact must read the same everywhere it is consumed.

Story Atom denormalizes physiology: `cast.phenotype` holds it and every
`CastAgeNode.physiological` holds its own copy. An inject names one node, so an
edit to `phenotype.hair` left the age rows on the authored value.

That is not cosmetic. `_cast_prompt` builds base -> age plate -> state, each
conditioned on the previous image, and the age plate is told to show "hair for
this period only" from `age.physiological`. The stale copy repainted the old
hair over a correct base — so the agent, the graph and the Cast tab all agreed
while the pixels disagreed with all three.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.agent.graph_sdk import GraphSDK, resolve_injects
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import NarrativeGraphV5

AUTHORED_HAIR = "style: loose waves with a slight sheen, length: shoulder-length"
NEW_HAIR = "blunt platinum bob, chin-length, with a sharp fringe"
CHILD_HAIR = "style: twin braids, length: mid-back"


def _payload(*, child_hair: str = CHILD_HAIR) -> dict:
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
        "cast": [
            {
                "cast_id": "cast_julie",
                "name": "Julie Rivera",
                "phenotype": {"hair": AUTHORED_HAIR, "eyes": "brown"},
            }
        ],
        "ages": [
            {
                "age_id": "age_julie_grad",
                "cast_id": "cast_julie",
                # Echoes the cast — inherited, so it must follow an edit.
                "physiological": {"hair": AUTHORED_HAIR, "eyes": "brown"},
            },
            {
                "age_id": "age_julie_child",
                "cast_id": "cast_julie",
                # Genuinely different — an authored age-specific trait.
                "physiological": {"hair": child_hair, "eyes": "brown"},
            },
        ],
        "locations": [], "props": [], "scenes": [], "beats": [],
        "frames": [], "dialogue": [], "dirty": [],
        "injects": [
            {
                "inject_id": "inj_1",
                "kind": "entity",
                "target_id": "cast_julie",
                "fields": {"phenotype": {"hair": NEW_HAIR}},
                "reason": "morpheus_edit",
                "actor": "morpheus",
                "status": "active",
            }
        ],
    }


def _resolved(**kwargs) -> NarrativeGraphV5:
    return resolve_injects(NarrativeGraphV5.model_validate(_payload(**kwargs)))


def _ages(graph: NarrativeGraphV5) -> dict[str, dict]:
    return {age.age_id: dict(age.physiological) for age in graph.ages}


def test_an_inherited_age_follows_the_edit() -> None:
    """The stale copy that repainted the old hair over a correct base."""
    assert _ages(_resolved())["age_julie_grad"]["hair"] == NEW_HAIR


def test_a_genuine_age_difference_is_not_flattened() -> None:
    """A child's hair is not the adult's — the edit must not erase it."""
    assert _ages(_resolved())["age_julie_child"]["hair"] == CHILD_HAIR


def test_untouched_traits_are_left_alone() -> None:
    for physiological in _ages(_resolved()).values():
        assert physiological["eyes"] == "brown"


def test_the_authored_graph_is_never_written() -> None:
    """Derived values are computed on read. Story Atom's rows stay as authored."""
    authored = NarrativeGraphV5.model_validate(_payload())
    resolve_injects(authored)

    assert authored.cast[0].phenotype["hair"] == AUTHORED_HAIR
    assert _ages(authored)["age_julie_grad"]["hair"] == AUTHORED_HAIR


def test_no_injects_means_no_projection() -> None:
    """The hot path: nearly every project has nothing to project."""
    payload = _payload()
    payload["injects"] = []
    resolved = resolve_injects(NarrativeGraphV5.model_validate(payload))

    assert _ages(resolved)["age_julie_grad"]["hair"] == AUTHORED_HAIR


def test_an_age_that_omits_the_trait_does_not_gain_it() -> None:
    """Adding a descriptor the vendor never authored would invent detail."""
    payload = _payload()
    payload["ages"][0]["physiological"] = {"eyes": "brown"}
    resolved = resolve_injects(NarrativeGraphV5.model_validate(payload))

    assert "hair" not in _ages(resolved)["age_julie_grad"]


def test_the_receipt_reports_the_derived_rows(tmp_path: Path) -> None:
    """"committed, and phenotype matches" is how the agent overclaimed."""
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    payload = _payload()
    payload["injects"] = []
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )

    receipt = GraphSDK(project).edit(
        "entity", "cast_julie", {"phenotype": {"hair": NEW_HAIR}}
    )

    assert receipt.committed
    # The receipt must show the render cascade agrees, not just the named node.
    assert receipt.projected["age_julie_grad"]["hair"] == NEW_HAIR
    assert receipt.projected["age_julie_child"]["hair"] == CHILD_HAIR
