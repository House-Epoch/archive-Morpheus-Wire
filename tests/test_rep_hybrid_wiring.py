"""
Unit tests for the hybrid REP chunk-authoring wiring
(MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid — Gate 3 of
docs/rep_migration_workflow.md, round-1-only).

Covers, with a stubbed LLM + stubbed chunk client (no network):
- rep_chunks.slim_work_order_schema: structured fields kept (types +
  required intact), absorbed + retired fields dropped everywhere, emptied
  containers pruned, required lists consistent, input never mutated;
- the Tier-2 dispatcher selects the hybrid two-step iff the env flag is
  ``hybrid`` (unset / ``json`` = byte-identical existing path);
- the per-chunk fallback ladder ordering: lint failure → ONE retry with
  lint feedback → full-json FCW fallback for that frame only (+ telemetry);
- the assembled contract returns through the same seam a json-mode
  contract does (checkpoint validator predicate, _normalize_frame_contract,
  _render_frame_contract) with the rep_chunk:<frame_id>:<kind>:r1 cache keys;
- the video_resolve seam hint: next frame's image_start prose when already
  authored in the wave, else its Stage-1 opening hint.
"""

from __future__ import annotations

import asyncio
import copy
from typing import Any

import pytest

import pipeline.graph.phase2_node_rep as pnr
from pipeline.graph.rep_chunks import (
    ABSORBED_FIELDS,
    RETIRED_FIELDS,
    slim_work_order_schema,
)

FRAME_ID = "s1__f001"

SCENE: dict[str, Any] = {
    "scene_id": "s1",
    "mood": ["tense"],
    "pacing": "slow",
    "location": "loc_bar",
    "time_of_day": "night",
    "cast_seeds": {"cast_zane": {"name": "Zane", "role": "lead"}},
    "prop_seeds": {},
    "location_seeds": {},
    "cast_states": {},
    "scene_pack": {},
}

MARKER: dict[str, Any] = {
    "local_frame": 1,
    "cam_direction": "east",
    "cast_in_frame": ["cast_zane"],
    "prop_in_frame": [],
    "has_dialogue": False,
    "description": "Zane waits at the bar",
    "shot_type_tag": "medium",
    "blocking": "",
    "dialogue": "",
    "dialogue_lines": [],
}

GOOD_CHUNKS = {
    "story": "STORY:\nZane waits in silence while the bar hums around him.",
    "blocking": (
        "BLOCKING:\nZane holds the north wall, weight square, three meters "
        "from the counter.\n[cast id=cast_zane x=0.2 z=-0.1 face=north]"
    ),
    "image_start": (
        "IMAGE-START:\nLantern glow holds Zane's still profile against the "
        "counter; dust hangs motionless in the amber light."
    ),
    "video_resolve": (
        "VIDEO-RESOLVE:\nZane turns from the counter and settles against the "
        "bar rail, coming to rest as the room noise fades.\n"
        "[sens if=zane_exits_early then=next_frame_reframes conf=0.5 to=scene.AXIS_SIDE]"
    ),
}

BAD_BLOCKING = "BLOCKING:\nZane stands at screen left of the frame, arms crossed."


def _work_order_payload(frame_id: str = FRAME_ID) -> dict[str, Any]:
    return {
        "frame_id": frame_id,
        "scene_id": "s1",
        "local_frame": 1,
        "suggested_duration": 4,
        "anchor_role": "rise",
        "visual_flow_element": "action",
        "composition": {"shot": "medium", "angle": "eye_level",
                        "movement": "static", "focus": "cast_zane"},
        "shot_variation": {"shot_type": "single", "prior_frame_relation": "new_setup",
                           "target_focus": "cast", "partial_subjects": []},
        "dialogue": {"coverage": "none", "coverage_anchor": "action_only"},
        "camera_intent": {"mode": "rig", "targets": ["cast_zane"]},
        "cast_bundles": [{"cast_id": "cast_zane", "frame_id": frame_id,
                          "fields": {"posture": "standing"}}],
        "prop_bundles": [],
        "field_sensitivities": [],
        "shot_type_sensitivities": [],
    }


class StubLLM:
    """Returns the slim work order for slim-schema calls and a marked
    full-json contract for full-schema (fallback) calls."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        props = (kwargs.get("schema") or {}).get("properties") or {}
        frame_id = FRAME_ID
        if "environment" in props:  # only the FULL frame-contract schema has it
            return {**_work_order_payload(frame_id), "kind": "full_json_fallback"}
        return _work_order_payload(frame_id)


class StubChunkClient:
    """Plain-text chunk stub; per-kind response queues (last item repeats)."""

    def __init__(self, responses: dict[str, str | list[str]]) -> None:
        self.responses = {
            k: (list(v) if isinstance(v, list) else [v]) for k, v in responses.items()
        }
        self.calls: list[dict[str, Any]] = []

    async def generate_plain_text(self, **kwargs: Any) -> str:
        self.calls.append(kwargs)
        kind = str(kwargs.get("task_hint") or "").removeprefix("rep_chunk_")
        queue = self.responses[kind]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def calls_for(self, kind: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c.get("task_hint") == f"rep_chunk_{kind}"]


def _invoke_writer(
    llm: Any,
    *,
    scene: dict[str, Any] | None = None,
    marker: dict[str, Any] | None = None,
    frame_id: str = FRAME_ID,
    hybrid_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async def _run() -> dict[str, Any]:
        sem = asyncio.Semaphore(4)
        return await pnr._run_frame_contract_writer(
            llm, scene or SCENE, marker or MARKER, frame_id, [], None,
            {"era": "modern"}, sem, "FULL_FCW_SYSTEM_PROMPT", None,
            {"creative_freedom": "balanced"},
            hybrid_state=hybrid_state,
        )

    return asyncio.run(_run())


# ─── slim_work_order_schema ─────────────────────────────────────────────────


def _resolve_schema_field(schema: dict[str, Any], field_path: str):
    """Independent test-side resolver: (owning object schema, leaf key)."""
    segments = field_path.split(".")
    if segments[0] in ("cast", "prop") and len(segments) == 2:
        bundle = "cast_bundles" if segments[0] == "cast" else "prop_bundles"
        node = schema["properties"][bundle]["items"]["properties"]["fields"]
        return node, segments[1]
    node = schema
    for segment in segments[:-1]:
        props = node.get("properties") or {}
        if segment not in props:
            return None, segments[-1]
        node = props[segment]
    return node, segments[-1]


def _assert_required_consistent(node: Any, path: str = "$") -> None:
    if not isinstance(node, dict):
        return
    props = node.get("properties")
    required = node.get("required")
    if isinstance(props, dict) and isinstance(required, list):
        missing = set(required) - set(props)
        assert not missing, f"{path}: required names missing from properties: {missing}"
    if isinstance(props, dict):
        for key, child in props.items():
            _assert_required_consistent(child, f"{path}.{key}")
    items = node.get("items")
    if isinstance(items, dict):
        _assert_required_consistent(items, f"{path}[]")


def test_slim_schema_drops_absorbed_and_retired_fields() -> None:
    slim = slim_work_order_schema(pnr._frame_contract_schema())
    for field_path in list(ABSORBED_FIELDS) + list(RETIRED_FIELDS):
        node, leaf = _resolve_schema_field(slim, field_path)
        if node is None:
            continue  # whole container pruned — the field is definitely gone
        assert leaf not in (node.get("properties") or {}), f"{field_path} still authored"
        assert leaf not in (node.get("required") or []), f"{field_path} still required"


def test_slim_schema_prunes_emptied_prose_containers() -> None:
    slim = slim_work_order_schema(pnr._frame_contract_schema())
    props = slim["properties"]
    for gone in ("environment", "background", "directing",
                 "action_summary", "video_optimized_prompt_block",
                 "frame_state", "transition_action", "rationale", "emotional_arc"):
        assert gone not in props, f"{gone} should be absent from the work order"
        assert gone not in slim["required"]


def test_slim_schema_keeps_structured_fields_required_exactly() -> None:
    full = pnr._frame_contract_schema()
    slim = slim_work_order_schema(full)
    props = slim["properties"]
    for kept in ("frame_id", "scene_id", "local_frame", "suggested_duration",
                 "visual_flow_element", "anchor_role", "composition", "dialogue",
                 "shot_variation", "camera_intent", "cast_bundles", "prop_bundles",
                 "field_sensitivities", "shot_type_sensitivities"):
        assert kept in props, f"structured field {kept} missing"
    # Required status preserved for every surviving field, at every level.
    assert [k for k in full["required"] if k in props] == slim["required"]
    comp = props["composition"]
    assert set(comp["properties"]) == {"shot", "angle", "movement", "focus"}
    assert comp["required"] == ["shot", "angle", "movement", "focus"]
    cast_fields = props["cast_bundles"]["items"]["properties"]["fields"]
    for kept in ("active_state_tag", "screen_position", "looking_at", "posture",
                 "frame_role", "x", "z"):
        assert kept in cast_fields["properties"]
    for gone in ("emotion", "action", "movement", "acting_cue",
                 "emotion_intensity", "voice_quality"):
        assert gone not in cast_fields["properties"]
    prop_fields = props["prop_bundles"]["items"]["properties"]["fields"]
    for kept in ("active_state_tag", "state", "frame_role", "holder_cast_id",
                 "interacting_cast"):
        assert kept in prop_fields["properties"]
    for gone in ("condition_or_action", "spatial_position", "screen_position"):
        assert gone not in prop_fields["properties"]
    _assert_required_consistent(slim)


def test_slim_schema_is_pure() -> None:
    full = pnr._frame_contract_schema()
    before = copy.deepcopy(full)
    slim_work_order_schema(full)
    assert full == before, "slim_work_order_schema mutated its input"


# ─── Branch selection (inertness) ───────────────────────────────────────────


@pytest.mark.parametrize("env_value, expect_hybrid", [
    (None, False),
    ("json", False),
    ("HYBRID", True),
    ("hybrid", True),
])
def test_hybrid_branch_selected_iff_env_hybrid(
    monkeypatch: pytest.MonkeyPatch, env_value: str | None, expect_hybrid: bool,
) -> None:
    if env_value is None:
        monkeypatch.delenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", raising=False)
    else:
        monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", env_value)
    routed: list[str] = []

    async def fake_hybrid(*args: Any, **kwargs: Any) -> dict[str, Any]:
        routed.append("hybrid")
        return {"frame_id": FRAME_ID}

    async def fake_json(*args: Any, **kwargs: Any) -> dict[str, Any]:
        routed.append("json")
        return {"frame_id": FRAME_ID}

    monkeypatch.setattr(pnr, "_run_frame_contract_writer_hybrid", fake_hybrid)
    monkeypatch.setattr(pnr, "_run_frame_contract_writer_json", fake_json)
    _invoke_writer(StubLLM())
    assert routed == (["hybrid"] if expect_hybrid else ["json"])


# ─── Fallback ladder ordering ───────────────────────────────────────────────


def test_chunk_lint_retry_then_grok_fallback_ordering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    llm = StubLLM()
    chunk_client = StubChunkClient({**GOOD_CHUNKS, "blocking": [BAD_BLOCKING]})
    monkeypatch.setattr(
        "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
    )
    state = pnr._init_hybrid_wave_state([(SCENE, MARKER, FRAME_ID)])
    contract = _invoke_writer(llm, hybrid_state=state)

    # Ladder: bad chunk called exactly twice, retry carries the lint feedback.
    blocking_calls = chunk_client.calls_for("blocking")
    assert len(blocking_calls) == 2
    assert "Lint feedback" in blocking_calls[1]["prompt"]
    assert "screen" in blocking_calls[1]["prompt"].lower()
    # Then the frame-level Grok fallback: work order first, full FCW second.
    assert len(llm.calls) == 2
    assert "environment" not in llm.calls[0]["schema"]["properties"]
    assert "environment" in llm.calls[1]["schema"]["properties"]
    assert llm.calls[1]["system_prompt"] == "FULL_FCW_SYSTEM_PROMPT"
    assert contract.get("kind") == "full_json_fallback"
    # Telemetry: 4 first-pass chunk calls + 1 retry; 1 lint retry; 1 fallback.
    t = state["telemetry"]["s1"]
    assert t == {"frames": 1, "frame_rounds": 1, "chunk_calls": 5,
                 "lint_retries": 1, "grok_fallbacks": 1}


def test_provider_error_joins_retry_then_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")

    class ExplodingClient(StubChunkClient):
        async def generate_plain_text(self, **kwargs: Any) -> str:
            self.calls.append(kwargs)
            if kwargs.get("task_hint") == "rep_chunk_story":
                raise RuntimeError("provider down")
            return await super().generate_plain_text(**kwargs)

    llm = StubLLM()
    chunk_client = ExplodingClient({k: [v] if isinstance(v, str) else v
                                    for k, v in GOOD_CHUNKS.items()})
    monkeypatch.setattr(
        "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
    )
    state = pnr._init_hybrid_wave_state([(SCENE, MARKER, FRAME_ID)])
    contract = _invoke_writer(llm, hybrid_state=state)
    assert len(chunk_client.calls_for("story")) == 2  # retry before fallback
    assert contract.get("kind") == "full_json_fallback"
    assert state["telemetry"]["s1"]["grok_fallbacks"] == 1


# ─── Assembled contract → same downstream seam as json mode ────────────────


def test_hybrid_contract_flows_through_json_downstream_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    llm = StubLLM()
    chunk_client = StubChunkClient({k: [v] for k, v in GOOD_CHUNKS.items()})
    monkeypatch.setattr(
        "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
    )
    state = pnr._init_hybrid_wave_state([(SCENE, MARKER, FRAME_ID)])
    # The seam function: the exact callable _run_frame_authoring_rounds jobs run.
    contract = _invoke_writer(llm, hybrid_state=state)

    # Checkpoint-wave validator predicate (verbatim from _run_frame_authoring_rounds).
    assert isinstance(contract, dict) and contract.get("frame_id") == FRAME_ID
    # Chunk prose routed by the mechanical assembler.
    assert "waits in silence" in contract["story_text"]
    assert contract["shot_description"] == contract["blocking_text"]
    assert "Lantern glow" in contract["frame_state"]
    assert contract["background_visual_description"] == contract["image_start_text"]
    assert "settles against the bar" in contract["transition_action"]
    assert "Zane turns from the counter" in contract["action_summary"]  # first sentence
    # Structured pass-through from the work order.
    assert contract["suggested_duration"] == 4
    assert contract["camera_intent"]["mode"] == "rig"
    # [sens] tag → existing field_sensitivities consumer shape.
    assert contract["field_sensitivities"][-1]["communication_target"] == "scene.AXIS_SIDE"
    # Chunk cache keys follow the drift-report convention.
    assert {c["cache_key"] for c in chunk_client.calls} == {
        f"rep_chunk:{FRAME_ID}:{kind}:r1"
        for kind in ("story", "blocking", "image_start", "video_resolve")
    }
    # Same downstream entry points as a json-mode contract, unchanged:
    normalized = pnr._normalize_frame_contract(contract)
    rendered = pnr._render_frame_contract(SCENE, normalized, {}, {}, FRAME_ID)
    assert rendered.startswith("///FRAME_CONTRACT")
    assert "holds the north wall" in rendered  # blocking prose reaches the markdown
    # image_start prose registered for the NEXT frame's video_resolve seam.
    assert state["image_start_prose"][FRAME_ID] == contract["image_start_text"]
    # No fallback, one retryless pass per chunk.
    assert state["telemetry"]["s1"] == {
        "frames": 1, "frame_rounds": 1, "chunk_calls": 4,
        "lint_retries": 0, "grok_fallbacks": 0,
    }


def test_video_resolve_seam_hint_prefers_wave_image_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    marker2 = {**MARKER, "local_frame": 2, "description": "Marla enters through the side door"}
    spawn = [(SCENE, MARKER, "s1__f001"), (SCENE, marker2, "s1__f002")]
    state = pnr._init_hybrid_wave_state(spawn)
    assert state["next_frame_id"] == {"s1__f001": "s1__f002"}

    def _video_prompt() -> str:
        chunk_client = StubChunkClient({k: [v] for k, v in GOOD_CHUNKS.items()})
        monkeypatch.setattr(
            "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
        )
        _invoke_writer(StubLLM(), hybrid_state=state)
        return chunk_client.calls_for("video_resolve")[0]["prompt"]

    # Next frame's image_start not authored yet → Stage-1 opening hint.
    assert "Marla enters through the side door" in _video_prompt()
    # Once the next frame's image_start prose lands in the wave, it wins.
    state["image_start_prose"]["s1__f002"] = "Marla stands framed in the side doorway."
    assert "Marla stands framed in the side doorway." in _video_prompt()


# ─── Stage-4.3 revision rounds ──────────────────────────────────────────────


def test_revision_round_skips_work_order_and_carries_theta_and_inbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Round > 1 with a settled prior contract: no Grok work-order call, the
    chunk prompts carry the θ line + this frame's inbox + the revise-only
    discipline, cache keys advance to :r2, and the frame counter does not
    double-count."""
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    llm = StubLLM()
    chunk_client = StubChunkClient(GOOD_CHUNKS)
    monkeypatch.setattr(
        "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
    )
    state = pnr._init_hybrid_wave_state([(SCENE, MARKER, FRAME_ID)])
    state["theta_line"] = {"s1": "θ CUT_RHYTHM: median_run=2.0 | AXIS_SIDE: bar→north"}
    prior = _work_order_payload()
    prior["field_sensitivities"] = [{
        "counterfactual": "stale round-1 sensitivity that must NOT accumulate",
        "predicted_delta": "keep",
        "confidence": 0.6,
        "communication_target": "next_frame",
    }]
    prior["incoming_sensitivities"] = [{
        "counterfactual": "if zane moves off the rail",
        "predicted_delta": "reframe wider",
        "confidence": 0.9,
        "communication_target": FRAME_ID,
        "from_frame": "s1__f000",
    }]

    async def _run() -> dict[str, Any]:
        sem = asyncio.Semaphore(4)
        return await pnr._run_frame_contract_writer_hybrid(
            llm, SCENE, MARKER, FRAME_ID, [], prior,
            {"era": "modern"}, sem, "FULL_FCW_SYSTEM_PROMPT", None,
            {"creative_freedom": "balanced"},
            round_idx=1, round_total=2,
            hybrid_state=state,
        )

    contract = asyncio.run(_run())

    assert llm.calls == [], "revision round must not re-author the work order"
    story_call = chunk_client.calls_for("story")[0]
    assert story_call["cache_key"] == f"rep_chunk:{FRAME_ID}:story:r2"
    prompt = story_call["prompt"]
    assert "θ CUT_RHYTHM" in prompt
    assert "reframe wider" in prompt
    assert "Revise your chunk ONLY" in prompt
    # inbox is consumed by the revision, not copied onto the new contract
    assert not contract.get("incoming_sensitivities")
    # this round's [sens] emission REPLACES the outgoing set — the stale
    # round-1 item must not accumulate (only GOOD_CHUNKS' video_resolve sens)
    sens = contract.get("field_sensitivities") or []
    assert len(sens) == 1, f"expected only the re-emitted sens, got {sens}"
    assert sens[0]["communication_target"] == "scene.AXIS_SIDE"
    # frames counter untouched on revision rounds; frame_rounds still ticks
    # (the fallback_rate denominator counts every authoring attempt)
    assert state["telemetry"]["s1"]["frames"] == 0
    assert state["telemetry"]["s1"]["frame_rounds"] == 1
    assert state["telemetry"]["s1"]["chunk_calls"] == 4


def test_round_one_without_prior_contract_still_authors_work_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    llm = StubLLM()
    chunk_client = StubChunkClient(GOOD_CHUNKS)
    monkeypatch.setattr(
        "pipeline.llm.phase2_chunk_client.get_chunk_client", lambda: chunk_client
    )
    state = pnr._init_hybrid_wave_state([(SCENE, MARKER, FRAME_ID)])
    contract = _invoke_writer(llm, hybrid_state=state)
    assert len(llm.calls) == 1, "round 1 authors the slim work order"
    assert contract.get("frame_id") == FRAME_ID
    story_call = chunk_client.calls_for("story")[0]
    assert story_call["cache_key"] == f"rep_chunk:{FRAME_ID}:story:r1"
    assert "Revise your chunk ONLY" not in story_call["prompt"]
    assert state["telemetry"]["s1"]["frames"] == 1
