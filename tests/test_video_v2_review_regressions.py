"""Focused regressions for layered Video-v2 review findings."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from storyatom.agents.roles import _patch_mandate
from storyatom.agents.runner import _rendered_video_context, call_agent
from storyatom.context.assembly import Payload
from storyatom.llm.client import LlmResult
from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.video_contract import (
    canonical_video_context,
    video_agent_emit_problems,
    video_agent_intake_problems,
)
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


def _write(
    store: Store,
    cid: str,
    *,
    wave: str,
    author: str,
    fields: dict | None = None,
    scope: str | None = None,
) -> None:
    store.write_node(
        cid=cid,
        type=cid.split("_", 1)[0],
        wave=wave,
        authored_by=author,
        run="r",
        fields=fields or {},
        scope=scope,
    )


def test_layered_video_patch_mandate_targets_only_canonical_video_opener() -> None:
    mandate = _patch_mandate(AGENTS["clip_planner_agent"])
    assert "mailbox" in mandate
    assert "video_{first approved picture cid}" in mandate
    assert "frame_scene_0012_0003" not in mandate
    assert "position" not in mandate


def test_comic_page_uses_panels_as_video_pictures(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "comic-video")
    try:
        _write(store, "page_0001", wave="4", author="page_agent", scope="comic")
        _write(
            store,
            "panel_page_0001_0001",
            wave="5",
            author="panel_agent",
            fields={"page_id": "page_0001", "delivery_order": 1},
            scope="comic",
        )
        _write(
            store,
            "video_panel_page_0001_0001",
            wave="8",
            author="assemble",
            scope="comic",
        )
        _view, pictures, opener = canonical_video_context(store, "page_0001", "comic")
        assert [row.cid for row in pictures] == ["panel_page_0001_0001"]
        assert opener is not None
        assert opener.cid == "video_panel_page_0001_0001"
    finally:
        store.close()


def _seed_scene(store: Store, scope: str | None = None) -> str:
    frame_id = "frame_scene_0001_0001"
    _write(
        store, "scene_0001", wave="4", author="scene_agent",
        fields={"number": 1}, scope=scope,
    )
    _write(
        store,
        frame_id,
        wave="6",
        author="frame_agent",
        fields={
            "container_id": "scene_0001",
            "delivery_order": 1,
            "evt_id": "evt_scene_0001_0001",
        },
        scope=scope,
    )
    _write(store, f"video_{frame_id}", wave="8", author="assemble", scope=scope)
    return frame_id


def _manifest(root: Path, *, scope: str, frame_id: str, artifact: Path) -> None:
    path = root / "video_context" / "rendered_frames.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "format": "morpheus.storyatom_video_context.v1",
                "scope": scope,
                "frames": [
                    {
                        "container_id": "scene_0001",
                        "frame_id": frame_id,
                        "order": 1,
                        "artifact_path": str(artifact),
                        "mime": "image/png",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_rendered_manifest_scope_must_match_exactly(tmp_path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    store = Store(sandbox / "store.sqlite", "scope-video")
    try:
        frame_id = _seed_scene(store, "film")
        image = sandbox / "frame.png"
        image.write_bytes(b"image")
        _manifest(sandbox, scope="", frame_id=frame_id, artifact=image)
        text, parts = _rendered_video_context(store, "scene_0001", "film", "base")
        assert parts == []
        assert "does not match" in text
    finally:
        store.close()


def test_rendered_manifest_cannot_attach_file_outside_project(tmp_path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    store = Store(sandbox / "store.sqlite", "path-video")
    try:
        frame_id = _seed_scene(store)
        outside = tmp_path / "secret.png"
        outside.write_bytes(b"secret")
        _manifest(sandbox, scope="", frame_id=frame_id, artifact=outside)
        text, parts = _rendered_video_context(store, "scene_0001", None, "base")
        assert parts == []
        assert "outside this project" in text
    finally:
        store.close()


def _seed_two_dialogue_acting(store: Store, frame_id: str) -> tuple[str, dict]:
    _write(
        store,
        "dlg_0001",
        wave="2.5",
        author="dialogue_agent",
        fields={"speaker": "cast_a", "line": "A", "mode": "spoken"},
    )
    _write(
        store,
        "dlg_0002",
        wave="2.5",
        author="dialogue_agent",
        fields={"speaker": "cast_b", "line": "B", "mode": "spoken"},
    )
    assemble_speech_tags(store)
    frame = store.node(frame_id)
    assert frame is not None
    store.write_node(
        cid=frame.cid,
        type=frame.type,
        wave="6",
        authored_by="frame_agent",
        run="r",
        fields={**dict(frame.fields or {}), "dialogue": ["dlg_0001", "dlg_0002"]},
    )
    opener = f"video_{frame_id}"
    store.patch_field(
        opener,
        "video_clip_plan_v2",
        {
            "format": "storyatom.video_clip_plan.v2",
            "container_id": "scene_0001",
            "clip_count": 1,
            "clips": [
                {
                    "clip_id": "clip_scene_0001_0001",
                    "sequence": 1,
                    "frames": [
                        {"frame_id": frame_id, "role": "opening_anchor", "order": 1}
                    ],
                    "references": {
                        "required": [{
                            "reference_id": frame_id,
                            "role": "opening_anchor",
                            "required": True,
                        }],
                        "optional": [],
                    },
                    "primary_duration_s": 6,
                    "extension_budget_s": 0,
                }
            ],
        },
        author="clip_planner_agent",
        run="r",
    )
    acting = {
        "format": "storyatom.video_acting_plan.v2",
        "container_id": "scene_0001",
        "dialogue_ownership": [
            {
                "dialogue_id": "spk_dlg_0001_0001",
                "clip_id": "clip_scene_0001_0001",
                "segment": "primary",
                "speaker_id": "cast_a",
                "start_s": 1.0,
                "end_s": 3.0,
                "delivery": "",
                "overlap_with": ["spk_dlg_0002_0001"],
            },
            {
                "dialogue_id": "spk_dlg_0002_0001",
                "clip_id": "clip_scene_0001_0001",
                "segment": "primary",
                "speaker_id": "cast_b",
                "start_s": 2.0,
                "end_s": 4.0,
                "delivery": "",
            },
        ],
    }
    return opener, acting


def test_acting_overlap_requires_explicit_authored_overlap_metadata(tmp_path) -> None:
    """Acting and Motion merged into one performance-agent call, so the
    overlap check that used to run as Motion's *intake* of a stored Acting
    emit now runs as the performance agent's own *emit* validation of the
    `video_acting_plan_v2` value it is about to patch (`video_clip_plan_v2`
    is the only field video_performance_agent still requires as intake)."""
    store = Store(tmp_path / "store.sqlite", "overlap-video")
    try:
        frame_id = _seed_scene(store)
        _opener, acting = _seed_two_dialogue_acting(store, frame_id)
        problems = video_agent_emit_problems(
            store, "video_performance_agent", "scene_0001", acting,
            field="video_acting_plan_v2",
        )
        assert not any("overlap in" in item for item in problems)

        acting["dialogue_ownership"][0].pop("overlap_with")
        problems = video_agent_emit_problems(
            store, "video_performance_agent", "scene_0001", acting,
            field="video_acting_plan_v2",
        )
        assert any("overlap in" in item for item in problems)
    finally:
        store.close()


def test_nonfinite_acting_timestamp_fails_closed_without_crashing(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "nonfinite-video")
    try:
        frame_id = _seed_scene(store)
        _opener, acting = _seed_two_dialogue_acting(store, frame_id)
        acting["dialogue_ownership"][0]["start_s"] = float("nan")
        problems = video_agent_emit_problems(
            store, "video_performance_agent", "scene_0001", acting,
            field="video_acting_plan_v2",
        )
        assert any("finite authored JSON numbers" in item for item in problems)
    finally:
        store.close()


def test_slow_authored_delivery_is_not_retimed_during_validation(tmp_path) -> None:
    from copy import deepcopy
    store = Store(tmp_path / "store.sqlite", "slow-delivery")
    try:
        frame_id = _seed_scene(store)
        _opener, acting = _seed_two_dialogue_acting(store, frame_id)
        speech = store.node("spk_dlg_0001_0001")
        assert speech is not None
        store.patch_field(speech.cid, "text", "I need time to think", author="test", run="r")
        acting["dialogue_ownership"][0]["start_s"] = 0.0
        acting["dialogue_ownership"][0]["end_s"] = 5.0
        acting["dialogue_ownership"][0]["delivery"] = "Slow, hesitant, with meaningful pauses."
        original = deepcopy(acting)
        problems = video_agent_emit_problems(store, "video_performance_agent", "scene_0001", acting, field="video_acting_plan_v2")
        assert acting == original
        assert not any("w/s" in p for p in problems)
    finally:
        store.close()


class _PlannerClient:
    def __init__(self, opener: str, frame_id: str) -> None:
        self.opener = opener
        self.frame_id = frame_id

    async def chat_json(self, _system: str, _user: str, **_kwargs) -> LlmResult:
        return LlmResult(
            content=json.dumps(
                {
                    "patches": [
                        {
                            "cid": self.opener,
                            "field": "video_clip_plan_v2",
                            "value": {
                                "format": "storyatom.video_clip_plan.v2",
                                "container_id": "scene_0001",
                                "clip_count": 1,
                                "clips": [
                                    {
                                        "clip_id": "clip_scene_0001_0001",
                                        "sequence": 1,
                                        "frames": [
                                            {
                                                "frame_id": self.frame_id,
                                                "role": "opening_anchor",
                                                "order": 1,
                                            }
                                        ],
                                        "references": {
                                            "required": [{
                                                "reference_id": self.frame_id,
                                                "role": "opening_anchor",
                                                "required": True,
                                            }],
                                            "optional": [],
                                        },
                                        "primary_duration_s": 4,
                                        "extension_budget_s": 0,
                                    }
                                ],
                            },
                        }
                    ],
                    "has_more": False,
                }
            ),
            model="grok-test",
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )


def test_video_usage_audits_actual_augmented_prompt_and_images(tmp_path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    store = Store(sandbox / "store.sqlite", "audit-video")
    try:
        frame_id = _seed_scene(store)
        opener = f"video_{frame_id}"
        image = sandbox / "frame.png"
        image.write_bytes(b"image")
        _manifest(sandbox, scope="", frame_id=frame_id, artifact=image)
        result = asyncio.run(
            call_agent(
                spec=AGENTS["clip_planner_agent"],
                payload=Payload(
                    system="system",
                    user="base-user-prompt",
                    segments=[],
                    prefix_hash="hash",
                    images=[],
                ),
                client=_PlannerClient(opener, frame_id),
                store=store,
                run="r",
                subject="scene_0001",
            )
        )
        assert result.parsed
        assert "# VIDEO V2 CONTAINER CONTEXT" in result.usage["effective_user_text"]
        assert "# RENDERED VIDEO ANCHORS" in result.usage["effective_user_text"]
        assert result.usage["effective_images"] == [
            {"path": str(image.resolve()), "mime": "image/png"}
        ]
    finally:
        store.close()
