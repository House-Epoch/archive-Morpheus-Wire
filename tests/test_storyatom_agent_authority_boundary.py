"""Morpheus consumes Story Atom agent truth without reconstructing it."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec
from pipeline.storyatom.packages.execute import (
    _clip_reference_images,
    execute_planned_item,
)
from pipeline.storyatom.packages.planner import PlannedItem
from pipeline.storyatom.packages.planner import plan_packages
from pipeline.storyatom.packages.reader import HANDOFF_FORMAT, PackageManifest
from pipeline.storyatom.packages.reader import (
    PackageCorruptError,
    PackageMissingError,
    PackageStaleError,
    load_manifest,
)
from pipeline.storyatom.packages.registry import (
    LANE_STORYATOM_PACKAGE,
    PackageRegistry,
)
from pipeline.storyatom.packages.resolver import ResolvedBindings
from pipeline.storyatom.location_degree_views import view_cells_for_row
from pipeline.media.reference_workflow import (
    MediaWorkflowError,
    _node_prompt,
    _recoverable_sublocation_placeholder,
    _tasks,
)
from pipeline.video_clip_preset import VIDEO_CLIP_MECHANICAL_PREFIX


def _current_clip_item(
    project: Path,
    *,
    package: dict,
    bindings: ResolvedBindings,
) -> PlannedItem:
    return PlannedItem(
        identity=str(package.get("package_id") or "pkg_clip"),
        kind="clip",
        package=package,
        package_hash="sha256:package",
        provider_ready=True,
        readiness="ready_for_generation",
        reason="ready",
        bindings=bindings,
        authoring_revision="sha256:authored",
        current_authoring_revision="sha256:authored",
        execution_lane=LANE_STORYATOM_PACKAGE,
    )


def test_revisioned_clip_missing_exact_prompt_fails_before_provider(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    frame = project / "frames" / "opening.png"
    frame.parent.mkdir(parents=True)
    frame.write_bytes(b"frame")
    package = {
        "package_kind": "clip",
        "package_id": "pkg_clip_1",
        "clip_id": "clip_1",
        "frames_consumed": ["frame_1"],
        "duration_s": 4,
        # An authored_prompt compatibility field is deliberately insufficient:
        # current packaging must emit the exact provider-ready prompt.
        "authored_prompt": "Morpheus must not promote this fallback.",
        "provider_ready": True,
    }
    bindings = ResolvedBindings(
        items=[
            {
                "role": "frame",
                "frame_id": "frame_1",
                "path": "frames/opening.png",
                "exists": True,
                "binding_required": True,
            }
        ],
        digest="sha256:bindings",
    )
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("provider must not run for missing agent/package truth")

    with pytest.raises(RuntimeError, match="exact authored prompt"):
        asyncio.run(
            execute_planned_item(
                project,
                _current_clip_item(project, package=package, bindings=bindings),
                generate=generate,
                state={"artifacts": {}},
            )
        )
    assert called is False


def test_revisioned_clip_uses_exact_package_prompt_without_graph_overlay(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    frame = project / "frames" / "opening.png"
    frame.parent.mkdir(parents=True)
    frame.write_bytes(b"frame")
    package = {
        "package_kind": "clip",
        "package_id": "pkg_clip_1",
        "clip_id": "clip_1",
        "frames_consumed": ["frame_1"],
        "duration_s": 4,
        "prompt": "EXACT AGENT/PACKAGE MOTION",
        "provider_ready": True,
    }
    bindings = ResolvedBindings(
        items=[
            {
                "role": "frame",
                "frame_id": "frame_1",
                "path": "frames/opening.png",
                "exists": True,
                "binding_required": True,
            }
        ],
        digest="sha256:bindings",
    )
    captured: list[object] = []

    def forbidden_graph_read(_root: Path) -> object:
        raise AssertionError("current package execution must not reopen raw graph semantics")

    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        forbidden_graph_read,
    )

    async def generate(_name: str, payload: object) -> object:
        captured.append(payload)
        output = project / "provider" / "clip.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"video")
        return SimpleNamespace(video_path=output)

    result = asyncio.run(
        execute_planned_item(
            project,
            _current_clip_item(project, package=package, bindings=bindings),
            generate=generate,
            state={"artifacts": {}},
        )
    )

    assert result == "video/clips/clip_1.mp4"
    assert len(captured) == 1
    assert captured[0].motion_prompt == (
        f"{VIDEO_CLIP_MECHANICAL_PREFIX}\n\nEXACT AGENT/PACKAGE MOTION"
    )
    assert captured[0].dialogue_text == ""


def test_revisioned_clip_does_not_accept_identity_or_frame_aliases() -> None:
    with pytest.raises(RuntimeError, match="authored clip_id"):
        clip_runtime_spec(
            {
                "package_id": "pkg_clip_1",
                "frames_consumed": ["frame_1"],
                "duration_s": 4,
                "prompt": "Exact.",
            },
            allow_legacy_aliases=False,
        )


def test_store_project_missing_package_handoff_never_builds_raw_reference_tasks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from pipeline.media import reference_workflow

    project = tmp_path / "project"
    sandbox = project / "story_atom" / "sw_current"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        '{"schema":"storyatom.graph/v1.5","nodes":[]}',
        encoding="utf-8",
    )
    (sandbox / "store.db").write_bytes(b"current-store")
    raw_planning_called = False

    def forbidden_raw_tasks(*_args: object, **_kwargs: object) -> list[object]:
        nonlocal raw_planning_called
        raw_planning_called = True
        raise AssertionError("current Store failure cannot enter raw graph planning")

    monkeypatch.setattr(reference_workflow, "_tasks", forbidden_raw_tasks)

    with pytest.raises(PackageMissingError, match="no generation-package handoff"):
        reference_workflow._select_reference_tasks(
            SimpleNamespace(project_dir=project),
        )
    assert raw_planning_called is False
    with pytest.raises(RuntimeError, match="frames_consumed"):
        clip_runtime_spec(
            {
                "clip_id": "clip_1",
                "frame_ids": ["frame_1"],
                "duration_s": 4,
                "prompt": "Exact.",
            },
            allow_legacy_aliases=False,
        )


def test_revisioned_cast_base_owns_crowd_without_raw_graph_prompt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from pipeline.media import reference_workflow

    crowd = reference_workflow._ReferenceTask(
        "crd_qinbing", "crowd",
        {"cid": "crd_qinbing", "appearance": "Exact authored crowd."},
        tmp_path / "crd_qinbing_ref.png", "crd_qinbing",
    )
    authority = SimpleNamespace(file_authoring_revision="sha256:current")
    planned = [SimpleNamespace(
        kind="cast_base",
        package={"cast_id": "crd_qinbing", "entity_id": "crd_qinbing"},
    )]
    monkeypatch.setattr(
        reference_workflow, "_package_cast_plan",
        lambda *_args, **_kwargs: (authority, planned, planned),
    )
    monkeypatch.setattr(reference_workflow, "_tasks", lambda *_args, **_kwargs: [crowd])

    pending, skipped = reference_workflow._select_reference_tasks(
        SimpleNamespace(project_dir=tmp_path),
    )

    assert pending == []
    assert skipped == ["crd_qinbing"]


def test_revisioned_cast_family_fails_closed_for_unowned_supporting_cast(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from pipeline.media import reference_workflow

    extra = reference_workflow._ReferenceTask(
        "xtr_shop_boy", "cast",
        {"cid": "xtr_shop_boy", "appearance": "Exact authored extra."},
        tmp_path / "xtr_shop_boy_ref.png", "xtr_shop_boy",
    )
    authority = SimpleNamespace(file_authoring_revision="sha256:current")
    planned = [SimpleNamespace(
        kind="cast_base",
        package={"cast_id": "cast_mei", "entity_id": "cast_mei"},
    )]
    monkeypatch.setattr(
        reference_workflow, "_package_cast_plan",
        lambda *_args, **_kwargs: (authority, planned, planned),
    )
    monkeypatch.setattr(reference_workflow, "_tasks", lambda *_args, **_kwargs: [extra])

    with pytest.raises(
        reference_workflow.MediaWorkflowError,
        match="xtr_shop_boy has no exact Story Atom cast reference package",
    ):
        reference_workflow._select_reference_tasks(
            SimpleNamespace(project_dir=tmp_path),
        )


@pytest.mark.parametrize("failure", ["corrupt", "stale"])
def test_store_project_bad_current_handoff_never_builds_raw_reference_tasks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    failure: str,
) -> None:
    from pipeline.media import reference_workflow
    from pipeline.storyatom import adapter

    project = tmp_path / "project"
    sandbox = project / "story_atom" / "sw_current"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        '{"schema":"storyatom.graph/v1.5","nodes":[]}',
        encoding="utf-8",
    )
    (sandbox / "store.db").write_bytes(b"current-store")
    handoff = graph / "generation_packages.json"
    if failure == "corrupt":
        handoff.write_text("{not-json", encoding="utf-8")
        expected_error = PackageCorruptError
    else:
        handoff.write_text(
            json.dumps(
                {
                    "format": HANDOFF_FORMAT,
                    "authoring_revision": "sha256:stale",
                    "families": ["frame"],
                    "package_count": 1,
                    "packages": [
                        {
                            "package_kind": "frame",
                            "frame_id": "frame_1",
                            "sequence": 1,
                            "prompt": "Exact authored frame instruction.",
                            "provider_ready": True,
                        }
                    ],
                    "gaps": [],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            adapter,
            "current_authoring_revision",
            lambda _project: "sha256:current",
        )
        expected_error = PackageStaleError

    raw_planning_called = False

    def forbidden_raw_tasks(*_args: object, **_kwargs: object) -> list[object]:
        nonlocal raw_planning_called
        raw_planning_called = True
        raise AssertionError("bad current handoff cannot enter raw graph planning")

    monkeypatch.setattr(reference_workflow, "_tasks", forbidden_raw_tasks)

    with pytest.raises(expected_error):
        reference_workflow._select_reference_tasks(
            SimpleNamespace(project_dir=project),
        )
    assert raw_planning_called is False


def test_revisioned_registry_uses_exact_kind_owned_identities() -> None:
    revision = "sha256:authored"
    packages = (
        {
            "package_kind": "cast_base",
            "package_id": "pkg_cast_ada",
            "cast_id": "cast_ada",
            "provider_ready": True,
        },
        {
            "package_kind": "cast_variant",
            "package_id": "pkg_cast_ada_age_adult",
            "cast_id": "cast_ada",
            "provider_ready": True,
        },
        {
            "package_kind": "frame",
            "frame_id": "frame_1",
            "sequence": 1,
            "provider_ready": True,
        },
        {
            "package_kind": "clip",
            "clip_id": "clip_1",
            "sequence": 1,
            "provider_ready": True,
        },
        {
            "package_kind": "comic_page",
            "page_id": "page_1",
            "provider_ready": True,
        },
    )
    manifest = PackageManifest(
        path=Path("generation_packages.json"),
        format=HANDOFF_FORMAT,
        families=("cast", "frame", "clip", "comic"),
        package_count=len(packages),
        packages=packages,
        gaps=(),
        authoring_revision=revision,
    )

    registry = PackageRegistry.from_manifest(
        manifest,
        current_authoring_revision=revision,
    )

    assert registry.order == [
        "pkg_cast_ada",
        "pkg_cast_ada_age_adult",
        "frame_1",
        "clip_1",
        "page_1",
    ]


def test_revisioned_clip_identity_cannot_disagree_with_logical_clip_id() -> None:
    revision = "sha256:authored"
    for package in (
        {
            "package_kind": "clip",
            "package_id": "pkg_shadow",
            "clip_id": "clip_truth",
            "provider_ready": True,
        },
        {
            "schema": "storyatom.video_generation.v2",
            "package_kind": "clip",
            "package_id": "pkg_shadow",
            "clip_id": "clip_truth",
            "provider_ready": True,
        },
    ):
        manifest = PackageManifest(
            path=Path("generation_packages.json"),
            format=HANDOFF_FORMAT,
            families=("clip",),
            package_count=1,
            packages=(package,),
            gaps=(),
            authoring_revision=revision,
        )
        with pytest.raises(PackageCorruptError, match="package_id"):
            PackageRegistry.from_manifest(
                manifest,
                current_authoring_revision=revision,
            )


def test_revisioned_clip_unknown_schema_cannot_downgrade_to_v1() -> None:
    revision = "sha256:authored"
    manifest = PackageManifest(
        path=Path("generation_packages.json"),
        format=HANDOFF_FORMAT,
        families=("clip",),
        package_count=1,
        packages=(
            {
                "schema": "storyatom.video_generation.v3",
                "package_kind": "clip",
                "clip_id": "clip_1",
                "provider_ready": True,
            },
        ),
        gaps=(),
        authoring_revision=revision,
    )

    with pytest.raises(PackageCorruptError, match="unsupported schema"):
        PackageRegistry.from_manifest(
            manifest,
            current_authoring_revision=revision,
        )

    with pytest.raises(RuntimeError, match="unsupported schema"):
        clip_runtime_spec(
            {
                "schema": "storyatom.video_generation.v3",
                "package_kind": "clip",
                "clip_id": "clip_1",
                "frames_consumed": ["frame_1"],
                "duration_s": 4,
                "prompt": "Exact authored prompt.",
            },
            allow_legacy_aliases=False,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [("sequence", "7"), ("provider_ready", "false")],
)
def test_revisioned_registry_rejects_coerced_package_fields(
    field: str,
    value: object,
) -> None:
    package = {
        "package_kind": "frame",
        "frame_id": "frame_1",
        "sequence": 1,
        "provider_ready": True,
    }
    package[field] = value
    revision = "sha256:authored"
    manifest = PackageManifest(
        path=Path("generation_packages.json"),
        format=HANDOFF_FORMAT,
        families=("frame",),
        package_count=1,
        packages=(package,),
        gaps=(),
        authoring_revision=revision,
    )

    with pytest.raises(PackageCorruptError, match=field):
        PackageRegistry.from_manifest(
            manifest,
            current_authoring_revision=revision,
        )


def test_manifest_rejects_string_package_count(tmp_path: Path) -> None:
    handoff = tmp_path / "generation_packages.json"
    handoff.write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "package_count": "1",
                "families": ["frame"],
                "packages": [
                    {
                        "package_kind": "frame",
                        "frame_id": "frame_1",
                        "provider_ready": True,
                    }
                ],
                "gaps": [],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(PackageCorruptError, match="package_count"):
        load_manifest(handoff)


def test_revisioned_cast_variant_missing_package_id_is_not_minted() -> None:
    revision = "sha256:authored"
    manifest = PackageManifest(
        path=Path("generation_packages.json"),
        format=HANDOFF_FORMAT,
        families=("cast",),
        package_count=1,
        packages=(
            {
                "package_kind": "cast_variant",
                "cast_id": "cast_ada",
                "target_age_id": "age_adult",
                "provider_ready": True,
            },
        ),
        gaps=(),
        authoring_revision=revision,
    )

    with pytest.raises(PackageCorruptError, match="package_id"):
        PackageRegistry.from_manifest(
            manifest,
            current_authoring_revision=revision,
        )


@pytest.mark.parametrize(
    ("kind", "package", "missing_field"),
    [
        (
            "cast_base",
            {
                "package_kind": "cast_base",
                "package_id": "pkg_cast_missing",
                "source_mode": "generated",
                "construction": {"appearance": "Exact authored appearance."},
            },
            "cast_id",
        ),
        (
            "frame",
            {
                "package_kind": "frame",
                "prompt": "Exact authored frame instruction.",
            },
            "frame_id",
        ),
        (
            "comic_page",
            {
                "package_kind": "comic_page",
                "tiling": "one",
                "panels": [],
            },
            "page_id",
        ),
    ],
)
def test_current_missing_logical_id_stops_before_provider(
    tmp_path: Path,
    kind: str,
    package: dict,
    missing_field: str,
) -> None:
    item = PlannedItem(
        identity="package_identity_must_not_become_logical_id",
        kind=kind,
        package=package,
        package_hash="sha256:package",
        provider_ready=True,
        readiness="ready_for_generation",
        reason="ready",
        bindings=ResolvedBindings(digest="sha256:bindings"),
        authoring_revision="sha256:authored",
        current_authoring_revision="sha256:authored",
        execution_lane=LANE_STORYATOM_PACKAGE,
    )
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("missing authored id must stop before provider")

    with pytest.raises(RuntimeError, match=f"exact authored {missing_field}"):
        asyncio.run(
            execute_planned_item(
                tmp_path,
                item,
                generate=generate,
                state={"artifacts": {}},
            )
        )
    assert called is False


def test_single_age_variant_passthrough_copies_base_without_provider(
    tmp_path: Path,
) -> None:
    project = tmp_path / 'project'
    parent = project / 'cast' / 'base.png'
    parent.parent.mkdir(parents=True)
    parent.write_bytes(b'base-bytes')
    package = {
        'package_kind': 'cast_variant',
        'package_id': 'pkg_cast_ada_age_adult',
        'variant_kind': 'age',
        'cast_id': 'cast_ada',
        'parent_package_id': 'pkg_cast_ada',
        'target_age_id': 'age_ada_adult',
        'delta': {},
        'provider_ready': True,
    }
    packages_by_id = {
        'pkg_cast_ada': {
            'package_kind': 'cast_base',
            'package_id': 'pkg_cast_ada',
            'primary_age_id': 'age_ada_adult',
            'age_variant_ids': ['pkg_cast_ada_age_adult'],
        },
        package['package_id']: package,
    }
    item = PlannedItem(
        identity=package['package_id'],
        kind='cast_variant',
        package=package,
        package_hash='sha256:package',
        provider_ready=True,
        readiness='ready_for_generation',
        reason='ready',
        bindings=ResolvedBindings(
            items=[
                {
                    'role': 'parent',
                    'parent_package_id': 'pkg_cast_ada',
                    'path': 'cast/base.png',
                    'exists': True,
                    'binding_required': True,
                }
            ],
            digest='sha256:bindings',
        ),
        authoring_revision='sha256:authored',
        current_authoring_revision='sha256:authored',
        execution_lane=LANE_STORYATOM_PACKAGE,
    )
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError('single-age plate must copy base without provider')

    rel = asyncio.run(
        execute_planned_item(
            project,
            item,
            generate=generate,
            state={'artifacts': {}},
            packages_by_id=packages_by_id,
        )
    )
    assert called is False
    assert (project / rel).read_bytes() == b'base-bytes'


def test_multi_age_branch_missing_agent_delta_stops_before_provider(
    tmp_path: Path,
) -> None:
    project = tmp_path / 'project'
    parent = project / 'cast' / 'base.png'
    parent.parent.mkdir(parents=True)
    parent.write_bytes(b'base')
    package = {
        'package_kind': 'cast_variant',
        'package_id': 'pkg_cast_ada_age_child',
        'variant_kind': 'age',
        'cast_id': 'cast_ada',
        'parent_package_id': 'pkg_cast_ada',
        'target_age_id': 'age_ada_child',
        'delta': {},
        'provider_ready': True,
    }
    packages_by_id = {
        'pkg_cast_ada': {
            'package_kind': 'cast_base',
            'package_id': 'pkg_cast_ada',
            'primary_age_id': 'age_ada_adult',
            'age_variant_ids': [
                'pkg_cast_ada_age_adult',
                'pkg_cast_ada_age_child',
            ],
        },
        package['package_id']: package,
    }
    item = PlannedItem(
        identity=package['package_id'],
        kind='cast_variant',
        package=package,
        package_hash='sha256:package',
        provider_ready=True,
        readiness='ready_for_generation',
        reason='ready',
        bindings=ResolvedBindings(
            items=[
                {
                    'role': 'parent',
                    'parent_package_id': 'pkg_cast_ada',
                    'path': 'cast/base.png',
                    'exists': True,
                    'binding_required': True,
                }
            ],
            digest='sha256:bindings',
        ),
        authoring_revision='sha256:authored',
        current_authoring_revision='sha256:authored',
        execution_lane=LANE_STORYATOM_PACKAGE,
    )
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError('provider must not invent a cast variant')

    with pytest.raises(RuntimeError, match='no authored renderer instruction'):
        asyncio.run(
            execute_planned_item(
                project,
                item,
                generate=generate,
                state={'artifacts': {}},
                packages_by_id=packages_by_id,
            )
        )
    assert called is False


def test_multi_age_branch_transports_delta_with_age_edit_preset(
    tmp_path: Path,
) -> None:
    project = tmp_path / 'project'
    parent = project / 'cast' / 'base.png'
    parent.parent.mkdir(parents=True)
    parent.write_bytes(b'base')
    package = {
        'package_kind': 'cast_variant',
        'package_id': 'pkg_cast_ada_age_child',
        'variant_kind': 'age',
        'cast_id': 'cast_ada',
        'parent_package_id': 'pkg_cast_ada',
        'target_age_id': 'age_ada_child',
        'delta': {'appearance': 'silver coat, weathered boots'},
        'provider_ready': True,
    }
    packages_by_id = {
        'pkg_cast_ada': {
            'package_kind': 'cast_base',
            'package_id': 'pkg_cast_ada',
            'primary_age_id': 'age_ada_adult',
            'age_variant_ids': [
                'pkg_cast_ada_age_adult',
                'pkg_cast_ada_age_child',
            ],
        },
        package['package_id']: package,
    }
    item = PlannedItem(
        identity=package['package_id'],
        kind='cast_variant',
        package=package,
        package_hash='sha256:package',
        provider_ready=True,
        readiness='ready_for_generation',
        reason='ready',
        bindings=ResolvedBindings(
            items=[
                {
                    'role': 'parent',
                    'parent_package_id': 'pkg_cast_ada',
                    'path': 'cast/base.png',
                    'exists': True,
                    'binding_required': True,
                }
            ],
            digest='sha256:bindings',
        ),
        authoring_revision='sha256:authored',
        current_authoring_revision='sha256:authored',
        execution_lane=LANE_STORYATOM_PACKAGE,
    )
    captured: list[object] = []

    async def generate(_name: str, payload: object) -> object:
        captured.append(payload)
        output = project / 'provider' / 'variant.png'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b'variant')
        return SimpleNamespace(image_path=output)

    asyncio.run(
        execute_planned_item(
            project,
            item,
            generate=generate,
            state={'artifacts': {}},
            packages_by_id=packages_by_id,
        )
    )

    assert len(captured) == 1
    prompt = captured[0].prompt
    assert 'appearance: silver coat, weathered boots' in prompt
    assert 'age of life' in prompt.lower()
    assert 'change the outfit' not in prompt


def test_v2_plate_transport_preserves_agent_package_order(tmp_path: Path) -> None:
    project = tmp_path / "project"
    location = project / "locations" / "loc.png"
    cast = project / "cast" / "cast.png"
    location.parent.mkdir(parents=True)
    cast.parent.mkdir(parents=True)
    location.write_bytes(b"location")
    cast.write_bytes(b"cast")
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_1",
    }
    bindings = ResolvedBindings(
        items=[
            {
                "role": "place",
                "reference_role": "location_reference",
                "path": "locations/loc.png",
                "exists": True,
                "binding_required": True,
            },
            {
                "role": "cast",
                "reference_role": "cast_state",
                "path": "cast/cast.png",
                "exists": True,
                "binding_required": True,
            },
        ]
    )
    item = _current_clip_item(project, package=package, bindings=bindings)

    assert _clip_reference_images(project, item) == [location, cast]


def test_clip_planning_preserves_manifest_order_when_local_sequences_restart(
    tmp_path: Path,
) -> None:
    packages = (
        {
            "package_kind": "clip",
            "package_id": "clip_scene_b_1",
            "clip_id": "clip_scene_b_1",
            "container_id": "scene_b",
            "sequence": 1,
            "frames_consumed": [],
            "duration_s": 4,
            "prompt": "Scene B first in the authored manifest.",
            "provider_ready": True,
        },
        {
            "package_kind": "clip",
            "package_id": "clip_scene_a_2",
            "clip_id": "clip_scene_a_2",
            "container_id": "scene_a",
            "sequence": 2,
            "frames_consumed": [],
            "duration_s": 4,
            "prompt": "Scene A follows in the authored manifest.",
            "provider_ready": True,
        },
    )
    manifest = PackageManifest(
        path=tmp_path / "generation_packages.json",
        format=HANDOFF_FORMAT,
        families=("clip",),
        package_count=2,
        packages=packages,
        gaps=(),
        authoring_revision="sha256:authored",
    )
    registry = PackageRegistry.from_manifest(
        manifest,
        current_authoring_revision="sha256:authored",
    )

    assert [row.identity for row in registry.clips_in_order()] == [
        "clip_scene_b_1",
        "clip_scene_a_2",
    ]
    assert [row.identity for row in plan_packages(tmp_path, registry, state={})] == [
        "clip_scene_b_1",
        "clip_scene_a_2",
    ]


class _PromptSA:
    production: dict = {"artifacts": {}}
    graph: dict = {"nodes": [], "edges": []}

    @staticmethod
    def style_led_prompt(
        body: str,
        *,
        lead_instruction: str = "",
    ) -> str:
        return "\n".join(part for part in (lead_instruction, body) if part)

    @staticmethod
    def locations() -> list[dict]:
        return []

    @staticmethod
    def sublocations() -> list[dict]:
        return []

    @staticmethod
    def node(_cid: str) -> None:
        return None


def test_wrap_option_does_not_manufacture_degree_view_nodes() -> None:
    assert view_cells_for_row({"cid": "loc_1", "wrap": "radial six"}) == []


def test_graph_reference_missing_agent_visual_fields_fails_closed() -> None:
    with pytest.raises(MediaWorkflowError, match="agent-authored description"):
        _node_prompt(
            _PromptSA(),
            {"cid": "loc_empty", "name": "Only a label"},
            role="location",
            strict_agent_authority=True,
        )
    with pytest.raises(MediaWorkflowError, match="degree-view cells"):
        _node_prompt(
            _PromptSA(),
            {
                "cid": "loc_empty",
                "name": "Only a label",
                "description": "A room.",
                "wrap": "radial six",
            },
            role="location_tour",
            strict_agent_authority=True,
        )


def test_named_sublocation_without_description_uses_parent_edit_context() -> None:
    class _SublocationSA(_PromptSA):
        @staticmethod
        def locations() -> list[dict]:
            return [{"cid": "loc_studio", "name": "United Western Recorders"}]

        @staticmethod
        def node(cid: str) -> dict | None:
            if cid == "loc_studio":
                return {
                    "cid": cid,
                    "name": "United Western Recorders",
                    "description": "A worn 1960s recording studio under tungsten light.",
                }
            return None

    prompt = _node_prompt(
        _SublocationSA(),
        {
            "cid": "subloc_studio_vocal_booth",
            "name": "Vocal booth",
        },
        role="location",
        strict_agent_authority=True,
    )

    assert "Vocal booth, an interior space within United Western Recorders" in prompt
    assert "Preserve the parent location's established visual identity" in prompt
    assert "worn 1960s recording studio" in prompt


def test_only_non_provider_ready_sublocation_placeholder_is_recoverable() -> None:
    placeholder = SimpleNamespace(
        identity="pkg_subloc_studio_vocal_booth",
        readiness="waiting_for_story_atom",
        why=lambda: "waiting_for_story_atom (package is not provider_ready)",
    )
    blocked_cast = SimpleNamespace(
        identity="pkg_cast_sinatra",
        readiness="waiting_for_story_atom",
        why=lambda: "waiting_for_story_atom (package is not provider_ready)",
    )

    assert _recoverable_sublocation_placeholder(placeholder)
    assert not _recoverable_sublocation_placeholder(blocked_cast)


def test_current_graph_reference_transports_one_exact_agent_field() -> None:
    prop_description = "Hammered brass, a dark solder seam, mica clouded by use."
    prop_prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "prop_lamp",
            "name": "DO NOT JOIN NAME",
            "description": prop_description,
            "function": "DO NOT JOIN FUNCTION",
            "appearance": "DO NOT CHOOSE ALIAS",
        },
        role="prop",
        strict_agent_authority=True,
    )
    assert prop_description in prop_prompt
    assert "DO NOT JOIN" not in prop_prompt
    assert "DO NOT CHOOSE" not in prop_prompt

    location_description = "Grey stone quay, pitted iron rings, green tide-line."
    location_prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "loc_quay",
            "name": "DO NOT JOIN LOCATION NAME",
            "description": location_description,
        },
        role="location",
        strict_agent_authority=True,
    )
    assert location_description in location_prompt
    assert "DO NOT JOIN" not in location_prompt

    mode_appearance = "Lens shutters closed; brass detent fully seated."
    mode_prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "mode_lamp_closed",
            "name": "DO NOT JOIN MODE NAME",
            "description": "DO NOT CHOOSE DESCRIPTION",
            "appearance": mode_appearance,
            "cause": "DO NOT JOIN CAUSE",
        },
        role="prop_mode",
        strict_agent_authority=True,
    )
    assert mode_appearance in mode_prompt
    assert "DO NOT" not in mode_prompt

    extra_description = "A courier in a rain-dark canvas coat."
    extra_prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "xtr_courier",
            "name": "DO NOT JOIN EXTRA NAME",
            "description": extra_description,
            "appearance": "DO NOT CHOOSE APPEARANCE",
        },
        role="cast",
        strict_agent_authority=True,
    )
    assert extra_description in extra_prompt
    assert "DO NOT" not in extra_prompt

    crowd_description = "A compact queue of dock workers in waxed coats."
    crowd_prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "crd_dockworkers",
            "name": "DO NOT JOIN CROWD NAME",
            "description": crowd_description,
            "how_many": "DO NOT JOIN COUNT",
        },
        role="crowd",
        strict_agent_authority=True,
    )
    assert crowd_description in crowd_prompt
    assert "DO NOT" not in crowd_prompt


@pytest.mark.parametrize(
    ("role", "row", "field"),
    [
        ("cast", {"cid": "xtr_empty", "name": "label only"}, "description"),
        ("crowd", {"cid": "crd_empty", "appearance": "alias only"}, "description"),
        ("prop_mode", {"cid": "mode_empty", "description": "alias only"}, "appearance"),
    ],
)
def test_current_graph_reference_missing_exact_renderer_field_blocks(
    role: str,
    row: dict,
    field: str,
) -> None:
    with pytest.raises(MediaWorkflowError, match=f"agent-authored {field}"):
        _node_prompt(
            _PromptSA(),
            row,
            role=role,
            strict_agent_authority=True,
        )


def test_current_location_tour_uses_only_exact_authored_view_strings() -> None:
    cells = {
        bearing: f"exact authored view {bearing}"
        for bearing in ("000", "060", "120", "180", "240", "300")
    }
    prompt = _node_prompt(
        _PromptSA(),
        {
            "cid": "loc_quay",
            "name": "DO NOT JOIN NAME",
            "description": "DO NOT JOIN BASE DESCRIPTION",
            "radial": cells,
        },
        role="location_tour",
        tour_family="radial",
        strict_agent_authority=True,
    )
    assert all(value in prompt for value in cells.values())
    assert "DO NOT JOIN" not in prompt


def test_current_root_location_tour_survives_authored_sublocations(
    tmp_path: Path,
) -> None:
    bearings = ("000", "060", "120", "180", "240", "300")
    root = {
        "cid": "loc_station",
        "description": "Exact station exterior.",
        "orbital": {bearing: f"root orbital {bearing}" for bearing in bearings},
    }
    child = {
        "cid": "subloc_station_hall",
        "description": "Exact station hall.",
        "radial": {bearing: f"hall radial {bearing}" for bearing in bearings},
        "edges": [{"type": "belongs_to", "to": "loc_station"}],
    }

    class _TaskSA:
        project_dir = tmp_path

        @staticmethod
        def nodes(_prefix: str) -> list[dict]:
            return []

        @staticmethod
        def cast() -> list[dict]:
            return []

        @staticmethod
        def extras() -> list[dict]:
            return []

        @staticmethod
        def crowds() -> list[dict]:
            return []

        @staticmethod
        def props() -> list[dict]:
            return []

        @staticmethod
        def locations() -> list[dict]:
            return [root]

        @staticmethod
        def sublocations() -> list[dict]:
            return [child]

        @staticmethod
        def node(cid: str) -> dict | None:
            return {"loc_station": root, "subloc_station_hall": child}.get(cid)

    tasks = _tasks(
        _TaskSA(),
        include_prop_modes=True,
        include_featured_cast=False,
        strict_agent_authority=True,
    )

    assert any(task.cid == "loc_station" and task.role == "location_tour" for task in tasks)
    assert any(task.cid == "subloc_station_hall" and task.role == "location" for task in tasks)
    assert any(task.cid == "subloc_station_hall" and task.role == "location_tour" for task in tasks)


def test_current_tour_rejects_camera_view_fallback() -> None:
    camera_views = [
        {"view_id": f"rad_{bearing}", "label": f"legacy camera {bearing}"}
        for bearing in ("000", "060", "120", "180", "240", "300")
    ]
    with pytest.raises(MediaWorkflowError, match="degree-view cells"):
        _node_prompt(
            _PromptSA(),
            {"cid": "loc_camera_only", "camera_views": camera_views},
            role="location_tour",
            tour_family="radial",
            strict_agent_authority=True,
        )


def test_clip_archive_preserves_two_container_manifest_order(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages import export as package_export

    packages = tuple(
        {
            "package_kind": "clip",
            "package_id": identity,
            "clip_id": identity,
            "container_id": container,
            "sequence": sequence,
            "frames_consumed": [],
            "duration_s": 4,
            "prompt": identity,
            "provider_ready": True,
        }
        for identity, container, sequence in (
            ("clip_a_1", "scene_a", 1),
            ("clip_a_2", "scene_a", 2),
            ("clip_b_1", "scene_b", 1),
            ("clip_b_2", "scene_b", 2),
        )
    )
    manifest = PackageManifest(
        path=tmp_path / "generation_packages.json",
        format=HANDOFF_FORMAT,
        families=("clip",),
        package_count=len(packages),
        packages=packages,
        gaps=(),
        authoring_revision="sha256:authored",
    )
    registry = PackageRegistry.from_manifest(
        manifest,
        current_authoring_revision="sha256:authored",
    )
    planned = [
        PlannedItem(
            identity=record.identity,
            kind="clip",
            package=record.package,
            package_hash=record.package_hash,
            provider_ready=True,
            readiness="complete",
            reason="complete",
            bindings=ResolvedBindings(),
            authoring_revision="sha256:authored",
            current_authoring_revision="sha256:authored",
            execution_lane=LANE_STORYATOM_PACKAGE,
            production={
                "status": "complete",
                "video_artifact_id": f"video/clips/{record.identity}.mp4",
            },
        )
        for record in registry.iter_records()
    ]
    monkeypatch.setattr(
        package_export,
        "resolve_package_authority",
        lambda _project: SimpleNamespace(
            lane=LANE_STORYATOM_PACKAGE,
            registry=registry,
            authoring_revision="sha256:authored",
        ),
    )
    monkeypatch.setattr(package_export, "load_production_state", lambda _project: {})
    monkeypatch.setattr(
        package_export,
        "plan_packages",
        lambda *_args, **_kwargs: planned,
    )

    entries = package_export.package_export_entries(tmp_path, kinds={"clip"})

    assert entries is not None
    assert [entry.entry_name for entry in entries] == [
        "clips/001_clip_a_1.mp4",
        "clips/002_clip_a_2.mp4",
        "clips/003_clip_b_1.mp4",
        "clips/004_clip_b_2.mp4",
    ]


class _SublocSelectSA:
    """Minimal Story Atom handle for _select_reference_tasks paths."""

    media_style = "live_clear"
    media_style_prefix = "live action."

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.production: dict = {"artifacts": {}}

    @staticmethod
    def style_led_prompt(body: str, *, lead_instruction: str = "") -> str:
        return "\n".join(part for part in (lead_instruction, body) if part)

    @staticmethod
    def locations() -> list[dict]:
        return [
            {
                "cid": "loc_studio",
                "name": "Studio",
                "description": "Exact authored studio.",
            }
        ]

    @staticmethod
    def sublocations() -> list[dict]:
        return []

    def node(self, cid: str) -> dict | None:
        return next(
            (row for row in self.locations() if row.get("cid") == cid), None
        )

    def _artifact_available(self, cid: str, key: str) -> bool:
        record = (self.production.get("artifacts") or {}).get(cid) or {}
        return bool(record.get(key))


def test_recoverable_sublocation_placeholder_schedules_the_parent_edit_task(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Live wedge 2026-08-19 (Brandon Test): 48/50 references rendered, the two
    # pkg_subloc_* placeholders stayed "waiting_for_story_atom (package is not
    # provider_ready)" forever, and phase 4 could never complete. The strict
    # ownership guard used to raise "no exact Story Atom location reference
    # package" instead of scheduling the authored parent-image edit.
    from pipeline.media import reference_workflow

    subloc_task = reference_workflow._ReferenceTask(
        "subloc_studio_control_room",
        "location",
        {"cid": "subloc_studio_control_room", "name": "control room"},
        tmp_path / "locations" / "primary" / "subloc_studio_control_room.png",
        "subloc_studio_control_room",
        base=tmp_path / "locations" / "primary" / "loc_studio.png",
    )
    authority = SimpleNamespace(file_authoring_revision="sha256:current")
    placeholder = SimpleNamespace(
        identity="pkg_subloc_studio_control_room",
        kind="location_base",
        readiness="waiting_for_story_atom",
        package={"location_id": "subloc_studio_control_room"},
        why=lambda: "waiting_for_story_atom (package is not provider_ready)",
    )
    monkeypatch.setattr(
        reference_workflow, "_package_cast_plan",
        lambda *_args, **_kwargs: (authority, [placeholder], []),
    )
    monkeypatch.setattr(reference_workflow, "_tasks", lambda *_args, **_kwargs: [subloc_task])

    pending, skipped = reference_workflow._select_reference_tasks(
        _SublocSelectSA(tmp_path),
    )

    assert [(task.role, task.cid) for task in pending] == [
        ("location", "subloc_studio_control_room")
    ]
    assert skipped == []


def test_scoped_placeholder_retry_translates_to_the_graph_cid(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # retryTargets name the package id; the graph task is keyed by the
    # authored subloc_* CID. A scoped retry must schedule exactly that task
    # and must not raise on the parent that only entered scope as edit base.
    from pipeline.media import reference_workflow

    parent_row = {"cid": "loc_studio", "name": "Studio", "description": "Exact."}
    subloc_row = {
        "cid": "subloc_studio_control_room",
        "name": "control room",
        "edges": [{"type": "belongs_to", "to": "loc_studio"}],
    }
    parent_task = reference_workflow._ReferenceTask(
        "loc_studio",
        "location",
        parent_row,
        tmp_path / "locations" / "primary" / "loc_studio.png",
        "loc_studio",
    )
    subloc_task = reference_workflow._ReferenceTask(
        "subloc_studio_control_room",
        "location",
        subloc_row,
        tmp_path / "locations" / "primary" / "subloc_studio_control_room.png",
        "subloc_studio_control_room",
        base=tmp_path / "locations" / "primary" / "loc_studio.png",
    )
    authority = SimpleNamespace(file_authoring_revision="sha256:current")
    placeholder = SimpleNamespace(
        identity="pkg_subloc_studio_control_room",
        kind="location_base",
        readiness="waiting_for_story_atom",
        package={"location_id": "subloc_studio_control_room"},
        why=lambda: "waiting_for_story_atom (package is not provider_ready)",
    )
    monkeypatch.setattr(
        reference_workflow, "_package_cast_plan",
        lambda *_args, **_kwargs: (authority, [placeholder], []),
    )
    monkeypatch.setattr(
        reference_workflow, "_tasks",
        lambda *_args, **_kwargs: [parent_task, subloc_task],
    )

    pending, skipped = reference_workflow._select_reference_tasks(
        _SublocSelectSA(tmp_path),
        only=["pkg_subloc_studio_control_room"],
        force=True,
    )

    assert [(task.role, task.cid) for task in pending] == [
        ("location", "subloc_studio_control_room")
    ]
    # The parent entered scope only as the edit base; it is owned by its own
    # package on a full plan and must be skipped here, never re-priced.
    assert skipped == ["loc_studio"]
