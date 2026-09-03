"""Native media executor: renders Studio media from graph-v5 with no legacy pass."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

from media.paths import prop_image_path, prop_state_grid_path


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


