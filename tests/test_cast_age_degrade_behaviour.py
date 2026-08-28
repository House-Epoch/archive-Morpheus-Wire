"""An empty cast age plate must degrade to the base WITHOUT failing the render.

This branch has now shipped broken twice, both times because no test ever
executed it -- the shared fixture's single cast always renders successfully, so
the degrade path was dead in CI and only live in production:

  1. It called `self._log(...)`, which is not a method on EnsembleMediaRuntime,
     raising AttributeError mid-render.
  2. After the retry stopped `continue`-ing, it fell through into the success
     path, which does `Path(output.image_path)` on an EMPTY output. Path("") is
     Path("."), so it tried to relocate a directory onto the age path and threw.
     Live on railway-dev 2026-07-25:
       cast_sister_wan:age_sister_wan_elder (cast_age):
       empty_output_degraded_to_base   -> job still exit 1

Both turned "one age plate came back empty" into a hard reference_build
failure -- the exact opposite of the degrade's purpose, and worse than the
original behaviour, which merely lost that age's states.

So this test drives the real branch: a handler that returns an empty
image_path for the AGE render only. Static checks cannot catch control flow.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from media.paths import cast_age_identity_path
from pipeline.graph.v5.models import NarrativeGraphV5

from tests.test_ensemble_media_runtime import _built_pipeline, _runtime

CAST_ID = "cast_mara"
AGE_ID = "elder"


class _EmptyAgeHandler:
    """cast_image handler whose AGE renders come back empty."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.age_attempts = 0
        # Target the age plate by its REAL path, not a filename guess. It lives
        # at cast/composites/<cast>_<age>_ref.png -- beside the base composite,
        # not under cast/variants where the state plates go. Guessing sent the
        # empty output to a state instead and the branch stayed untested.
        self.age_rel = cast_age_identity_path(CAST_ID, AGE_ID)

    async def __aenter__(self) -> "_EmptyAgeHandler":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def generate(self, inp):  # noqa: ANN001 - mirrors handler duck-type
        output_dir = Path(inp.output_dir)
        target = getattr(inp, "output_path", None)
        path = Path(target) if target else (
            output_dir / "cast" / "composites" / f"{inp.cast_id}_ref.png"
        )
        if path.as_posix().endswith(self.age_rel):
            self.age_attempts += 1
            return SimpleNamespace(image_path=None)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"png:" + path.name.encode())
        return SimpleNamespace(image_path=path)


@pytest.fixture()
def _pipeline_with_empty_ages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    pipeline = _built_pipeline(tmp_path)
    # The shared fixture graph has ZERO ages (`graph.ages == []`), so the whole
    # base -> age -> state cascade never executes and the degrade branch is
    # unreachable. That absence is precisely why this shipped broken twice, so
    # the age has to be authored here rather than assumed.
    from pipeline.graph.v5.models import CastAgeNode

    graph = pipeline._graph()
    cast = graph.cast[0]
    # The first/only authored age is deliberately the base identity alias.
    # Give the cast a real base period before the elder period so this fixture
    # exercises the generated age-plate branch instead of the alias shortcut.
    graph.ages.extend(
        [
            CastAgeNode(
                age_id=f"age_{cast.cast_id}_default",
                cast_id=cast.cast_id,
                source_age_id="default",
                label="Default",
                states=list(cast.states),
            ),
            CastAgeNode(
                age_id=f"age_{cast.cast_id}_{AGE_ID}",
                cast_id=cast.cast_id,
                source_age_id=AGE_ID,
                label="Elder",
                states=list(cast.states),
            ),
        ]
    )
    pipeline._save_graph()
    runtime = _runtime(pipeline)
    handler = _EmptyAgeHandler("cast_image")
    real_handler = runtime._handler

    def _patched(name: str):
        if name == "cast_image":
            return handler
        return real_handler(name)

    monkeypatch.setattr(runtime, "_handler", _patched)
    return pipeline, runtime, handler


def test_empty_age_plate_does_not_raise(_pipeline_with_empty_ages) -> None:
    _pipeline, runtime, _handler = _pipeline_with_empty_ages
    # The whole point: this used to throw AttributeError, then TypeError on
    # Path(""). It must simply return a report.
    report = asyncio.run(runtime.render_references())
    assert report is not None


def test_empty_age_plate_does_not_fail_the_render(_pipeline_with_empty_ages) -> None:
    _pipeline, runtime, _handler = _pipeline_with_empty_ages
    report = asyncio.run(runtime.render_references())
    # A cast base exists, so the age degrades onto it. Nothing here is fatal:
    # report.failures is what drives MediaRenderReport.complete -> exit code.
    assert [f for f in report.failures if "cast_age" in f] == []


def test_empty_age_plate_is_recorded_not_hidden(_pipeline_with_empty_ages) -> None:
    _pipeline, runtime, _handler = _pipeline_with_empty_ages
    report = asyncio.run(runtime.render_references())
    degraded = [k for k in report.item_errors if "cast_age" in k]
    notes = " ".join(report.notes)
    # Degrading silently would be its own bug; the operator must still see it.
    assert degraded or "cast_age" in notes


def test_age_render_is_retried_before_degrading(_pipeline_with_empty_ages) -> None:
    _pipeline, runtime, handler = _pipeline_with_empty_ages
    asyncio.run(runtime.render_references())
    # Retry then degrade -- a single attempt means the retry never ran.
    assert handler.age_attempts >= 2


def test_cast_still_stamps_so_the_references_gate_can_open(
    _pipeline_with_empty_ages,
) -> None:
    pipeline, runtime, _handler = _pipeline_with_empty_ages
    asyncio.run(runtime.render_references())
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    cast = graph.cast[0]
    # references_rendered requires every cast base state to carry a reference.
    # If a degraded age broke that, the project would wedge at
    # generating_references exactly as the original bug class did.
    assert cast.states[0].reference_artifact_ids
