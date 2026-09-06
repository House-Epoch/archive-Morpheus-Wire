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
LOSSY_FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_reference_contract_20260818"
)
CANONICAL_FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_confident_short_film_20260818"
)
EXPECTED_TRACE_HASH = "13fa1f8088aad20180010364fc02edcde5b49df8dc951327a964f3923781704f"
# acc3ade8 made authored generation authoritative over mutable upload aliases:
# three accidental supplied roots disappear; exact source/order/readiness do
# not change. See MS Package Smoke Baseline Audit for the structural proof.
EXPECTED_CURRENT_TRACE_HASH = "bab5748da3b6a6d63b5d7b9c597de056da48b7194256e1cd9a08b880ea814729"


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


def test_current_orchid_trace_preserves_authored_generation_over_upload_aliases() -> None:
    state = json.loads(
        (LOSSY_FIXTURE / "smoke_production_state.json").read_text(encoding="utf-8")
    )
    trace = build_package_smoke_trace(
        LOSSY_FIXTURE,
        scope="feature-length",
        state=state,
    )
    report = trace["report"]

    assert report["traceHash"] == EXPECTED_CURRENT_TRACE_HASH
    assert report["providerCalls"] == 0
    assert report["packages"]["declaredCount"] == 250
    assert report["packages"]["byEffectiveBranch"] == {
        "gen_reference": 53,
    }
    assert report["packages"]["byReadiness"] == {
        "ready_for_generation": 44,
        "waiting_for_parent": 206,
    }
    assert report["contractAudit"] == {
        "complete": True,
        "issueCount": 0,
        "issues": [],
    }
    assert report["suppliedEntityKinds"] == []
    supplied = {
        row["packageId"]: row["suppliedAsset"]
        for row in trace["packages"]
        if row["effectiveSelectedBranch"] == "supplied_reference"
    }
    assert supplied == {}
    uploaded_roots = {"pkg_cast_mei", "pkg_loc_alley", "pkg_prop_carriage"}
    assert len(uploaded_roots & {row["packageId"] for row in trace["packages"]}) == 3
    assert all(
        row["authoredSelectedBranch"] == row["effectiveSelectedBranch"] == "gen_reference"
        for row in trace["packages"]
        if row["packageId"] in uploaded_roots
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
    assert report["graphHandoffObservation"]["complete"] is False
    assert report["graphHandoffObservation"]["issueCount"] == 204
    assert report["graphHandoffObservation"]["dialogue"][
        "claimedMoreThanOnce"
    ] == [f"dlg_{number:04d}" for number in range(26, 41)]
    assert report["graphHandoffObservation"]["scenePartition"]["unclaimed"] == [
        "chr_0014", "chr_0015", "chr_0016",
    ]
    assert {path.suffix for path in (LOSSY_FIXTURE / "smoke_assets").iterdir()} == {
        ".txt"
    }


def test_current_orchid_trace_fails_the_declared_short_film_handoff() -> None:
    state = json.loads(
        (LOSSY_FIXTURE / "smoke_production_state.json").read_text(encoding="utf-8")
    )
    expectations = json.loads(
        (LOSSY_FIXTURE / "desired_short_film_handoff.json").read_text(
            encoding="utf-8"
        )
    )
    report = build_package_smoke_trace(
        LOSSY_FIXTURE,
        scope="feature-length",
        state=state,
        expectations=expectations,
    )["report"]

    assert report["expectations"]["complete"] is False
    assert {
        failure["code"] for failure in report["expectations"]["failures"]
    } == {
        "scope_mismatch",
        "clip_count_below_minimum",
        "gap_count_mismatch",
        "drop_count_mismatch",
        "graph_handoff_incomplete",
        "supplied_entity_kind_missing",
    }
    assert report["expectations"]["frameGuideObservation"] == {
        "guide": 24,
        "actual": 0,
        "delta": -24,
    }


def test_canonical_frozen_graph_is_the_complete_media_free_smoke_source() -> None:
    state = json.loads(
        (CANONICAL_FIXTURE / "smoke_production_state.json").read_text(
            encoding="utf-8"
        )
    )
    expectations = json.loads(
        (CANONICAL_FIXTURE / "expectations.json").read_text(encoding="utf-8")
    )
    trace = build_package_smoke_trace(
        CANONICAL_FIXTURE,
        scope="short-film",
        state=state,
        expectations=expectations,
    )
    report = trace["report"]

    # Structural diff against the PR #633 hash (fba5c4e3…): acc3ade8 removes
    # three accidental supplied roots from explicitly generated packages
    # (resolved 59→56, generated 28→31). The expectation now requires no
    # supplied kinds. Source bytes, authored packages/order, readiness,
    # coverage, missing bindings and handoff remain exact; see the audit.
    assert report["traceHash"] == "2d93bbc7d15d9a6830b0de1fb00e43db375dd6a5c3e0bab29045b9b91d885649"
    assert report["providerCalls"] == 0
    # Asserted explicitly so a future shift names itself instead of only
    # showing up as an opaque hash mismatch.
    assert report["bindings"]["resolvedCount"] == 56
    assert report["bindings"]["missingCount"] == 720
    assert report["bindings"]["missingByRole"]["place"] == 153
    assert {row["name"]: row["sha256"] for row in report["sourceFiles"]} == {
        "generation_packages.json": "c73184f635b7f536b04544affc805b21ffe03753737e98819fa5239832e7f585",
        "project_graph.json": "57bafdff70c329960d597b1c0c894bb9e39cb8a45b473e77b0f350d600f07e76",
    }
    assert report["packages"]["declaredCount"] == 328
    assert report["coverage"]["frames"]["authoredCount"] == 134
    assert report["coverage"]["clips"]["authoredCount"] == 30
    assert report["drops"] == {}
    assert report["contractAudit"]["complete"] is True
    assert report["graphHandoffObservation"]["complete"] is True
    assert report["suppliedEntityKinds"] == []
    assert report["packages"]["byEffectiveBranch"]["gen_reference"] == 31
    assert report["expectations"]["complete"] is True
    packages = {
        row["packageId"]: row["authoredPackage"]
        for row in trace["packages"]
    }
    mei_fields = packages["pkg_cast_mei"]["reference_contract"]["gen_reference"][
        "generation"
    ]["fields"]
    assert mei_fields["spc_name"] == "human"
    assert mei_fields["spc_general"].startswith("Adults stand between five and six feet.")
    extra = packages["pkg_xtr_xiao_hong"]
    assert extra["reference_role"] == "cast"
    assert extra["reference_contract"]["gen_reference"]["generation"]["fields"] == {
        "label": "Xiao Hong",
        "appearance": (
            "A girl two years older than Mei, barefoot when dragged out, later "
            "begging in the lane."
        ),
        "genotype": "spc_human",
        "gender": "female",
        "spc_name": "human",
        "spc_general": mei_fields["spc_general"],
    }
    assert packages["pkg_loc_carriage"]["reference_contract"]["gen_reference"][
        "generation"
    ]["fields"] == {
        "name": "the carriage",
        "description": packages["pkg_loc_carriage"]["description"],
    }


def test_canonical_frozen_graph_routes_each_frame_dlgx_to_exactly_one_clip() -> None:
    """Authored dialogue remains identity-bearing data through video packaging.

    The Script surface and video execution are separate consumers. Proving that
    ``dlgx_`` appears in Studio does not prove that the clip provider receives
    it, so this assertion starts from the stored graph and compares its exact
    frame bindings with the persisted clip packages.
    """
    graph_dir = (
        CANONICAL_FIXTURE
        / "story_atom"
        / "orchid-handoff-smoke-final-20260818"
        / "graph"
    )
    graph = json.loads((graph_dir / "project_graph.json").read_text(encoding="utf-8"))
    package_document = json.loads(
        (graph_dir / "generation_packages.json").read_text(encoding="utf-8")
    )

    frame_dlgx = [
        str(dialogue_id)
        for node in graph.get("nodes") or []
        if str(node.get("cid") or "").startswith("frame_")
        for dialogue_id in (node.get("fields") or {}).get("dialogue") or []
        if str(dialogue_id).startswith("dlgx_")
    ]
    clip_dlgx = [
        str(turn.get("dialogue_id") or "")
        for package in package_document.get("packages") or []
        if package.get("package_kind") == "clip"
        for turn in (package.get("acting") or {}).get("dialogue") or []
        if str(turn.get("dialogue_id") or "").startswith("dlgx_")
    ]
    clips_with_dlgx = {
        str(package.get("clip_id") or "")
        for package in package_document.get("packages") or []
        if package.get("package_kind") == "clip"
        if any(
            str(turn.get("dialogue_id") or "").startswith("dlgx_")
            for turn in (package.get("acting") or {}).get("dialogue") or []
        )
    }

    assert len(frame_dlgx) == len(set(frame_dlgx)) == 27
    assert clip_dlgx == list(dict.fromkeys(clip_dlgx))
    assert set(clip_dlgx) == set(frame_dlgx)
    assert len(clips_with_dlgx) == 5
