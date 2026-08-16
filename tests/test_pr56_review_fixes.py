"""Regressions for PR #56 review findings."""
from __future__ import annotations

import tempfile
from pathlib import Path

from storyatom.agents.runner import _write_patches
from storyatom.package.compiler import compile_packages
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, PATCH_TARGETS


def _store(tmp: str) -> Store:
    return Store(Path(tmp) / "store.sqlite", "pr56-review")


def test_patch_targets_are_agent_specific() -> None:
    assert PATCH_TARGETS == ("frame_", "panel_")
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp)
        try:
            store.write_node(
                cid="xtr_clerk", type="xtr", wave="2.2", authored_by="body_roster_agent",
                run="test", fields={"cid": "xtr_clerk", "label": "clerk"},
            )
            problems: list[str] = []
            written = _write_patches(
                AGENTS["atmosphere_agent"],
                {"patches": [{"cid": "xtr_clerk", "field": "light", "value": "wrong"}]},
                store=store, run="test", scope=None, problems=problems,
            )
            assert written == []
            assert "light" not in (store.node("xtr_clerk").fields or {})

            problems = []
            written = _write_patches(
                AGENTS["presence_agent"],
                {"patches": [{"cid": "xtr_clerk", "field": "applies", "value": ["chr_0001"]}]},
                store=store, run="test", scope=None, problems=problems,
            )
            assert written == ["xtr_clerk.applies"]
            assert problems == []
            assert store.node("xtr_clerk").fields["applies"] == ["chr_0001"]
        finally:
            store.close()


def test_presence_persists_each_scope_without_overwriting_shared_identity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp)
        try:
            store.write_node(
                cid="xtr_clerk", type="xtr", wave="2.2", authored_by="body_roster_agent",
                run="test", fields={"cid": "xtr_clerk", "label": "clerk"},
            )
            for scope, events in (
                ("full-feature", ["chr_0001", "chr_0002"]),
                ("comic", ["chr_0001"]),
            ):
                problems: list[str] = []
                assert _write_patches(
                    AGENTS["presence_agent"],
                    {"patches": [{"cid": "xtr_clerk", "field": "applies", "value": events}]},
                    store=store, run="test", scope=scope, problems=problems,
                ) == ["xtr_clerk.applies"]
                assert problems == []
            body = store.node("xtr_clerk")
            assert body is not None
            assert body.fields["applies_by_scope"] == {
                "full-feature": ["chr_0001", "chr_0002"],
                "comic": ["chr_0001"],
            }
            # Identity remains shared; branch mappings are data, not duplicate bodies.
            assert len(store.nodes_at("xtr_clerk")) == 1
        finally:
            store.close()


def test_frame_package_resolves_prop_mode_from_authored_evt() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp)
        try:
            store.write_node(
                cid="evt_beat_scene_0001_0001_0001", type="evt", wave="5",
                authored_by="beat_agent", run="test", scope="full-feature",
                fields={"cid": "evt_beat_scene_0001_0001_0001", "prop_state": "prop_ledger in mode_ledger_shut"},
            )
            store.write_node(
                cid="frame_scene_0001_0001", type="frame", wave="6",
                authored_by="frame_agent", run="test", scope="full-feature",
                fields={
                    "cid": "frame_scene_0001_0001", "container_id": "scene_0001",
                    "delivery_order": 1, "evt_id": "evt_beat_scene_0001_0001_0001",
                    "shot": "detail", "composition": "The closed ledger fills the frame.",
                    "subjects": [], "props": ["prop_ledger"],
                },
            )
            result = compile_packages(store, scope="full-feature", families={"frame"})
            frame = result["packages"][0]
            assert frame["reference_bindings"]["props"] == [
                {"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}
            ]
        finally:
            store.close()


def test_direct_render_import_is_routed_through_observable_handoff() -> None:
    from storyatom.package import render
    assert render.write_graph.__module__ == "storyatom.package"
