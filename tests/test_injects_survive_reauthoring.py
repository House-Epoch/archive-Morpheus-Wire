"""An agent edit must survive Story Atom re-authoring.

That claim is the entire justification for the inject model over an in-place
edit, and it was false. The word "injects" appeared nowhere in
`pipeline/ensemble/runner.py` or `pipeline/storyatom/translate.py`: every stage
rebuilt the graph from translated vendor output and carried exactly one
repo-owned field forward.

    self.graph = translated.model_copy(
        update={"dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[1])}
    )

So a phase re-run silently destroyed every agent edit on the project — worse
than an in-place edit, which would at least have been visibly overwritten.
Three stages independently forgot the same field, which is why the carry-over
is now one method instead of three call sites.
"""

from __future__ import annotations

import inspect
import re

from pipeline.ensemble import runner as runner_module
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import NarrativeGraphV5

INJECT = {
    "inject_id": "inj_1",
    "kind": "entity",
    "target_id": "cast_julie",
    "fields": {"phenotype": {"hair": "blunt platinum bob"}},
    "reason": "morpheus_edit",
    "actor": "morpheus",
    "status": "active",
}


def _graph(*, injects: list[dict], dirty: list[dict] | None = None) -> NarrativeGraphV5:
    return NarrativeGraphV5.model_validate(
        {
            "schema_version": 5,
            "project": {
                "project_id": "p",
                "pipeline_engine": PIPELINE_ENGINE,
                "gates": [
                    {"name": n, "status": "approved", "revision": 1}
                    for n in ("outline", "entity", "references", "script", "timeline", "video")
                ],
            },
            "cast": [{"cast_id": "cast_julie", "name": "Julie Rivera"}],
            "locations": [], "props": [], "scenes": [], "beats": [],
            "frames": [], "dialogue": [],
            "dirty": dirty or [],
            "injects": injects,
        }
    )


def _carry(previous: NarrativeGraphV5, translated: NarrativeGraphV5, phase: int):
    # _carry_forward touches no instance state, so it can be exercised without
    # standing up a runner (which would want a project dir and a vendor run).
    return runner_module.EnsemblePipeline._carry_forward(
        None, translated, previous, phase=phase
    )


def test_an_agent_edit_survives_a_phase_1_reauthor() -> None:
    previous = _graph(injects=[INJECT])
    translated = _graph(injects=[])  # what the vendor hands back: no injects

    assert _carry(previous, translated, 1).injects[0].target_id == "cast_julie"


def test_it_survives_every_reauthoring_phase() -> None:
    """Three stages forgot this independently; none may forget it again."""
    previous = _graph(injects=[INJECT])
    translated = _graph(injects=[])

    for phase in (1, 3, 4):
        assert _carry(previous, translated, phase).injects, f"phase {phase} dropped injects"


def test_no_reauthoring_stage_hand_rolls_the_carry_over() -> None:
    """The bug was three copies of the same forgetting. Keep one copy.

    A new stage that writes its own `translated.model_copy(update={"dirty":
    ...})` is the bug returning, so the shape itself is what this forbids.
    """
    source = inspect.getsource(runner_module).replace(
        # The helper is the one legitimate place this shape may appear.
        inspect.getsource(runner_module.EnsemblePipeline._carry_forward), ""
    )
    hand_rolled = re.findall(
        r"translated\.model_copy\(\s*update=\{[^}]*?[\"']dirty[\"']", source, re.DOTALL
    )

    assert not hand_rolled, (
        "a re-authoring stage is carrying dirty forward by hand — route it "
        "through _carry_forward so injects come with it"
    )


def test_the_vendors_own_output_is_not_modified() -> None:
    """We carry OUR state onto the vendor's graph; we never edit the vendor's."""
    previous = _graph(injects=[INJECT])
    translated = _graph(injects=[])

    _carry(previous, translated, 1)

    assert translated.injects == [], "the translated vendor checkpoint was mutated"


def test_dirty_carry_over_still_works() -> None:
    """Widening the carry-over must not drop what it already carried.

    Phase 3 re-authors beats and does NOT rebuild entities, so an entity record
    survives to drive a scoped reference re-render. (Phase 1 rebuilds every
    kind, so nothing carries there — that is the existing contract, not a
    regression.)
    """
    previous = _graph(
        injects=[],
        dirty=[{"kind": "entity", "target_id": "cast_julie", "reason": "r", "source_id": ""}],
    )
    translated = _graph(injects=[])

    carried = _carry(previous, translated, 3)

    assert [(d.kind, d.target_id) for d in carried.dirty] == [("entity", "cast_julie")]


def test_a_full_rebuild_still_clears_superseded_dirty() -> None:
    """Phase 1 rebuilds every kind; its records are superseded, not carried."""
    previous = _graph(
        injects=[INJECT],
        dirty=[{"kind": "entity", "target_id": "cast_julie", "reason": "r", "source_id": ""}],
    )
    carried = _carry(previous, _graph(injects=[]), 1)

    assert carried.dirty == []
    assert carried.injects, "clearing dirty must not take the agent's edit with it"
