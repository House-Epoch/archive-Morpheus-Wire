"""Cross-repo contract: MW's stage split must cover Story Atom's phase plans.

Story Atom stopped running one phase list for every scope. `PHASE_ORDER` is a
superset and each scope declares the pipeline its form needs — a trailer runs
`cut` in place of scenes and beats, a comic runs `pages` in place of beats and
frames. MW splits that plan across three delegation stages in
``pipeline/storyatom/adapter.py``.

Nothing in the vendor enforces the agreement. ``normalize_phase_plan``
validates ``--phases`` for membership and DAG order but does **not** filter it
against the scope, so asking a trailer for `scenes` runs the film cascade and
returns a chronological synopsis instead of a cut — a silently wrong result,
not a failure. The adapter tests cannot catch that either: they inject the
fixture engine from ``pipeline/storyatom/testing.py``, whose sandbox JSON this
repository owns, so the vendor's own policy is never consulted.

These tests read the vendor's `policy.py` and schemas directly, which is the
point — vendoring a local copy of either would defeat the purpose.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from pipeline.storyatom.adapter import WIRE_SCOPE_TO_STORYATOM, stage_phases
from pipeline.storyatom.translate import _atmosphere_text


VENDOR = Path(__file__).resolve().parents[1] / "vendors" / "story_atom"
POLICY = VENDOR / "storyatom" / "policy.py"
PIPELINE = VENDOR / "storyatom" / "pipeline.py"
FRAMES_SCHEMA = VENDOR / "schemas" / "frames.schema.json"

_SKIP = pytest.mark.skipif(
    not POLICY.is_file(),
    reason=(
        "vendors/story_atom is not checked out; this is a cross-repo contract "
        "test that must read Story Atom's own policy.py and schemas. Run "
        "`git submodule update --init` to exercise it."
    ),
)


def _load_by_path(name: str, path: Path) -> Any:
    """Import a vendor module by path, without the vendor package on sys.path.

    Runtime code never imports from ``vendors/`` (``core/vendor_pins.py``,
    ``docs/VENDORS.md``) — this is a test reading the pinned contract, not the
    wire executing vendor code.

    The module is registered in ``sys.modules`` before execution because
    ``dataclasses`` resolves ``ClassVar`` annotations by looking the defining
    class's module back up there; an unregistered module makes that lookup
    return ``None`` and the decorator raises.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _load_policy() -> Any:
    """The vendor's scope policy. Imports only ``dataclasses`` and ``typing``."""
    return _load_by_path("_vendor_storyatom_policy", POLICY)


@_SKIP
def test_every_wire_scope_maps_to_a_scope_the_vendor_declares() -> None:
    policy = _load_policy()
    for wire_scope, sa_scope in WIRE_SCOPE_TO_STORYATOM.items():
        assert sa_scope in policy.SCOPES, (
            f"wire scope {wire_scope!r} maps to {sa_scope!r}, which Story Atom "
            f"no longer declares; known scopes are {sorted(policy.SCOPES)}"
        )


@_SKIP
def test_stage_split_covers_each_scope_plan_in_order() -> None:
    """Stages 1/3/4 concatenated must equal the scope's plan, minus `package`.

    `package` is excluded because MW runs it separately through
    ``package_wiki`` rather than as part of a stage.
    """
    policy = _load_policy()
    for sa_scope in sorted(set(WIRE_SCOPE_TO_STORYATOM.values())):
        plan = [phase for phase in policy.SCOPES[sa_scope].phase_plan if phase != "package"]
        stage1, stage3, stage4 = stage_phases(sa_scope)
        assert list(stage1) + list(stage3) + list(stage4) == plan, (
            f"scope {sa_scope!r}: MW delegates {list(stage1) + list(stage3) + list(stage4)} "
            f"but Story Atom's plan is {plan}"
        )


@_SKIP
def test_stage_plans_are_accepted_by_the_vendors_own_validator() -> None:
    """Each stage plan must survive ``normalize_phase_plan`` unchanged.

    This is what rejects a plan that names an unknown phase or breaks DAG
    order — the two things the vendor *does* check when MW shells out.
    """
    try:
        module = _load_by_path("_vendor_storyatom_pipeline", PIPELINE)
    except Exception as exc:  # pragma: no cover - vendor deps absent locally
        pytest.skip(f"vendor pipeline module needs its dependency tree: {exc}")
    normalize = module.PipelineOrchestrator.normalize_phase_plan
    for sa_scope in sorted(set(WIRE_SCOPE_TO_STORYATOM.values())):
        for phases in stage_phases(sa_scope):
            if not phases:
                continue
            assert normalize(list(phases)) == list(phases)


@_SKIP
def test_trailer_authors_a_cut_and_never_the_scene_beat_cascade() -> None:
    # The specific regression: a trailer asked for `scenes`/`beats` gets a
    # decomposition of the story, which is the one thing a trailer is not.
    stage1, stage3, stage4 = stage_phases("trailer")
    assert "cut" in stage3
    assert "scenes" not in stage1
    assert "beats" not in stage3
    assert "frames" in stage4, "cut replaces scenes and beats, not frames"


@_SKIP
def test_comic_authors_pages_and_has_no_frames_stage() -> None:
    stage1, stage3, stage4 = stage_phases("comic")
    assert "pages" in stage3
    assert "beats" not in stage3
    # `pages` writes graph/frames.json itself; running `frames` afterwards
    # would overwrite the authored issue with per-event shots.
    assert stage4 == ()


@_SKIP
def test_every_declared_atmosphere_channel_reaches_the_prompt() -> None:
    """`atmosphere` is an object now; no channel may be silently dropped.

    The pinned predecessor authored it as a prose string, so MW stringified it.
    Against the current vendor that yields a dict repr in the frame prompt.
    """
    schema = json.loads(FRAMES_SCHEMA.read_text(encoding="utf-8"))
    channels = schema["properties"]["atmosphere"]["properties"]

    # Deliberately not rendered: MW prints time of day in its own labeled slot
    # directly above the atmosphere line, and `inherited_from` is cascade
    # bookkeeping rather than anything a prompt should carry.
    skipped = {"time_of_day", "inherited_from"}

    for name in channels:
        if name in skipped:
            continue
        rendered = _atmosphere_text({name: "sentinel value"})
        assert "sentinel value" in rendered, (
            f"atmosphere channel {name!r} is declared by the vendor but never "
            "reaches the rendered prompt text"
        )

    for name in sorted(skipped):
        assert _atmosphere_text({name: "sentinel value"}) == ""


@_SKIP
def test_atmosphere_object_renders_without_a_dict_repr() -> None:
    rendered = _atmosphere_text(
        {
            "life": "gulls blown sideways past the rail",
            "mood": "waiting for something already decided",
            "light": "last grey daylight",
            "inherited_from": {"mood": "scene"},
            "time_of_day": "dusk",
        }
    )
    # The failure this guards against is `str(dict)` reaching the prompt.
    for token in ("{", "}", "'", "inherited_from", "dusk"):
        assert token not in rendered, rendered
    # `life` leads, and is labelled like every other channel: it decides
    # whether a shot is populated or empty, so the frame prompt has to say
    # which clause it is rather than gluing it on anonymously.
    assert rendered.startswith("life: gulls blown sideways past the rail")
    assert "mood: waiting for something already decided" in rendered
    assert "light: last grey daylight" in rendered


def test_atmosphere_still_accepts_the_previous_prose_string() -> None:
    # A sandbox authored against the older pin must keep translating.
    assert _atmosphere_text("ducks on the pond, a tram passing") == (
        "ducks on the pond, a tram passing"
    )
    assert _atmosphere_text("") == ""
    assert _atmosphere_text(None) == ""


def test_atmosphere_renders_deterministically() -> None:
    # The graph content hash is computed over this text, so channel order must
    # not follow dict insertion order.
    forward = {"life": "a", "mood": "b", "light": "c"}
    reverse = {"light": "c", "mood": "b", "life": "a"}
    assert _atmosphere_text(forward) == _atmosphere_text(reverse)


def test_unknown_future_channel_is_carried_rather_than_dropped() -> None:
    rendered = _atmosphere_text({"life": "a", "humidity": "close and heavy"})
    assert "humidity: close and heavy" in rendered


def test_atmosphere_flattens_list_and_nested_channels() -> None:
    rendered = _atmosphere_text(
        {
            "sensory_motifs": ["salt", "diesel"],
            "tension": {"emotional": "held", "pace": "slow"},
        }
    )
    assert "sensory motifs: salt, diesel" in rendered
    assert "tension: emotional held, pace slow" in rendered
