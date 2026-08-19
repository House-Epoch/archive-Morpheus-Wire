from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

from pipeline.storyatom.package_smoke import (
    build_package_smoke_trace,
    write_package_smoke_trace,
)


FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_wave4_20260818"
)
CURRENT_FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_reference_contract_20260818"
)
EXPECTED_TRACE_HASH = "b57323b0f9aa37c80cd3ad43d230602e4fed29ee950ca2ffbc32151047b9bba4"
EXPECTED_CURRENT_TRACE_HASH = "f88e7e5c2391ddf10ae27a7d09de4dcc8000b848b21df07a42cfddd61782433f"


def test_orchid_package_trace_is_deterministic_and_media_free(
    tmp_path: Path,
    monkeypatch,
) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("package smoke must not use network, subprocesses, or providers")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)

    first = write_package_smoke_trace(
        FIXTURE,
        tmp_path / "first",
        scope="feature-length",
    )
    second = write_package_smoke_trace(
        FIXTURE,
        tmp_path / "second",
        scope="feature-length",
    )

    assert first == second
    assert first["report"]["traceHash"] == EXPECTED_TRACE_HASH
    assert first["report"]["providerCalls"] == 0
    assert first["report"]["mediaExecution"] == "disabled"
    for name in ("report.json", "packages.jsonl", "gaps.jsonl", "summary.txt"):
        assert (tmp_path / "first" / name).read_bytes() == (
            tmp_path / "second" / name
        ).read_bytes()
    assert {path.suffix for path in (tmp_path / "first").iterdir()} <= {
        ".json",
        ".jsonl",
        ".txt",
    }


def test_orchid_package_trace_exposes_the_exact_observed_drops() -> None:
    trace = build_package_smoke_trace(FIXTURE, scope="feature-length")
    report = trace["report"]

    assert report["authority"] == {
        "lane": "storyatom_package",
        "packageNative": True,
        "authoringRevision": "sha256:ae53902b32fc3a37356c54986df8c0a63cc143986d5c88d6181ef16e65f40f48",
        "scope": "feature-length",
        "handoffAvailable": True,
    }
    assert report["packages"]["declaredCount"] == 149
    assert report["packages"]["consumedCount"] == 149
    assert report["packages"]["byKind"] == {
        "location_base": 17,
        "location_variant": 108,
        "prop_base": 9,
        "prop_variant": 15,
    }
    assert report["gaps"] == {
        "count": 10,
        "byKind": {"state_cast_missing": 10},
    }
    assert report["coverage"]["propBases"]["complete"] is True
    assert report["coverage"]["propModes"]["complete"] is True
    assert report["coverage"]["locationBases"]["complete"] is True
    assert report["coverage"]["castStates"]["authoredCount"] == 10
    assert report["coverage"]["castStates"]["packagedCount"] == 0
    assert report["drops"]["castStates"] == sorted(
        {
            "state_a_qiao_servant",
            "state_commander_zhao_military",
            "state_lin_working",
            "state_madame_chou_mistress",
            "state_mei_after_release",
            "state_mei_bridal_red",
            "state_mei_rehearsal_week",
            "state_min_zhu_first_meetings",
            "state_min_zhu_wager_night",
            "state_sister_wan_chaperone",
        }
    )


def test_orchid_package_trace_preserves_exact_package_order_and_authored_payload() -> None:
    trace = build_package_smoke_trace(FIXTURE, scope="feature-length")
    rows = trace["packages"]

    assert [row["sequence"] for row in rows] == list(range(1, 150))
    assert [row["packageId"] for row in rows] == trace["report"]["packages"][
        "orderedIds"
    ]
    assert rows[0]["authoredPackage"]["package_id"] == rows[0]["packageId"]
    assert all(row["packageHash"] for row in rows)
    assert len({row["packageHash"] for row in rows}) == 149


def test_current_orchid_trace_exercises_supplied_and_generated_branches() -> None:
    state = json.loads(
        (CURRENT_FIXTURE / "smoke_production_state.json").read_text(encoding="utf-8")
    )
    trace = build_package_smoke_trace(
        CURRENT_FIXTURE,
        scope="feature-length",
        state=state,
    )
    report = trace["report"]

    assert report["traceHash"] == EXPECTED_CURRENT_TRACE_HASH
    assert report["providerCalls"] == 0
    assert report["packages"]["declaredCount"] == 250
    assert report["packages"]["byEffectiveBranch"] == {
        "gen_reference": 50,
        "supplied_reference": 3,
    }
    supplied = {
        row["packageId"]: row["suppliedAsset"]
        for row in trace["packages"]
        if row["effectiveSelectedBranch"] == "supplied_reference"
    }
    assert supplied == {
        "pkg_cast_mei": "smoke_assets/cast_mei.supplied.txt",
        "pkg_loc_alley": "smoke_assets/loc_alley.supplied.txt",
        "pkg_prop_carriage": "smoke_assets/prop_carriage.supplied.txt",
    }
    assert all(
        row["authoredSelectedBranch"] == "gen_reference"
        for row in trace["packages"]
        if row["packageId"] in supplied
    )
    packages = {row["packageId"]: row["authoredPackage"] for row in trace["packages"]}
    assert packages["pkg_cast_aqiao_state_aqiao_brushing"]["parent_package_id"] == (
        "pkg_cast_aqiao_age_aqiao_child"
    )
    assert packages["pkg_cast_mei_state_mei_rehearsal"]["parent_package_id"] == (
        "pkg_cast_mei_age_mei_adult"
    )
    assert packages["pkg_cast_sister_wan_state_sister_wan_chair"][
        "parent_package_id"
    ] == "pkg_cast_sister_wan_age_sister_wan_adult"
    assert report["gaps"] == {
        "count": 5,
        "byKind": {
            "state_age_variant_missing": 4,
            "state_cast_missing": 1,
        },
    }
    assert set(report["drops"]) == {"castStates", "propModes"}
    assert {path.suffix for path in (CURRENT_FIXTURE / "smoke_assets").iterdir()} == {
        ".txt"
    }
