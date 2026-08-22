"""Native media executor: renders Studio media from graph-v5 with no legacy pass."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

from media.paths import prop_image_path, prop_state_grid_path
from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, run_render_operation
from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.graph.v5.models import (
    CastAgeNode,
    EntityState,
    NarrativeGraphV5,
    SubLocationNode,
)
from tests.test_ensemble_pipeline_v31 import FakeClient, _project


class _FakeHandler:
    def __init__(self, name: str) -> None:
        self.name = name

    async def __aenter__(self) -> "_FakeHandler":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def generate(self, inp):  # noqa: ANN001 - mirrors handler duck-type
        output_dir = Path(inp.output_dir)
        if self.name == "cast_image":
            # Honor explicit output_path so cast base → age → state cascade
            # lands distinct artifacts (production FrameHandler does this).
            if getattr(inp, "output_path", None):
                path = Path(inp.output_path)
            else:
                path = output_dir / "cast" / "composites" / f"{inp.cast_id}_ref.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            # Location establishing plates must request landscape 16:9; cast
            # portraits keep the default empty override (handler → 9:16).
            if "locations" in path.as_posix() and "primary" in path.as_posix():
                assert str(getattr(inp, "aspect_ratio", "") or "") == "16:9"
            # A prop's state grid is square — a grid of equal cells, shown in
            # a 1:1 Studio card. Only cast portraits ride the 9:16 default.
            if path.as_posix().startswith(output_dir.as_posix() + "/props/"):
                assert str(getattr(inp, "aspect_ratio", "") or "") == "1:1"
            path.write_bytes(b"png:" + inp.cast_id.encode() + b":" + path.name.encode())
            return SimpleNamespace(image_path=path)
        if self.name == "location_grid":
            primary = output_dir / "locations" / f"{inp.location_id}_grid.png"
            primary.parent.mkdir(parents=True, exist_ok=True)
            primary.write_bytes(b"grid")
            variants = {}
            for cell in ("north", "east", "south", "west"):
                cell_path = (
                    output_dir / "locations" / "variants" / f"{inp.location_id}_{cell}.png"
                )
                cell_path.parent.mkdir(parents=True, exist_ok=True)
                cell_path.write_bytes(b"cell:" + cell.encode())
                variants[cell] = cell_path
            rough = output_dir / "locations" / f"rough_{inp.location_id}_grid.png"
            rough.write_bytes(b"rough")
            return SimpleNamespace(
                image_path=primary, variant_paths=variants, rough_grid_path=rough
            )
        if self.name == "frame":
            path = output_dir / "frames" / "composed" / f"{inp.frame_id}_gen.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image = Image.new("RGB", (800, 400), "black")
            draw = ImageDraw.Draw(image)
            colors = ("red", "green", "blue", "yellow", "magenta", "cyan", "orange", "white")
            for index, color in enumerate(colors):
                row, column = divmod(index, 4)
                draw.rectangle(
                    (column * 200, row * 200, (column + 1) * 200 - 1, (row + 1) * 200 - 1),
                    fill=color,
                )
            image.save(path, format="PNG")
            return SimpleNamespace(image_path=path, refs_used=[str(p) for p in inp.reference_images])
        if self.name == "video_clip":
            path = output_dir / "video" / "clips" / f"{inp.frame_id}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"mp4")
            return SimpleNamespace(video_path=path, duration=inp.suggested_duration)
        raise AssertionError(f"unexpected handler {self.name}")


def _fake_factory(name: str, **_kwargs) -> _FakeHandler:
    return _FakeHandler(name)


def _built_pipeline(tmp_path: Path) -> EnsemblePipeline:
    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.run(through_phase=4, auto_approve=True, approval_actor="test")
    return pipeline


def _runtime(pipeline: EnsemblePipeline) -> EnsembleMediaRuntime:
    return EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=_fake_factory,
    )


def test_reference_render_emits_item_progress_markers(tmp_path: Path, capsys) -> None:
    pipeline = _built_pipeline(tmp_path)

    import asyncio

    report = asyncio.run(_runtime(pipeline).render_references())
    output = capsys.readouterr().out

    assert not report.failures
    assert "[SUBSTAGE] phase=4 stage=references" in output
    assert "[ACTIVITY] kind=cast" in output
    assert "[CHECKPOINT] kind=prop" in output
    assert "done=3" in output


def test_reference_render_parallelizes_independent_dependency_branches(
    tmp_path: Path,
    monkeypatch,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    cast = graph.cast[0].model_copy(
        update={
            "age_ids": ["age_mara_adult"],
            "states": [
                EntityState(state_id="state_calm", age_id="adult"),
                EntityState(state_id="state_alert", age_id="adult"),
            ],
        }
    )
    age = CastAgeNode(
        age_id="age_mara_adult",
        cast_id=cast.cast_id,
        source_age_id="adult",
        states=[
            EntityState(state_id="state_calm"),
            EntityState(state_id="state_alert"),
        ],
    )
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit"),
                EntityState(state_id="state_dim"),
            ]
        }
    )
    root = graph.locations[0]
    sublocations = [
        SubLocationNode(
            location_id="subloc_dome",
            parent_location_id=root.location_id,
            name="Dome",
        ),
        SubLocationNode(
            location_id="subloc_control",
            parent_location_id=root.location_id,
            name="Control Room",
        ),
    ]
    pipeline.graph = graph.model_copy(
        update={
            "cast": [cast],
            "ages": [age],
            "props": [prop],
            "sublocations": sublocations,
        }
    )
    pipeline._save_graph()

    events: list[tuple[str, str]] = []
    active = 0
    max_active = 0

    class _TrackedHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            nonlocal active, max_active
            if self.name == "location_grid":
                label = f"location:{inp.location_id}"
            else:
                output_path = getattr(inp, "output_path", None)
                label = (
                    f"image:{Path(output_path).stem}"
                    if output_path
                    else f"image:{inp.cast_id}_ref"
                )
            base_image = getattr(inp, "base_image", None)
            if base_image is not None:
                assert Path(base_image).is_file(), (
                    f"{label} started before parent material existed: {base_image}"
                )
            events.append(("start", label))
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.02)
            try:
                return await super().generate(inp)
            finally:
                active -= 1
                events.append(("finish", label))

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _TrackedHandler(name),
    )
    monkeypatch.setattr(runtime, "_tag_reference_image", lambda *args, **kwargs: None)
    monkeypatch.setattr(runtime, "_tag_all_reference_images", lambda: None)
    monkeypatch.setattr(runtime, "_ensure_project_cover_after_references", lambda: None)

    report = asyncio.run(runtime.render_references())

    assert not report.failures
    assert max_active >= 3

    def _before(first: tuple[str, str], second: tuple[str, str]) -> bool:
        return events.index(first) < events.index(second)

    # Three top-level lanes begin without waiting on one another.
    first_finishes = [
        event for event in events if event[0] == "finish"
    ]
    prop_grid_label = "image:" + Path(
        prop_state_grid_path(prop.prop_id, [state.state_id for state in prop.states])
    ).stem + "_incoming"
    assert all(
        _before(("start", label), first_finishes[0])
        for label in (
            "image:cast_mara_ref",
            prop_grid_label,
            "image:loc_observatory",
        )
    )
    # Siblings share a parent but not a dependency on each other.
    for left, right in (
        (
            "image:cast_mara_adult_state_calm",
            "image:cast_mara_adult_state_alert",
        ),
        ("location:subloc_dome", "location:subloc_control"),
    ):
        assert _before(("start", left), ("finish", right))
        assert _before(("start", right), ("finish", left))
    # A lone named age aliases the base. States edit that base still —
    # there is no second age-change plate to wait on.
    assert ("start", "image:cast_mara_adult_ref") not in events
    assert _before(
        ("finish", "image:cast_mara_ref"),
        ("start", "image:cast_mara_adult_state_calm"),
    )
    # A prop is exactly ONE render — the all-states grid. No hero pass, and
    # never one render per state. (It renders to a staging name and moves into
    # place only once the provider returns bytes, so the handler sees the
    # staged stem.)
    assert [
        label for kind, label in events
        if kind == "start" and label.startswith("image:prop_lantern")
    ] == [prop_grid_label]
    assert _before(
        ("finish", "image:loc_observatory"),
        ("start", "location:subloc_dome"),
    )


def test_reference_render_triggers_project_cover_generation(tmp_path: Path, monkeypatch) -> None:
    """End of reference_build must compose the project poster (549b7a19)."""
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    calls: list[dict] = []

    def _fake_generate(project_dir, *, dry_run, context, force_reference_refresh=False, force_regenerate=False):
        calls.append(
            {
                "project_dir": Path(project_dir),
                "dry_run": dry_run,
                "phase": getattr(context, "phase", None),
                "force_reference_refresh": force_reference_refresh,
                "force_regenerate": force_regenerate,
            }
        )
        reports = Path(project_dir) / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        # Valid-size stub so project_cover_is_valid would pass on a second pass.
        (reports / "project_cover.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 12000)
        (reports / "project_cover_meta.json").write_text(
            json.dumps({"generationStatus": "generated"}),
            encoding="utf-8",
        )

    monkeypatch.setattr(
        "pipeline.project_cover.generate_project_cover_art",
        _fake_generate,
    )
    monkeypatch.setattr(
        "pipeline.project_cover.ensure_project_cover_art",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("ensure should not run when generate succeeds")),
    )

    report = asyncio.run(_runtime(pipeline).render_references())

    assert not report.failures
    assert len(calls) == 1
    assert calls[0]["project_dir"] == pipeline.project_dir
    assert calls[0]["dry_run"] is False
    assert calls[0]["phase"] == "phase_2_references"
    assert (pipeline.project_dir / "reports" / "project_cover.png").exists()


def test_package_native_references_still_launch_cover(tmp_path: Path, monkeypatch) -> None:
    """Generation-package projects used to return before the poster hook."""
    from pipeline.ensemble.media_runtime import MediaRenderReport

    pipeline = _built_pipeline(tmp_path)
    runtime = _runtime(pipeline)
    launched: list[str] = []

    async def _packaged(*_args, **_kwargs):
        return MediaRenderReport(operation="reference_build")

    monkeypatch.setattr(runtime, "_render_packages", _packaged)
    monkeypatch.setattr(
        runtime,
        "_ensure_project_cover_after_references",
        lambda: launched.append("cover"),
    )

    report = asyncio.run(runtime.render_references())

    assert report.operation == "reference_build"
    assert launched == ["cover"]


def test_package_native_clips_still_launch_cover(tmp_path: Path, monkeypatch) -> None:
    from pipeline.ensemble.media_runtime import MediaRenderReport

    pipeline = _built_pipeline(tmp_path)
    runtime = _runtime(pipeline)
    launched: list[str] = []

    async def _packaged(*_args, **_kwargs):
        return MediaRenderReport(operation="video_generation")

    async def _no_recover(*_args, **_kwargs):
        return None

    monkeypatch.setattr(runtime, "_recover_package_dependencies", _no_recover)
    monkeypatch.setattr(runtime, "_render_packages", _packaged)
    monkeypatch.setattr(
        runtime,
        "_ensure_project_cover_after_references",
        lambda: launched.append("cover"),
    )

    report = asyncio.run(runtime.render_clips())

    assert report.operation == "video_generation"
    assert launched == ["cover"]


def test_reference_render_fills_v5_artifact_fields(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    report = asyncio.run(_runtime(pipeline).render_references())

    assert not report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = graph.cast[0]
    # Cast base always stamped; wardrobe states may also attach a variant plate
    # (cascade: cast base → age → state).
    assert "cast/composites/cast_mara_ref.png" in cast.states[0].reference_artifact_ids
    assert (pipeline.project_dir / "cast/composites/cast_mara_ref.png").exists()
    prop = graph.props[0]
    # A prop's one final image is the all-states grid; every state binds to it
    # and no separate hero is generated.
    prop_grid_rel = prop_state_grid_path(
        prop.prop_id, [state.state_id for state in prop.states]
    )
    assert prop.states[0].reference_artifact_ids == [prop_grid_rel]
    assert (pipeline.project_dir / prop_grid_rel).exists()
    assert not (pipeline.project_dir / "props/generated/prop_lantern.png").exists()
    location = graph.locations[0]
    # Northstar location_reference_handler: a MAIN location's deliverable is
    # exactly one 16:9 establishing base plate. The 21:9 / 2x3 tour grids belong
    # to its sublocations, which the Story Atom graph always provides, so a root
    # renders no grid of its own -- that cost a grid plus six crops per root and
    # put a 2x3 on the main card identical to the ones stacked beneath it.
    assert location.uploaded_base_identity == "locations/primary/loc_observatory.png"
    assert (pipeline.project_dir / location.uploaded_base_identity).exists()
    # Assert the exact contents, not absence-of-one-name: `not in` would still
    # pass if some OTHER grid artifact were stamped on the root. A gridless root
    # carries nothing here -- not even its base plate.
    #
    # The plate used to land here: _existing_location_media_for_heal() listed
    # locations/primary/<id>.png last among its tour-grid candidates, so with no
    # grid on disk the stamp healer fell back to it. Harmless for the root
    # itself, but grid_artifact_ids means "tour grid" to its name and to its
    # consumers -- _frame_reference_images() feeds every entry in as a full grid
    # plate, and one that cropped six cells out of a "grid" would have been
    # handed a 16:9 establishing still. The plate is reachable through
    # uploaded_base_identity, asserted above.
    assert location.spatial.grid_artifact_ids == []
    # ...and dropping that fallback must not cost the root its view stamps: the
    # plate still reaches camera_views (through the base-identity channel now),
    # so the references gate closes and the root does not re-render forever.
    assert location.camera_views
    assert [view.asset_path for view in location.camera_views] == [
        location.uploaded_base_identity for _ in location.camera_views
    ]
    # grid_artifact_ids was also how a root's plate reached frame reference
    # resolution. It still gets there -- via the camera_view stamps above, and
    # via uploaded_base_identity as the last resort -- so emptying the grid list
    # costs a frame no location reference.
    refs = _runtime(pipeline)._frame_reference_images(graph, graph.frames[0])
    assert pipeline.project_dir / location.uploaded_base_identity in refs


def test_reference_render_heals_lost_prop_cast_and_location_stamps(tmp_path: Path) -> None:
    """Media retained but stamps wiped (harbor-radio / mid-loop replace) reopens the gate."""
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    asyncio.run(_runtime(pipeline).render_references())
    graph = pipeline._graph()
    cast = graph.cast[0]
    prop = graph.props[0]
    location = graph.locations[0]
    assert (pipeline.project_dir / "cast/composites" / f"{cast.cast_id}_ref.png").exists()
    prop_grid_rel = prop_state_grid_path(
        prop.prop_id, [state.state_id for state in prop.states]
    )
    assert (pipeline.project_dir / prop_grid_rel).exists()

    for state in cast.states:
        state.reference_artifact_ids = []
    for state in prop.states:
        state.reference_artifact_ids = []
    # Extra radio-style variant present on disk only.
    idle = pipeline.project_dir / "props" / "variants" / f"{prop.prop_id}_state_idle.png"
    idle.parent.mkdir(parents=True, exist_ok=True)
    idle.write_bytes(b"variant")
    cleared = [
        view.model_copy(update={"asset_path": "", "untagged_asset_path": ""})
        for view in location.camera_views
    ]
    location.camera_views = cleared
    if location.spatial.grid_artifact_ids:
        location.spatial = location.spatial.model_copy(update={"grid_artifact_ids": []})
    pipeline._save_graph()

    runtime = _runtime(pipeline)
    counts = runtime._heal_reference_stamps()
    assert counts["cast"] >= 1
    assert counts["prop"] >= 1
    assert counts["location"] >= 1
    healed = pipeline._graph()
    assert healed.cast[0].states[0].reference_artifact_ids
    assert healed.props[0].states[0].reference_artifact_ids
    assert any(
        "props/variants/" in path or f"{prop.prop_id}_" in path
        for path in healed.props[0].states[0].reference_artifact_ids
    )
    assert all(view.asset_path for view in healed.locations[0].camera_views) or (
        healed.locations[0].spatial.grid_artifact_ids
    )

    report = asyncio.run(_runtime(pipeline).render_references())
    assert not report.failures
    final = pipeline._graph()
    assert final.props[0].states[0].reference_artifact_ids
    assert final.cast[0].states[0].reference_artifact_ids


def test_cast_prompt_uses_story_atom_custom_species_anatomy(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = graph.cast[0].model_copy(
        update={"genotype": {"species": "Dragonkin", "gender": "woman"}}
    )
    graph = graph.model_copy(
        update={
            "cast": [cast, *graph.cast[1:]],
            "world": graph.world.model_copy(
                update={
                    "species_records": [
                        {
                            "name": "Dragonkin",
                            "description": "Scaled mountain people.",
                            "anatomy": "Winged shoulders and heatproof scales.",
                        }
                    ]
                }
            ),
        }
    )
    pipeline.graph = graph

    prompt = _runtime(pipeline)._cast_prompt(cast, cast.states[0], kind="base")

    assert "Species: Dragonkin (Winged shoulders and heatproof scales.). Honor" in prompt


def _uploaded_identity_cast(graph: NarrativeGraphV5):
    """A cast whose graph text describes every trait an upload already fixes."""
    cast = graph.cast[0]
    return cast.model_copy(
        update={
            "genotype": {
                "species": "Lyran",
                "gender": "female",
                "color": "eyes bright amber, hair dark, skin fur-covered",
            },
            "phenotype": {
                "hair": "style: loose and flowing, length: shoulder-length",
                "facial": "head_shape: heart-shaped with high cheekbones",
                "stature": "height: 5'6\", build: lean and agile",
            },
        }
    )


def test_user_reference_state_prompt_ships_wardrobe_and_drops_physical_description(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = _uploaded_identity_cast(graph)
    graph = graph.model_copy(
        update={
            "cast": [cast, *graph.cast[1:]],
            "world": graph.world.model_copy(
                update={
                    "species_records": [
                        {
                            "name": "Lyran",
                            "anatomy": "Erect ears, golden manes, retractable claws.",
                        }
                    ]
                }
            ),
        }
    )
    pipeline.graph = graph
    state = cast.states[0].model_copy(
        update={
            "state_id": "ceremony",
            "label": "Ceremony",
            "wardrobe": {"top": "black silk coat", "footwear": "silver boots"},
            "appearance_delta": "hair cropped short, fresh scar across the cheek",
        }
    )
    runtime = _runtime(pipeline)
    prompt = runtime._cast_prompt(cast, state, kind="state", user_reference=True)

    # An uploaded reference makes the render an EDIT of that image. The media
    # style still LEADS — the edit instruction used to be written ahead of it,
    # so the prefix did not lead the prompt at all and the runtime's backstop
    # prepended a second copy of the envelope.
    lines = prompt.splitlines()
    assert lines[0] == "cinematic live action"
    assert lines[1] == (
        "Edit image: change the outfit of the entity to match this description."
    )
    assert "Identity lock: the uploaded image is the ONLY source of truth" in prompt

    # The state's own CONTENT ships — what the character is wearing and what
    # happened to them. Dropping these alongside the physical descriptors meant
    # every state of an uploaded cast rendered as the same clean studio plate.
    assert "black silk coat" in prompt
    assert "silver boots" in prompt
    assert "fresh scar across the cheek" in prompt

    # ...but NO graph-derived physical description ships, because the editor
    # model performs those descriptors as edits and returns a different person.
    for leaked in (
        "loose and flowing",
        "shoulder-length",
        "heart-shaped",
        "high cheekbones",
        "lean and agile",
        "5'6",
        "bright amber",
        "fur-covered",
        "Erect ears",
        "Honor this anatomy",
    ):
        assert leaked not in prompt, leaked


def test_user_reference_state_prompt_does_not_age_change(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = _uploaded_identity_cast(graph)
    pipeline.graph = graph.model_copy(update={"cast": [cast, *graph.cast[1:]]})
    age = SimpleNamespace(
        age_id="age_aqiao_child",
        source_age_id="age_aqiao_child",
        label="",
        years="",
        physiological={"hair": "dyed platinum", "stature": "still growing"},
    )
    state = cast.states[0].model_copy(
        update={"label": "Cheer", "wardrobe": {"top": "cheer uniform"}}
    )

    prompt = _runtime(pipeline)._cast_prompt(
        cast, state, kind="state", age=age, user_reference=True
    )

    assert "change the outfit of the entity" in prompt
    assert "cheer uniform" in prompt
    assert "different age of life" not in prompt
    assert "age_aqiao_child" not in prompt
    assert "dyed platinum" not in prompt
    assert "still growing" not in prompt


def test_user_reference_age_prompt_humanizes_the_life_stage(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = _uploaded_identity_cast(graph)
    pipeline.graph = graph.model_copy(update={"cast": [cast, *graph.cast[1:]]})
    age = SimpleNamespace(
        age_id="age_aqiao_child",
        source_age_id="age_aqiao_child",
        label="",
        years="13",
        physiological={"hair": "dyed platinum"},
    )

    prompt = _runtime(pipeline)._cast_prompt(
        cast, kind="age", age=age, user_reference=True
    )

    assert "defined here [child (13)]" in prompt
    assert "age_aqiao_child" not in prompt
    assert "change the outfit" not in prompt
    assert "dyed platinum" not in prompt


def test_generated_state_prompt_is_an_outfit_edit_not_a_new_person(
    tmp_path: Path,
) -> None:
    """A state plate edits the still. Anatomy stays in the input image."""
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = _uploaded_identity_cast(graph)
    pipeline.graph = graph.model_copy(update={"cast": [cast, *graph.cast[1:]]})
    state = cast.states[0].model_copy(
        update={"label": "Ceremony", "wardrobe": {"top": "black silk coat"}}
    )

    prompt = _runtime(pipeline)._cast_prompt(cast, state, kind="state")

    assert not prompt.startswith("Edit image:")
    assert "Edit image: change the outfit of the entity to match this description." in prompt
    assert "black silk coat" in prompt
    assert "loose and flowing" not in prompt
    assert "lean and agile" not in prompt


def test_a_prop_is_one_render_one_progress_unit_and_one_artifact(
    tmp_path: Path, capsys
) -> None:
    """The whole prop lifecycle is one operation, whatever the state count.

    One provider call, one progress unit keyed on the prop (never a per-state
    row), one tracker completion, one canonical artifact.
    """
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
                EntityState(state_id="state_dim", label="Dim", description="Dim."),
                EntityState(state_id="state_broken", label="Broken", description="Broken."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    calls: list[str] = []

    class _CountingHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            if self.name == "cast_image" and inp.cast_id == prop.prop_id:
                calls.append(str(getattr(inp, "output_path", "") or ""))
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _CountingHandler(name),
    )
    report = asyncio.run(runtime.render_references())
    output = capsys.readouterr().out

    assert not report.failures
    # One provider call for a four-state prop.
    assert len(calls) == 1
    # One progress unit, keyed on the prop — no per-state rows.
    assert output.count(f"[ACTIVITY] kind=prop id={prop.prop_id} ") == 1
    assert output.count(f"[CHECKPOINT] kind=prop id={prop.prop_id} ") == 1
    assert "kind=prop_state" not in output
    # One canonical artifact under props/, and every state resolves to it.
    grid_rel = prop_state_grid_path(
        prop.prop_id, [state.state_id for state in prop.states]
    )
    written = sorted(
        path.relative_to(pipeline.project_dir).as_posix()
        for path in (pipeline.project_dir / "props").rglob("*.png")
    )
    assert written == [grid_rel]
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    for state in saved.states:
        assert state.reference_artifact_ids == [grid_rel]


def test_prop_states_render_one_grid_bound_to_every_state(tmp_path: Path) -> None:
    """One grid covers every state, and each state binds to that one path."""
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Wick burning."),
                EntityState(state_id="state_dim", label="Dim", description="Guttering low."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    prompts: list[str] = []

    class _PromptCapturingHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            if self.name == "cast_image":
                prompts.append(inp.prompt)
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _PromptCapturingHandler(name),
    )
    report = asyncio.run(runtime.render_references())

    assert not report.failures
    grid_rel = prop_state_grid_path(
        prop.prop_id, [state.state_id for state in prop.states]
    )
    assert (pipeline.project_dir / grid_rel).is_file()
    # No per-state renders survive: one grid covers every state.
    variants = sorted(
        path.name for path in (pipeline.project_dir / "props" / "variants").glob("*.png")
    )
    assert variants == [Path(grid_rel).name]

    saved = pipeline._graph()
    rendered_prop = next(item for item in saved.props if item.prop_id == prop.prop_id)
    # EVERY state binds to the grid, base included.
    for state in rendered_prop.states:
        assert grid_rel in state.reference_artifact_ids
    # And no separate hero was generated.
    assert not (pipeline.project_dir / prop_image_path(prop.prop_id)).is_file()

    grid_prompt = next(
        prompt for prompt in prompts if "States to showcase:" in prompt
    )
    # One cell per authored state, base included — the grid is the prop's only
    # final image.
    assert "grid of 3 cells" in grid_prompt
    assert "Wick burning." in grid_prompt
    assert "Guttering low." in grid_prompt


def test_prop_state_grid_renders_square_not_the_cast_portrait(tmp_path: Path) -> None:
    """Props ride the cast lane but request 1:1, never the lane's 9:16 default.

    The grid draws equal cells of one object and the Studio prop card is a 1:1
    box, so a portrait render was letterboxed by the prompt and then
    centre-cropped by the card.
    """
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Wick burning."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    calls: list[tuple[str, str]] = []

    class _AspectCapturingHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            if self.name == "cast_image":
                calls.append((
                    str(getattr(inp, "output_path", "") or ""),
                    str(getattr(inp, "aspect_ratio", "") or ""),
                ))
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _AspectCapturingHandler(name),
    )
    report = asyncio.run(runtime.render_references())

    assert not report.failures
    prop_aspects = [
        aspect for output, aspect in calls if "/props/" in Path(output).as_posix()
    ]
    assert prop_aspects == ["1:1"]
    # Cast portraits on the same lane are untouched: no override, so the
    # handler's own 9:16 default stands.
    cast_aspects = [
        aspect for output, aspect in calls if "/cast/" in Path(output).as_posix()
    ]
    assert all(aspect == "" for aspect in cast_aspects)


def test_prop_state_grid_prompt_covers_every_state_including_base(
    tmp_path: Path,
) -> None:
    """Every authored state gets a cell, base included."""
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(
                    state_id="base",
                    label="Pristine",
                    description="BASE_MARKER pristine and unlit.",
                ),
                EntityState(state_id="state_lit", label="Lit", description="Wick burning."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    prompt = _runtime(pipeline)._prop_state_grid_prompt(prop, list(prop.states), "style")

    assert "grid of 2 cells" in prompt
    assert "BASE_MARKER" in prompt
    assert "Wick burning." in prompt


def test_uploaded_prop_base_conditions_the_grid_and_is_not_redrawn(
    tmp_path: Path,
) -> None:
    """An operator upload IS the prop's base identity.

    It must be passed as the grid render's base_image, never replaced by a
    generated hero, and the resulting grid is still the artifact every state
    resolves to.
    """
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base", user_uploaded_reference=True),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
            ]
        }
    )
    upload_rel = prop_image_path(prop.prop_id)
    upload = pipeline.project_dir / upload_rel
    upload.parent.mkdir(parents=True, exist_ok=True)
    upload.write_bytes(b"png:operator-upload")
    prop = prop.model_copy(update={"uploaded_base_identity": upload_rel})
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    base_images: list[str] = []

    class _BaseCapturingHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            if self.name == "cast_image" and inp.cast_id == prop.prop_id:
                base_images.append(str(getattr(inp, "base_image", "") or ""))
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _BaseCapturingHandler(name),
    )
    assert not asyncio.run(runtime.render_references()).failures

    # Exactly one prop render, and it consumed the upload as its base.
    assert len(base_images) == 1
    assert base_images[0].endswith(upload_rel)
    assert base_images[0] != ""
    # The upload survives untouched — no generated hero replaced it.
    assert upload.read_bytes() == b"png:operator-upload"

    grid_rel = prop_state_grid_path(prop.prop_id, ["base", "state_lit"])
    assert (pipeline.project_dir / grid_rel).is_file()
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    for state in saved.states:
        assert grid_rel in state.reference_artifact_ids


def test_prop_upload_at_a_declared_path_still_conditions_the_grid(
    tmp_path: Path,
) -> None:
    """An upload need not sit at props/generated/{prop_id}.png.

    ``uploaded_base_identity`` may point elsewhere, or carry a .jpg suffix.
    Sending the canonical path regardless would hand the provider nothing
    while the prompt still asks it to edit the pictured object.
    """
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    declared_rel = "props/uploads/lantern_from_operator.jpg"
    upload = pipeline.project_dir / declared_rel
    upload.parent.mkdir(parents=True, exist_ok=True)
    upload.write_bytes(b"jpg:operator-upload")
    prop = graph.props[0].model_copy(
        update={
            "uploaded_base_identity": declared_rel,
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
            ],
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    base_images: list[str] = []

    class _BaseCapturingHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            if self.name == "cast_image" and inp.cast_id == prop.prop_id:
                base_images.append(str(getattr(inp, "base_image", "") or ""))
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _BaseCapturingHandler(name),
    )
    assert not asyncio.run(runtime.render_references()).failures

    assert len(base_images) == 1
    assert base_images[0].endswith(declared_rel)
    assert upload.read_bytes() == b"jpg:operator-upload"


def test_base_only_prop_still_renders_one_grid(tmp_path: Path) -> None:
    """A prop with no alternate states still gets its one grid, not a hero."""
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={"states": [EntityState(state_id="base", description="A lantern.")]}
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    assert not asyncio.run(_runtime(pipeline).render_references()).failures

    grid_rel = prop_state_grid_path(prop.prop_id, ["base"])
    assert (pipeline.project_dir / grid_rel).is_file()
    assert not (pipeline.project_dir / prop_image_path(prop.prop_id)).is_file()
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    assert grid_rel in saved.states[0].reference_artifact_ids


def test_prop_state_grid_keeps_authored_state_ids_that_mimic_the_grid_tag(
    tmp_path: Path,
) -> None:
    """`state_grid_alt` is a legal state id, not a superseded grid.

    Classifying it as one would delete that state's uploaded or legacy render
    from `reference_artifact_ids` on every regeneration.
    """
    from media.paths import is_prop_state_grid_path

    for state_id in ("state_grid_alt", "state_grid_2", "state_grid_broken"):
        assert not is_prop_state_grid_path(
            f"props/variants/prop_a_{state_id}.png", "prop_a"
        )
    # Real grids — bare tag, digest-suffixed, and collision-widened — match.
    for stem in ("state_grid", "state_grid_292072b9", "state_grid_292072b9_grid"):
        assert is_prop_state_grid_path(f"props/variants/prop_a_{stem}.png", "prop_a")

    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_grid_alt", label="Alt", description="Alt."),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    # An operator upload already recorded against the mimicking state.
    uploaded = "props/variants/prop_lantern_state_grid_alt.png"
    (pipeline.project_dir / uploaded).parent.mkdir(parents=True, exist_ok=True)
    (pipeline.project_dir / uploaded).write_bytes(b"png:uploaded")
    graph = pipeline._graph()
    live = next(item for item in graph.props if item.prop_id == prop.prop_id)
    live.states[1].reference_artifact_ids.append(uploaded)
    pipeline._save_graph()

    assert not asyncio.run(_runtime(pipeline).render_references()).failures

    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    alt = next(item for item in saved.states if item.state_id == "state_grid_alt")
    assert uploaded in alt.reference_artifact_ids


def test_prop_state_grid_failure_does_not_stamp_a_missing_grid(tmp_path: Path) -> None:
    """An empty provider response must leave no stamp and no file behind."""
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    class _GridFailsHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            return SimpleNamespace(image_path=None)

    from pipeline.ensemble.media_runtime import MediaRenderReport

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _GridFailsHandler(name),
    )
    report = MediaRenderReport(operation="reference_build")
    asyncio.run(
        runtime._render_prop_state_grid(
            report, None, prop_id=prop.prop_id, force=True
        )
    )

    grid_rel = prop_state_grid_path(prop.prop_id, ["base", "state_lit"])
    assert f"prop:{prop.prop_id}" in report.failures
    assert not (pipeline.project_dir / grid_rel).is_file()
    # An empty provider output must not stamp a path that has no bytes behind
    # it — a state pointing at a missing file is worse than no reference.
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    for state in saved.states[1:]:
        assert grid_rel not in state.reference_artifact_ids
    # No staging leftovers.
    assert not list((pipeline.project_dir / "props" / "variants").glob("*_incoming.*"))


def test_failed_forced_prop_grid_rerender_keeps_the_bound_grid(tmp_path: Path) -> None:
    """A forced rerender must not destroy the grid its states point at.

    Versioning the current artifact aside before the provider call would, on
    an empty response, leave every non-base state stamped with a path that no
    longer resolves.
    """
    from pipeline.ensemble.media_runtime import MediaRenderReport

    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Lit."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    assert not asyncio.run(_runtime(pipeline).render_references()).failures
    grid_rel = prop_state_grid_path(prop.prop_id, ["base", "state_lit"])
    grid = pipeline.project_dir / grid_rel
    assert grid.is_file()
    original = grid.read_bytes()

    class _GridFailsHandler(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001
            return SimpleNamespace(image_path=None)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _GridFailsHandler(name),
    )
    report = MediaRenderReport(operation="reference_build")
    asyncio.run(
        runtime._render_prop_state_grid(
            report, None, prop_id=prop.prop_id, force=True
        )
    )

    assert f"prop:{prop.prop_id}" in report.failures
    # The bound grid survives the failed replacement, bytes intact.
    assert grid.is_file()
    assert grid.read_bytes() == original
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    for state in saved.states[1:]:
        assert grid_rel in state.reference_artifact_ids
    assert not list((pipeline.project_dir / "props" / "variants").glob("*_incoming.*"))


def test_prop_state_grid_path_tracks_the_state_set_it_depicts() -> None:
    """The grid path is a function of the states the grid draws.

    Without that, a non-forced render_references() keeps an existing grid and
    binds it to states it never drew.
    """
    from media.paths import prop_variant_path

    base = prop_state_grid_path("prop_a", ["base", "state_lit"])
    assert base == prop_state_grid_path("prop_a", ["base", "state_lit"])  # stable

    # Adding and removing a depicted state each move the path.
    assert prop_state_grid_path("prop_a", ["base", "state_lit", "state_dim"]) != base
    assert prop_state_grid_path("prop_a", ["base"]) != base
    # Order alone moves it too — same membership, same size, swapped only. A
    # digest that sorted before hashing would pass every assertion above.
    assert prop_state_grid_path(
        "prop_a", ["base", "state_lit", "state_dim"]
    ) != prop_state_grid_path("prop_a", ["base", "state_dim", "state_lit"])
    # The base is drawn too, so swapping it invalidates the grid as well.
    assert prop_state_grid_path("prop_a", ["origin", "state_lit"]) != base

    # An authored state may legally be named `state_grid`; its variant path
    # must not be byte-identical to the grid path.
    collided = prop_state_grid_path("prop_a", ["base", "state_grid"])
    assert collided != prop_variant_path("prop_a", "state_grid")
    assert not any(
        collided == prop_variant_path("prop_a", state_id)
        for state_id in ("base", "state_grid")
    )


def test_prop_state_grid_regenerates_when_a_state_is_added(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0].model_copy(
        update={
            "states": [
                EntityState(state_id="base"),
                EntityState(state_id="state_lit", label="Lit", description="Wick burning."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [prop]})
    pipeline._save_graph()

    runtime = _runtime(pipeline)
    assert not asyncio.run(runtime.render_references()).failures
    first_rel = prop_state_grid_path(prop.prop_id, ["base", "state_lit"])
    assert (pipeline.project_dir / first_rel).is_file()

    # Author a third state, then run the ordinary un-forced reference build.
    graph = pipeline._graph()
    grown = next(item for item in graph.props if item.prop_id == prop.prop_id)
    grown = grown.model_copy(
        update={
            "states": [
                *grown.states,
                EntityState(state_id="state_dim", label="Dim", description="Guttering low."),
            ]
        }
    )
    pipeline.graph = graph.model_copy(update={"props": [grown]})
    pipeline._save_graph()

    runtime = _runtime(pipeline)
    report = asyncio.run(runtime.render_references())
    assert not report.failures

    second_rel = prop_state_grid_path(
        prop.prop_id, ["base", "state_lit", "state_dim"]
    )
    assert second_rel != first_rel
    assert second_rel in report.rendered
    assert (pipeline.project_dir / second_rel).is_file()

    # Every state points at the current grid and none carries the superseded one.
    saved = next(
        item for item in pipeline._graph().props if item.prop_id == prop.prop_id
    )
    for state in saved.states[1:]:
        assert second_rel in state.reference_artifact_ids
        assert first_rel not in state.reference_artifact_ids


def test_sublocation_grid_is_graph_owned_and_the_frame_uses_its_facing_cell(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    parent = graph.locations[0]
    sub = SubLocationNode(
        location_id="subloc_observatory_dome",
        parent_location_id=parent.location_id,
        name="Observatory Dome",
        description="Interior dome with the telescope platform.",
        space_kind="interior",
    )
    graph = graph.model_copy(
        update={
            "sublocations": [sub],
            "beats": [graph.beats[0].model_copy(update={"sublocation_id": sub.location_id}), *graph.beats[1:]],
            # Author an explicit facing so this exercises facing resolution --
            # without one the reader skips that block entirely and the cell
            # arrives via the generic camera_views route, which would let the
            # assertion below pass while proving nothing about direction.
            "frames": [
                graph.frames[0].model_copy(
                    update={
                        "sublocation_id": sub.location_id,
                        "authored_camera": graph.frames[0].authored_camera.model_copy(
                            update={"facing_direction": "north"}
                        ),
                    }
                ),
                *graph.frames[1:],
            ],
        }
    )
    pipeline.graph = graph
    pipeline._save_graph()

    import asyncio

    report = asyncio.run(_runtime(pipeline).render_references())

    assert not report.failures
    saved = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    saved_parent = saved.locations[0]
    saved_sub = saved.sublocations[0]
    # The parent keeps only its base plate; the tour lives on the sublocation.
    assert saved_parent.uploaded_base_identity == (
        f"locations/primary/{saved_parent.location_id}.png"
    )
    assert f"locations/{saved_parent.location_id}_grid.png" not in (
        saved_parent.spatial.grid_artifact_ids
    )
    assert saved_sub.spatial.grid_artifact_ids == [
        "locations/subloc_observatory_dome_grid.png"
    ]
    assert (pipeline.project_dir / saved_sub.spatial.grid_artifact_ids[0]).exists()

    # ...and the FRAME gets the single cell for its camera facing, not the
    # plate. The tour grid is a production artifact and the source the cells
    # are cut from; it is not itself a frame reference. Handing the model a
    # six-panel contact sheet asks it to reconcile the shot's direction
    # against five wrong ones, and the frame prompt describes "image1 is the
    # location" -- singular. The plate remains the fallback for a frame that
    # resolves no single view (covered in
    # tests/test_frame_location_reference_is_facing_cell.py).
    refs = _runtime(pipeline)._frame_reference_images(saved, saved.frames[0])
    plate = pipeline.project_dir / saved_sub.spatial.grid_artifact_ids[0]
    cells = [
        path
        for path in refs
        if "locations/variants" in path.as_posix().replace("\\", "/")
    ]
    assert cells, f"no facing cell reached the frame; refs={[p.name for p in refs]}"
    # Assert the EXACT cell for this frame's authored facing, not merely "some
    # variant of this sublocation" -- the latter would still pass if the
    # resolver handed back the wrong direction.
    facing = str(
        getattr(getattr(saved.frames[0], "authored_camera", None), "facing_direction", "")
        or ""
    ).strip().lower()
    assert facing, "fixture frame carries no authored facing to assert against"
    expected = f"{saved_sub.location_id}_{facing}.png"
    assert [path.name for path in cells] == [expected]
    assert plate not in refs


def test_frame_render_writes_one_composed_image_per_authored_frame(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    asyncio.run(_runtime(pipeline).render_references())
    report = asyncio.run(_runtime(pipeline).render_frames())

    assert not report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    selected = {
        selection.frame_id
        for beat in graph.beats
        for selection in beat.timeline_slot.frames
    }
    all_frame_ids = {frame.frame_id for frame in graph.frames}
    assert selected
    # Product path: one composed image per authored SA frame (not six-camera).
    assert len(all_frame_ids) >= 1
    rendered = {
        frame.frame_id: frame.image_artifact_id
        for frame in graph.frames
        if frame.image_artifact_id
    }
    assert set(rendered) == all_frame_ids
    assert graph.frame_grids == []
    for artifact in rendered.values():
        assert (pipeline.project_dir / artifact).exists()


def test_clip_render_executes_phase5_plan_and_marks_beats(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    report = asyncio.run(_runtime(pipeline).render_clips())

    assert not report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert graph.video_clips
    for clip in graph.video_clips:
        assert clip.video_artifact_id.startswith("video/clips/")
        assert (pipeline.project_dir / clip.video_artifact_id).exists()
    for beat in graph.beats:
        assert beat.clip.status == "complete"
        assert beat.timeline_slot.clip_id == f"clip_{beat.beat_id}"


class _RecordingFactory:
    """Handler factory that captures every VideoClipInput the runtime builds."""

    def __init__(self) -> None:
        self.video_inputs: list = []

    def __call__(self, name: str, **_kwargs) -> _FakeHandler:
        handler = _FakeHandler(name)
        if name == "video_clip":
            inner = handler.generate

            async def generate(inp):  # noqa: ANN001 - mirrors handler duck-type
                self.video_inputs.append(inp)
                return await inner(inp)

            handler.generate = generate  # type: ignore[method-assign]
        return handler


def _rendered_clip_inputs(pipeline: EnsemblePipeline) -> list:
    import asyncio

    factory = _RecordingFactory()
    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=factory,
    )
    asyncio.run(runtime.render_references())
    asyncio.run(runtime.render_frames())
    report = asyncio.run(runtime.render_clips())
    assert not report.failures
    return factory.video_inputs


def test_clip_render_carries_prompt_sheet_text_when_prompt_overflows(
    monkeypatch, tmp_path: Path
) -> None:
    # A beat prompt with sections the video handler slims out of the text
    # prompt (assuming they ride prompt_sheet_video.png) must ship them in
    # prompt_sheet_video_text — parity with the legacy phase6 CLI's
    # --prompt-sheet-video-text flow.
    import pipeline.ensemble.media_plan as media_plan

    template = (
        "Input: active frame for beat {beat_id} (start image), cast references for {cast_visible}.\n"
        "Motion: {beat.resolving_action}. Duration target: {s}s.\n\n"
        "CAMERA:\n"
        "Hold the authored composition; motion belongs to subjects only.\n\n"
        "NEGATIVE CONSTRAINTS:\n"
        "No subtitles, captions, watermarks, or UI overlays.\n"
    )
    monkeypatch.setattr(media_plan, "read_prompt_module", lambda _name: template)

    pipeline = _built_pipeline(tmp_path)
    clip_inputs = _rendered_clip_inputs(pipeline)

    assert clip_inputs
    for inp in clip_inputs:
        assert inp.prompt_sheet_video_text == (
            "CAMERA:\nHold the authored composition; motion belongs to subjects only.\n\n"
            "NEGATIVE CONSTRAINTS:\nNo subtitles, captions, watermarks, or UI overlays."
        )
        # The full assembled prompt still travels as motion_prompt; slimming
        # the overlapping sections back out stays the handler's job.
        assert "CAMERA:" in inp.motion_prompt


def test_clip_render_omits_prompt_sheet_text_without_overflow(tmp_path: Path) -> None:
    # The stock video_beat template has no sheet-bound sections, so the
    # reserved final r2v slot must stay empty — matching the legacy CLI when
    # the assembler ships no sheet text.
    pipeline = _built_pipeline(tmp_path)
    clip_inputs = _rendered_clip_inputs(pipeline)

    assert clip_inputs
    for inp in clip_inputs:
        assert inp.prompt_sheet_video_text == ""


def test_trailer_clip_render_honors_scope_authoring_selection(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    import asyncio

    graph = pipeline._graph()
    selected_beat = graph.beats[0].beat_id
    pipeline.graph = graph.model_copy(
        update={
            "project": graph.project.model_copy(update={"scope": "trailer"}),
        }
    )
    pipeline._save_graph()
    authoring_path = pipeline.project_dir / "reports" / "scope_authoring.json"
    authoring_path.write_text(
        json.dumps(
            {
                "slots": [
                    {"role": "hook", "beat": selected_beat},
                    {"role": "escalation", "beat": selected_beat},
                    {"role": "button", "beat": selected_beat},
                ]
            }
        ),
        encoding="utf-8",
    )

    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    report = asyncio.run(_runtime(pipeline).render_clips())

    assert not report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert graph.beats[0].clip.status == "complete"
    assert all(beat.clip.status != "complete" for beat in graph.beats[1:])


def test_run_render_operation_is_idempotent(monkeypatch, tmp_path: Path) -> None:
    import pipeline.ensemble.media_runtime as media_runtime

    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    monkeypatch.setattr(media_runtime, "get_handler", _fake_factory)
    pipeline = _built_pipeline(tmp_path)

    first = run_render_operation(pipeline, "references")
    assert first.rendered
    assert not first.failures

    second = run_render_operation(pipeline, "references")
    assert not second.rendered
    assert second.skipped
    assert not second.failures

    # The worker's unlink-after-sync deletes local media once published;
    # the graph record must still prevent a re-render (and re-spend).
    for rel in ("cast/composites", "cast/variants", "props/generated", "locations"):
        target = pipeline.project_dir / rel
        if target.exists():
            for f in target.rglob("*.png"):
                f.unlink()
    third = run_render_operation(pipeline, "references")
    assert not third.rendered
    assert not third.failures


def test_storyatom_owned_project_refuses_retired_v5_planner(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "storyatom", "projectScope": "film"}),
        encoding="utf-8",
    )
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "cast_a", "type": "cast_"}]}),
        encoding="utf-8",
    )

    class _StubPipeline:
        project_dir = tmp_path

        def _graph(self):
            raise AssertionError("Story Atom projects must not plan from NarrativeGraphV5")

    runtime = EnsembleMediaRuntime(_StubPipeline())

    async def _no_packages(*_args, **_kwargs):
        return None

    runtime._render_packages = _no_packages  # type: ignore[method-assign]
    report = asyncio.run(runtime.render_references())
    assert report.failures == ["packages"]
    assert "refused_v5_planner" in report.notes
