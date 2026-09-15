"""Comic pages render on GPT Image 2 or they do not render.

Product lock: the page is the deliverable a reader looks at, and the model
choice IS the product. Slice 0 of the comics Goal Lock is the enforcement of
that in code, and it had four holes, all of which compounded:

1. The route carried `["google/nano-banana-2", "google/nano-banana-pro"]` as
   fallback, and `_run_model_chain` walks the whole chain on ANY terminal
   failure -- not just transient ones. One content or capacity rejection
   shipped a nano page.
2. `FrameHandler.generate` reaches around the chain twice more on failure:
   capacity rescue (nano-banana-pro) and the Grok Imagine rescue.
3. Nothing asserted or even recorded which model drew a page. The `frame`
   branch of the package executor stamped full provider evidence; the page
   branch stamped a content hash. Pages were the least auditable lane in the
   pipeline while carrying the strictest lock.
4. The page reference pack was unbounded and only warned when it exceeded the
   provider's image ceiling -- so a dense page was rejected BY the provider and
   fell through hole 1. Holes 1 and 4 together meant the very first dense page
   could violate the lock with no durable evidence that it had.

The geometry half of the lock is amended, not relaxed: GPT Image 2 offers
1:1 / 3:2 / 2:3 only, so the "2:3 or 3:4" the lock originally allowed cannot
both hold. 2:3 stands; moving pages off GPT Image 2 to reach 3:4 does not.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.handlers.base import BaseHandler
from pipeline.handlers.models import (
    COMIC_PAGE_MODEL,
    COMIC_PAGE_REFERENCE_MODE,
    COMIC_PAGE_ROUTE,
    MODEL_ROUTES,
    RESOLUTION_SPECS,
    ComicPageProviderLockError,
    assert_comic_page_model,
)
from pipeline.handlers.reference_pack import (
    PAGE_MAX_INPUT_IMAGES,
    build_reference_pack,
)


class _Chain(BaseHandler):
    handler_name = "frame"

    async def generate(self, inp: Any) -> Any:  # pragma: no cover - unused
        return inp


def _terminal_failure(model: str) -> dict[str, Any]:
    return {
        "id": f"failed-{model}",
        "status": "failed",
        "error": "Your request was rejected by the safety system",
    }


def _transient_failure(model: str) -> dict[str, Any]:
    # The one classification that arms BOTH rescue paths -- so the page lane's
    # refusal is tested against the case where a frame would be rescued.
    return {
        "id": f"busy-{model}",
        "status": "failed",
        "error": "upstream service unavailable, please retry",
    }


# ── 1. The chain has nowhere else to go ────────────────────────────


def test_the_page_route_carries_no_fallback() -> None:
    assert MODEL_ROUTES[COMIC_PAGE_ROUTE].primary == COMIC_PAGE_MODEL
    assert MODEL_ROUTES[COMIC_PAGE_ROUTE].fallback == []


def test_a_terminal_page_failure_never_walks_to_another_model() -> None:
    """The frame lane deliberately does walk; the page lane must not.

    `_run_model_chain` does not distinguish terminal from transient when
    deciding to continue -- it continues on both -- so an empty chain is the
    only thing that stops it.
    """
    tried: list[str] = []

    async def run(route: str, **inputs: Any) -> tuple[dict[str, Any], str]:
        handler = _Chain(replicate_token="token")

        async def predict(model: str, _input: dict[str, Any], *, extra_headers: dict | None = None):
            tried.append(model)
            return _terminal_failure(model)

        async def resolve(prediction: dict[str, Any], *, extra_headers: dict | None = None):
            return prediction

        handler._replicate_predict = predict  # type: ignore[method-assign]
        handler._resolve_prediction = resolve  # type: ignore[method-assign]
        handler._track_replicate_cost = lambda **_k: None  # type: ignore[method-assign]
        return await handler._run_model_chain(route, {"prompt": "a page", **inputs})

    prediction, model = asyncio.run(run(COMIC_PAGE_ROUTE, aspect_ratio="2:3", quality="high"))

    assert tried == [COMIC_PAGE_MODEL], tried
    assert model == COMIC_PAGE_MODEL
    assert prediction["status"] == "failed"

    tried.clear()
    asyncio.run(run("frame", resolution="1K"))
    assert len(tried) > 1, "the frame lane still has a fallback; this is a page-only lock"


# ── 2. The rescues that reach around the chain ─────────────────────


def _frame_input(tmp_path: Path, *, mode: str):
    from pipeline.handlers.models import FrameInput

    return FrameInput(
        frame_id="page_0001" if mode == COMIC_PAGE_REFERENCE_MODE else "frame_0001",
        prompt="Wren reaches the brass door in the rain.",
        reference_images=[],
        output_dir=tmp_path,
        reference_mode=mode,
    )


async def _render(tmp_path: Path, *, mode: str) -> tuple[Any, list[str]]:
    """Run FrameHandler.generate with every provider path failing terminally."""
    from pipeline.handlers.frame import FrameHandler

    reached: list[str] = []
    handler = FrameHandler(replicate_token="token")

    async def chain(route: str, _input: dict[str, Any], **_kwargs: Any):
        reached.append(f"chain:{route}")
        return _transient_failure(MODEL_ROUTES[route].primary), MODEL_ROUTES[route].primary

    async def capacity(*_args: Any, **_kwargs: Any):
        reached.append("capacity_rescue")
        return None

    async def xai(*_args: Any, **_kwargs: Any):
        reached.append("xai_rescue")
        return None

    handler._run_model_chain = chain  # type: ignore[method-assign]
    handler._try_capacity_rescue = capacity  # type: ignore[method-assign]
    handler._try_xai_image_rescue = xai  # type: ignore[method-assign]
    handler.upload_many = lambda paths: asyncio.sleep(0, result=[])  # type: ignore[method-assign]

    async with handler:
        output = await handler.generate(_frame_input(tmp_path, mode=mode))
    return output, reached


def test_a_failed_page_is_not_rescued_onto_another_model(tmp_path: Path) -> None:
    output, reached = asyncio.run(_render(tmp_path, mode=COMIC_PAGE_REFERENCE_MODE))

    assert reached == [f"chain:{COMIC_PAGE_ROUTE}"], reached
    assert "capacity_rescue" not in reached
    assert "xai_rescue" not in reached
    assert output.success is False


def test_a_failed_frame_still_gets_both_rescues(tmp_path: Path) -> None:
    """The lock is page-only; removing the frame lane's rescues is not the ask."""
    _output, reached = asyncio.run(_render(tmp_path, mode="frame"))

    assert reached == ["chain:frame", "capacity_rescue", "xai_rescue"], reached


# ── 3. What drew the page is asserted and recorded ─────────────────


def test_the_lock_refuses_an_unnamed_or_off_model_page() -> None:
    assert assert_comic_page_model(COMIC_PAGE_MODEL) == COMIC_PAGE_MODEL
    for drew in ("", None, "google/nano-banana-2", "google/nano-banana-pro", "local/title_card"):
        with pytest.raises(ComicPageProviderLockError):
            assert_comic_page_model(drew, page_id="page_0001")


def test_a_page_drawn_off_model_fails_instead_of_shipping(tmp_path: Path) -> None:
    """The media workflow's page lane, end to end, with an off-model provider."""
    from tests.test_media_workflow import RecordingHandler, _project
    from pipeline.media.workflow import run_page_generation

    nodes = [
        {"cid": "page_0001", "fields": {"number": 1}},
        {
            "cid": "panel_page_0001_0001",
            "fields": {
                "page_id": "page_0001",
                "delivery_order": 1,
                "description": "Wren reaches the brass door.",
                "size": "full page",
                "dialogue": [],
            },
        },
        {
            "cid": "image_panel_page_0001_0001",
            "fields": {
                "of": "panel_page_0001_0001",
                "prompt": "Wren reaches the brass door in the rain.",
            },
        },
    ]

    project = _project(tmp_path / "locked", nodes)
    handler = RecordingHandler(model_used="google/nano-banana-2")
    report = asyncio.run(run_page_generation(project, handler=handler, require_spend=False))

    assert report.rendered == []
    assert [entry["id"] for entry in report.failed] == ["page_0001"]
    assert "ComicPageProviderLockError" in json.dumps(report.failed)
    assert COMIC_PAGE_MODEL in json.dumps(report.failed)
    # And the page did not land as a finished artifact.
    state = json.loads((project / "graph/production_state.json").read_text(encoding="utf-8"))
    assert "page_0001" not in state.get("artifacts", {})

    # The same page, drawn by the locked model, still ships.
    allowed = _project(tmp_path / "allowed", nodes)
    ok = asyncio.run(run_page_generation(allowed, handler=RecordingHandler(), require_spend=False))
    assert ok.rendered == ["comic/pages/page_0001.png"]


# ── 4. The pack is bounded, and says what it dropped ───────────────


def _refs(tmp_path: Path, spec: dict[str, int]) -> list[Path]:
    """Build reference files whose paths classify into the named buckets."""
    from PIL import Image

    made: list[Path] = []
    for folder, count in spec.items():
        for index in range(count):
            # The bucket is decided by the project-relative path prefix
            # (media.paths.KIND_BY_PREFIX), not by the file name.
            path = tmp_path / "project" / folder / f"ref_{index:02d}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (32, 32), (10 + index, 20, 30)).save(path)
            made.append(path)
    return made


def _packed(result) -> list[dict]:
    return [row for row in result.provenance if row.get("packed")]


def _dropped(result, reason: str) -> list[dict]:
    return [row for row in result.provenance if row.get("drop_reason") == reason]


def test_a_dense_page_pack_is_trimmed_to_the_provider_ceiling(tmp_path: Path) -> None:
    # Far past the ceiling in the buckets a dense page actually fills.
    references = _refs(tmp_path, {"frames/composed": 12, "cast/variants": 6, "props": 4, "locations": 3})

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="A dense page.",
        reference_images=references,
        reference_mode=COMIC_PAGE_REFERENCE_MODE,
    )

    assert len(pack.reference_images) <= PAGE_MAX_INPUT_IMAGES
    assert len(_packed(pack)) == len(pack.reference_images)
    # It shipped the trim on the record rather than silently.
    drops = _dropped(pack, "page_provider_image_limit")
    assert drops, "an over-limit page pack must record what it dropped"
    assert all(row["packed"] == "" and row["dropped"] for row in drops)


def test_the_trim_gives_up_context_before_it_gives_up_panels(tmp_path: Path) -> None:
    """Panels are the page's own artwork; everything else goes first."""
    references = _refs(tmp_path, {"frames/composed": 10, "cast/variants": 6, "props": 4, "locations": 3})

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="A dense page.",
        reference_images=references,
        reference_mode=COMIC_PAGE_REFERENCE_MODE,
    )

    buckets = [row["bucket"] for row in _packed(pack)]
    assert buckets.count("panel") == 10, "every panel survived"
    assert {row["bucket"] for row in _dropped(pack, "page_provider_image_limit")} <= {
        "misc", "previous", "presence", "prop", "cast", "location", "directional",
    }


@pytest.mark.parametrize(
    ("sheet_kwargs", "sheet_bucket"),
    [
        ({"prompt_sheet_nodes_text": "Page packet instructions."}, "prompt_sheet_nodes"),
        ({"include_prompt_image": True}, "prompt_sheet"),
    ],
)
def test_the_rendered_prompt_text_is_never_what_gets_dropped(
    tmp_path: Path, sheet_kwargs: dict, sheet_bucket: str
) -> None:
    """A dropped prompt sheet removes authored instructions from the page."""
    references = _refs(tmp_path, {"frames/composed": 20})

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="A dense page. " * 400,
        reference_images=references,
        reference_mode=COMIC_PAGE_REFERENCE_MODE,
        **sheet_kwargs,
    )

    buckets = [row["bucket"] for row in _packed(pack)]
    assert len(pack.reference_images) <= PAGE_MAX_INPUT_IMAGES
    assert sheet_bucket in buckets
    # The sheet costs a slot, so the panels absorbed the difference.
    assert buckets.count("panel") == PAGE_MAX_INPUT_IMAGES - 1


def test_the_protocol_preamble_describes_exactly_what_shipped(tmp_path: Path) -> None:
    """The preamble numbers the images in send order; a trim must move with it."""
    references = _refs(tmp_path, {"frames/composed": 20})

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="A dense page.",
        reference_images=references,
        reference_mode=COMIC_PAGE_REFERENCE_MODE,
    )

    described = pack.prompt_text.count("source frame")
    assert described == len(pack.reference_images) == PAGE_MAX_INPUT_IMAGES
    assert f"  {PAGE_MAX_INPUT_IMAGES + 1}." not in pack.prompt_text


def test_a_frame_pack_is_untouched_by_the_page_bound(tmp_path: Path) -> None:
    """Frames keep the old warn-and-ship: their lane has a fallback chain."""
    references = _refs(tmp_path, {"cast/variants": 8, "props": 6, "locations": 5})

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="A frame.",
        reference_images=references,
        reference_mode="frame",
    )

    assert not _dropped(pack, "page_provider_image_limit")


# ── 5. Geometry: the amended half of the lock ──────────────────────


def test_the_page_aspect_is_one_the_locked_provider_actually_offers() -> None:
    spec = RESOLUTION_SPECS[COMIC_PAGE_ROUTE]
    # GPT Image 2's complete aspect_ratio set.
    assert spec.aspect_ratio in {"1:1", "3:2", "2:3"}
    assert spec.aspect_ratio == "2:3"
    assert spec.quality == "high"
    # 3:4 is withdrawn from the lock, not worked around by changing provider.
    assert spec.aspect_ratio != "3:4"
    assert MODEL_ROUTES[COMIC_PAGE_ROUTE].primary == "openai/gpt-image-2"


# ── 6. The package executor records it, like the frame lane does ───


def _page_generate(model: str, drawn: list[str]):
    from types import SimpleNamespace

    async def generate(_name: str, payload: Any) -> Any:
        drawn.append(getattr(payload, "reference_mode", ""))
        out = Path(payload.output_dir) / "provider" / f"{payload.frame_id}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"page")
        return SimpleNamespace(
            image_path=out, model_used=model, error=None, error_detail=None,
            provider="replicate", cost_usd=0.25,
        )

    return generate


def _execute_page(project_root: Path, *, model: str):
    from tests.test_storyatom_packages import PAGE, _manifest, _project_with_handoff
    from pipeline.storyatom.packages.execute import execute_packages

    # No cast/prop/place bindings: this exercises the render + stamp path, not
    # the reference resolver, which has its own tests.
    page = {**PAGE, "reference_bindings": {
        "cast": [], "presence": [], "props": [], "places": [], "carried": []}}
    drawn: list[str] = []
    project = _project_with_handoff(project_root, _manifest(page))
    report = asyncio.run(
        execute_packages(
            project,
            generate=_page_generate(model, drawn),
            kinds=["comic_page"],
            scope="short-film",
        )
    )
    state = json.loads(
        (project / "graph" / "production_state.json").read_text(encoding="utf-8")
    )
    return report, state, drawn


def test_the_package_executor_stamps_provider_evidence_for_a_page(tmp_path: Path) -> None:
    """Parity with the `frame` branch, which has always stamped this."""
    report, state, drawn = _execute_page(tmp_path / "ok", model=COMIC_PAGE_MODEL)

    assert report.failed == []
    assert drawn == [COMIC_PAGE_REFERENCE_MODE]
    stamped = state["artifacts"]["page_0001"]
    # `model` was empty on this branch; it is the field reconciliation reads.
    assert stamped["model"] == COMIC_PAGE_MODEL
    assert stamped["provider_model_lock"] == COMIC_PAGE_MODEL
    assert stamped["status"] == "complete"
    # The evidence the frame lane records and the page lane used not to.
    for key in ("exact_provider_prompt", "provider_reference_order", "provider_result",
                "story_atom_package", "artifact_content_hash", "reference_packing"):
        assert key in stamped, key


def test_the_package_executor_refuses_an_off_model_page(tmp_path: Path) -> None:
    report, state, _ = _execute_page(tmp_path / "off", model="google/nano-banana-pro")

    assert report.failed == ["page_0001"]
    assert "ComicPageProviderLockError" in json.dumps(report.item_errors)
    assert COMIC_PAGE_MODEL in json.dumps(report.item_errors)
    # Nothing was stamped complete off-model.
    assert state.get("artifacts", {}).get("page_0001", {}).get("status") != "complete"
