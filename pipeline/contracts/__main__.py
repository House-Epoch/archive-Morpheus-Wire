"""Mechanical contract guidance and fulfillment checks.

Examples:
  python -m pipeline.contracts list
  python -m pipeline.contracts describe --stage 2
  python -m pipeline.contracts validate --stage 2 --project projects/demo --role outputs
  python -m pipeline.contracts template --stage phase_2_writer
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pipeline.contracts.models import StageExecutionTemplate
from pipeline.contracts.registry import STAGES, get_stage
from pipeline.contracts.validation import validate_stage_io


def _template(stage_value: int | str) -> StageExecutionTemplate:
    stage = get_stage(stage_value)
    return StageExecutionTemplate(
        stage_key=stage.key,
        contract_hash=stage.contract_hash,
        required_sequence=(
            "validate_declared_inputs",
            "acquire_fenced_stage_lease",
            "plan_idempotent_work_items",
            "execute_with_declared_retry_and_concurrency_limits",
            "write_outputs_to_transaction_staging",
            "validate_declared_outputs",
            "content_address_outputs",
            "atomically_commit_manifest_artifacts_completion_and_outbox",
            "transition_lease_to_committed_or_release_on_abort",
        ),
        work_item_fields=(
            "run_id",
            "stage_key",
            "entity_key",
            "input_hash",
            "attempt_no",
            "status",
        ),
        completion_evidence=(
            "contract_hash",
            "input_hash",
            "fence_version",
            "artifact_sha256",
            "attempt_status",
            "stage_commit_id",
            "outbox_event_id",
        ),
        retry_policy=stage.retry.model_dump(mode="json"),
        concurrency_policy=stage.concurrency.model_dump(mode="json"),
    )


def _print(value: Any) -> None:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    print(json.dumps(value, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Morpheus Wire executable pipeline contracts")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List Stage 0-7 definitions")

    describe = commands.add_parser("describe", help="Print one strict stage definition")
    describe.add_argument("--stage", required=True)

    template = commands.add_parser("template", help="Print the compiler execution template")
    template.add_argument("--stage", required=True)

    validate = commands.add_parser("validate", help="Validate project artifacts against a contract")
    validate.add_argument("--stage", required=True)
    validate.add_argument("--project", required=True, type=Path)
    validate.add_argument("--role", required=True, choices=("inputs", "outputs"))

    args = parser.parse_args(argv)
    if args.command == "list":
        _print(
            [
                {
                    "phase": stage.phase_number,
                    "key": stage.key,
                    "version": stage.version,
                    "contractHash": stage.contract_hash,
                    "label": stage.label,
                }
                for stage in STAGES
            ]
        )
        return 0
    if args.command == "describe":
        _print(get_stage(args.stage))
        return 0
    if args.command == "template":
        _print(_template(args.stage))
        return 0
    report = validate_stage_io(args.project, get_stage(args.stage), role=args.role)
    _print(report)
    return 0 if report.satisfied else 2


if __name__ == "__main__":
    raise SystemExit(main())
