from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

from pipeline.storyatom.package_smoke_studio import (
    build_smoke_studio_walkthrough,
    write_smoke_studio_walkthrough,
)


FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_confident_short_film_20260818"
)


def _state() -> dict:
    return json.loads(
        (FIXTURE / "smoke_production_state.json").read_text(encoding="utf-8")
    )


def test_smoke_studio_walks_real_gates_without_provider_or_billing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("smoke Studio must not use network or subprocesses")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)

    first = write_smoke_studio_walkthrough(
        FIXTURE,
        tmp_path / "first",
        scope="short-film",
        production_state=_state(),
    )
    second = write_smoke_studio_walkthrough(
        FIXTURE,
        tmp_path / "second",
        scope="short-film",
        production_state=_state(),
    )

    assert first == second
    assert first["providerCalls"] == 0
    assert first["billingWrites"] == 0
    assert [row["gate"] for row in first["operations"]] == [
        "outline",
        "entity",
        "references",
        "script",
        "timeline",
        "video",
    ]
    assert first["snapshots"][-1]["snapshot"]["workspaceStatus"] == "complete"
    supplied_base_costs = [
        row["cost"]["credits"]
        for operation in first["operations"]
        for row in operation["units"]
        if (row.get("package") or {}).get("effectiveSelectedBranch")
        == "supplied_reference"
    ]
    # Frozen packages author generation. Mutable upload aliases must not turn
    # those roots into free supplied operations (acc3ade8 authority contract).
    assert supplied_base_costs == []
    generated_roots = {
        row["unitId"]
        for operation in first["operations"]
        for row in operation["units"]
        if (row.get("package") or {}).get("effectiveSelectedBranch")
        == "gen_reference"
    }
    assert {"pkg_cast_aqiao", "pkg_loc_carriage", "pkg_prop_bronze_mirror"} <= generated_roots
    assert (tmp_path / "first" / "reference_build.packages.jsonl").is_file()
    assert (tmp_path / "first" / "cost_ledger.jsonl").read_bytes() == (
        tmp_path / "second" / "cost_ledger.jsonl"
    ).read_bytes()


def test_smoke_studio_credit_stop_is_incremental_and_never_negative() -> None:
    result = build_smoke_studio_walkthrough(
        FIXTURE,
        scope="short-film",
        production_state=_state(),
        starting_credits=0.1,
    )

    stopped = result["operations"][-1]
    assert stopped["operation"] == "reference_build"
    assert stopped["status"] == "credit_stop"
    assert result["endingCredits"] == 0.1
    assert result["simulatedCreditsSpent"] == 0.0
    assert result["snapshots"][-1]["snapshot"]["stages"][2]["status"] == (
        "credit_stop"
    )
