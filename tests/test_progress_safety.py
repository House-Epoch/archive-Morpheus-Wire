"""Deterministic progress safety: do not stall a film on recoverable media."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.packages import resolve_bindings
from pipeline.storyatom.packages.planner import package_missing_reference_ids
from pipeline.storyatom.production_state import empty_state, stamp_package_execution

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "progress_safety"


def _install_graph(tmp_path: Path, name: str) -> Path:
    project = tmp_path / name
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    src = FIXTURES / name / "generation_packages.json"
    payload = json.loads(src.read_text(encoding="utf-8"))
    (graph / "generation_packages.film.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return project


def test_prop_mode_frame_resolves_package_identity_graph(tmp_path: Path) -> None:
    """Live 0824: mode still existed only as pkg_prop_*_mode_*."""
    project = _install_graph(tmp_path, "prop_mode_pkg_only")
    still = project / "props" / "variants" / "prop_motorcycle_state_grid.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"bike-in-motion")
    state = empty_state()
    stamp_package_execution(
        state,
        "pkg_prop_motorcycle_mode_motorcycle_in_motion",
        package_id="pkg_prop_motorcycle_mode_motorcycle_in_motion",
        package_kind="prop_variant",
        input_package_hash="abc",
        artifact=still.relative_to(project).as_posix(),
        status="complete",
    )
    packages = json.loads(
        (project / "story_atom" / "handoff" / "graph" / "generation_packages.film.json").read_text(
            encoding="utf-8"
        )
    )
    frame = next(row for row in packages["packages"] if row["package_kind"] == "frame")
    resolved = resolve_bindings(project, frame, state=state)
    prop = next(row for row in resolved.items if row["role"] == "prop")
    assert prop["exists"] is True
    assert not any(row.get("role") == "prop" for row in resolved.missing)


def test_recovery_asks_for_prop_package_id_not_bare_mode(tmp_path: Path) -> None:
    project = _install_graph(tmp_path, "prop_mode_pkg_only")
    missing = package_missing_reference_ids(project, kinds=["frame"])
    assert "pkg_prop_motorcycle_mode_motorcycle_in_motion" in missing
    assert "mode_motorcycle_in_motion" not in missing


def test_rendered_waiting_reference_does_not_block_lane(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    import pipeline.storyatom.packages as packages_module
    from pipeline.storyatom.recovery import reference_package_status

    waiting = SimpleNamespace(
        identity="pkg_prop_leather_jacket_mode_leather_jacket_blank",
        kind="prop_variant",
        readiness="waiting_for_reference",
        package={
            "prop_id": "prop_leather_jacket",
            "variant_id": "mode_leather_jacket_blank",
        },
        why=lambda: "waiting_for_reference (unresolved bindings)",
    )
    records = [SimpleNamespace(identity=waiting.identity)]
    registry = SimpleNamespace(
        manifest=SimpleNamespace(authoring_revision="sha256:authored"),
        is_current=True,
        of_kind=lambda *_kinds: records,
    )
    monkeypatch.setattr(packages_module, "packages_available", lambda _root: True)
    monkeypatch.setattr(
        packages_module.PackageRegistry, "load", classmethod(lambda _cls, _root: registry)
    )
    monkeypatch.setattr(packages_module, "plan_packages", lambda *_args, **_kwargs: [waiting])

    class _SA:
        project_dir = tmp_path
        production = {
            "artifacts": {
                waiting.identity: {
                    "image_artifact_id": "props/variants/jacket.png",
                    "status": "complete",
                }
            }
        }

        def _artifact_available(self, cid: str, key: str) -> bool:
            record = (self.production.get("artifacts") or {}).get(cid) or {}
            return bool(record.get(key))

    status = reference_package_status(_SA())
    assert status is not None
    assert status.ready is True
    assert status.blocked_ids == ()
    assert waiting.identity in status.complete_ids


def test_settle_without_usage_rows_keeps_durable_media(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    import core.media_item_billing as billing
    from tests.test_media_item_billing import _Persistence, _enable

    persistence = _Persistence(
        [{"reason": "reserved", "item_charge_id": "charge-1", "lease_token": "lease-1"}]
    )
    persistence.usage_rows = []
    _enable(monkeypatch, persistence)

    async def run() -> None:
        lease = await billing.reserve_media_item(
            project_dir=tmp_path,
            stage="clips",
            item_id="clip:clip_scene_0003_0001",
            input_hash="package-1",
            provider="xai",
            model="grok-imagine-video",
            max_cost_usd=0.8,
        )
        await lease.settle(artifact_content_hash="a" * 64)

    asyncio.run(run())
    assert persistence.settlements[0]["actual_cost_usd"] == pytest.approx(0.8)
    assert persistence.settlements[0]["metadata"]["usage_attribution"] == (
        "deferred_reserved_ceiling"
    )


def test_fixture_graphs_are_readable_handoffs() -> None:
    for name in ("prop_mode_pkg_only", "refs_waiting_rendered"):
        payload = json.loads(
            (FIXTURES / name / "generation_packages.json").read_text(encoding="utf-8")
        )
        assert payload["format"] == "storyatom.generation_packages.v1"
        assert payload["packages"]
