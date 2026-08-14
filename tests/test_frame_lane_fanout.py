"""How the frame lane schedules its provider calls.

Two shapes, and both must work:

* ``blocking_agent`` (Story Atom wave 7) marked shots that return to a setup
  already drawn. Those chain **sequentially** so each one edits the previous
  still and the face stays put across a cut.
* It marked nothing. Every frame is then independent and they draw in
  **parallel** -- which is the ordinary case and must never be mistaken for an
  error. The Orchids Gambit carries 54 frames and not one ``position.reuse``.

The bug these tests pin: the parallel shape handed the whole wave to
``asyncio.gather`` with no bound, so an unchained film opened one provider call
per frame at once. Every other media lane (references, pages, restyle) already
gates its fan-out.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime


def _runtime() -> EnsembleMediaRuntime:
    """A runtime with only the state these scheduling paths touch.

    ``__init__`` builds provider clients and a project tree; the wave planner
    and the semaphore are pure and need neither.
    """
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime._frame_generate_semaphore = None
    return runtime


def _frame(frame_id: str, *, reuse_of: str = "", reuse_same: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        frame_id=frame_id,
        source_frame_id=frame_id,
        reuse_of_frame_id=reuse_of,
        reuse_same=reuse_same,
    )


def _graph(frames: list[SimpleNamespace]) -> SimpleNamespace:
    return SimpleNamespace(frames=frames)


def test_unmarked_frames_all_draw_together_in_one_parallel_wave() -> None:
    """Zero reuse marks is the ordinary case, not a failure to schedule.

    Live shape: The Orchids Gambit, 54 authored frames, no ``position.reuse``
    on any of them.
    """
    frames = [_frame(f"frame_{i:04d}") for i in range(1, 55)]
    waves = _runtime()._frame_reuse_waves(_graph(frames), frames)

    assert len(waves) == 1, "unchained frames must not be serialised"
    assert len(waves[0]) == 54
    assert {f.frame_id for f in waves[0]} == {f.frame_id for f in frames}


def test_a_marked_return_waits_for_the_setup_it_reuses() -> None:
    """The stairs case: A, cut away to B, back to A's setup as C.

    C shares >=75% of A's picture, so it must draw *after* A and edit A's
    still. B is independent and rides in the first wave.
    """
    a = _frame("frame_0015")
    b = _frame("frame_0016")
    c = _frame("frame_0017", reuse_of="frame_0015", reuse_same=92)
    frames = [a, b, c]

    waves = _runtime()._frame_reuse_waves(_graph(frames), frames)

    assert [[f.frame_id for f in wave] for wave in waves] == [
        ["frame_0015", "frame_0016"],
        ["frame_0017"],
    ]


def test_a_weak_match_is_not_a_chain() -> None:
    """Below the 75% gate the shots do not line up, so they draw in parallel.

    The over-the-shoulder reverse of a setup is a different picture; chaining
    it would feed the wrong still in as a base.
    """
    frames = [
        _frame("frame_0001"),
        _frame("frame_0002", reuse_of="frame_0001", reuse_same=40),
    ]
    waves = _runtime()._frame_reuse_waves(_graph(frames), frames)

    assert len(waves) == 1
    assert len(waves[0]) == 2


def test_a_reuse_chain_is_walked_one_link_at_a_time() -> None:
    """A -> B -> C each edit the previous still, so each gets its own wave."""
    frames = [
        _frame("frame_0001"),
        _frame("frame_0002", reuse_of="frame_0001", reuse_same=88),
        _frame("frame_0003", reuse_of="frame_0002", reuse_same=81),
    ]
    waves = _runtime()._frame_reuse_waves(_graph(frames), frames)

    assert [[f.frame_id for f in wave] for wave in waves] == [
        ["frame_0001"],
        ["frame_0002"],
        ["frame_0003"],
    ]


def test_a_reuse_cycle_still_schedules_every_frame() -> None:
    """A malformed mark must not drop frames or hang the planner.

    If wave 7 ever emits a cycle, the lane still has to draw all of it --
    silently scheduling nothing is how a job stalls at 0 artifacts.
    """
    frames = [
        _frame("frame_0001", reuse_of="frame_0002", reuse_same=90),
        _frame("frame_0002", reuse_of="frame_0001", reuse_same=90),
    ]
    waves = _runtime()._frame_reuse_waves(_graph(frames), frames)

    scheduled = [f.frame_id for wave in waves for f in wave]
    assert sorted(scheduled) == ["frame_0001", "frame_0002"]


def test_frame_semaphore_bounds_the_parallel_fan_out() -> None:
    """54 independent frames must not become 54 simultaneous provider calls.

    This is the whole point of the bound: unchained films are the common case,
    and an unbounded gather is a rate-limit refusal rather than a fast render
    -- with nothing drawn, indistinguishable from a silent stall.
    """
    runtime = _runtime()
    limit = runtime._frame_semaphore()._value
    assert limit >= 1

    peak = 0
    live = 0

    async def call() -> None:
        nonlocal peak, live
        async with runtime._frame_semaphore():
            live += 1
            peak = max(peak, live)
            await asyncio.sleep(0)
            live -= 1

    async def drive() -> None:
        await asyncio.gather(*(call() for _ in range(54)))

    asyncio.run(drive())

    assert peak <= limit, f"fan-out reached {peak}, above the {limit} bound"
    assert live == 0


def test_frame_concurrency_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_CONCURRENCY", "3")
    assert _runtime()._frame_semaphore()._value == 3


def test_frame_concurrency_survives_a_junk_env_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bad override must fall back, never crash the render before it starts."""
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_CONCURRENCY", "not-a-number")
    assert _runtime()._frame_semaphore()._value == (
        EnsembleMediaRuntime._FRAME_GENERATE_LIMIT
    )
