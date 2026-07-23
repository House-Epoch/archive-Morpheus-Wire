"""Scan a Morpheus Wire project and export workflow integrity artifacts.

Examples:
  python scripts/workflow_observability.py C:\\path\\to\\project
  python scripts/workflow_observability.py C:\\path\\to\\project --verify-hashes --strict
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from observability.workflow_report import refresh_workflow_report  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--run-id", default=None, help="Select a recorded run instead of the latest.")
    parser.add_argument(
        "--verify-hashes",
        action="store_true",
        help="Recompute recorded SHA-256 values (files up to 256 MiB).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 when a critical integrity finding exists.",
    )
    parser.add_argument("--json", action="store_true", help="Print the complete JSON report.")
    args = parser.parse_args(argv)

    project_dir = args.project_dir.expanduser().resolve()
    if not (project_dir / "project_manifest.json").is_file():
        parser.error(f"project_manifest.json not found under {project_dir}")

    report = refresh_workflow_report(
        project_dir,
        run_id=args.run_id,
        verify_hashes=bool(args.verify_hashes),
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    else:
        health = report.get("health") or {}
        counts = report.get("counts") or {}
        run = report.get("run") or {}
        native = report.get("native3d") or {}
        print(f"Project: {report.get('projectId')}")
        print(f"Run: {run.get('runId') or 'inventory'} ({run.get('status') or 'inventory'})")
        print(
            f"Health: {health.get('score', 0)}/100 {health.get('grade', 'F')} "
            f"[{health.get('status', 'unknown')}]"
        )
        print(
            f"Evidence: {counts.get('artifacts', 0)} artifacts, "
            f"{counts.get('attempts', 0)} attempts, {counts.get('events', 0)} events"
        )
        print(
            f"Findings: {health.get('critical', 0)} critical, "
            f"{health.get('warning', 0)} warning, {health.get('info', 0)} info"
        )
        if native:
            frames = native.get("frames") or {}
            prompts = native.get("image_prompts") or {}
            print(
                "Native 3D: "
                f"ready={native.get('ready')} "
                f"act_frames={frames.get('with_act_frame', 0)}/{frames.get('total', 0)} "
                f"grounded={frames.get('with_spatial_grounding', 0)}/{frames.get('total', 0)} "
                f"previs_prompts={prompts.get('with_native_previs', 0)}/{prompts.get('found', 0)}"
            )
        print(f"JSON: {project_dir / 'observability' / 'workflow_report.json'}")
        print(f"Markdown: {project_dir / 'observability' / 'workflow_report.md'}")
        for finding in list(report.get("anomalies") or [])[:12]:
            print(
                f"- {str(finding.get('severity') or 'info').upper()} "
                f"{finding.get('code')}: {finding.get('message')}"
            )

    return 1 if args.strict and int((report.get("health") or {}).get("critical") or 0) > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
