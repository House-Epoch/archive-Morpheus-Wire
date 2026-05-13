from __future__ import annotations

from pipeline.cast_identity_quality import (
    edit_distance_le_one,
    is_aggregate_cast_identifier,
    is_allowed_numbered_cast_name,
    suspicious_cast_name_reasons,
)
from pipeline import legacy_runner


def test_numbered_cast_names_allow_known_ordinal_roles() -> None:
    assert is_allowed_numbered_cast_name("Reporter 1")
    assert is_allowed_numbered_cast_name("alpha 5")
    assert not is_allowed_numbered_cast_name("Maya 5")
    assert not is_allowed_numbered_cast_name("Reporter One")


def test_aggregate_cast_identifier_detects_plural_groups() -> None:
    assert is_aggregate_cast_identifier("cast_crowd")
    assert is_aggregate_cast_identifier("cast_all_students")
    assert is_aggregate_cast_identifier("police_officers")
    assert not is_aggregate_cast_identifier("cast_reporter_1")
    assert not is_aggregate_cast_identifier("cast_maya")


def test_edit_distance_le_one_bounds_near_duplicate_names() -> None:
    assert edit_distance_le_one("maya", "maya")
    assert edit_distance_le_one("maya", "maia")
    assert edit_distance_le_one("maya", "may")
    assert not edit_distance_le_one("maya", "mario")


def test_suspicious_cast_name_reasons_flag_unusable_names() -> None:
    assert suspicious_cast_name_reasons("") == ["empty"]
    assert suspicious_cast_name_reasons("Maya 5") == ["contains digits"]
    assert suspicious_cast_name_reasons("Maya Canyon") == ["ends with location-like token"]
    assert suspicious_cast_name_reasons("Reporter 1") == []


def test_legacy_runner_keeps_compatibility_wrappers() -> None:
    assert legacy_runner._is_allowed_numbered_cast_name("Reporter 1")
    assert legacy_runner._is_aggregate_cast_identifier("cast_crowd")
    assert legacy_runner._edit_distance_le_one("maya", "maia")
    assert legacy_runner._suspicious_cast_name_reasons("Maya 5") == ["contains digits"]
