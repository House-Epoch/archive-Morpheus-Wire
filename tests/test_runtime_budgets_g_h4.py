"""G-H4 budgets + auto frameBudget vs test gen cap."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pipeline.runtime_budgets import (
    SPATIAL_BUDGET,
    BudgetError,
    apply_frame_gen_cap_to_frame_order,
    apply_frame_gen_cap_to_targets,
    assert_mapcog_act_batch_size,
    assert_mapcog_s0_slot_available,
    budget_defaults_public,
    clamp_cameras_per_beat,
    max_cameras_per_beat,
    resolve_frame_gen_cap,
)


def test_max_cameras_per_beat_default_q_d(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT", raising=False)
    assert max_cameras_per_beat() == 3
    assert clamp_cameras_per_beat(9) == 3
    assert clamp_cameras_per_beat(1) == 1
    monkeypatch.setenv("MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT", "2")
    assert clamp_cameras_per_beat(5) == 2


def test_apply_frame_gen_cap_trims_early_beats() -> None:
    targets = {
        "beat_a": 3,
        "beat_b": 3,
        "beat_c": 3,
        "beat_d": 3,
    }
    trimmed = apply_frame_gen_cap_to_targets(
        targets,
        5,
        beat_order=["beat_a", "beat_b", "beat_c", "beat_d"],
    )
    assert sum(trimmed.values()) == 5
    assert trimmed["beat_a"] >= 1
    assert trimmed["beat_d"] == 0 or sum(trimmed.values()) == 5


def test_apply_frame_gen_cap_no_op_when_under() -> None:
    targets = {"b1": 2, "b2": 2}
    assert apply_frame_gen_cap_to_targets(targets, 10) == targets


def test_frame_order_cap() -> None:
    order = [f"f_{i:03d}" for i in range(1, 21)]
    assert apply_frame_gen_cap_to_frame_order(order, 12) == order[:12]
    assert apply_frame_gen_cap_to_frame_order(order, None) == order


def test_resolve_frame_gen_cap_env_and_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_TEST_MAX_FRAMES", raising=False)
    assert resolve_frame_gen_cap(config={"testMaxFrames": 12}) == 12
    monkeypatch.setenv("MORPHEUSWIRE_TEST_MAX_FRAMES", "8")
    assert resolve_frame_gen_cap(config={"testMaxFrames": 12}) == 8  # env wins

    monkeypatch.delenv("MORPHEUSWIRE_TEST_MAX_FRAMES", raising=False)
    onboard = tmp_path / "source_files"
    onboard.mkdir()
    (onboard / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto", "testMaxFrames": 12}),
        encoding="utf-8",
    )
    assert resolve_frame_gen_cap(project_dir=tmp_path) == 12


def test_mapcog_s0_over_cap_raises() -> None:
    with pytest.raises(BudgetError) as exc:
        assert_mapcog_s0_slot_available(active=99)
    assert exc.value.code == SPATIAL_BUDGET
    assert "SPATIAL_BUDGET" in str(exc.value)


def test_mapcog_act_batch_over_cap() -> None:
    with pytest.raises(BudgetError) as exc:
        assert_mapcog_act_batch_size(10_000)
    assert exc.value.code == SPATIAL_BUDGET


def test_mapcog_act_batch_ok() -> None:
    assert assert_mapcog_act_batch_size(2) == 2


def test_budget_defaults_public_shape() -> None:
    d = budget_defaults_public()
    assert d["maxCamerasPerBeat"] >= 1
    assert "env" in d
    assert d["env"]["MORPHEUSWIRE_TEST_MAX_FRAMES"]


def test_probe_seed_auto_not_exact_twelve() -> None:
    from scripts.live_pipeline_probe import create_seed_description

    text = create_seed_description("auto", max_frames=12)
    assert "GLOBAL FRAME BUDGET: auto" in text
    assert "exactly 12" not in text
    assert "TEST HARNESS NOTE" in text
    assert "12" in text  # cap note mentions 12


def test_probe_seed_numeric_still_exact() -> None:
    from scripts.live_pipeline_probe import create_seed_description

    text = create_seed_description(24, max_frames=None)
    assert "exactly 24" in text
    assert "TEST HARNESS NOTE" not in text
