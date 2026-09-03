"""Story Atom package intake, hashes, resolver, planner, and pin alignment."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pipeline.storyatom.packages import execute as execute_module

from core.vendor_pins import STORY_ATOM_PINNED_REF
from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.storyatom.packages import (
    HANDOFF_FORMAT,
    PackageReadError,
    PackageRegistry,
    discover_handoff_paths,
    load_manifest,
    package_hash,
    plan_packages,
    resolve_bindings,
)
from pipeline.storyatom.packages.execute import execute_packages
from pipeline.storyatom.packages.instruction import (
    package_instruction,
    reference_provider_preset,
)
from pipeline.storyatom.production_state import (
    empty_state,
    load_production_state,
    save_production_state,
    stamp_package_execution,
)

PIN = STORY_ATOM_PINNED_REF

CAST_BASE = {
    "package_kind": "cast_base",
    "package_id": "pkg_cast_ren",
    "cast_id": "cast_ren",
    "name": "Ren",
    "source_mode": "generated",
    "primary_age_id": "age_ren_adult",
    "age_variant_ids": ["pkg_cast_ren_age_ren_adult"],
    "reference_assets": [],
    "construction": {"genotype": "spc_human", "color": {"eyes": "grey"}},
    "provider_ready": True,
}
CAST_AGE = {
    "package_kind": "cast_variant",
    "package_id": "pkg_cast_ren_age_ren_adult",
    "variant_kind": "age",
    "cast_id": "cast_ren",
    "parent_package_id": "pkg_cast_ren",
    "target_age_id": "age_ren_adult",
    "target_state_id": None,
    "delta": {"build": "heavy through the shoulders"},
    "provider_ready": True,
}
CAST_STATE = {
    "package_kind": "cast_variant",
    "package_id": "pkg_cast_ren_state_ren_oilskin",
    "variant_kind": "state",
    "cast_id": "cast_ren",
    "parent_package_id": "pkg_cast_ren_age_ren_adult",
    "target_age_id": "age_ren_adult",
    "target_state_id": "state_ren_oilskin",
    "delta": {"wardrobe": {"top": "tarred oilskin"}},
    "provider_ready": True,
}
FRAME = {
    "package_kind": "frame",
    "sequence": 1,
    "frame_id": "frame_scene_0001_0001",
    "container_id": "scene_0001",
    "prompt": "Shot: medium\nAngle: level\n\nRen over the ledger.",
    "provider_ready": True,
    "reference_bindings": {
        "cast": [
            {
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
                "condition_state_ids": [],
            }
        ],
        "presence": ["xtr_second_clerk"],
        "props": [{"prop_id": "prop_ledger", "mode_id": ""}],
        "places": ["subloc_counting_house"],
        "carried": ["prop_ledger"],
    },
}
CLIP = {
    "package_kind": "clip",
    "sequence": 1,
    "clip_id": "clip_scene_0001_0001",
    "frames_consumed": ["frame_scene_0001_0001", "frame_scene_0001_0002"],
    "duration_s": 4,
    "authored_prompt": "Ren releases the ledger. Stay.",
    "prompt": "Ren releases the ledger. Stay.\n\nSpeaker Voice Details\ncast_ren: pitch low; timbre gravelled; tone level; delivery unhurried\n",
    "dialogue_ids": ["dlg_0001"],
    "speakers": ["cast_ren"],
    "timeline": [
        {
            "kind": "dialogue",
            "start": 0.5,
            "end": 1.5,
            "frame_ids": ["frame_scene_0001_0001"],
            "dialogue_id": "dlg_0001",
            "speaker": "cast_ren",
            "text": "Stay.",
        }
    ],
    "extension": None,
    "provider_ready": True,
    "reference_bindings": {
        "cast": [
            {
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
                "condition_state_ids": [],
            }
        ],
        "presence": [],
        "props": [],
        "places": [],
        "carried": [],
    },
}
PAGE = {
    "package_kind": "comic_page",
    "page_id": "page_0001",
    "number": 1,
    "tiling": "two_stack",
    "panel_ids": ["panel_page_0001_0001", "panel_page_0001_0002"],
    "provider_ready": True,
    "panels": [
        {
            "panel_id": "panel_page_0001_0001",
            "delivery_order": 1,
            "visual_prompt": "Ren over the ledger.",
            "dialogue": [
                {"id": "dlg_0001", "text": "Stay.", "speaker": "cast_ren", "lettering": "balloon"}
            ],
        },
        {
            "panel_id": "panel_page_0001_0002",
            "delivery_order": 2,
            "visual_prompt": "The released ledger under his hand.",
            "dialogue": [],
        },
    ],
    "lettering": [
        {
            "panel_id": "panel_page_0001_0001",
            "id": "dlg_0001",
            "text": "Stay.",
            "speaker": "cast_ren",
            "lettering": "balloon",
        }
    ],
    "reference_bindings": {
        "cast": [
            {
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
                "condition_state_ids": [],
            }
        ],
        "presence": [],
        "props": [],
        "places": [],
        "carried": [],
    },
}


def _manifest(*packages, gaps=None, families=None) -> dict:
    return {
        "format": HANDOFF_FORMAT,
        "families": families or sorted({p["package_kind"].split("_")[0] for p in packages}),
        "package_count": len(packages),
        "packages": list(packages),
        "gaps": list(gaps or []),
    }


def _project_with_handoff(tmp_path: Path, payload: dict, *, scope: str = "short-film") -> Path:
    project = tmp_path / "proj"
    sandbox = project / "story_atom" / "handoff"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / f"generation_packages.{scope}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return project


def test_pin_constant_is_required_story_atom_main() -> None:
    # The sha itself is owned by vendors/STORY_ATOM_REF and its agreement with
    # the submodule gitlink is enforced in tests/test_story_atom_vendor_pin.py;
    # here we only require that the runtime constant is that file's value.
    pin_file = Path(__file__).resolve().parents[1] / "vendors" / "STORY_ATOM_REF"
    assert STORY_ATOM_PINNED_REF == pin_file.read_text(encoding="utf-8").strip()


def test_reader_accepts_current_handoff_and_preserves_gaps(tmp_path: Path) -> None:
    gaps = [{"kind": "frame_prompt_empty", "where": "frame_x", "detail": "no prose"}]
    payload = _manifest(CAST_BASE, FRAME, CLIP, PAGE, gaps=gaps, families=["cast", "frame", "clip", "comic"])
    project = _project_with_handoff(tmp_path, payload)
    paths = discover_handoff_paths(project / "story_atom" / "handoff", scope="short-film")
    manifest = load_manifest(paths[0])
    assert manifest.format == HANDOFF_FORMAT
    assert [item["package_kind"] for item in manifest.packages] == [
        "cast_base",
        "frame",
        "clip",
        "comic_page",
    ]
    assert manifest.gaps[0]["kind"] == "frame_prompt_empty"


def test_reader_rejects_unsupported_schema(tmp_path: Path) -> None:
    path = tmp_path / "generation_packages.json"
    path.write_text(json.dumps({"format": "storyatom.generation_packages.v0", "packages": [], "gaps": []}))
    with pytest.raises(PackageReadError, match="unsupported package format"):
        load_manifest(path)


def test_package_hash_is_stable_and_sensitive() -> None:
    first = package_hash(FRAME)
    second = package_hash(dict(FRAME))
    assert first == second
    changed = dict(FRAME)
    changed["prompt"] = "different"
    assert package_hash(changed) != first


def test_missing_reference_blocks_and_does_not_guess(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    resolved = resolve_bindings(project, FRAME)
    assert not resolved.complete
    assert any(row["role"] == "cast" for row in resolved.missing)


def test_place_view_binding_consumes_location_primary(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    still = project / "locations" / "primary" / "loc_bus_stop_shelter.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"location-primary")
    state = empty_state()
    stamp_package_execution(
        state,
        "loc_bus_stop_shelter",
        package_id="pkg_loc_bus_stop_shelter",
        package_kind="location_base",
        input_package_hash="abc",
        artifact=still.relative_to(project).as_posix(),
        status="complete",
    )
    frame = {
        **FRAME,
        "reference_bindings": {
            **FRAME["reference_bindings"],
            "places": [],
            "place_views": [
                {"location_id": "loc_bus_stop_shelter", "view_id": "rad_000"},
            ],
        },
    }

    resolved = resolve_bindings(project, frame, state=state)
    place = next(row for row in resolved.items if row["role"] == "place")
    assert place["exists"] is True
    assert place["path"].endswith("loc_bus_stop_shelter.png")
    assert not any(row["role"] == "place" for row in resolved.missing)


def test_place_view_does_not_take_another_locations_orbit_cell(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    uwr = project / "locations" / "variants" / "loc_united_western_recorders_orb_240.png"
    martoni = project / "locations" / "variants" / "loc_martonis_orb_240.png"
    uwr.parent.mkdir(parents=True)
    uwr.write_bytes(b"uwr-orb-240")
    martoni.write_bytes(b"martoni-orb-240")
    state = empty_state()
    stamp_package_execution(
        state,
        "orb_240",
        package_id="pkg_loc_united_western_recorders_orb_240",
        package_kind="location_variant",
        input_package_hash="abc",
        artifact=uwr.relative_to(project).as_posix(),
        status="complete",
    )
    stamp_package_execution(
        state,
        "loc_martonis_orb_240",
        package_id="pkg_loc_martonis_orb_240",
        package_kind="location_variant",
        input_package_hash="abc",
        artifact=martoni.relative_to(project).as_posix(),
        status="complete",
    )
    frame = {
        **FRAME,
        "reference_bindings": {
            **FRAME["reference_bindings"],
            "places": [],
            "place_views": [
                {"location_id": "loc_martonis", "view_id": "orb_240"},
            ],
        },
    }

    resolved = resolve_bindings(project, frame, state=state)
    place = next(row for row in resolved.items if row["role"] == "place")
    assert place["exists"] is True
    assert place["path"].endswith("loc_martonis_orb_240.png")
    assert "united_western" not in place["path"]


def test_prop_mode_resolves_from_package_identity(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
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
    frame = {
        **FRAME,
        "reference_bindings": {
            **FRAME["reference_bindings"],
            "props": [
                {
                    "prop_id": "prop_motorcycle",
                    "mode_id": "mode_motorcycle_in_motion",
                }
            ],
        },
    }

    resolved = resolve_bindings(project, frame, state=state)
    prop = next(row for row in resolved.items if row["role"] == "prop")
    assert prop["exists"] is True
    assert prop["path"].endswith("prop_motorcycle_state_grid.png")
    assert not any(row.get("role") == "prop" for row in resolved.missing)


def test_resolver_hash_moves_only_when_artifacts_change(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    still = project / "cast" / "variants" / "cast_ren_age_ren_adult_state_ren_oilskin.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"one")
    state = empty_state()
    stamp_package_execution(
        state,
        "state_ren_oilskin",
        package_id="pkg_cast_ren_state_ren_oilskin",
        package_kind="cast_variant",
        input_package_hash="abc",
        status="complete",
        artifact=still.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    first = resolve_bindings(project, FRAME)
    assert any(row["role"] == "cast" and row["exists"] for row in first.items)
    digest = first.digest
    still.write_bytes(b"two")
    second = resolve_bindings(project, FRAME)
    assert second.digest != digest


def test_cast_variant_accepts_cloud_parent_without_local_file(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE, CAST_AGE))
    state = empty_state()
    stamp_package_execution(
        state,
        "pkg_cast_ren",
        package_id="pkg_cast_ren",
        package_kind="cast_base",
        input_package_hash="abc",
        status="complete",
        artifact="cast/composites/cast_ren_ref.png",
    )
    artifacts = state["artifacts"]["pkg_cast_ren"]
    artifacts["storage_bucket"] = "project-assets"
    artifacts["storage_object_path"] = "owners/u/proj/cast/composites/cast_ren_ref.png"
    save_production_state(project, state)

    resolved = resolve_bindings(project, CAST_AGE, state=state)
    assert any(row["role"] == "parent" and row["exists"] for row in resolved.items)
    assert not resolved.missing

    registry = PackageRegistry.load(project, scope="short-film")
    planned = plan_packages(
        project, registry, kinds={"cast_variant"}, state=state
    )
    age = next(item for item in planned if item.identity == "pkg_cast_ren_age_ren_adult")
    assert age.readiness == "ready_for_generation"


def test_cast_tree_waits_for_parent_then_executes(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE))
    registry = PackageRegistry.load(project, scope="short-film")
    planned = plan_packages(project, registry, kinds={"cast_base", "cast_variant"})
    assert [item.identity for item in planned] == [
        "pkg_cast_ren",
        "pkg_cast_ren_age_ren_adult",
        "pkg_cast_ren_state_ren_oilskin",
    ]
    assert planned[0].readiness == "ready_for_generation"
    assert planned[1].readiness in {"waiting_for_parent", "waiting_for_reference"}


def test_targeted_cast_state_plan_includes_exact_parent_package_closure(
    tmp_path: Path,
) -> None:
    project = _project_with_handoff(
        tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE)
    )
    registry = PackageRegistry.load(project, scope="short-film")

    planned = plan_packages(
        project,
        registry,
        kinds={"cast_base", "cast_variant"},
        only=("state_ren_oilskin",),
    )

    assert [item.identity for item in planned] == [
        "pkg_cast_ren",
        "pkg_cast_ren_age_ren_adult",
        "pkg_cast_ren_state_ren_oilskin",
    ]


@pytest.mark.asyncio
async def test_targeted_cast_state_executes_declared_parent_chain(
    tmp_path: Path,
) -> None:
    project = _project_with_handoff(
        tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE)
    )
    calls: list[tuple[str, Path | None]] = []

    async def generate(name: str, payload: object) -> object:
        calls.append((name, getattr(payload, "base_image", None)))
        out = project / "provider-stage" / f"call-{len(calls)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"image-{len(calls)}".encode())
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        only=["state_ren_oilskin"],
        scope="short-film",
    )

    assert report.failed == []
    assert report.blocked_ids == []
    assert report.completed == [
        "pkg_cast_ren",
        "pkg_cast_ren_age_ren_adult",
        "pkg_cast_ren_state_ren_oilskin",
    ]
    assert calls == [
        ("cast_image", None),
        (
            "cast_image",
            project / "cast" / "composites" / "cast_ren_age_ren_adult_ref.png",
        ),
    ]


@pytest.mark.asyncio
async def test_package_native_references_keep_provider_operation_prefixes(
    tmp_path: Path,
) -> None:
    revision = "sha256:" + "a" * 64
    base = {
        **CAST_BASE,
        "description": "Ren has a narrow face and a permanent white forelock.",
        "reference_contract": {
            "gen_reference": {
                "identity_authority": "story_atom",
                "generation": {
                    "fields": {
                        "name": "Ren",
                        "description": (
                            "Ren has a narrow face and a permanent white forelock."
                        ),
                    },
                },
            },
        },
    }
    age = {
        **CAST_AGE,
        "description": "Ren at the exact authored adult age; shoulders remain broad.",
    }
    state = {
        **CAST_STATE,
        "description": "Tarred oilskin coat over the adult identity.",
    }
    payload = {
        **_manifest(base, age, state),
        "authoring_revision": revision,
    }
    project = _project_with_handoff(tmp_path, payload)
    prompts: list[str] = []
    initial_plan = plan_packages(
        project,
        PackageRegistry.load(
            project,
            scope="short-film",
            current_authoring_revision=revision,
            expected_authoring_revision=revision,
        ),
        kinds={"cast_base", "cast_variant"},
    )
    primary_age = next(
        item
        for item in initial_plan
        if item.identity == "pkg_cast_ren_age_ren_adult"
    )
    assert primary_age.readiness == "waiting_for_parent"
    assert primary_age.reason == "age_reference_parent_missing"

    async def generate(name: str, provider_payload: object) -> object:
        prompts.append(str(getattr(provider_payload, "prompt", "")))
        out = project / "provider-stage" / f"call-{len(prompts)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"image-{len(prompts)}".encode())
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        scope="short-film",
        expected_authoring_revision=revision,
        current_authoring_revision=revision,
    )

    assert report.failed == []
    assert report.blocked_ids == []
    # The sole/primary age plate is a deterministic copy of cast_base, so only
    # the base and wardrobe-state packages cross the provider boundary.
    assert len(prompts) == 2
    cast_base_prefix = (
        "White gray gradient background fullbody image of this character "
        "in safe undergarments, neutral pose."
    )
    assert prompts[0].startswith(MEDIA_STYLE_PREFIX["live_clear"].strip())
    assert prompts[0].index("live action") < prompts[0].index(cast_base_prefix)
    assert prompts[0].index(cast_base_prefix) < prompts[0].index("name: Ren")
    assert prompts[0].index("name: Ren") < prompts[0].index("Ren has a narrow face")
    assert prompts[1].index("Edit image: change the outfit") < prompts[1].index(
        "wardrobe: top: tarred oilskin"
    )
    production = load_production_state(project)
    assert production["artifacts"]["pkg_cast_ren_age_ren_adult"][
        "selected_branch"
    ] == "primary_age_passthrough"
    base_row = production["artifacts"]["pkg_cast_ren"]
    assert base_row["provider_operation_preset_hash"]
    base_row["provider_operation_preset_hash"] = ""
    production["artifacts"]["cast_ren"]["provider_operation_preset_hash"] = ""
    save_production_state(project, production)
    stale_base = plan_packages(
        project,
        PackageRegistry.load(
            project,
            scope="short-film",
            current_authoring_revision=revision,
            expected_authoring_revision=revision,
        ),
        kinds={"cast_base"},
    )[0]
    assert stale_base.readiness == "stale"
    assert stale_base.reason == "provider_operation_preset_changed"


def test_cast_base_instruction_serializes_only_story_atom_packaged_identity_fields() -> None:
    package = {
        "package_kind": "cast_base",
        "source_mode": "generated",
        "description": "compatibility description must not replace packaged fields",
        "reference_contract": {
            "schema": "storyatom.reference_contract.v1",
            "gen_reference": {
                "generation": {
                    "description": "authored renderer description",
                    "fields": {
                        "name": "Lyra",
                        "label": "The navigator",
                        "description": "An unusually tall, narrow woman.",
                        "appearance": "Silver waist-length braid.",
                        "physical_description": "Prosthetic right forearm.",
                        "color": {"left_eye": "white", "right_eye": "dark green"},
                        "build": "unusually tall and narrow",
                        "face": "three diagonal scars",
                        "hair": "silver waist-length braid",
                        "marks": "three diagonal scars",
                        "genotype": "spc_human",
                        "gender": "female",
                        "spc_name": "Human",
                        "spc_general": "A terrestrial bipedal species.",
                    },
                }
            },
        },
    }

    assert package_instruction(package).splitlines() == [
        "name: Lyra",
        "label: The navigator",
        "description: An unusually tall, narrow woman.",
        "appearance: Silver waist-length braid.",
        "physical_description: Prosthetic right forearm.",
        "color: left_eye: white; right_eye: dark green",
        "build: unusually tall and narrow",
        "face: three diagonal scars",
        "hair: silver waist-length braid",
        "marks: three diagonal scars",
        "genotype: spc_human",
        "gender: female",
        "spc_name: Human",
        "spc_general: A terrestrial bipedal species.",
    ]


@pytest.mark.asyncio
async def test_package_native_base_retries_one_empty_provider_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(execute_module.asyncio, "sleep", _no_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    calls = 0

    async def generate(_name: str, _payload: object) -> object:
        nonlocal calls
        calls += 1
        if calls == 1:
            return SimpleNamespace(
                image_path=None,
                error="No output URL in prediction response",
                error_detail={"failure_type": "empty_output", "retryable": True},
            )
        out = project / "provider-stage" / "retry-success.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"image")
        return SimpleNamespace(image_path=out, error=None, error_detail=None)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert calls == 2
    assert report.failed == []
    assert report.item_errors == {}
    assert report.completed == ["pkg_cast_ren"]


@pytest.mark.asyncio
async def test_package_native_base_preserves_provider_failure_detail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(execute_module.asyncio, "sleep", _no_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    calls = 0

    async def generate(_name: str, _payload: object) -> object:
        nonlocal calls
        calls += 1
        return SimpleNamespace(
            image_path=None,
            error="No output URL in prediction response",
            error_detail={"failure_type": "empty_output", "retryable": True},
        )

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert calls == 3
    assert report.failed == ["pkg_cast_ren"]
    error = report.item_errors["pkg_cast_ren"]
    assert "No output URL in prediction response" in error
    assert '"failure_type": "empty_output"' in error
    assert '"retryable": true' in error


@pytest.mark.asyncio
async def test_package_reference_retries_a_classified_provider_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(execute_module.asyncio, "sleep", _no_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    calls = 0

    async def generate(_name: str, _payload: object) -> object:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError(
                'ModelRateLimitError: high demand '
                '{"failure_type":"UPSTREAM_TRANSIENT","is_retryable":true}'
            )
        out = project / "provider-stage" / "retry-after-exception.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"image")
        return SimpleNamespace(image_path=out, error=None, error_detail=None)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert calls == 2
    assert report.failed == []
    assert report.completed == ["pkg_cast_ren"]


@pytest.mark.asyncio
async def test_failed_reference_retains_exact_pre_spend_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(execute_module.asyncio, "sleep", _no_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))

    async def generate(_name: str, _payload: object) -> object:
        raise RuntimeError(
            'provider unavailable '
            '{"failure_type":"UPSTREAM_TRANSIENT","is_retryable":true}'
        )

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    row = load_production_state(project)["artifacts"]["pkg_cast_ren"]
    assert report.failed == ["pkg_cast_ren"]
    assert row["status"] == "failed"
    assert row["story_atom_package"]["package_id"] == "pkg_cast_ren"
    assert row["exact_provider_prompt"]
    assert row["authoring_revision"] == row["input_authoring_revision"]
    assert "UPSTREAM_TRANSIENT" in row["error"]


@pytest.mark.asyncio
async def test_retryable_leftover_uses_short_in_claim_backoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []

    async def _record_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(execute_module.asyncio, "sleep", _record_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    calls = 0

    async def generate(_name: str, _payload: object) -> object:
        nonlocal calls
        calls += 1
        raise RuntimeError(
            "ModelRateLimitError: Service is currently unavailable due to "
            "high demand. Please try again later."
        )

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert calls == 3
    assert delays == [2.0, 8.0]
    assert report.failed == ["pkg_cast_ren"]


def test_explicitly_retryable_provider_output_is_transient_for_auto_recovery() -> None:
    """Structured provider retryability must reach the bounded queue retry."""
    output = SimpleNamespace(
        error="upstream render unavailable",
        error_detail={"retryable": True},
    )

    assert execute_module._provider_failure_cause(output) == "provider_transient"


@pytest.mark.asyncio
async def test_non_retryable_empty_reference_raises_after_two_fast_tries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []

    async def _record_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(execute_module.asyncio, "sleep", _record_sleep)
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    calls = 0

    async def generate(_name: str, _payload: object) -> object:
        nonlocal calls
        calls += 1
        return SimpleNamespace(
            image_path=None,
            error="prompt rejected",
            error_detail={"failure_type": "validation", "retryable": False},
        )

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert calls == 2
    assert delays == []
    assert report.failed == ["pkg_cast_ren"]


@pytest.mark.asyncio
async def test_transient_leftover_keeps_sibling_durables_and_replans_only_leftover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(execute_module.asyncio, "sleep", _no_sleep)
    ernie = {
        **CAST_BASE,
        "package_id": "pkg_xtr_ernie_freeman",
        "cast_id": "cast_ernie_freeman",
        "name": "Ernie Freeman",
        "age_variant_ids": [],
        "primary_age_id": None,
    }
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE, ernie))

    async def generate(_name: str, payload: object) -> object:
        cast_id = str(getattr(payload, "cast_id", "") or "")
        out = project / "provider-stage" / f"{cast_id or 'item'}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        if "ernie" in cast_id:
            raise RuntimeError(
                "ModelRateLimitError: Service is currently unavailable due to "
                "high demand. Please try again later."
            )
        out.write_bytes(b"image")
        return SimpleNamespace(image_path=out, error=None, error_detail=None)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    assert report.completed == ["pkg_cast_ren"]
    assert report.failed == ["pkg_xtr_ernie_freeman"]
    state = load_production_state(project)
    assert state["artifacts"]["pkg_cast_ren"]["status"] == "complete"
    assert state["artifacts"]["pkg_xtr_ernie_freeman"]["status"] == "failed"
    registry = PackageRegistry.load(project, scope="short-film")
    planned = plan_packages(project, registry, kinds={"cast_base"}, state=state)
    leftover = [item.identity for item in planned if item.readiness != "complete"]
    assert leftover == ["pkg_xtr_ernie_freeman"]


@pytest.mark.asyncio
async def test_successful_reference_retry_clears_previous_failure_text(
    tmp_path: Path,
) -> None:
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    state = load_production_state(project)
    state.setdefault("artifacts", {})["pkg_cast_ren"] = {
        "status": "failed",
        "error": "old provider failure",
        "error_detail": {"failure_type": "UPSTREAM_TRANSIENT"},
    }
    save_production_state(project, state)

    async def generate(_name: str, _payload: object) -> object:
        out = project / "provider-stage" / "recovered.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"image")
        return SimpleNamespace(image_path=out, error=None, error_detail=None)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )

    row = load_production_state(project)["artifacts"]["pkg_cast_ren"]
    assert report.failed == []
    assert row["status"] == "complete"
    assert row["error"] == ""
    assert row["error_detail"] == {}


def test_crowd_base_uses_legacy_group_prefix_and_packaged_identity() -> None:
    package = {
        "package_kind": "cast_base",
        "source_mode": "generated",
        "reference_role": "crowd",
        "reference_contract": {
            "gen_reference": {
                "generation": {
                    "role": "crowd_identity",
                    "fields": {
                        "label": "the qinbing",
                        "appearance": "Six officers in quilted armor.",
                        "how_many": "six",
                        "spc_name": "Human",
                        "spc_general": "A terrestrial bipedal species.",
                    },
                },
            },
        },
    }

    assert reference_provider_preset(package) == (
        "One group identity reference, many bodies as a single visual mass, "
        "no named faces, no location."
    )
    assert package_instruction(package).splitlines() == [
        "label: the qinbing",
        "appearance: Six officers in quilted armor.",
        "how_many: six",
        "spc_name: Human",
        "spc_general: A terrestrial bipedal species.",
    ]


def test_location_base_serializes_exact_legacy_packaged_fields() -> None:
    package = {
        "package_kind": "location_base",
        "source_mode": "generated",
        "description": "compatibility description",
        "reference_contract": {
            "gen_reference": {
                "generation": {
                    "fields": {
                        "name": "Counting House",
                        "label": "The Counting House",
                        "description": "A salt-stained counting room overlooking the quay.",
                    },
                },
            },
        },
    }

    assert package_instruction(package).splitlines() == [
        "name: Counting House",
        "label: The Counting House",
        "description: A salt-stained counting room overlooking the quay.",
    ]


@pytest.mark.parametrize(
    ("package", "expected"),
    [
        (
            {"package_kind": "prop_base"},
            "One clear object identity reference",
        ),
        (
            {"package_kind": "prop_variant"},
            "Use the supplied canonical prop identity as authority",
        ),
        (
            {"package_kind": "location_base"},
            "One empty wide establishing identity reference",
        ),
        (
            {"package_kind": "location_variant"},
            "Render one 21:9 2x3 composite",
        ),
    ],
)
def test_prop_and_location_packages_retain_provider_operation_prefix(
    package: dict[str, str], expected: str
) -> None:
    assert expected in reference_provider_preset(package)


def test_cast_state_preset_forbids_age_and_permanent_appearance_changes() -> None:
    preset = reference_provider_preset(
        {"package_kind": "cast_variant", "variant_kind": "state"}
    )
    assert "Edit image: change the outfit" in preset
    assert "absolute authority for age and permanent appearance" in preset
    assert "Do not change age, face shape, facial features" in preset
    assert "unless the authored state explicitly changes it" not in preset
    assert "temporary appearance" not in preset


def test_cast_state_instruction_includes_only_wardrobe_and_carried() -> None:
    from pipeline.storyatom.packages.instruction import package_instruction

    text = package_instruction(
        {
            "package_kind": "cast_variant",
            "variant_kind": "state",
            "delta": {
                "wardrobe": {"top": "robe"},
                "carried": ["prop_letter"],
                "face": "must not appear",
                "build": "must not appear",
                "age": "must not appear",
            },
        }
    )
    assert "wardrobe" in text
    assert "prop_letter" in text
    assert "face" not in text
    assert "build" not in text
    assert "age" not in text


def test_single_age_does_not_alter_and_emits_empty_age_prompt() -> None:
    from pipeline.storyatom.packages.instruction import (
        cast_age_should_alter,
        package_instruction,
        reference_provider_preset,
    )

    package = {
        "package_kind": "cast_variant",
        "variant_kind": "age",
        "target_age_id": "age_mei_adult",
        "delta": {"face": "Fine-featured", "build": "Slender"},
    }
    assert (
        cast_age_should_alter(
            package,
            primary_age_id="age_mei_adult",
            age_variant_ids=["pkg_cast_mei_age_mei_adult"],
        )
        is False
    )
    assert package_instruction(
        package,
        primary_age_id="age_mei_adult",
        age_variant_ids=["pkg_cast_mei_age_mei_adult"],
    ) == ""
    assert (
        reference_provider_preset(
            package,
            primary_age_id="age_mei_adult",
            age_variant_ids=["pkg_cast_mei_age_mei_adult"],
        )
        == ""
    )


def test_non_primary_age_branch_may_alter_from_primary() -> None:
    from pipeline.storyatom.packages.instruction import (
        cast_age_should_alter,
        package_instruction,
        reference_provider_preset,
    )

    package = {
        "package_kind": "cast_variant",
        "variant_kind": "age",
        "target_age_id": "age_mei_child",
        "delta": {"face": "rounder", "build": "shorter"},
    }
    ages = ["pkg_cast_mei_age_mei_adult", "pkg_cast_mei_age_mei_child"]
    assert (
        cast_age_should_alter(
            package,
            primary_age_id="age_mei_adult",
            age_variant_ids=ages,
        )
        is True
    )
    assert "rounder" in package_instruction(
        package, primary_age_id="age_mei_adult", age_variant_ids=ages
    )
    assert "age of life" in reference_provider_preset(
        package, primary_age_id="age_mei_adult", age_variant_ids=ages
    ).lower()


def test_non_primary_age_package_is_not_misclassified_as_waiting_for_storyatom(
    tmp_path: Path,
) -> None:
    """Planner validation must receive the lineage used by the renderer.

    A prior call omitted the resolved primary/age IDs when it checked the
    authored instruction.  That made every non-primary age branch appear to
    be a no-op primary plate, then report a false missing-instruction blocker.
    """
    primary = {
        **CAST_AGE,
        "package_id": "pkg_cast_ren_age_ren_adult",
        "target_age_id": "age_ren_adult",
    }
    child = {
        **CAST_AGE,
        "package_id": "pkg_cast_ren_age_ren_child",
        "target_age_id": "age_ren_child",
        "delta": {"build": "shorter, rounder"},
    }
    base = {
        **CAST_BASE,
        "primary_age_id": "age_ren_adult",
        "age_variant_ids": [primary["package_id"], child["package_id"]],
    }
    project = _project_with_handoff(tmp_path, _manifest(base, primary, child))
    registry = PackageRegistry.load(project, scope="short-film")

    planned = plan_packages(project, registry, kinds={"cast_variant"})
    age_child = next(item for item in planned if item.identity == child["package_id"])

    assert age_child.readiness == "waiting_for_parent"
    assert age_child.reason != "cast_variant_authored_renderer_instruction_missing"


@pytest.mark.asyncio
async def test_prop_modes_and_location_views_batch_into_single_composite_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prop_base = {
        "package_kind": "prop_base",
        "package_id": "pkg_prop_box",
        "prop_id": "prop_box",
        "source_mode": "generated",
        "description": "A black lacquered box.",
        "provider_ready": True,
    }
    prop_modes = [
        {
            "package_kind": "prop_variant",
            "package_id": f"pkg_prop_box_mode_{mode}",
            "prop_id": "prop_box",
            "variant_kind": "mode",
            "variant_id": f"mode_{mode}",
            "parent_package_id": "pkg_prop_box",
            "description": description,
            "provider_ready": True,
        }
        for mode, description in (("closed", "The box is closed."), ("open", "The box is open."))
    ]
    location_base = {
        "package_kind": "location_base",
        "package_id": "pkg_loc_hall",
        "location_id": "loc_hall",
        "source_mode": "generated",
        "description": "An empty timber hall.",
        "provider_ready": True,
    }
    location_views = [
        {
            "package_kind": "location_variant",
            "package_id": f"pkg_loc_hall_rad_{degree:03d}",
            "location_id": "loc_hall",
            "variant_kind": "view",
            "variant_id": f"rad_{degree:03d}",
            "parent_package_id": "pkg_loc_hall",
            "view_family": "radial",
            "description": f"Authored interior view at {degree} degrees.",
            "provider_ready": True,
        }
        for degree in (0, 60, 120, 180, 240, 300)
    ]
    project = _project_with_handoff(
        tmp_path,
        _manifest(prop_base, *prop_modes, location_base, *location_views),
    )
    calls: list[tuple[str, object]] = []
    staging_boundaries: list[tuple[Path, bool]] = []

    def record_staging_boundary(path: Path, *, force: bool = False) -> Path:
        staging_boundaries.append((Path(path), force))
        return Path(path)

    monkeypatch.setattr(
        "pipeline.storyatom.packages.execute.path_for_io",
        record_staging_boundary,
    )

    async def generate(name: str, payload: object) -> object:
        calls.append((name, payload))
        if name == "location_grid":
            output_dir = getattr(payload, "output_dir")
            grid = output_dir / "locations" / "loc_hall_interior_grid.png"
            grid.parent.mkdir(parents=True, exist_ok=True)
            grid.write_bytes(b"one-location-grid")
            variants = {}
            for degree in (0, 60, 120, 180, 240, 300):
                variant_id = f"rad_{degree:03d}"
                cell = output_dir / "locations" / "variants" / f"loc_hall_{variant_id}.png"
                cell.parent.mkdir(parents=True, exist_ok=True)
                cell.write_bytes(variant_id.encode())
                variants[variant_id] = cell
            return SimpleNamespace(image_path=grid, variant_paths=variants)
        out = project / "provider-stage" / f"call-{len(calls)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"image-{len(calls)}".encode())
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["prop_base", "prop_variant", "location_base", "location_variant"],
        scope="short-film",
    )

    assert report.failed == []
    assert [name for name, _payload in calls] == [
        "cast_image",  # prop base
        "cast_image",  # location base
        "cast_image",  # one all-modes prop grid
        "location_grid",  # one six-cell interior grid
    ]
    prop_grid = calls[2][1]
    assert getattr(prop_grid, "base_image") == project / "props" / "generated" / "prop_box.png"
    assert "CELL 1: mode_closed" in getattr(prop_grid, "prompt")
    assert "CELL 2: mode_open" in getattr(prop_grid, "prompt")
    location_grid = calls[3][1]
    assert getattr(location_grid, "base_image") == project / "locations" / "primary" / "loc_hall.png"
    assert str(getattr(location_grid, "output_dir")).startswith(
        str(project / ".morpheus-staging" / "reference-grids")
    )
    assert staging_boundaries == [(getattr(location_grid, "output_dir"), True)]
    assert getattr(location_grid, "grid_role") == "interior"
    assert len(getattr(location_grid, "location_seed")["degree_cells"]) == 6
    state = load_production_state(project)["artifacts"]
    prop_artifacts = {
        state[package["package_id"]]["image_artifact_id"] for package in prop_modes
    }
    assert len(prop_artifacts) == 1
    assert next(iter(prop_artifacts)).startswith("props/variants/prop_box_state_grid_")
    assert all(
        state[package["package_id"]]["shared_composite_artifact_id"]
        == "locations/loc_hall_interior_grid.png"
        for package in location_views
    )


@pytest.mark.asyncio
async def test_batch_replans_child_binding_after_stale_parent_regeneration(
    tmp_path: Path,
) -> None:
    supplied_base = {
        **CAST_BASE,
        "source_mode": "supplied",
        "reference_assets": ["uploads/ren.png"],
        "construction": None,
        "reference_contract": {
            "supplied_reference": {"asset_binding": {"asset_id": "uploads/ren.png"}}
        },
    }
    project = _project_with_handoff(
        tmp_path, _manifest(supplied_base, CAST_AGE, CAST_STATE)
    )
    upload = project / "uploads" / "ren.png"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"first-supplied-identity")
    calls: list[Path | None] = []
    serial = 0

    async def generate(name: str, payload: object) -> object:
        nonlocal serial
        serial += 1
        calls.append(getattr(payload, "base_image", None))
        out = project / "provider-stage" / f"call-{serial}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"new-image-{serial}".encode())
        return SimpleNamespace(image_path=out)

    first = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        scope="short-film",
    )
    assert first.failed == []

    # Replace the supplied source while retaining the old complete package
    # ledger. The next targeted batch must rematerialize base -> age -> state.
    # Primary age is a deterministic copy; only state crosses the provider.
    upload.write_bytes(b"operator-replacement")
    calls.clear()
    repaired = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        only=[
            "pkg_cast_ren_age_ren_adult",
            "pkg_cast_ren_state_ren_oilskin",
            "pkg_cast_ren",
        ],
        scope="short-film",
    )
    planned = plan_packages(
        project,
        PackageRegistry.load(project, scope="short-film"),
        kinds={"cast_base", "cast_variant"},
    )

    assert repaired.failed == []
    assert len(calls) == 1, [
        (item.identity, item.readiness, item.reason) for item in planned
    ]
    assert [item.readiness for item in planned] == ["complete", "complete", "complete"]


@pytest.mark.asyncio
async def test_reference_gate_and_recovery_use_complete_package_dag(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.recovery import reconcile_storyatom_production

    project = _project_with_handoff(
        tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE)
    )
    graph_dir = project / "story_atom" / "handoff" / "graph"
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "cast_ren", "fields": {"name": "Ren"}},
                    {
                        "cid": "age_ren_adult",
                        "fields": {"cast_id": "cast_ren", "band": "adult"},
                    },
                    {
                        "cid": "state_ren_oilskin",
                        "fields": {
                            "cast_id": "cast_ren",
                            "age_id": "age_ren_adult",
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    calls: list[Path | None] = []

    async def generate(name: str, payload: object) -> object:
        calls.append(getattr(payload, "base_image", None))
        out = project / "provider-stage" / f"call-{len(calls)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"image-{len(calls)}".encode())
        return SimpleNamespace(image_path=out)

    first = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base"],
        scope="short-film",
    )
    assert first.completed == ["pkg_cast_ren"]

    partial = open_story_atom_graph(project).gate_facts()
    recovery = reconcile_storyatom_production(project)["references"]
    assert partial["references_complete"] is False
    assert partial["expected_reference_count"] == 3
    assert partial["rendered_reference_count"] == 1
    assert recovery["retryTargets"] == [
        "pkg_cast_ren_age_ren_adult",
        "pkg_cast_ren_state_ren_oilskin",
    ]

    repaired = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        only=recovery["retryTargets"],
        scope="short-film",
    )
    assert repaired.failed == []
    assert open_story_atom_graph(project).gate_facts()["references_complete"] is True


@pytest.mark.asyncio
async def test_package_binding_hash_survives_worker_local_media_eviction(
    tmp_path: Path,
) -> None:
    project = _project_with_handoff(
        tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE)
    )

    async def generate(name: str, payload: object) -> object:
        out = project / "provider-stage" / f"{getattr(payload, 'cast_id', 'ref')}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(str(getattr(payload, "prompt", "image")).encode())
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
        scope="short-film",
    )
    assert report.failed == []
    state = load_production_state(project)
    for row in state["artifacts"].values():
        if not isinstance(row, dict) or not row.get("image_artifact_id"):
            continue
        row["storage_bucket"] = "project-assets"
        row["storage_object_path"] = f"project/{row['image_artifact_id']}"
    save_production_state(project, state)
    for rel in {
        str(row.get("image_artifact_id"))
        for row in state["artifacts"].values()
        if isinstance(row, dict) and row.get("image_artifact_id")
    }:
        path = project / rel
        if path.is_file():
            path.unlink()

    planned = plan_packages(
        project,
        PackageRegistry.load(project, scope="short-film"),
        kinds={"cast_base", "cast_variant"},
    )
    assert [item.readiness for item in planned] == ["complete", "complete", "complete"]


def test_malformed_declared_reference_packages_fail_closed(tmp_path: Path) -> None:
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.recovery import reconcile_storyatom_production

    project = tmp_path / "project"
    handoff = project / "story_atom" / "handoff"
    graph_dir = handoff / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [{"cid": "cast_ren", "fields": {"name": "Ren"}}],
            }
        ),
        encoding="utf-8",
    )
    # Its presence declares the package-native contract, but it is not a
    # consumable manifest and therefore must not reopen legacy CID inference.
    (graph_dir / "generation_packages.json").write_text(
        "{malformed", encoding="utf-8"
    )

    graph = open_story_atom_graph(project)
    facts = graph.gate_facts()
    recovery = reconcile_storyatom_production(project)["references"]
    assert facts["references_complete"] is False
    assert facts["expected_reference_count"] == 1
    assert facts["rendered_reference_count"] == 0
    assert recovery["ready"] is False
    assert recovery["blocked"] == ["reference_packages"]
    assert recovery["retryTargets"] == []
    assert recovery["source"] == "storyatom.packages"


@pytest.mark.asyncio
async def test_reference_runtime_submits_every_package_reference_family(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, MediaRenderReport

    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = tmp_path
    calls: list[tuple[str, tuple[str, ...]]] = []

    async def render_packages(operation, kinds, *, force=False, only=None):
        calls.append((operation, tuple(kinds)))
        return MediaRenderReport(operation=operation)

    monkeypatch.setattr(runtime, "_render_packages", render_packages)
    monkeypatch.setattr(runtime, "_launch_project_cover_after_references", lambda: None)

    await runtime.render_references()

    assert calls == [
        (
            "reference_build",
            (
                "cast_base",
                "cast_variant",
                "prop_base",
                "prop_variant",
                "location_base",
                "location_variant",
            ),
        )
    ]


@pytest.mark.asyncio
async def test_supplied_cast_does_not_reconstruct_identity(tmp_path: Path) -> None:
    supplied = dict(CAST_BASE)
    supplied.update({"source_mode": "supplied", "construction": None, "reference_assets": ["uploads/ren.png"]})
    project = _project_with_handoff(tmp_path, _manifest(supplied))
    upload = project / "uploads" / "ren.png"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"photo")

    async def generate(name: str, payload: object) -> object:
        raise AssertionError("supplied root must not call a provider")

    report = await execute_packages(project, generate=generate, kinds=["cast_base"], scope="short-film")
    assert report.rendered == ["uploads/ren.png"]
    assert not report.failed


@pytest.mark.asyncio
async def test_frame_uses_package_prompt_and_bound_refs(tmp_path: Path) -> None:
    frame = {
        **FRAME,
        "prompt": (
            "Shot: wide\n\n[extra] xtr_second_clerk\n"
            "[crowd] crd_counting_house_customers\n\n"
            "Living environment:\n"
            "xtr_second_clerk, crd_counting_house_customers: "
            "The clerk serves the waiting customers around Ren."
        ),
        "reference_bindings": {
            **FRAME["reference_bindings"],
            "presence": ["xtr_second_clerk", "crd_counting_house_customers"],
        },
    }
    project = _project_with_handoff(tmp_path, _manifest(frame))
    still = project / "cast" / "variants" / "oilskin.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"ref")
    loc = project / "locations" / "counting.png"
    loc.parent.mkdir(parents=True)
    loc.write_bytes(b"place")
    prop = project / "props" / "ledger.png"
    prop.parent.mkdir(parents=True)
    prop.write_bytes(b"prop")
    crowd = project / "cast" / "composites" / "crd_counting_house_customers_ref.png"
    crowd.parent.mkdir(parents=True, exist_ok=True)
    crowd.write_bytes(b"crowd")
    extra = project / "cast" / "composites" / "xtr_second_clerk_ref.png"
    extra.write_bytes(b"extra")
    state = empty_state()
    stamp_package_execution(
        state, "state_ren_oilskin", package_id="s", package_kind="cast_variant",
        input_package_hash="x", status="complete", artifact=still.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        state, "subloc_counting_house", package_id="l", package_kind="location",
        input_package_hash="x", status="complete", artifact=loc.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        state, "prop_ledger", package_id="p", package_kind="prop",
        input_package_hash="x", status="complete", artifact=prop.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        state, "crd_counting_house_customers", package_id="c", package_kind="cast_base",
        input_package_hash="x", status="complete", artifact=crowd.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        state, "xtr_second_clerk", package_id="x", package_kind="cast_base",
        input_package_hash="x", status="complete", artifact=extra.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    seen: dict[str, object] = {}

    async def generate(name: str, payload: object) -> object:
        seen["name"] = name
        seen["prompt"] = payload.prompt
        seen["refs"] = list(payload.reference_images)
        out = project / "frames" / "composed" / "frame_scene_0001_0001.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"frame")
        return SimpleNamespace(image_path=out)

    report = await execute_packages(project, generate=generate, kinds=["frame"], scope="short-film")
    assert not report.failed
    assert "[extra] xtr_second_clerk" in str(seen["prompt"])
    assert "[crowd] crd_counting_house_customers" in str(seen["prompt"])
    assert "The clerk serves the waiting customers around Ren." in str(seen["prompt"])
    assert still in seen["refs"]
    assert extra in seen["refs"]
    assert crowd in seen["refs"]


def _continuation_frame(**reuse: object) -> dict[str, object]:
    linked = dict(FRAME)
    linked["frame_id"] = "frame_scene_0001_0002"
    linked["sequence"] = 2
    linked["reference_bindings"] = {
        **FRAME["reference_bindings"],
        "reuse": {"of": "frame_scene_0001_0001", "same": 90,
                  "difference": "Ren now looks up from the ledger.", **reuse},
    }
    return linked


def _stage_frame_project(project: Path, prior_on_disk: bool) -> Path:
    still = project / "cast" / "variants" / "oilskin.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"ref")
    loc = project / "locations" / "counting.png"
    loc.parent.mkdir(parents=True)
    loc.write_bytes(b"place")
    prop = project / "props" / "ledger.png"
    prop.parent.mkdir(parents=True)
    prop.write_bytes(b"prop")
    prior = project / "frames" / "composed" / "frame_scene_0001_0001_gen.png"
    prior.parent.mkdir(parents=True)
    rows = [
        ("state_ren_oilskin", "s", "cast_variant", still),
        ("subloc_counting_house", "l", "location", loc),
        ("prop_ledger", "p", "prop", prop),
    ]
    if prior_on_disk:
        prior.write_bytes(b"the picture this shot continues from")
        rows.append(("frame_scene_0001_0001", "f", "frame", prior))
    state = empty_state()
    for cid, package_id, kind, artifact in rows:
        stamp_package_execution(
            state, cid, package_id=package_id, package_kind=kind,
            input_package_hash="x", status="complete",
            artifact=artifact.relative_to(project).as_posix(),
        )
    save_production_state(project, state)
    return prior


@pytest.mark.asyncio
async def test_frame_ships_the_reuse_still_as_a_sequential_input(tmp_path: Path) -> None:
    """Blocking marked this shot a continuation, so it renders from that still.

    Production renders frames through this executor, not through the ensemble
    runtime, so a continuation wired only into the latter ships no image at all
    -- which is exactly what every live frame did.
    """
    project = _project_with_handoff(tmp_path, _manifest(_continuation_frame()))
    prior = _stage_frame_project(project, prior_on_disk=True)
    seen: dict[str, object] = {}

    async def generate(_name: str, payload: object) -> object:
        seen["sequential"] = list(payload.sequential_reference_images)
        seen["refs"] = list(payload.reference_images)
        out = project / "frames" / "composed" / "frame_scene_0001_0002.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"frame")
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project, generate=generate, kinds=["frame"], scope="short-film"
    )
    assert not report.failed
    assert seen["sequential"] == [prior]


@pytest.mark.asyncio
async def test_unresolved_continuation_is_recorded_not_silently_dropped(
    tmp_path: Path,
) -> None:
    """A continuation that cannot resolve still renders, but leaves evidence.

    Blocking it would strand a frame that is otherwise fully bound; dropping it
    without a trace is how this defect survived every run.
    """
    project = _project_with_handoff(tmp_path, _manifest(_continuation_frame()))
    _stage_frame_project(project, prior_on_disk=False)

    async def generate(_name: str, payload: object) -> object:
        assert list(payload.sequential_reference_images) == []
        out = project / "frames" / "composed" / "frame_scene_0001_0002.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"frame")
        return SimpleNamespace(image_path=out)

    report = await execute_packages(
        project, generate=generate, kinds=["frame"], scope="short-film"
    )
    assert not report.failed
    state = load_production_state(project)
    row = state["artifacts"]["frame_scene_0001_0002"]
    continuation = row["sequential_continuation"]
    assert continuation["requested"] == ["frame_scene_0001_0001"]
    assert continuation["unresolved"] == ["frame_scene_0001_0001"]
    assert continuation["shipped"] == []


def test_comic_preserves_panel_order_and_lettering() -> None:
    text = package_instruction(PAGE)
    assert "Ren over the ledger." in text
    assert "Stay." in text
    assert text.index("Ren over the ledger.") < text.index("The released ledger")
    assert PAGE["panels"][0]["delivery_order"] == 1
    assert PAGE["lettering"][0]["text"] == "Stay."


def test_clip_runtime_reads_duration_extension_and_owned_dialogue() -> None:
    from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec

    spec = clip_runtime_spec(
        {
            **CLIP,
            "extension": {
                "required": True,
                "duration_s": 8,
                "source": "primary_tail",
                "tail_visibility_window_s": 3,
                "required_visible_cast": ["cast_ren"],
                "timeline": [],
            },
            "extension_prompt": "Continue the line.",
        }
    )

    assert spec.duration_s == 4
    assert spec.owned_dialogue == "cast_ren: Stay."
    assert spec.extension_required is True
    assert spec.extension_duration_s == 8
    assert spec.extension_prompt == "Continue the line."
    assert spec.primary_frame_id == "frame_scene_0001_0001"


def test_clip_runtime_ignores_non_dialogue_timeline_text() -> None:
    from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec

    spec = clip_runtime_spec(
        {
            **CLIP,
            "timeline": [
                {
                    "kind": "action",
                    "text": "Ren sets the ledger down.",
                    "dialogue_id": "dlg_0001",
                },
                {"kind": "", "text": "A beat of silence."},
                {
                    "kind": "dialogue",
                    "speaker": "cast_ren",
                    "text": "Stay.",
                    "dialogue_id": "dlg_0001",
                },
            ],
        }
    )
    assert spec.owned_dialogue == "cast_ren: Stay."


def test_clip_runtime_does_not_copy_another_clips_dialogue() -> None:
    from pipeline.storyatom.packages.clip_runtime import (
        clip_owned_prompt,
        clip_runtime_spec,
    )

    leaked = {
        **CLIP,
        "clip_id": "clip_scene_0001_0002",
        "frames_consumed": ["frame_scene_0001_0002"],
        "dialogue_ids": ["dlg_0002"],
        "speakers": ["cast_ren"],
        "timeline": [
            {
                "kind": "dialogue",
                "start": 0.0,
                "end": 2.0,
                "frame_ids": ["frame_scene_0001_0002"],
                "dialogue_id": "dlg_0002",
                "speaker": "cast_ren",
                "text": "Walk.",
            }
        ],
        "voices": [
            {
                "cast_id": "cast_ren",
                "pitch": "low",
                "timbre": "gravelled",
                "tone": "level",
                "delivery": "unhurried",
            }
        ],
        "authored_prompt": (
            "CAMERA: slow push in\n"
            "MOTION: he turns toward the door\n"
            "cast_ren: Stay.\n"
            "cast_ren: Walk.\n"
            "cast_lyra: Not yours.\n"
            "\nSpeaker Voice Details\n"
            "cast_ren: pitch low; timbre gravelled; tone level; delivery unhurried\n"
            "cast_lyra: pitch high; timbre bright; tone sharp; delivery clipped\n"
        ),
        "prompt": (
            "CAMERA: slow push in\n"
            "MOTION: he turns toward the door\n"
            "cast_ren: Stay.\n"
            "cast_ren: Walk.\n"
            "cast_lyra: Not yours.\n"
            "\nSpeaker Voice Details\n"
            "cast_ren: pitch low; timbre gravelled; tone level; delivery unhurried\n"
            "cast_lyra: pitch high; timbre bright; tone sharp; delivery clipped\n"
        ),
    }

    spec = clip_runtime_spec(leaked)
    prompt = clip_owned_prompt(leaked)

    assert spec.owned_dialogue == "cast_ren: Walk."
    assert "Stay." not in spec.owned_dialogue
    assert "Stay." not in prompt
    assert "Not yours." not in prompt
    assert "Walk." in prompt
    assert "CAMERA: slow push in" in prompt
    assert "MOTION: he turns toward the door" in prompt
    assert prompt.strip().endswith(
        "cast_ren: pitch low; timbre gravelled; tone level; delivery unhurried"
    )
    assert "cast_lyra" not in prompt.split("Speaker Voice Details", 1)[-1]


@pytest.mark.asyncio
async def test_clip_consumes_frames_in_authored_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    project = _project_with_handoff(tmp_path, _manifest(CLIP))
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"mediaStyle": "2d_animation"}), encoding="utf-8")
    f1 = project / "frames" / "composed" / "a.png"
    f2 = project / "frames" / "composed" / "b.png"
    f1.parent.mkdir(parents=True)
    f1.write_bytes(b"1")
    f2.write_bytes(b"2")
    state = empty_state()
    stamp_package_execution(
        state, "frame_scene_0001_0001", package_id="f1", package_kind="frame",
        input_package_hash="x", status="complete", artifact=f1.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        state, "frame_scene_0001_0002", package_id="f2", package_kind="frame",
        input_package_hash="x", status="complete", artifact=f2.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    seen: dict[str, object] = {}

    async def generate(name: str, payload: object) -> object:
        seen["duration"] = payload.suggested_duration
        seen["first"] = payload.frame_image_path
        seen["rest"] = list(payload.reference_images)
        seen["owned"] = list(payload.owned_frame_images)
        seen["prompt"] = payload.motion_prompt
        seen["dialogue"] = payload.dialogue_text
        seen["media_style"] = payload.media_style
        out = project / "video" / "clips" / "clip_scene_0001_0001.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return SimpleNamespace(video_path=out)

    report = await execute_packages(project, generate=generate, kinds=["clip"], scope="short-film")
    assert report.rendered
    assert seen["duration"] == 4
    assert seen["first"] == f1
    assert seen["owned"] == [f2]
    assert "Stay." in str(seen["prompt"])
    assert seen["dialogue"] == "cast_ren: Stay."
    assert seen["media_style"] == "2d_animation"


@pytest.mark.asyncio
async def test_clip_passes_cast_state_references(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    project = _project_with_handoff(tmp_path, _manifest(CLIP))
    frame = project / "frames" / "composed" / "a.png"
    extra = project / "frames" / "composed" / "b.png"
    state_still = project / "cast" / "states" / "cast_ren_oilskin.png"
    frame.parent.mkdir(parents=True)
    state_still.parent.mkdir(parents=True)
    frame.write_bytes(b"1")
    extra.write_bytes(b"2")
    state_still.write_bytes(b"state")
    prod = empty_state()
    stamp_package_execution(
        prod, "frame_scene_0001_0001", package_id="f1", package_kind="frame",
        input_package_hash="x", status="complete",
        artifact=frame.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        prod, "frame_scene_0001_0002", package_id="f2", package_kind="frame",
        input_package_hash="x", status="complete",
        artifact=extra.relative_to(project).as_posix(),
    )
    stamp_package_execution(
        prod, "state_ren_oilskin", package_id="st", package_kind="cast_variant",
        input_package_hash="x", status="complete",
        artifact=state_still.relative_to(project).as_posix(),
    )
    save_production_state(project, prod)
    seen: dict[str, object] = {}

    async def generate(name: str, payload: object) -> object:
        seen["refs"] = list(payload.reference_images)
        seen["owned"] = list(payload.owned_frame_images)
        out = project / "video" / "clips" / "clip_scene_0001_0001.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return SimpleNamespace(video_path=out)

    report = await execute_packages(project, generate=generate, kinds=["clip"], scope="short-film")
    assert report.rendered
    assert state_still in seen["refs"]
    assert extra in seen["owned"]


def _text_only_v2_clip() -> dict:
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_scene_0001_text_only",
        "clip_id": "clip_scene_0001_text_only",
        "frames": [
            {"frame_id": "frame_scene_0001_0001", "role": "opening_anchor", "order": 1}
        ],
        "frames_consumed": ["frame_scene_0001_0001"],
        "opening_anchor_context": {
            "frame_id": "frame_scene_0001_0001",
            "role": "opening_anchor",
            "authored_frame": {
                "composition": "A florist opens the shop in soft morning light.",
                "shot": "wide",
            },
        },
        "duration_s": 4,
        "voices": [],
        "acting": {"dialogue": []},
        "motion": {"direction": "The door opens and orchids stir in the breeze.", "timeline": []},
        "extension": {"budget_s": 0, "dialogue": [], "motion_direction": None, "timeline": None},
        "references": {"required": [], "optional": []},
        "provider_ready": True,
    }


def _stage_text_only_clip_project(tmp_path: Path) -> tuple[Path, str]:
    """A short-film handoff with one v2 clip whose opening still is on disk."""
    project = _project_with_handoff(tmp_path, _manifest(_text_only_v2_clip()))
    opening = project / "frames" / "composed" / "frame_scene_0001_0001.png"
    opening.parent.mkdir(parents=True, exist_ok=True)
    opening.write_bytes(b"opening")
    state = empty_state()
    stamp_package_execution(
        state,
        "frame_scene_0001_0001",
        package_id="frame_scene_0001_0001",
        package_kind="frame",
        input_package_hash="x",
        status="complete",
        artifact=opening.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    revision = PackageRegistry.load(project, scope="short-film").authoring_revision
    return project, revision


@pytest.mark.asyncio
async def test_video_v2_requires_the_opening_frame_as_image1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    project, revision = _stage_text_only_clip_project(tmp_path)
    opening = project / "frames" / "composed" / "frame_scene_0001_0001.png"
    seen: dict[str, object] = {}

    async def generate(name: str, payload: object) -> object:
        seen["name"] = name
        seen["frame"] = payload.frame_image_path
        seen["refs"] = list(payload.reference_images)
        seen["owned"] = list(payload.owned_frame_images)
        seen["prompt"] = payload.motion_prompt
        out = project / "provider-stage" / "clip.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return SimpleNamespace(video_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["clip"],
        scope="short-film",
        expected_authoring_revision=revision,
        current_authoring_revision=revision,
    )

    assert report.rendered
    assert seen["name"] == "video_clip"
    assert seen["frame"] == opening
    assert seen["refs"] == []
    assert seen["owned"] == []
    assert "The door opens and orchids stir in the breeze." in str(seen["prompt"])
    assert "A florist opens the shop in soft morning light." not in str(seen["prompt"])
    assert "frames[0] -> image1" not in str(seen["prompt"])


@pytest.mark.asyncio
async def test_clip_execution_emits_a_content_free_activity_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The worker only learns what a job is doing from ``[ACTIVITY]`` lines on
    stdout.  Clip renders emitted none, so a 13-minute video_generation job
    carried a null currentActivity and Studio read "waiting to start"."""
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    project, revision = _stage_text_only_clip_project(tmp_path)

    async def generate(name: str, payload: object) -> object:
        out = project / "provider-stage" / "clip.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return SimpleNamespace(video_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["clip"],
        scope="short-film",
        expected_authoring_revision=revision,
        current_authoring_revision=revision,
    )

    assert report.rendered
    markers = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("[ACTIVITY]")
    ]
    assert markers == [
        "[ACTIVITY] kind=clip id=clip_scene_0001_text_only action=render done=0 total=1"
    ]
    # Ids and counts only -- authored motion text never rides the marker.
    assert "orchids" not in markers[0]


def test_v2_ordered_frame_paths_refuse_a_missing_declared_still(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.execute import _v2_ordered_frame_paths

    opening = tmp_path / "frames" / "composed" / "frame_001.png"
    opening.parent.mkdir(parents=True)
    opening.write_bytes(b"open")
    item = SimpleNamespace(
        identity="clip_0001",
        package={
            "frames": [
                {"frame_id": "frame_001", "role": "opening_anchor"},
                {"frame_id": "frame_002", "role": "terminal_anchor"},
            ]
        },
        bindings=SimpleNamespace(
            items=[
                {
                    "role": "frame",
                    "frame_id": "frame_001",
                    "path": opening.relative_to(tmp_path).as_posix(),
                }
            ]
        ),
    )

    with pytest.raises(RuntimeError, match="missing resolved stills: \\['frame_002'\\]"):
        _v2_ordered_frame_paths(tmp_path, item)


def test_stale_when_package_hash_changes(tmp_path: Path) -> None:
    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE))
    still = project / "cast" / "composites" / "cast_ren_ref.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"old")
    state = empty_state()
    stamp_package_execution(
        state,
        "pkg_cast_ren",
        package_id="pkg_cast_ren",
        package_kind="cast_base",
        input_package_hash="outdated",
        status="complete",
        artifact=still.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    registry = PackageRegistry.load(project, scope="short-film")
    planned = plan_packages(project, registry, kinds={"cast_base"})
    assert planned[0].readiness == "stale"


def test_pre_package_complete_artifact_is_not_rebilled_when_bindings_are_absent(
    tmp_path: Path,
) -> None:
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    still = project / "frames" / "composed" / "frame_scene_0001_0001.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"historical-frame")
    state = empty_state()
    state["artifacts"]["frame_scene_0001_0001"] = {
        "status": "complete",
        "kind": "image",
        "image_artifact_id": still.relative_to(project).as_posix(),
    }
    save_production_state(project, state)

    planned = plan_packages(
        project,
        PackageRegistry.load(project, scope="short-film"),
        kinds={"frame"},
    )

    assert planned[0].bindings.complete is False
    assert planned[0].readiness == "complete"


def test_package_spend_keeps_blocked_retry_target_out_of_authorization(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages.spend import package_spend_census

    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    census = package_spend_census(project, kinds={"frame"})

    assert census.authored == 1
    assert census.payable == ()


def test_package_spend_prices_explicit_retry_of_complete_artifact(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages.spend import package_spend_census

    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    still = project / "frames" / "composed" / "frame_scene_0001_0001.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"prior-provider-output")
    state = empty_state()
    state["artifacts"]["frame_scene_0001_0001"] = {
        "status": "complete",
        "kind": "image",
        "image_artifact_id": still.relative_to(project).as_posix(),
    }
    save_production_state(project, state)

    unscoped = package_spend_census(project, kinds={"frame"})
    retry = package_spend_census(
        project,
        kinds={"frame"},
        only=("frame_scene_0001_0001",),
    )

    assert unscoped.payable == ()
    assert [(row["kind"], row["id"]) for row in retry.payable] == [
        ("frame", "frame_scene_0001_0001")
    ]


def test_stage_spend_classifier_does_not_reprice_blocked_package_from_graph(
    tmp_path: Path,
) -> None:
    from pipeline.ensemble.spend import SKIP, classify_stage_spend

    project = _project_with_handoff(
        tmp_path,
        _manifest(FRAME),
        scope="feature-length",
    )
    graph = project / "story_atom" / "handoff" / "graph" / "project_graph.json"
    graph.write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "frame_scene_0001_0001", "fields": {"composition": "Ren"}},
                    {
                        "cid": "image_frame_scene_0001_0001",
                        "fields": {
                            "of": "frame_scene_0001_0001",
                            "prompt": "Ren over the ledger",
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"projectScope": "film", "projectScopes": ["film"]}),
        encoding="utf-8",
    )

    verdict = classify_stage_spend(None, "frames", project_dir=project)

    assert verdict.verdict == SKIP
    assert verdict.source == "storyatom.packages"
    assert verdict.reason == "no authored frames package is currently executable"


def test_package_spend_scopes_retry_to_ready_target(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.spend import package_spend_items

    ready = FRAME | {
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        }
    }
    second = ready | {"sequence": 2, "frame_id": "frame_scene_0001_0002"}
    project = _project_with_handoff(tmp_path, _manifest(ready, second))

    items = package_spend_items(
        project,
        kinds={"frame"},
        only=("frame_scene_0001_0002",),
    )

    assert [(item["kind"], item["id"]) for item in items] == [
        ("frame", "frame_scene_0001_0002")
    ]


def test_package_spend_alias_includes_ready_parent_for_blocked_cast_state(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages.spend import package_spend_census

    project = _project_with_handoff(
        tmp_path,
        _manifest(CAST_BASE, CAST_AGE, CAST_STATE),
    )

    census = package_spend_census(
        project,
        kinds={"cast_base", "cast_variant"},
        only=("state_ren_oilskin",),
    )

    assert census.authored == 3
    assert [row["id"] for row in census.payable] == ["pkg_cast_ren"]


def test_package_recovery_reports_only_missing_media_dependencies(tmp_path: Path) -> None:
    from pipeline.media.items import paid_stage_scopes_for_job
    from pipeline.storyatom.packages.planner import package_missing_reference_ids

    project = _project_with_handoff(tmp_path, _manifest(FRAME))

    missing = package_missing_reference_ids(
        project,
        kinds={"frame"},
        only=("frame_scene_0001_0001",),
    )

    assert set(missing) == {
        "state_ren_oilskin",
        "prop_ledger",
        "subloc_counting_house",
    }
    assert paid_stage_scopes_for_job(
        project,
        "frame_generation",
        only=("frame_scene_0001_0001",),
    ) == (
        ("references", missing),
        ("frames", ("frame_scene_0001_0001",)),
    )


@pytest.mark.asyncio
async def test_package_frame_retry_repairs_only_missing_references_first(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, MediaRenderReport

    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project
    calls: list[tuple[str, tuple[str, ...] | None]] = []

    async def recover_references(*, dirty_only=False, only=None):
        calls.append(("references", tuple(only) if only is not None else None))
        return MediaRenderReport(operation="reference_build")

    async def render_packages(operation, kinds, *, force=False, only=None):
        calls.append((operation, tuple(only) if only is not None else None))
        return MediaRenderReport(operation=operation)

    monkeypatch.setattr(runtime, "render_references", recover_references)
    monkeypatch.setattr(runtime, "_render_packages", render_packages)

    await runtime.render_frames(only=("frame_scene_0001_0001",))

    assert calls == [
        (
            "references",
            (
                "state_ren_oilskin",
                "prop_ledger",
                "subloc_counting_house",
            ),
        ),
        ("frame_generation", ("frame_scene_0001_0001",)),
    ]


def test_clip_retry_prices_only_its_missing_frame_dependency_chain(tmp_path: Path) -> None:
    from pipeline.media.items import paid_stage_scopes_for_job
    from pipeline.storyatom.packages.planner import (
        package_missing_frame_ids,
        package_missing_reference_ids,
    )

    second = FRAME | {"sequence": 2, "frame_id": "frame_scene_0001_0002"}
    project = _project_with_handoff(tmp_path, _manifest(FRAME, second, CLIP))
    frames = package_missing_frame_ids(
        project,
        kinds={"clip"},
        only=("clip_scene_0001_0001",),
    )
    references = package_missing_reference_ids(
        project,
        kinds={"frame"},
        only=frames,
    )

    assert frames == ("frame_scene_0001_0001", "frame_scene_0001_0002")
    assert paid_stage_scopes_for_job(
        project,
        "video_generation",
        only=("clip_scene_0001_0001",),
    ) == (
        ("references", references),
        ("frames", frames),
        ("clips", ("clip_scene_0001_0001",)),
    )


def test_clip_retry_matches_the_recovery_frame_cid_alias(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.planner import package_missing_frame_ids

    second = FRAME | {"sequence": 2, "frame_id": "frame_scene_0001_0002"}
    project = _project_with_handoff(tmp_path, _manifest(FRAME, second, CLIP))

    assert package_missing_frame_ids(
        project,
        kinds={"clip"},
        only=("frame_scene_0001_0001",),
    ) == ("frame_scene_0001_0001", "frame_scene_0001_0002")


def test_mixed_video_retry_does_not_price_the_unrelated_primary_lane(
    tmp_path: Path,
) -> None:
    from pipeline.media.items import paid_stage_scopes_for_job

    second = FRAME | {"sequence": 2, "frame_id": "frame_scene_0001_0002"}
    project = _project_with_handoff(
        tmp_path,
        _manifest(FRAME, second, CLIP, PAGE),
        scope="feature-length",
    )
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"projectScope": "film", "projectScopes": ["film", "comic"]}),
        encoding="utf-8",
    )

    clip_scopes = paid_stage_scopes_for_job(
        project,
        "video_generation",
        only=("clip_scene_0001_0001",),
    )
    page_scopes = paid_stage_scopes_for_job(
        project,
        "video_generation",
        only=("page_0001",),
    )

    assert ("clips", ("clip_scene_0001_0001",)) in clip_scopes
    assert all(stage != "pages" for stage, _only in clip_scopes)
    assert ("pages", ("page_0001",)) in page_scopes
    assert all(stage != "clips" for stage, _only in page_scopes)


@pytest.mark.asyncio
async def test_package_clip_retry_repairs_only_consumed_frames_first(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, MediaRenderReport

    second = FRAME | {"sequence": 2, "frame_id": "frame_scene_0001_0002"}
    project = _project_with_handoff(tmp_path, _manifest(FRAME, second, CLIP))
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project
    calls: list[tuple[str, tuple[str, ...] | None]] = []

    async def recover_frames(*, dirty_only=False, only=None):
        calls.append(("frames", tuple(only) if only is not None else None))
        return MediaRenderReport(operation="frame_generation")

    async def render_packages(operation, kinds, *, force=False, only=None):
        calls.append((operation, tuple(only) if only is not None else None))
        return MediaRenderReport(operation=operation)

    monkeypatch.setattr(runtime, "render_frames", recover_frames)
    monkeypatch.setattr(runtime, "_render_packages", render_packages)

    await runtime.render_clips(only=("clip_scene_0001_0001",))

    assert calls == [
        ("frames", ("frame_scene_0001_0001", "frame_scene_0001_0002")),
        ("video_generation", ("clip_scene_0001_0001",)),
    ]


@pytest.mark.asyncio
async def test_blocked_package_report_is_not_a_false_success(tmp_path: Path) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project

    report = await runtime._render_packages("frame_generation", ["frame"])

    assert report is not None
    assert report.complete is False
    assert report.expected == ["frame_scene_0001_0001"]
    assert report.failures == ["frame_scene_0001_0001"]
    assert "waiting_for_reference" in report.item_errors["frame_scene_0001_0001"]


@pytest.mark.asyncio
async def test_waiting_sibling_does_not_fail_ready_package(
    tmp_path: Path, monkeypatch
) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
    from pipeline.storyatom.packages.execute import ExecutionReport

    ready_frame = {
        **FRAME,
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        },
    }
    waiting_frame = {
        **FRAME,
        "sequence": 2,
        "frame_id": "frame_scene_0001_0002",
    }
    project = _project_with_handoff(tmp_path, _manifest(ready_frame, waiting_frame))
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project
    runtime._check_spend = lambda *_args, **_kwargs: None

    async def fake_execute(*_args, **_kwargs):
        return ExecutionReport(
            rendered=["frames/composed/ready.png"],
            completed=["frame_scene_0001_0001"],
        )

    monkeypatch.setattr(
        "pipeline.storyatom.packages.execute.execute_packages",
        fake_execute,
    )

    report = await runtime._render_packages("frame_generation", ["frame"])

    assert report is not None
    assert report.complete is True
    assert report.job_ok is True
    assert report.expected == ["frame_scene_0001_0001"]
    assert "frame_scene_0001_0002" in report.skipped
    assert "frame_scene_0001_0002" in report.deferred
    assert "frame_scene_0001_0002" not in report.failures


def test_adapter_no_longer_lists_pre_handoff_waves_only() -> None:
    from pipeline.storyatom.adapter import STAGE1_WAVES

    # Ends at 3.5, not 4: the outline reads the source and stops before anything
    # is cut, so the operator approves the story before the scene list exists.
    assert STAGE1_WAVES == (
        "1",
        "2",
        "2.2",
        "2.5",
        "2.7",
        "3",
        "3.2",
        "3.4",
        "3.5",
    )


def test_package_spend_lists_ready_cast_items(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.spend import package_spend_items

    project = _project_with_handoff(tmp_path, _manifest(CAST_BASE, CAST_AGE, CAST_STATE))
    items = package_spend_items(project, kinds={"cast_base", "cast_variant"})
    ids = {row["id"] for row in items}
    assert "pkg_cast_ren" in ids


def test_package_export_entries_use_production_state(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.export import package_export_entries

    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    still = project / "frames" / "composed" / "frame.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"img")
    state = empty_state()
    stamp_package_execution(
        state,
        "frame_scene_0001_0001",
        package_id="frame_scene_0001_0001",
        package_kind="frame",
        input_package_hash="x",
        status="complete",
        artifact=still.relative_to(project).as_posix(),
    )
    save_production_state(project, state)
    entries = package_export_entries(project, kinds={"frame"})
    assert entries
    assert entries[0].source_rel.endswith("frame.png")


def test_runner_stage1_does_not_require_v5_file(tmp_path: Path) -> None:
    from pipeline.ensemble.runner import EnsemblePipeline
    from pipeline.storyatom.testing import FixtureStoryAtomEngine

    project = tmp_path / "proj"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "pitch.md").write_text("A knock at the blue door.", encoding="utf-8")
    (source / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectName": "Blue",
                "projectId": "blue",
                "projectScope": "film",
                "storyEngine": "storyatom",
                "sourceFiles": ["source_files/pitch.md"],
            }
        ),
        encoding="utf-8",
    )
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()
    from pipeline.storyatom.authored import load_authored

    authored = load_authored(project)
    assert authored.get("cast_")
    # The outline authors the world and stops: the cut runs in stage 3, once the
    # reference images are approved. A scene here would mean phase 1 had spent
    # the cut before the operator ever saw the story it was cut from.
    assert authored.get("scene_") == []
    assert 1 in pipeline.completed_phases


def test_cast_binding_falls_back_to_parent_still_when_state_is_deferred(tmp_path: Path) -> None:
    """A frame bound to an unrendered cast state renders from the identity it has.

    The references gate defers a ``provider_ready: false`` state variant
    (docs/Architecture/PIPELINE_RELIABILITY.md rule 6); the frame that bound it
    must not then wait forever on ``waiting_for_reference``. Fall back to the
    age still, then the cast base, and say so on the pointer.
    """
    project = _project_with_handoff(tmp_path, _manifest(FRAME))
    base = project / "cast" / "primary" / "cast_ren.png"
    base.parent.mkdir(parents=True)
    base.write_bytes(b"ren-base")
    state = empty_state()
    stamp_package_execution(
        state,
        "cast_ren",
        package_id="pkg_cast_ren",
        package_kind="cast_base",
        input_package_hash="abc",
        artifact=base.relative_to(project).as_posix(),
        status="complete",
    )

    resolved = resolve_bindings(project, FRAME, state=state)
    cast = next(row for row in resolved.items if row["role"] == "cast")
    assert cast["exists"] is True
    assert cast["path"].endswith("cast_ren.png")
    assert cast["fallback"] == "parent"
    assert cast["requested_cid"] == "state_ren_oilskin"
    assert not any(row["role"] == "cast" for row in resolved.missing)

    # The exact state still wins once it exists, and the binding hash moves
    # with it so the frame is re-planned against the specific reference.
    fallback_digest = resolved.digest
    still = project / "cast" / "variants" / "state_ren_oilskin.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"ren-oilskin")
    stamp_package_execution(
        state,
        "state_ren_oilskin",
        package_id="pkg_cast_ren_state_ren_oilskin",
        package_kind="cast_variant",
        input_package_hash="abc",
        artifact=still.relative_to(project).as_posix(),
        status="complete",
    )
    exact = resolve_bindings(project, FRAME, state=state)
    cast = next(row for row in exact.items if row["role"] == "cast")
    assert cast["path"].endswith("state_ren_oilskin.png")
    assert "fallback" not in cast
    assert exact.digest != fallback_digest


def test_deferrable_variant_placeholder_requires_a_parent_and_a_variant_kind() -> None:
    from types import SimpleNamespace

    from pipeline.storyatom.packages.planner import deferrable_variant_placeholder

    def item(identity: str, package: dict, readiness: str = "waiting_for_story_atom"):
        return SimpleNamespace(
            identity=identity,
            readiness=readiness,
            reason="package is not provider_ready",
            package=package,
            why=lambda: f"{identity}: {readiness} (package is not provider_ready)",
        )

    variant = {
        "package_kind": "cast_variant",
        "parent_package_id": "pkg_cast_ren",
        "provider_ready": False,
    }
    assert deferrable_variant_placeholder(item("pkg_cast_ren_state_x", variant)) is True
    assert (
        deferrable_variant_placeholder(
            item("pkg_prop_x_mode_y", {"package_kind": "prop_variant", "parent_package_id": "pkg_prop_x"})
        )
        is True
    )
    # A base identity is never deferrable: nothing downstream can stand in for it.
    assert (
        deferrable_variant_placeholder(item("pkg_cast_ren", {"package_kind": "cast_base"})) is False
    )
    # A variant without a declared parent has nothing to fall back to.
    assert (
        deferrable_variant_placeholder(
            item("pkg_cast_ren_state_x", {"package_kind": "cast_variant"})
        )
        is False
    )
    # A ready variant is simply ready.
    assert (
        deferrable_variant_placeholder(
            item("pkg_cast_ren_state_x", variant, readiness="ready_for_generation")
        )
        is False
    )
    # The named-room placeholder keeps its own recovery path.
    assert (
        deferrable_variant_placeholder(
            item(
                "pkg_subloc_room",
                {"package_kind": "location_variant", "parent_package_id": "pkg_loc_house"},
            )
        )
        is False
    )


@pytest.mark.asyncio
async def test_a_line_the_pictures_carry_is_spoken_even_when_the_package_forgot_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The chronicle owns the words; a package with empty acting rows must not silence them."""
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    project, revision = _stage_text_only_clip_project(tmp_path)
    graph_dir = project / "story_atom" / "handoff" / "graph"
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "cast_ren", "type": "cast", "fields": {"cid": "cast_ren", "name": "Ren"}},
                    {"cid": "dlg_0001", "type": "dlg", "fields": {"cid": "dlg_0001", "speaker": "cast_ren", "line": "Stay.", "mode": "quoted"}},
                    {
                        "cid": "spk_dlg_0001_0001",
                        "type": "speech_tag",
                        "fields": {"parent": "dlg_0001", "speaker": "cast_ren", "text": "Stay.", "chunk_index": 1, "chunk_count": 1},
                    },
                    {
                        "cid": "frame_scene_0001_0001",
                        "type": "frame",
                        "fields": {"cid": "frame_scene_0001_0001", "container_id": "scene_0001", "dialogue": ["spk_dlg_0001_0001"]},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    seen: dict[str, object] = {}

    async def generate(name: str, payload: object) -> object:
        seen["dialogue"] = payload.dialogue_text
        out = project / "provider-stage" / "clip.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return SimpleNamespace(video_path=out)

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["clip"],
        scope="short-film",
        expected_authoring_revision=revision,
        current_authoring_revision=revision,
    )

    assert report.rendered
    assert seen["dialogue"] == 'Ren: "Stay."'


@pytest.mark.asyncio
async def test_a_continued_frame_leads_its_prompt_with_the_edit(tmp_path: Path) -> None:
    """The renderer is changing the picture it is given; the first words say what to change."""
    project = _project_with_handoff(tmp_path, _manifest(_continuation_frame()))
    _stage_frame_project(project, prior_on_disk=True)
    seen: dict[str, object] = {}

    async def generate(_name: str, payload: object) -> object:
        seen["prompt"] = payload.prompt
        out = project / "frames" / "composed" / "frame_scene_0001_0002.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"frame")
        return SimpleNamespace(image_path=out)

    report = await execute_packages(project, generate=generate, kinds=["frame"], scope="short-film")
    assert not report.failed
    prompt = str(seen["prompt"])
    assert prompt.startswith("edit image: Ren now looks up from the ledger. Edit the provided previous frame image (frame_scene_0001_0001); 90% of the picture stays as it is.")
    assert "Ren over the ledger." in prompt


@pytest.mark.asyncio
async def test_a_missing_still_walks_the_reuse_chain_to_the_closest_rendered_one(tmp_path: Path) -> None:
    """frame 3 -> frame 2 (never rendered) -> frame 1 (on disk): frame 1 is the base."""
    second = _continuation_frame()  # frame 2 continues frame 1
    third = dict(FRAME)
    third["frame_id"] = "frame_scene_0001_0003"
    third["sequence"] = 3
    third["reference_bindings"] = {
        **FRAME["reference_bindings"],
        "reuse": {"of": "frame_scene_0001_0002", "same": 70, "difference": "Ren closes the ledger."},
    }
    project = _project_with_handoff(tmp_path, _manifest(second, third))
    prior = _stage_frame_project(project, prior_on_disk=True)
    seen: dict[str, object] = {}

    async def generate(_name: str, payload: object) -> object:
        if payload.frame_id == "frame_scene_0001_0002":
            raise RuntimeError("provider refused frame 2")
        seen["sequential"] = list(payload.sequential_reference_images)
        seen["prompt"] = payload.prompt
        out = project / "frames" / "composed" / f"{payload.frame_id}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"frame")
        return SimpleNamespace(image_path=out)

    report = await execute_packages(project, generate=generate, kinds=["frame"], scope="short-film")
    assert seen["sequential"] == [prior]
    assert str(seen["prompt"]).startswith("edit image: Ren closes the ledger. Edit the provided previous frame image (frame_scene_0001_0001)")
    state = load_production_state(project)
    continuation = state["artifacts"]["frame_scene_0001_0003"]["sequential_continuation"]
    assert continuation["chain"] == ["frame_scene_0001_0002", "frame_scene_0001_0001"]
    assert continuation["shipped"] == [prior.name]
