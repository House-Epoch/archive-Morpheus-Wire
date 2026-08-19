"""Media-free Studio gate and incremental-cost simulation for a frozen handoff.

The simulator deliberately consumes :mod:`pipeline.storyatom.package_smoke`
instead of Story Atom or a provider.  It walks the canonical gate contracts,
stores the exact package rows assigned to each production operation as JSONL,
and feeds deterministic durable facts/jobs into the real progression policy.
Costs are labelled simulated and never touch the wallet or billing services.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from pipeline.ensemble.spec import GATE_CONTRACTS
from pipeline.storyatom.package_smoke import build_package_smoke_trace
from pipeline.storyatom.packages.hashes import canonical_dumps, digest_text
from pipeline.storyatom.progression import evaluate

SIMULATION_SCHEMA = "morpheus.storyatom.package_smoke_studio.v1"

_OPERATION_KINDS = {
    "reference_build": frozenset(
        {
            "cast_base",
            "cast_variant",
            "prop_base",
            "prop_variant",
            "location_base",
            "location_variant",
        }
    ),
    "frame_generation": frozenset({"frame"}),
    "video_generation": frozenset({"clip"}),
}

# Stable test-only prices. They exercise incremental accumulation and credit
# stops without pretending to be a production quote or provider invoice.
_SIMULATED_UNIT_CREDITS = {
    "atom_outline": 0.0,
    "preproduction_build": 0.0,
    "reference_build": 0.25,
    "script_generation": 0.5,
    "frame_generation": 0.4,
    "video_generation": 1.5,
    "export": 0.1,
}

_FACT_FOR_OPERATION = {
    "preproduction_build": ("has_cast", True),
    "reference_build": ("references_complete", True),
    "script_generation": ("beats_compiled", True),
    "frame_generation": ("frames_rendered", True),
    "video_generation": ("clips_complete", True),
    "export": ("exports_done", True),
}


@dataclass(frozen=True)
class SmokeUnit:
    operation: str
    unit_id: str
    package: dict[str, Any] | None


def _units_for(
    operation: str,
    package_rows: Iterable[dict[str, Any]],
) -> list[SmokeUnit]:
    kinds = _OPERATION_KINDS.get(operation)
    if kinds is None:
        return [SmokeUnit(operation, operation, None)]
    return [
        SmokeUnit(operation, str(row.get("packageId") or ""), dict(row))
        for row in package_rows
        if str(row.get("packageKind") or "") in kinds
    ]


def _unit_price(operation: str, unit: SmokeUnit) -> float:
    if (
        operation == "reference_build"
        and unit.package is not None
        and unit.package.get("effectiveSelectedBranch") == "supplied_reference"
    ):
        # Materializing the supplied canonical base is deliberately provider
        # free. Its generated derivatives remain separate charged units.
        return 0.0
    return float(_SIMULATED_UNIT_CREDITS[operation])


def _snapshot(
    *,
    revision: str,
    approvals: dict[str, Any],
    facts: dict[str, Any],
    jobs: list[dict[str, Any]],
) -> dict[str, Any]:
    return evaluate(
        authoring_revision=revision,
        revision_source="frozen_smoke_fixture",
        package_native=True,
        approvals=approvals,
        facts=facts,
        jobs=jobs,
        renders_video=True,
    ).as_dict()


def build_smoke_studio_walkthrough(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    production_state: dict[str, Any] | None = None,
    starting_credits: float = 10_000.0,
) -> dict[str, Any]:
    """Walk the frozen packages through every real gate without paid work."""
    trace = build_package_smoke_trace(
        project_dir,
        scope=scope,
        state=production_state,
    )
    report = trace["report"]
    revision = str(report["authority"].get("authoringRevision") or "")
    package_rows = [dict(row) for row in trace["packages"]]
    approvals: dict[str, Any] = {}
    facts: dict[str, Any] = {"has_story": True}
    jobs: list[dict[str, Any]] = [
        {"id": "atom_outline", "status": "complete", "attempt_id": "smoke:atom_outline:1"}
    ]
    balance = round(float(starting_credits), 6)
    operations: list[dict[str, Any]] = []
    costs: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = [
        {
            "moment": "outline_ready",
            "snapshot": _snapshot(
                revision=revision,
                approvals=approvals,
                facts=facts,
                jobs=jobs,
            ),
        }
    ]

    for gate_index, contract in enumerate(GATE_CONTRACTS, start=1):
        approvals[contract.approval_key] = f"smoke-gate-{gate_index:02d}"
        operation = contract.continue_operation
        units = _units_for(operation, package_rows)
        job = {
            "id": operation,
            "status": "running",
            "attempt_id": f"smoke:{operation}:1",
        }
        jobs.append(job)
        snapshots.append(
            {
                "moment": f"{contract.gate}_approved",
                "snapshot": _snapshot(
                    revision=revision,
                    approvals=approvals,
                    facts=facts,
                    jobs=jobs,
                ),
            }
        )

        operation_rows: list[dict[str, Any]] = []
        credit_stopped = False
        for unit_index, unit in enumerate(units, start=1):
            unit_price = _unit_price(operation, unit)
            if balance + 1e-9 < unit_price:
                credit_stopped = True
                job.update(
                    {
                        "status": "failed",
                        "reasonCode": "credit_stop",
                        "message": "Simulated credits exhausted before the next unit.",
                    }
                )
                operation_rows.append(
                    {
                        "sequence": unit_index,
                        "unitId": unit.unit_id,
                        "status": "credit_stop",
                        "package": unit.package,
                    }
                )
                break
            before = balance
            balance = round(balance - unit_price, 6)
            cost_row = {
                "operation": operation,
                "unitId": unit.unit_id,
                "simulated": True,
                "credits": unit_price,
                "balanceBefore": before,
                "balanceAfter": balance,
                "packageId": (
                    str(unit.package.get("packageId") or "") if unit.package else None
                ),
                "authoringRevision": revision,
            }
            costs.append(cost_row)
            operation_rows.append(
                {
                    "sequence": unit_index,
                    "unitId": unit.unit_id,
                    "status": "complete",
                    "cost": cost_row,
                    "package": unit.package,
                }
            )

        operations.append(
            {
                "operation": operation,
                "gate": contract.gate,
                "status": "credit_stop" if credit_stopped else "complete",
                "unitCount": len(operation_rows),
                "units": operation_rows,
            }
        )
        if credit_stopped:
            snapshots.append(
                {
                    "moment": f"{operation}_credit_stop",
                    "snapshot": _snapshot(
                        revision=revision,
                        approvals=approvals,
                        facts=facts,
                        jobs=jobs,
                    ),
                }
            )
            break

        job["status"] = "complete"
        fact = _FACT_FOR_OPERATION.get(operation)
        if fact is not None:
            facts[fact[0]] = fact[1]
        snapshots.append(
            {
                "moment": f"{operation}_complete",
                "snapshot": _snapshot(
                    revision=revision,
                    approvals=approvals,
                    facts=facts,
                    jobs=jobs,
                ),
            }
        )

    payload: dict[str, Any] = {
        "schema": SIMULATION_SCHEMA,
        "mediaExecution": "disabled",
        "providerCalls": 0,
        "billingWrites": 0,
        "costMode": "simulated_incremental",
        "authoringRevision": revision,
        "sourceTraceHash": report["traceHash"],
        "packageCount": int(report["packages"]["consumedCount"]),
        "startingCredits": round(float(starting_credits), 6),
        "endingCredits": balance,
        "simulatedCreditsSpent": round(sum(row["credits"] for row in costs), 6),
        "approvals": approvals,
        "facts": facts,
        "jobs": jobs,
        "operations": operations,
        "costLedger": costs,
        "snapshots": snapshots,
    }
    payload["walkthroughHash"] = digest_text(canonical_dumps(payload))
    return payload


def write_smoke_studio_walkthrough(
    project_dir: Path | str,
    output_dir: Path | str,
    **kwargs: Any,
) -> dict[str, Any]:
    """Persist the walkthrough and exact per-operation package movement."""
    payload = build_smoke_studio_walkthrough(project_dir, **kwargs)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "walkthrough.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (target / "cost_ledger.jsonl").write_text(
        "".join(canonical_dumps(row) + "\n" for row in payload["costLedger"]),
        encoding="utf-8",
    )
    for operation in payload["operations"]:
        name = str(operation["operation"])
        (target / f"{name}.packages.jsonl").write_text(
            "".join(canonical_dumps(row) + "\n" for row in operation["units"]),
            encoding="utf-8",
        )
    return payload


__all__ = [
    "SIMULATION_SCHEMA",
    "build_smoke_studio_walkthrough",
    "write_smoke_studio_walkthrough",
]
