"""A run out of credit pauses at a clean seam, keeping everything it made.

There is no hold and no pre-charge, so the wallet can only be found empty
*after* a piece of work has been paid for. The rule is therefore not "stop the
moment the balance hits zero" — it is "finish the image, clip or wave you are
in, then stop at the seam". That is what the bounded overdraft buys.
"""
from __future__ import annotations

import pytest

from core.credit_stops import (
    DEFAULT_OVERDRAFT_FLOOR_CREDITS,
    OVERDRAFT_FLOOR_ENV,
    evaluate_stop,
    overdraft_floor_credits,
)


def test_a_healthy_balance_passes_every_checkpoint() -> None:
    for checkpoint in ("wave", "image", "clip", "export"):
        decision = evaluate_stop(120.0, checkpoint=checkpoint)
        assert decision.stop is False
        assert decision.reason == "within_balance"


def test_a_small_negative_keeps_going_so_the_piece_in_flight_survives() -> None:
    """Zero is not the stop line; the floor is.

    The work that emptied the wallet has already been charged. Stopping the
    instant the balance crosses zero would abandon the artifact that spend paid
    for, which costs the user money and gives them nothing.
    """
    decision = evaluate_stop(-5.0, checkpoint="image", floor_credits=20)

    assert decision.stop is False
    assert decision.balance_credits == -5.0


def test_past_the_floor_stops_and_says_how_to_resume() -> None:
    decision = evaluate_stop(-42.0, checkpoint="clip", floor_credits=20)

    assert decision.stop is True
    assert decision.reason == "out_of_credits"
    assert decision.short_credits == 42
    # The message is what a person reads, so it must say the work is safe.
    assert "saved" in decision.message
    assert "between clips" in decision.message


def test_the_floor_is_exact_not_approximate() -> None:
    floor = 20.0
    assert evaluate_stop(-19.99, checkpoint="wave", floor_credits=floor).stop is False
    assert evaluate_stop(-20.0, checkpoint="wave", floor_credits=floor).stop is True


def test_each_checkpoint_names_where_it_paused() -> None:
    assert "between writing passes" in evaluate_stop(-99, checkpoint="wave", floor_credits=1).message
    assert "between images" in evaluate_stop(-99, checkpoint="image", floor_credits=1).message
    assert "before the export" in evaluate_stop(-99, checkpoint="export", floor_credits=1).message


@pytest.mark.parametrize("raw, expected", [("35", 35.0), ("-35", 35.0), ("", DEFAULT_OVERDRAFT_FLOOR_CREDITS), ("junk", DEFAULT_OVERDRAFT_FLOOR_CREDITS)])
def test_the_floor_is_operator_configurable_and_sign_agnostic(monkeypatch, raw, expected) -> None:
    """An operator writing -35 and one writing 35 mean the same thing."""
    if raw:
        monkeypatch.setenv(OVERDRAFT_FLOOR_ENV, raw)
    else:
        monkeypatch.delenv(OVERDRAFT_FLOOR_ENV, raising=False)

    assert overdraft_floor_credits() == expected


def test_short_credits_rounds_up_so_a_top_up_actually_clears_the_debt() -> None:
    """Quoting 12 credits against a 12.4 debt leaves the user still stopped."""
    decision = evaluate_stop(-12.4, checkpoint="wave", floor_credits=1)

    assert decision.short_credits == 13
