"""Phase B — Stage-1 STABLE LAYER (named marks + claimed_props) on the floorplan.

PR 1 is pure data-model + schema + refine-round plumbing (no engine/render behavior
change yet). These tests pin the three guarantees PR 1 must hold:

  1. round-trip   — the new Floorplan fields (marks, objects[].claimed_props,
                    objects[].height) survive model_validate -> model_dump ->
                    re-validate, AND a LEGACY floorplan (none of the new fields)
                    still loads with empty defaults (back-compat: old room_intent.json).
  2. schema       — the set-designer LLM schema ACCEPTS marks/claimed_props/height,
                    and still REJECTS an undeclared key (additionalProperties:False).
  3. survival     — a mark + a claimed_prop authored in round 1 of the additive
                    set-designer settle is still present in the FINAL settled
                    floorplan (the prior is injected + kept verbatim across rounds).

The structural drift fix (claimed props pinned to identical coords every shot) lands
in PR 2 (bridge + engine wiring) and is gated/verified there.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from pipeline.graph.phase2_node_rep import (
    _set_designer_schema,
    _settle_set_designer_floorplan,
)
from pipeline.graph.schema_support import (
    Floorplan,
    FloorplanClaimedProp,
    FloorplanMark,
    FloorplanObject,
)


# ── 1. Pydantic round-trip + back-compat ─────────────────────────────────────


def _floorplan_with_stable_layer() -> dict:
    return {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "walls": [{"side": "north", "desc": "shoji screen", "openings": []}],
        "objects": [
            {
                "object_id": "obj_go_board",
                "name": "go board",
                "desc": "a low wooden go board",
                "x": 0.0,
                "z": 0.1,
                "landmark": True,
                "rationale": "the focal surface the match is played on",
                "shape": "low_box",
                "size": "small",
                "height": 0.3,
                "claimed_props": [
                    {"prop_id": "prop_stones", "home": "", "shape": "low_box", "size": "small"},
                ],
            }
        ],
        "marks": [
            {"mark_id": "west_seat", "x": -0.5, "z": 0.1, "desc": "the challenger's cushion"},
        ],
    }


def test_stable_layer_roundtrip_idempotent():
    fp = Floorplan.model_validate(_floorplan_with_stable_layer())

    # Fields landed as typed models.
    assert isinstance(fp.marks[0], FloorplanMark)
    assert fp.marks[0].mark_id == "west_seat"
    obj = fp.objects[0]
    assert isinstance(obj, FloorplanObject)
    assert obj.height == 0.3
    assert isinstance(obj.claimed_props[0], FloorplanClaimedProp)
    assert obj.claimed_props[0].prop_id == "prop_stones"

    # dump -> re-validate is idempotent (mirrors room_intent.json persist/rehydrate).
    dump = fp.model_dump()
    again = Floorplan(**dump)
    assert again.model_dump() == dump
    assert again.marks[0].mark_id == "west_seat"
    assert again.objects[0].claimed_props[0].prop_id == "prop_stones"


def test_legacy_floorplan_loads_with_empty_defaults():
    """A floorplan authored before Phase B (no marks/claimed_props/height) must load."""
    legacy = {
        "grid_width": 6.0,
        "grid_depth": 5.0,
        "walls": [{"side": "north", "desc": "window wall", "openings": ["window"]}],
        "objects": [
            {"object_id": "obj_table", "desc": "round table", "x": 0.0, "z": 0.0, "landmark": True},
        ],
    }
    fp = Floorplan.model_validate(legacy)
    assert fp.marks == []
    assert fp.objects[0].claimed_props == []
    assert fp.objects[0].height is None


def test_claimed_prop_home_override_defaults():
    """home_x/home_z default to None so 'inherit host coords' is the unset state."""
    c = FloorplanClaimedProp(prop_id="prop_cup")
    assert c.home == ""
    assert c.home_x is None and c.home_z is None
    assert c.shape == "low_box" and c.size == "small"


# ── 2. Set-designer LLM schema acceptance ─────────────────────────────────────


def _setdesigner_payload(*, stable_layer: bool) -> dict:
    # xAI strict mode requires EVERY property present, so marks/claimed_props are
    # always emitted — empty when no stable layer is authored yet.
    obj: dict = {
        "object_id": "obj_go_board",
        "name": "go board",
        "desc": "a low wooden go board",
        "x": 0.0,
        "z": 0.1,
        "landmark": True,
        "rationale": "the focal surface",
        "shape": "low_box",
        "size": "small",
        "w_m": 1.2,
        "d_m": 1.2,
        "h_m": 0.3,
        "zone": "center",
        "yaw_deg": 0.0,
        "mount_y_m": 0.0,
        "claimed_props": [],
    }
    floorplan: dict = {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "wall_height": 3.0,
        "walls": [
            {"side": "north", "desc": "shoji screen",
             "kind": "wall", "height_m": 3.0,
             "openings": [{"type": "passage", "desc": "open archway", "offset": 0.0}]},
        ],
        "objects": [obj],
        "marks": [],
        "zones": [],
        "barriers": [],
        "paths": [],
        "floor_patches": [],
        "buildings": [],
        "stairs": [],
    }
    if stable_layer:
        obj["claimed_props"] = [
            {"prop_id": "prop_stones", "home": "", "shape": "low_box", "size": "small"},
        ]
        floorplan["marks"] = [
            {"mark_id": "west_seat", "x": -0.5, "z": 0.1, "desc": "challenger cushion"},
        ]
    return {"scene_id": "sc_1", "location_id": "loc_pavilion", "floorplan": floorplan}


# ── strict-mode contract (CI guard so a new optional field can't 400 prod) ────


def _walk_object_nodes(node):
    """Yield every ``{"type": "object", "properties": ...}`` subschema."""
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            yield node
        for value in node.values():
            yield from _walk_object_nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_object_nodes(value)


def test_set_designer_schema_is_xai_strict_compliant():
    """xAI strict mode requires every property to be listed in `required` and
    additionalProperties:False (xai_client.py:314-316). The schema is sent verbatim
    with strict=True; a property missing from `required` 400s the live call and
    regresses set-designer to stub-only. Enforce the contract in CI, not at runtime.
    """
    schema = _set_designer_schema()
    nodes = list(_walk_object_nodes(schema))
    assert nodes, "expected object nodes in the set-designer schema"
    for node in nodes:
        props = set(node.get("properties", {}))
        required = set(node.get("required", []))
        assert props == required, (
            f"strict-mode violation at node {sorted(props)}: "
            f"{props - required} declared but not required "
            f"(or {required - props} required but not declared)"
        )
        assert node.get("additionalProperties") is False, (
            f"strict mode requires additionalProperties:False at node {sorted(props)}"
        )


def test_schema_accepts_stable_layer():
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(_setdesigner_payload(stable_layer=True), _set_designer_schema())
    # legacy payload (no stable layer) still validates
    jsonschema.validate(_setdesigner_payload(stable_layer=False), _set_designer_schema())


def test_schema_still_rejects_undeclared_key():
    """additionalProperties:False must still bite — proves the gate isn't loosened."""
    jsonschema = pytest.importorskip("jsonschema")
    payload = _setdesigner_payload(stable_layer=True)
    payload["floorplan"]["objects"][0]["bogus_field"] = "nope"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, _set_designer_schema())


# ── 3. Refine-round survival ──────────────────────────────────────────────────


def _extract_prior_floorplan(prompt: str) -> dict | None:
    """Pull the injected PRIOR FLOORPLAN JSON back out of a refine-round prompt.

    The settle loop injects the prior round's floorplan as indent=2 JSON under a
    '## PRIOR FLOORPLAN' header. Echoing exactly what was injected is what proves
    the prior actually round-tripped through _settle (not the fake's own memory).
    """
    marker = "## PRIOR FLOORPLAN"
    idx = prompt.find(marker)
    if idx == -1:
        return None
    brace = prompt.find("{", idx)
    if brace == -1:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(prompt[brace:])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _base_floorplan_no_stable_layer() -> dict:
    return {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "walls": [{"side": "north", "desc": "shoji screen", "openings": []}],
        "objects": [
            {
                "object_id": "obj_go_board",
                "name": "go board",
                "desc": "a low wooden go board",
                "x": 0.0,
                "z": 0.1,
                "landmark": True,
                "rationale": "the focal surface",
                "shape": "low_box",
                "size": "small",
            }
        ],
    }


_SURVIVE_MARK = {"mark_id": "west_seat", "x": -0.5, "z": 0.1, "desc": "challenger cushion"}
_SURVIVE_CLAIM = {"prop_id": "prop_stones", "home": "", "shape": "low_box", "size": "small"}


class _AddThenEchoLLM:
    """A round with NO injected prior -> the base floorplan (no stable layer).

    The FIRST round that actually parses a prior out of the prompt -> echo that prior
    and ADD the stable layer (a mark + a claimed_prop). Every later round -> echo the
    injected prior VERBATIM (no re-add). So the stable layer can only reach the final
    result by (a) being added once a prior exists, and (b) surviving verbatim through
    the remaining rounds. If _settle ever drops the prior, no round both sees a prior
    and the final never carries the layer -> the assertions below fail. This makes the
    test sensitive to a real injection/survival regression (the prior version was not).
    """

    def __init__(self, sid: str) -> None:
        self.sid = sid
        self.rounds_seen = 0
        self.layer_added = False

    async def generate_json(self, *, prompt: str, **_: object) -> dict:
        self.rounds_seen += 1
        prior = _extract_prior_floorplan(prompt)
        if prior is None:
            fp = _base_floorplan_no_stable_layer()
        else:
            fp = prior
            if not self.layer_added:
                fp = {**fp, "marks": [*fp.get("marks", []), dict(_SURVIVE_MARK)]}
                fp["objects"] = [
                    {**o, "claimed_props": [*o.get("claimed_props", []), dict(_SURVIVE_CLAIM)]}
                    if o.get("object_id") == "obj_go_board" else dict(o)
                    for o in fp.get("objects", [])
                ]
                self.layer_added = True
        return {"scene_id": self.sid, "location_id": "loc_test", "floorplan": fp}


def test_stable_layer_survives_refine_rounds():
    sid = "sc_1"
    llm = _AddThenEchoLLM(sid)
    scene = {"scene_id": sid, "location": "loc_test", "prop_in_scene": ["prop_stones"]}

    async def _run() -> dict:
        sem = asyncio.Semaphore(1)
        return await _settle_set_designer_floorplan(
            llm, scene, cast_roster=[], prop_roster=["prop_stones"],
            world_lock={}, sem=sem, system_prompt="", rounds=3,
        )

    settled = asyncio.run(_run())

    assert llm.rounds_seen == 3, "settle should run all three additive rounds"
    assert llm.layer_added, "a prior must have been injected for the layer to be added"
    fp = settled["floorplan"]
    assert any(m["mark_id"] == "west_seat" for m in fp.get("marks", [])), \
        "the mark must survive injection + the remaining rounds to the final floorplan"
    claims = fp["objects"][0].get("claimed_props", [])
    assert any(c["prop_id"] == "prop_stones" for c in claims), \
        "the claimed prop must survive injection + the remaining rounds to the final floorplan"
