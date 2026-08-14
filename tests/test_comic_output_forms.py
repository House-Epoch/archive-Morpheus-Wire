"""Tranche 5 comic output forms: page renders, export widening, shared archives."""
from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from pipeline.ensemble.media_plan import comic_page_render_set, page_panel_frame_ids
from pipeline.handlers.models import MODEL_ROUTES
from pipeline.media_style import resolve_media_style_prefix
from pipeline.ensemble.media_runtime import (
    RENDER_OPERATIONS,
    EnsembleMediaRuntime,
    run_render_operation,
)
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    build_spend_plan,
    stage_spend_required,
)
from pipeline.export_archives import (
    ExportArchiveError,
    build_frame_images_zip,
    build_video_clips_zip,
)
from pipeline.graph.v5.models import (
    ExportNode,
    NarrativeGraphV5,
    PageNode,
    VideoClipNode,
    stamp_content_hash,
)

from tests.test_ensemble_story_order import _graph as _story_order_graph


EXPECTED_PAGE_IDS = [
    "page_scene_zulu_opening_01",
    "page_scene_zulu_opening_02",
    "page_scene_alpha_finale_01",
]


class _StubPipeline:
    """Just enough EnsemblePipeline surface for EnsembleMediaRuntime."""

    def __init__(self, project_dir: Path, graph: NarrativeGraphV5, config: dict | None = None) -> None:
        self.project_dir = Path(project_dir)
        self.config = config or {}
        self._stub_graph = graph

    def _graph(self) -> NarrativeGraphV5:
        return self._stub_graph

    def _save_graph(self, *, phase: int | None = None) -> None:
        return None


class _FakePageHandler:
    """Frame-handler stand-in that writes a real PNG (fpdf/PIL must read it)."""

    def __init__(self, record: list) -> None:
        self.record = record

    async def __aenter__(self) -> "_FakePageHandler":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def generate(self, inp):  # noqa: ANN001 - mirrors handler duck-type
        self.record.append(inp)
        path = Path(inp.output_dir) / "frames" / "composed" / f"{inp.frame_id}_gen.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 32), "white").save(path, format="PNG")
        return SimpleNamespace(image_path=path)


class _PageFactory:
    def __init__(self) -> None:
        self.inputs: list = []

    def __call__(self, name: str, **_kwargs) -> _FakePageHandler:
        assert name == "frame", f"pages must render via the frame handler, got {name}"
        return _FakePageHandler(self.inputs)


def _comic_project(project_dir: Path) -> NarrativeGraphV5:
    """Synthetic comic-scope graph with rendered timeline frames on disk."""
    graph = _story_order_graph("comic")
    frames = {frame.frame_id: frame for frame in graph.frames}
    for beat in graph.beats:
        for selection in beat.timeline_slot.frames:
            rel = f"frames/composed/{selection.frame_id}_gen.png"
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (32, 32), "black").save(target, format="PNG")
            frames[selection.frame_id].image_artifact_id = rel
    return graph


def _runtime(project_dir: Path, graph: NarrativeGraphV5, factory=None) -> EnsembleMediaRuntime:
    return EnsembleMediaRuntime(
        _StubPipeline(project_dir, graph, {"projectScopes": ["comic"]}),
        handler_factory=factory or _PageFactory(),
    )


# ── ExportNode.scope widening: old-graph content-hash stability ──────────────


def test_export_scope_widening_keeps_existing_serialized_graphs_stable() -> None:
    # A graph serialized before the widening only ever contained
    # "film"/"trailer" scopes; its dump must be byte-identical under the new
    # Literal and its stored content_hash must survive load -> restamp.
    graph = _story_order_graph("film")
    graph.exports.append(
        ExportNode(export_id="export_film", scope="film", status="complete")
    )
    graph.exports.append(
        ExportNode(export_id="export_trailer", scope="trailer", status="complete")
    )
    stamped = stamp_content_hash(graph)
    payload = stamped.model_dump_json()

    reloaded = NarrativeGraphV5.model_validate_json(payload)
    restamped = stamp_content_hash(reloaded)

    assert reloaded.content_hash == stamped.content_hash
    assert restamped.content_hash == stamped.content_hash
    assert restamped.model_dump(mode="json") == json.loads(payload)


def test_comic_export_node_round_trips_and_restamps_stable() -> None:
    graph = _story_order_graph("comic")
    graph.exports.append(
        ExportNode(
            export_id="export_comic",
            scope="comic",
            artifact_id="comic/export/project_x_comic.pdf",
            content_hash="ab" * 32,
            size_bytes=10,
            status="complete",
        )
    )
    stamped = stamp_content_hash(graph)
    reloaded = NarrativeGraphV5.model_validate_json(stamped.model_dump_json())
    assert reloaded.exports[0].scope == "comic"
    assert stamp_content_hash(reloaded).content_hash == reloaded.content_hash


# ── page render set + spend ──────────────────────────────────────────────────


def test_comic_page_render_set_excludes_zero_panel_pages() -> None:
    graph = _story_order_graph("comic")
    pages = comic_page_render_set(graph)
    assert [page.page_id for page in pages] == EXPECTED_PAGE_IDS
    for page in pages:
        assert page_panel_frame_ids(graph, page)
    # Inactive comic scope plans nothing.
    assert comic_page_render_set(_story_order_graph("film")) == ()


def test_pages_spend_plan_prices_exactly_the_render_set() -> None:
    graph = _story_order_graph("comic")
    plan = build_spend_plan(graph, "pages")
    assert list(plan.expected_items) == [f"page:{item}" for item in EXPECTED_PAGE_IDS]
    assert stage_spend_required(graph, "pages") is True

    film = _story_order_graph("film")
    assert stage_spend_required(film, "pages") is False
    with pytest.raises(SpendAuthorizationError, match="no payable items"):
        build_spend_plan(film, "pages")


def test_pages_spend_authorization_survives_render_writebacks() -> None:
    # render_pages writes media_artifact_id/render_status onto graph.pages and
    # render_clips mutates beat.clip; neither may invalidate an authorized
    # pages plan (idempotent re-runs would otherwise read as stale).
    graph = _story_order_graph("comic")
    before = build_spend_plan(graph, "pages")
    for page in comic_page_render_set(graph):
        graph.pages.append(
            page.model_copy(
                update={
                    "media_artifact_id": f"comic/pages/{page.page_id}.png",
                    "render_status": "complete",
                }
            )
        )
    graph.beats[0].clip.status = "complete"
    graph.beats[0].timeline_slot.clip_id = "clip_beat_finale_only"
    after = build_spend_plan(graph, "pages")
    assert after.plan_hash == before.plan_hash
    assert after.authoring_hash == before.authoring_hash


# ── render_pages ─────────────────────────────────────────────────────────────


def test_render_pages_renders_planned_pages_without_network(tmp_path: Path) -> None:
    graph = _comic_project(tmp_path)
    factory = _PageFactory()
    runtime = _runtime(tmp_path, graph, factory)

    report = asyncio.run(runtime.render_pages())

    assert report.complete
    assert report.expected == [f"page:{item}" for item in EXPECTED_PAGE_IDS]
    assert not report.failures
    pages = {page.page_id: page for page in graph.pages}
    assert set(pages) == set(EXPECTED_PAGE_IDS)
    for page_id in EXPECTED_PAGE_IDS:
        rel = f"comic/pages/{page_id}.png"
        assert (tmp_path / rel).is_file()
        assert pages[page_id].media_artifact_id == rel
        assert pages[page_id].render_status == "complete"
    # The spend plan for the paid stage is persisted alongside the render.
    persisted = json.loads(
        (tmp_path / "reports" / "media_plans" / "pages.json").read_text(encoding="utf-8")
    )
    assert persisted["expectedItems"] == [f"page:{item}" for item in EXPECTED_PAGE_IDS]
    # A page is drawn in one call from the fixed lead, the media style and the
    # page's own panel prose — it is not assembled from rendered panels.
    assert len(factory.inputs) == 3
    for inp in factory.inputs:
        for placeholder in ("{n}", "{beat_ids}", "{style_token_qualities}", "{compositor_layout}", "{speaker -> line}"):
            assert placeholder not in inp.prompt
        assert inp.prompt.startswith(EnsembleMediaRuntime.COMIC_PAGE_LEAD)
        # The media-style prefix leads the body, directly after the lead.
        assert inp.prompt[len(EnsembleMediaRuntime.COMIC_PAGE_LEAD):].startswith(
            resolve_media_style_prefix("", graph.project.media_style)
        )
        assert "Reading order left-right, top-bottom." in inp.prompt
        assert inp.reference_mode == "page_panels"
        assert all(path.exists() for path in inp.reference_images)
    # Graph checkpoint contract: page media write-backs restamp stable.
    stamped = stamp_content_hash(graph)
    reloaded = NarrativeGraphV5.model_validate_json(stamped.model_dump_json())
    assert stamp_content_hash(reloaded).content_hash == reloaded.content_hash


def test_render_pages_is_idempotent(tmp_path: Path) -> None:
    graph = _comic_project(tmp_path)
    factory = _PageFactory()
    runtime = _runtime(tmp_path, graph, factory)

    first = asyncio.run(runtime.render_pages())
    calls_after_first = len(factory.inputs)
    second = asyncio.run(runtime.render_pages())

    assert first.complete and second.complete
    assert len(factory.inputs) == calls_after_first
    assert not second.rendered
    assert [item for item in second.skipped if item.startswith("comic/pages/")]


def test_render_pages_draws_the_page_without_any_rendered_frames(tmp_path: Path) -> None:
    # Pages replaced frames as the comic render unit: Story Atom's `pages`
    # phase authors the panels as prose and the page is drawn from that in one
    # call, so a project with no frame renders on disk is the normal case
    # rather than the failure it used to be.
    graph = _story_order_graph("comic")  # no frame renders on disk
    factory = _PageFactory()
    runtime = _runtime(tmp_path, graph, factory)

    report = asyncio.run(runtime.render_pages())

    assert report.complete
    assert not report.failures
    assert factory.inputs, "the page still has to reach the handler"
    for inp in factory.inputs:
        assert inp.prompt.startswith(EnsembleMediaRuntime.COMIC_PAGE_LEAD)


def test_render_pages_plans_nothing_when_no_page_declares_a_panel(tmp_path: Path) -> None:
    graph = _story_order_graph("comic")
    # Strip the panels every page would otherwise inherit from its beats.
    for beat in graph.beats:
        beat.timeline_slot.frames = []
        beat.timeline_slot.frame_ids = []
    for page in graph.pages:
        page.frame_ids = []
        page.beat_ids = []
    runtime = _runtime(tmp_path, graph)

    report = asyncio.run(runtime.render_pages())

    # comic_page_render_set drops panel-less pages before the render set, so
    # the plan is empty rather than each page failing individually.
    assert not report.complete
    assert report.failures == ["pages:plan"]


def test_render_pages_rejects_inactive_comic_scope(tmp_path: Path) -> None:
    graph = _story_order_graph("film")
    runtime = EnsembleMediaRuntime(
        _StubPipeline(tmp_path, graph, {"projectScopes": ["film"]}),
        handler_factory=_PageFactory(),
    )

    report = asyncio.run(runtime.render_pages())

    assert not report.complete
    assert report.failures == ["pages:plan"]


def _bind_visible_cast(graph: NarrativeGraphV5, project_dir: Path) -> None:
    """Give every timeline-selected panel frame a visible cast member bound to
    a non-base state whose variant image exists on disk."""
    from pipeline.graph.v5.models import CastNode, EntityState, EntityStateBinding

    graph.cast.append(
        CastNode(
            cast_id="cast_hero",
            name="Hero",
            states=[EntityState(state_id="base"), EntityState(state_id="alert")],
        )
    )
    variant = project_dir / "cast" / "variants" / "cast_hero_alert.png"
    variant.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (48, 64), "blue").save(variant, format="PNG")
    selected = {
        selection.frame_id for beat in graph.beats for selection in beat.timeline_slot.frames
    }
    for frame in graph.frames:
        if frame.frame_id in selected:
            frame.visible_entity_ids = ["cast_hero"]
            frame.bound_states = [
                EntityStateBinding(entity_id="cast_hero", state_id="alert")
            ]


def test_render_pages_real_frame_handler_ships_panel_semantics(
    monkeypatch, tmp_path: Path
) -> None:
    """Close the _FakePageHandler blind spot: drive render_pages through the
    REAL FrameHandler with only the network layer stubbed and assert the page
    pack provenance — every panel frame ships first-class (unstamped, in
    order, none dropped), cast state refs ship, the prompt panel count matches
    the shipped panels, and strict directional mode does not raise."""
    import pipeline.handlers.frame as frame_module
    from pipeline.handlers.frame import FrameHandler
    from pipeline.handlers.reference_pack import _is_cast_state_ref

    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    graph = _comic_project(tmp_path)
    _bind_visible_cast(graph, tmp_path)

    packs: list[object] = []
    real_build = frame_module.build_reference_pack

    def capture_pack(**kwargs):  # noqa: ANN003 - passthrough of the real signature
        pack = real_build(**kwargs)
        packs.append(pack)
        return pack

    monkeypatch.setattr(frame_module, "build_reference_pack", capture_pack)

    model_calls: list[dict] = []
    routes: list[str] = []

    def factory(name: str, **_kwargs) -> FrameHandler:
        assert name == "frame"
        handler = FrameHandler(replicate_token="stub-token", xai_key="stub-key")

        async def fake_run_model_chain(handler_name, base_input, **_chain_kwargs):
            routes.append(handler_name)
            model_calls.append(dict(base_input))
            out = tmp_path / "stub_outputs" / f"out_{len(model_calls)}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 32), "white").save(out, format="PNG")
            return {"status": "succeeded", "local_output_path": str(out)}, "stub-model"

        async def fake_upload_many(paths):
            return [f"data:stub/{path.name}" for path in paths]

        handler._run_model_chain = fake_run_model_chain
        handler.upload_many = fake_upload_many
        return handler

    runtime = EnsembleMediaRuntime(
        _StubPipeline(tmp_path, graph, {"projectScopes": ["comic"]}),
        handler_factory=factory,
    )

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    assert len(packs) == len(EXPECTED_PAGE_IDS)
    assert len(model_calls) == len(EXPECTED_PAGE_IDS)
    pages = {page.page_id: page for page in comic_page_render_set(graph)}
    for page_id, pack, call in zip(EXPECTED_PAGE_IDS, packs, model_calls):
        panel_sources = [
            str(tmp_path / f"frames/composed/{frame_id}_gen.png")
            for frame_id in page_panel_frame_ids(graph, pages[page_id])
        ]
        shipped = [entry for entry in pack.provenance if entry.get("packed")]
        # Panel frames ship FIRST, in panel order, one slot each, and NONE
        # are dropped or routed into the capped/stamped "previous" bucket.
        panel_entries = shipped[: len(panel_sources)]
        assert [entry["bucket"] for entry in panel_entries] == ["panel"] * len(panel_sources)
        assert [entry["sources"] for entry in panel_entries] == [
            [source] for source in panel_sources
        ]
        assert not any(entry["bucket"] == "previous" for entry in pack.provenance)
        assert not any(entry.get("dropped") for entry in pack.provenance)
        # Cast identity ships and is a real state image, not a composite.
        cast_entries = [entry for entry in shipped if entry["bucket"] == "cast"]
        assert cast_entries, "page pack must carry the visible cast state refs"
        assert all(
            _is_cast_state_ref(Path(entry["sources"][0])) for entry in cast_entries
        )
        # The pack preamble still names each panel slot for whatever panel
        # artwork ships; the prompt itself is the authored page, not a count of
        # input frames.
        assert "panel 1 source frame" in call["prompt"]
        assert EnsembleMediaRuntime.COMIC_PAGE_LEAD in call["prompt"]
        assert len(call["image_input"]) == len(shipped)
        # A page is the deliverable, drawn at the portrait GPT Image 2 offers
        # and at its top quality tier — not the 1K a frame is capped to for r2v
        # conditioning. `resolution` rides along for the nano-banana fallbacks,
        # and is dropped again for the primary, which has no such knob.
        assert call["aspect_ratio"] == "2:3"
        assert call["quality"] == "high"
        assert call["resolution"] == "4K"

    # ...and on the page's own MODEL, not just the page's resolution. The spec
    # branched to "comic_page" while the model chain still passed handler_name,
    # so every page was drawn at print proportions and 4K on
    # nano-banana-2-lite — the economy tier the frame lane uses precisely
    # because a frame is a conditioning image and a page is the thing a reader
    # looks at. Asserting the resolution alone is what let that survive.
    assert routes == ["comic_page"] * len(EXPECTED_PAGE_IDS)
    assert MODEL_ROUTES["comic_page"].primary == "openai/gpt-image-2"


def test_run_render_operation_dispatches_pages(monkeypatch, tmp_path: Path) -> None:
    import pipeline.ensemble.media_runtime as media_runtime

    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    monkeypatch.setattr(media_runtime, "get_handler", _PageFactory())
    graph = _comic_project(tmp_path)
    pipeline = _StubPipeline(tmp_path, graph, {"projectScopes": ["comic"]})

    report = run_render_operation(pipeline, "pages")

    assert report.operation == "page_generation"
    assert report.complete


def test_pages_operation_is_registered_everywhere() -> None:
    from pipeline.ensemble.cli import parse_args as ensemble_parse_args
    from pipeline.testbed.cli import MEDIA_OPERATIONS, parse_args as testbed_parse_args

    assert "pages" in RENDER_OPERATIONS
    assert "pages" in MEDIA_OPERATIONS
    assert testbed_parse_args(["--project-dir", ".", "--render", "pages"]).render == ["pages"]
    assert (
        ensemble_parse_args(["--project-dir", ".", "--render", "pages"]).render == "pages"
    )


# ── comic export (pages zip + PDF) ───────────────────────────────────────────


def _rendered_comic_runtime(tmp_path: Path) -> tuple[EnsembleMediaRuntime, NarrativeGraphV5]:
    graph = _comic_project(tmp_path)
    runtime = _runtime(tmp_path, graph)
    report = asyncio.run(runtime.render_pages())
    assert report.complete
    return runtime, graph


def test_render_export_comic_builds_pages_zip_and_pdf(tmp_path: Path) -> None:
    runtime, graph = _rendered_comic_runtime(tmp_path)
    # An authored zero-panel page must be accounted for, never silently lost.
    graph.pages.append(
        PageNode(page_id="page_scene_alpha_finale_02", scene_id="scene_alpha_finale", number=2)
    )

    report = asyncio.run(runtime.render_export())

    assert report.complete
    assert report.expected == ["export:comic"]
    assert report.completed == ["export:comic"]
    zip_path = tmp_path / "comic" / "export" / "project_project_story_order_comic_pages.zip"
    pdf_path = tmp_path / "comic" / "export" / "project_project_story_order_comic.pdf"
    assert zip_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF")
    with zipfile.ZipFile(io.BytesIO(zip_path.read_bytes())) as archive:
        names = set(archive.namelist())
        index = json.loads(archive.read("page_index.json").decode("utf-8"))
        delivered_pages = [archive.read(name) for name in sorted(names) if name.endswith(".jpg")]
    assert {
        "pages/001_page_scene_zulu_opening_01.jpg",
        "pages/002_page_scene_zulu_opening_02.jpg",
        "pages/003_page_scene_alpha_finale_01.jpg",
        "page_index.json",
    } == names
    assert index["pageCount"] == 3
    assert index["missingCount"] == 0
    assert index["emptyPages"] == ["page_scene_alpha_finale_02"]
    assert index["deliveryFormat"] == "JPEG"
    assert index["jpegQuality"] == 95
    assert index["jpegChromaSubsampling"] == "4:4:4"
    assert index["sourcePagesPreserved"] is True
    assert all(payload.startswith(b"\xff\xd8\xff") for payload in delivered_pages)
    assert [Image.open(io.BytesIO(payload)).size for payload in delivered_pages] == [
        (64, 32),
        (64, 32),
        (64, 32),
    ]
    # The authoritative source pages remain the original PNG objects.
    assert all(
        (tmp_path / page.media_artifact_id).read_bytes().startswith(b"\x89PNG")
        for page in graph.pages
        if page.media_artifact_id
    )
    exports = {node.export_id: node for node in graph.exports}
    assert set(exports) == {"export_comic"}
    assert exports["export_comic"].scope == "comic"
    assert exports["export_comic"].status == "complete"
    assert exports["export_comic"].artifact_id == "comic/export/project_project_story_order_comic.pdf"
    assert exports["export_comic"].size_bytes > 0
    # Stored checkpoint contract still restamps stable with the comic export.
    stamped = stamp_content_hash(graph)
    reloaded = NarrativeGraphV5.model_validate_json(stamped.model_dump_json())
    assert stamp_content_hash(reloaded).content_hash == reloaded.content_hash


def test_render_export_comic_fails_loudly_when_a_page_file_is_missing(tmp_path: Path) -> None:
    runtime, graph = _rendered_comic_runtime(tmp_path)
    (tmp_path / "comic" / "pages" / "page_scene_zulu_opening_02.png").unlink()

    report = asyncio.run(runtime.render_export())

    assert not report.complete
    assert report.failures == ["export:comic"]
    assert "page_scene_zulu_opening_02" in report.item_errors["export:comic"]
    # No partial zip/PDF deliverable survives on disk.
    assert not (tmp_path / "comic" / "export" / "project_project_story_order_comic_pages.zip").exists()
    assert not (tmp_path / "comic" / "export" / "project_project_story_order_comic.pdf").exists()


# ── shared archives from a scaffolded project dir ────────────────────────────


def _scaffolded_project(tmp_path: Path) -> NarrativeGraphV5:
    graph = _comic_project(tmp_path)
    for beat in graph.beats:
        hero = beat.timeline_slot.frames[0].frame_id
        rel = f"video/clips/{hero}.mp4"
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"mp4:" + beat.beat_id.encode())
        graph.video_clips.append(
            VideoClipNode(
                clip_id=f"clip_{beat.beat_id}",
                beat_id=beat.beat_id,
                hero_frame_id=hero,
                video_artifact_id=rel,
                status="complete",
            )
        )
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        stamp_content_hash(graph).model_dump_json(), encoding="utf-8"
    )
    return graph


def test_build_frame_images_zip_walks_the_project_dir(tmp_path: Path) -> None:
    _scaffolded_project(tmp_path)

    assembly = build_frame_images_zip(tmp_path)

    assert assembly.written == 3
    assert not assembly.missing
    with zipfile.ZipFile(assembly.archive_path) as archive:
        names = archive.namelist()
        index = json.loads(archive.read("frame_index.json").decode("utf-8"))
    # Story order (scene ordinals), not scene-id string order. Each image is
    # followed by the .txt carrying the prompt that produced it.
    assert names[:6] == [
        "frames/001_frame_beat_opening_first_01.png",
        "frames/001_frame_beat_opening_first_01.txt",
        "frames/002_frame_beat_opening_second_01.png",
        "frames/002_frame_beat_opening_second_01.txt",
        "frames/003_frame_beat_finale_only_01.png",
        "frames/003_frame_beat_finale_only_01.txt",
    ]
    assert index["imageCount"] == 3
    assert index["missingCount"] == 0
    assert index["projectId"] == "project_story_order"
    assert [row["promptPath"] for row in index["frames"]] == [
        "frames/001_frame_beat_opening_first_01.txt",
        "frames/002_frame_beat_opening_second_01.txt",
        "frames/003_frame_beat_finale_only_01.txt",
    ]


def test_build_video_clips_zip_walks_the_project_dir(tmp_path: Path) -> None:
    _scaffolded_project(tmp_path)

    assembly = build_video_clips_zip(tmp_path)

    assert assembly.written == 3
    with zipfile.ZipFile(assembly.archive_path) as archive:
        assert (
            archive.read("clips/001_beat_opening_first.mp4") == b"mp4:beat_opening_first"
        )
        index = json.loads(archive.read("clip_index.json").decode("utf-8"))
    assert index["clipCount"] == 3
    assert [row["beatId"] for row in index["clips"]] == [
        "beat_opening_first",
        "beat_opening_second",
        "beat_finale_only",
    ]


def test_strict_archive_fails_loudly_and_leaves_no_partial(tmp_path: Path) -> None:
    _scaffolded_project(tmp_path)
    (tmp_path / "frames" / "composed" / "frame_beat_opening_second_01_gen.png").unlink()

    with pytest.raises(ExportArchiveError, match="missing 1 entries"):
        build_frame_images_zip(tmp_path)
    target = tmp_path / "reports" / "exports" / "project_story_order_frame_images.zip"
    assert not target.exists()

    # Non-strict assembly ships, but the index marks the gap explicitly.
    assembly = build_frame_images_zip(tmp_path, strict=False)
    assert assembly.written == 2
    assert len(assembly.missing) == 1
    with zipfile.ZipFile(assembly.archive_path) as archive:
        index = json.loads(archive.read("frame_index.json").decode("utf-8"))
    assert index["missingCount"] == 1
    assert index["missing"][0]["frameId"] == "frame_beat_opening_second_01"
    assert index["missing"][0]["imagePath"] is None
