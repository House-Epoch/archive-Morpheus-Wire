from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from media.image_tagger import _load_tag_manifest, tag_image
from pipeline.storyatom.packages.execute import execute_planned_item
from pipeline.storyatom.packages.planner import PlannedItem
from pipeline.storyatom.packages.registry import LANE_STORYATOM_PACKAGE
from pipeline.storyatom.packages.resolver import ResolvedBindings, resolve_bindings
from pipeline.storyatom.production_state import empty_state, stamp_artifact


def _item(package: dict, *, bindings: list[dict] | None = None) -> PlannedItem:
    return PlannedItem(
        identity=package["package_id"], kind=package["package_kind"],
        package=package, package_hash="sha256:package", provider_ready=True,
        readiness="ready_for_generation", reason="ready",
        bindings=ResolvedBindings(items=list(bindings or []), digest="sha256:bindings"),
        authoring_revision="sha256:authored", current_authoring_revision="sha256:authored",
        execution_lane=LANE_STORYATOM_PACKAGE,
    )


def _png(path: Path, color: tuple[int, int, int] = (42, 84, 126)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 480), color).save(path, "PNG")
    return path


def test_image_tagger_success_output_is_windows_console_safe(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    upload = _png(tmp_path / "uploads" / "mei.png")

    assert tag_image(upload, "Mei", tmp_path, force=True)

    output = capsys.readouterr().out
    output.encode("cp1252", errors="strict")
    assert " -> \"Mei\"" in output
    assert _load_tag_manifest(tmp_path)["uploads/mei.png"]["label"] == "Mei"


@pytest.mark.asyncio
async def test_package_native_generated_cast_reference_keeps_identity_tag(
    tmp_path: Path,
) -> None:
    package = {
        "package_kind": "cast_base",
        "package_id": "pkg_cast_mei",
        "cast_id": "cast_mei",
        "entity_id": "cast_mei",
        "entity_kind": "cast",
        "name": "Mei",
        "source_mode": "generated",
        "reference_contract_type": "gen_reference",
        "primary_age_id": "age_mei_adult",
        "description": "Exact authored identity.",
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }

    async def generate(_name: str, _payload: object) -> object:
        return SimpleNamespace(image_path=_png(tmp_path / "provider.png"))

    state = empty_state()
    rel = await execute_planned_item(
        tmp_path, _item(package), generate=generate, state=state
    )

    canonical = tmp_path / rel
    manifest = _load_tag_manifest(tmp_path)
    assert rel in manifest
    assert manifest[rel]["label"] == "Mei"
    artifact = state["artifacts"]["pkg_cast_mei"]
    assert artifact["visible_label"] == "Mei"
    assert artifact["image_tagged"] is True
    assert artifact["artifact_content_hash"]
    assert canonical.is_file()


@pytest.mark.asyncio
async def test_package_native_supplied_reference_inherits_upload_tag_without_double_stamp(
    tmp_path: Path,
) -> None:
    upload = _png(tmp_path / "uploads" / "mei.png")
    assert tag_image(upload, "Mei", tmp_path, force=True)
    tagged_bytes = upload.read_bytes()
    package = {
        "package_kind": "cast_base",
        "package_id": "pkg_cast_mei",
        "cast_id": "cast_mei",
        "entity_id": "cast_mei",
        "entity_kind": "cast",
        "name": "Mei",
        "source_mode": "supplied",
        "reference_contract_type": "supplied_reference",
        "primary_age_id": "age_mei_adult",
        "reference_assets": ["uploads/mei.png"],
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }

    async def generate(_name: str, _payload: object) -> object:
        raise AssertionError("supplied base must not call provider")

    state = empty_state()
    rel = await execute_planned_item(
        tmp_path,
        _item(package, bindings=[{
            "role": "supplied_root",
            "path": "uploads/mei.png",
            "exists": True,
            "binding_required": True,
        }]),
        generate=generate,
        state=state,
    )

    canonical = tmp_path / rel
    assert canonical.read_bytes() == tagged_bytes
    assert rel in _load_tag_manifest(tmp_path)
    assert state["artifacts"]["pkg_cast_mei"]["image_tagged"] is True


@pytest.mark.asyncio
async def test_generated_cast_description_parent_chain_and_frame_reference_are_exact(tmp_path: Path) -> None:
    description = (
        "White left eye; dark green right eye; three diagonal scars; silver waist-length braid; "
        "prosthetic right forearm; unusually tall narrow build."
    )
    base = {
        "package_kind": "cast_base", "package_id": "pkg_cast_lyra", "cast_id": "cast_lyra",
        "entity_id": "cast_lyra", "entity_kind": "cast", "source_mode": "generated",
        "reference_contract_type": "gen_reference", "primary_age_id": "age_lyra_adult",
        "description": description, "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    captured: list[object] = []

    async def generate(_name: str, payload: object) -> object:
        captured.append(payload)
        output = tmp_path / f"provider-{len(captured)}.png"
        output.write_bytes(b"image")
        return SimpleNamespace(image_path=output, provider="fixture", request_id=f"req-{len(captured)}")

    state = empty_state()
    base_rel = await execute_planned_item(tmp_path, _item(base), generate=generate, state=state)
    assert description in captured[0].prompt
    assert "genotype:" not in captured[0].prompt
    assert state["artifacts"]["pkg_cast_lyra"]["exact_provider_prompt"] == captured[0].prompt

    state_package = {
        "package_kind": "cast_variant", "package_id": "pkg_cast_lyra_state_ceremony",
        "cast_id": "cast_lyra", "parent_package_id": "pkg_cast_lyra",
        "variant_kind": "state", "target_age_id": "age_lyra_adult",
        "target_state_id": "state_lyra_ceremony",
        "delta": {"wardrobe": "red ceremonial coat", "condition": "black gloves; gold collar"},
        "provider_ready": True,
    }
    state_rel = await execute_planned_item(
        tmp_path, _item(state_package, bindings=[{
            "role": "parent", "parent_package_id": "pkg_cast_lyra", "path": base_rel,
            "exists": True, "binding_required": True,
        }]), generate=generate, state=state,
    )
    assert captured[1].base_image == tmp_path / base_rel
    assert "red ceremonial coat" in captured[1].prompt

    frame = {
        "package_kind": "frame", "package_id": "frame_1", "frame_id": "frame_1",
        "prompt": "Medium shot: Lyra lifts the orchid.", "provider_ready": True,
    }
    await execute_planned_item(
        tmp_path, _item(frame, bindings=[{
            "role": "cast", "cast_id": "cast_lyra", "age_id": "age_lyra_adult",
            "state_id": "state_lyra_ceremony", "path": state_rel,
            "exists": True, "binding_required": True,
        }]), generate=generate, state=state,
    )
    assert captured[2].reference_images == [tmp_path / state_rel]


@pytest.mark.asyncio
async def test_supplied_cast_materializes_canonical_without_base_provider_call(tmp_path: Path) -> None:
    upload = tmp_path / "uploads" / "lyra.png"
    upload.parent.mkdir(parents=True); upload.write_bytes(b"supplied")
    package = {
        "package_kind": "cast_base", "package_id": "pkg_cast_lyra", "cast_id": "cast_lyra",
        "entity_id": "cast_lyra", "entity_kind": "cast", "source_mode": "supplied",
        "reference_contract_type": "supplied_reference", "primary_age_id": "age_lyra_adult",
        "description": "Inspector-only authored alternative.", "reference_assets": ["uploads/lyra.png"],
        "provider_ready": True, "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called; called = True
        raise AssertionError("supplied base must not call provider")

    state = empty_state()
    rel = await execute_planned_item(tmp_path, _item(package, bindings=[{
        "role": "supplied_root", "path": "uploads/lyra.png", "exists": True,
        "binding_required": True,
    }]), generate=generate, state=state)
    assert not called
    assert rel == "cast/composites/cast_lyra_ref.png"
    assert (tmp_path / rel).read_bytes() == b"supplied"
    assert state["artifacts"]["pkg_cast_lyra"]["source_asset_id"] == "uploads/lyra.png"


@pytest.mark.asyncio
async def test_canonical_ui_upload_binding_stays_current_after_materialization(
    tmp_path: Path,
) -> None:
    canonical_rel = "cast/composites/cast_mei_ref.png"
    upload = _png(tmp_path / canonical_rel)
    assert tag_image(upload, "Mei", tmp_path, force=True)
    package = {
        "package_kind": "cast_base",
        "package_id": "pkg_cast_mei",
        "cast_id": "cast_mei",
        "entity_id": "cast_mei",
        "entity_kind": "cast",
        "name": "Mei",
        "source_mode": "supplied",
        "reference_contract_type": "supplied_reference",
        "primary_age_id": "age_mei_adult",
        "reference_assets": [canonical_rel],
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    state = empty_state()
    stamp_artifact(
        state,
        "cast_mei",
        image_artifact_id=canonical_rel,
        source_asset_id=canonical_rel,
        status="user_uploaded",
        modified_by="ui_upload",
    )
    bindings = resolve_bindings(tmp_path, package, state=state)
    item = _item(package)
    item.bindings = bindings

    async def generate(_name: str, _payload: object) -> object:
        raise AssertionError("supplied base must not call provider")

    await execute_planned_item(
        tmp_path,
        item,
        generate=generate,
        state=state,
    )

    refreshed = resolve_bindings(tmp_path, package, state=state)
    assert refreshed.digest == bindings.digest
    assert state["artifacts"]["cast_mei"]["status"] == "user_uploaded"
    assert state["artifacts"]["pkg_cast_mei"]["status"] == "complete"


def test_generated_base_ignores_stale_operator_alias_provenance(tmp_path: Path) -> None:
    """A generated Story Atom contract must not adopt a UI alias as its root."""
    canonical_rel = "cast/composites/cast_mei_ref.png"
    _png(tmp_path / canonical_rel)
    package = {
        "package_kind": "cast_base",
        "package_id": "pkg_cast_mei",
        "cast_id": "cast_mei",
        "entity_id": "cast_mei",
        "entity_kind": "cast",
        "source_mode": "generated",
        "reference_contract_type": "gen_reference",
        "reference_assets": [],
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    state = empty_state()
    stamp_artifact(
        state,
        "cast_mei",
        image_artifact_id=canonical_rel,
        source_asset_id=canonical_rel,
        status="user_uploaded",
        modified_by="ui_upload",
        package_id="pkg_cast_mei",
        input_package_hash="sha256:previous-generated-package",
    )

    bindings = resolve_bindings(tmp_path, package, state=state)

    assert not [row for row in bindings.items if row.get("role") == "supplied_root"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "id_field", "entity_id", "expected_path", "aspect"),
    [
        ("prop_base", "prop_id", "prop_shears", "props/generated/prop_shears.png", "1:1"),
        ("location_base", "location_id", "loc_shop", "locations/primary/loc_shop.png", "16:9"),
    ],
)
async def test_prop_and_location_generated_bases_use_package_description(
    tmp_path: Path, kind: str, id_field: str, entity_id: str,
    expected_path: str, aspect: str,
) -> None:
    exact = f"Exact authored renderer identity for {entity_id}."
    package = {
        "package_kind": kind, "package_id": f"pkg_{entity_id}", id_field: entity_id,
        "entity_id": entity_id, "entity_kind": kind.removesuffix("_base"),
        "source_mode": "generated", "reference_contract_type": "gen_reference",
        "description": exact, "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    seen: list[object] = []

    async def generate(_name: str, payload: object) -> object:
        seen.append(payload)
        output = tmp_path / "provider.png"; output.write_bytes(b"image")
        return SimpleNamespace(image_path=output)

    rel = await execute_planned_item(
        tmp_path, _item(package), generate=generate, state=empty_state()
    )
    assert rel == expected_path
    assert exact in seen[0].prompt
    assert seen[0].aspect_ratio == aspect


@pytest.mark.asyncio
async def test_generated_prop_keeps_identity_tag_and_location_stays_unlabeled(
    tmp_path: Path,
) -> None:
    async def generate(_name: str, _payload: object) -> object:
        return SimpleNamespace(image_path=_png(tmp_path / "provider.png"))

    prop = {
        "package_kind": "prop_base",
        "package_id": "pkg_prop_shears",
        "prop_id": "prop_shears",
        "entity_id": "prop_shears",
        "entity_kind": "prop",
        "name": "Shears",
        "source_mode": "generated",
        "reference_contract_type": "gen_reference",
        "description": "Authored shears.",
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }
    location = {
        "package_kind": "location_base",
        "package_id": "pkg_loc_shop",
        "location_id": "loc_shop",
        "entity_id": "loc_shop",
        "entity_kind": "location",
        "name": "The Shop",
        "source_mode": "generated",
        "reference_contract_type": "gen_reference",
        "description": "Authored shop.",
        "provider_ready": True,
        "reference_contract": {"schema": "storyatom.reference_contract.v1"},
    }

    prop_rel = await execute_planned_item(
        tmp_path, _item(prop), generate=generate, state=empty_state()
    )
    loc_rel = await execute_planned_item(
        tmp_path, _item(location), generate=generate, state=empty_state()
    )
    manifest = _load_tag_manifest(tmp_path)
    assert prop_rel in manifest
    assert manifest[prop_rel]["label"] == "Shears"
    assert loc_rel not in manifest
