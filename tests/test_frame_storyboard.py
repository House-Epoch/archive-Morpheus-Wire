"""Part A — per-frame visual grounding + 3x3 scene storyboard.

Proves the standalone ``pipeline.graph.frame_storyboard`` module:

  1. ``select_storyboard_window`` — partial fill (<9), exact (==9), and the
     sliding 3x3 window for >9 frames, centered on the agent's own frame and
     clamped at scene edges.
  2. ``build_scene_storyboard`` — stitches a fixed 3x3 board at the module's
     canonical canvas size, tolerates blank/unreadable cells, burns labels.
  3. ``render_frame_grounding`` — with NO live engine (a forced placeholder
     path) returns both artifacts as existing PNGs and never raises.

All tests pass WITHOUT the directional Node engine / Chromium (CI/sandbox-safe):
the camera-view render falls through to the labeled placeholder tile.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.graph.frame_storyboard import (
    _SB_CANVAS_H,
    _SB_CANVAS_W,
    _SB_CELLS,
    build_scene_storyboard,
    render_frame_grounding,
    select_storyboard_window,
)


# ── 1. select_storyboard_window ───────────────────────────────────────────────


def test_window_partial_fill_pads_with_none() -> None:
    ids = ["f1", "f2", "f3", "f4"]
    win = select_storyboard_window(ids, None)
    assert len(win) == _SB_CELLS == 9
    # Partial fill in scene/frame order, remaining cells None.
    assert win[:4] == ["f1", "f2", "f3", "f4"]
    assert win[4:] == [None] * 5


def test_window_empty_is_all_none() -> None:
    assert select_storyboard_window([], None) == [None] * 9


def test_window_exact_nine_one_per_cell() -> None:
    ids = [f"f{i}" for i in range(1, 10)]
    win = select_storyboard_window(ids, "f5")
    assert win == ids
    assert len(win) == 9 and None not in win


def test_window_slides_and_centers_on_middle_frame() -> None:
    # 15 frames > 9 -> sliding 3x3 window centered on the agent's own frame.
    ids = [f"f{i:02d}" for i in range(1, 16)]  # f01..f15
    center = "f08"
    win = select_storyboard_window(ids, center)
    assert len(win) == 9
    # Center cell of the 3x3 board (index 4) == the agent's own frame.
    assert win[4] == center
    # Its nearest neighbors sit immediately before/after in scene order.
    assert win[3] == "f07"
    assert win[5] == "f09"
    assert win == [f"f{i:02d}" for i in range(4, 13)]  # f04..f12


def test_window_clamps_at_first_frame() -> None:
    ids = [f"f{i:02d}" for i in range(1, 16)]
    win = select_storyboard_window(ids, "f01")
    # Clamped at the start: first frame sits in cell 0, not the center.
    assert win == ids[:9]
    assert win[0] == "f01"
    assert win[4] == "f05"  # first frame is off-center (not padded past the scene)


def test_window_clamps_at_last_frame() -> None:
    ids = [f"f{i:02d}" for i in range(1, 16)]
    win = select_storyboard_window(ids, "f15")
    # Clamped at the end: last frame sits in cell 8, not the center.
    assert win == ids[-9:]
    assert win[-1] == "f15"
    assert win[4] == "f11"  # last frame off-center, board still full (no None pad)


def test_window_absent_center_behaves_as_first_window() -> None:
    ids = [f"f{i:02d}" for i in range(1, 16)]
    # center None or not present -> first-window case (start at frame 0).
    assert select_storyboard_window(ids, None) == ids[:9]
    assert select_storyboard_window(ids, "does_not_exist") == ids[:9]


# ── 2. build_scene_storyboard ─────────────────────────────────────────────────


def _tiny_png(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (64, 36), color).save(path)
    return path


def test_storyboard_canvas_size_and_writes_file(tmp_path: Path) -> None:
    a = _tiny_png(tmp_path / "a.png", (200, 60, 60))
    b = _tiny_png(tmp_path / "b.png", (60, 200, 60))
    c = _tiny_png(tmp_path / "c.png", (60, 60, 200))
    cells = [
        ("f1", a),
        ("f2", b),
        ("f3", c),
        (None, None),     # blank cell tolerated
    ]
    out = build_scene_storyboard(cells, out_path=tmp_path / "board.png")
    assert out is not None
    assert out.exists() and out.stat().st_size > 0
    with Image.open(out) as im:
        # Fixed 3x3 canvas at the module's LOCAL geometry constants.
        assert im.size == (_SB_CANVAS_W, _SB_CANVAS_H)


def test_storyboard_tolerates_all_blank_and_unreadable(tmp_path: Path) -> None:
    cells = [
        (None, None),
        ("only-label", None),                      # label, no image
        ("bad", tmp_path / "missing_does_not_exist.png"),  # unreadable image
    ]
    out = build_scene_storyboard(cells, out_path=tmp_path / "blank_board.png")
    assert out is not None and out.exists()
    with Image.open(out) as im:
        assert im.size == (_SB_CANVAS_W, _SB_CANVAS_H)


def test_storyboard_full_nine_cells(tmp_path: Path) -> None:
    pngs = [_tiny_png(tmp_path / f"c{i}.png", (i * 25 % 255, 80, 120)) for i in range(9)]
    cells = [(f"frame_{i}", p) for i, p in enumerate(pngs)]
    out = build_scene_storyboard(cells, out_path=tmp_path / "full.png")
    assert out is not None and out.exists()
    with Image.open(out) as im:
        assert im.size == (_SB_CANVAS_W, _SB_CANVAS_H)


def test_storyboard_extra_cells_truncated_to_nine(tmp_path: Path) -> None:
    # More than 9 cells: the stitch caps at 9 and still writes a valid board.
    cells = [(f"f{i}", None) for i in range(20)]
    out = build_scene_storyboard(cells, out_path=tmp_path / "trunc.png")
    assert out is not None and out.exists()
    with Image.open(out) as im:
        assert im.size == (_SB_CANVAS_W, _SB_CANVAS_H)


# ── 3. render_frame_grounding (NO live engine — placeholder path) ─────────────


def _frame_intent() -> dict:
    return {
        "placements": [
            {"entity_id": "cast_hero", "x": -0.4, "z": 0.2, "facing": "cast_foe",
             "looking_at": "cast_foe", "posture": "standing", "surface": "floor"},
            {"entity_id": "cast_foe", "x": 0.5, "z": -0.3, "facing": "cast_hero",
             "looking_at": "cast_hero", "posture": "sitting", "surface": "obj_chair"},
            {"entity_id": "prop_table", "x": 0.0, "z": 0.0, "facing": "",
             "looking_at": "", "posture": "standing", "surface": "floor"},
        ],
        "camera": {"mode": "focus", "x": 0.0, "z": 0.0, "facing": "north",
                   "on": "cast_hero", "ots": "", "angle": "front", "dist": 3.0},
    }


def _floorplan_dict() -> dict:
    return {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "walls": [
            {"side": "north", "desc": "window wall", "openings": []},
            {"side": "south", "desc": "fireplace", "openings": []},
        ],
        "objects": [
            {"object_id": "obj_chair", "desc": "armchair", "x": 0.5, "z": -0.3,
             "landmark": True},
        ],
    }


class _BoomProvider:
    """A provider whose every render op raises — forces the placeholder path."""

    def render_capture(self, *a, **k):
        raise RuntimeError("no node / chromium")

    def render_svg(self, *a, **k):
        raise RuntimeError("no node / chromium")


def test_grounding_returns_both_artifacts_with_none_provider(tmp_path: Path) -> None:
    # provider=None: the module lazily constructs the engine provider; with no
    # Node/Chromium the camera-view falls through to a placeholder tile. Either
    # way both artifacts must be existing PNG files and nothing may raise.
    result = render_frame_grounding(
        _floorplan_dict(), _frame_intent(),
        out_dir=tmp_path, frame_id="frame_001", provider=None,
    )
    assert set(result) == {"floorplan", "camera_view"}
    for key in ("floorplan", "camera_view"):
        path = result[key]
        assert path is not None
        assert Path(path).exists() and Path(path).stat().st_size > 0
        with Image.open(path) as im:
            assert im.size[0] > 0 and im.size[1] > 0


def test_grounding_forced_placeholder_with_boom_provider(tmp_path: Path) -> None:
    # A provider that raises on every op must NOT propagate; both artifacts are
    # produced as placeholders (floorplan is pure-Python; camera-view placeholder).
    result = render_frame_grounding(
        _floorplan_dict(), _frame_intent(),
        out_dir=tmp_path, frame_id="frame_boom", provider=_BoomProvider(),
    )
    assert result["floorplan"] is not None and Path(result["floorplan"]).exists()
    assert result["camera_view"] is not None and Path(result["camera_view"]).exists()


def test_grounding_never_raises_on_empty_inputs(tmp_path: Path) -> None:
    # No location, empty frame_intent, bogus provider -> still both PNGs, no raise.
    result = render_frame_grounding(
        None, {}, out_dir=tmp_path, frame_id="frame_empty", provider=_BoomProvider(),
    )
    for key in ("floorplan", "camera_view"):
        assert result[key] is not None and Path(result[key]).exists()


def test_grounding_accepts_location_object_with_floorplan(tmp_path: Path) -> None:
    # A LocationNode-like object exposing `.floorplan` is resolved correctly.
    class _Loc:
        floorplan = _floorplan_dict()

    result = render_frame_grounding(
        _Loc(), _frame_intent(),
        out_dir=tmp_path, frame_id="frame_obj", provider=_BoomProvider(),
    )
    assert Path(result["floorplan"]).exists()
    assert Path(result["camera_view"]).exists()
