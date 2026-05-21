#!/usr/bin/env python3
"""Observability test harness — run all validators and produce report.

Usage:
    python -m tests.observability.run_harness [--json] [--auto-fix] [--verbose]

Exits 0 if all checks pass, 1 if any fail, 2 if any warn-only.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from tests.observability.contact_registry import CONTACT_REGISTRY, CheckStatus
from tests.observability.validators import ALL_VALIDATORS, CheckResult


# ═══════════════════════════════════════════════════════════════════════════════
# Auto-troubleshoot — attempt to fix common issues
# ═══════════════════════════════════════════════════════════════════════════════


def auto_troubleshoot(result: CheckResult) -> CheckResult:
    """Attempt automatic fixes for known failure patterns.

    Returns the original result if no fix is applicable, or a new
    CheckResult with the fix applied.
    """
    # Pattern: missing Pydantic field → likely a typo or alias mismatch
    if result.missing_fields and "schema" in result.contact_name:
        result.auto_fix_applied = (
            f"SUGGESTION: Add missing fields {result.missing_fields} to the "
            f"corresponding Pydantic model. Check field aliases and Optional defaults."
        )

    # Pattern: DSL round-trip failure → check parser regex
    if result.contact_name == "dsl_roundtrip" and result.status == CheckStatus.FAIL:
        result.auto_fix_applied = (
            "SUGGESTION: Check pipeline/graph/dsl/parser.py regex patterns. "
            "Ensure _RE_TOP, _RE_L2, _RE_L3, _RE_FIELD match the DSL spec."
        )

    # Pattern: migration file missing → check file path
    if result.contact_name == "supabase_migration" and "not found" in result.message:
        result.auto_fix_applied = (
            "SUGGESTION: Migration file may not be committed. Run "
            "'git status supabase/migrations/' to verify."
        )

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# Report generation
# ═══════════════════════════════════════════════════════════════════════════════


def generate_text_report(results: list[CheckResult], elapsed: float) -> str:
    """Generate a human-readable text report."""
    lines: list[str] = []
    lines.append("=" * 80)
    lines.append("MORPHEUS PIPELINE OBSERVABILITY REPORT")
    lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    lines.append(f"Elapsed: {elapsed:.2f}s")
    lines.append("=" * 80)
    lines.append("")

    # Summary
    passed = sum(1 for r in results if r.status == CheckStatus.PASS)
    failed = sum(1 for r in results if r.status == CheckStatus.FAIL)
    warned = sum(1 for r in results if r.status == CheckStatus.WARN)
    skipped = sum(1 for r in results if r.status == CheckStatus.SKIP)
    total = len(results)

    lines.append(f"SUMMARY: {passed}/{total} passed, {failed} failed, {warned} warnings, {skipped} skipped")
    lines.append("")

    # Contact point inventory
    lines.append("-" * 80)
    lines.append("CONTACT POINT INVENTORY (per morpheuswire_plan.md)")
    lines.append("-" * 80)
    for cp in CONTACT_REGISTRY:
        lines.append(f"  [{cp.plan_section}] {cp.name}")
        lines.append(f"    {cp.upstream} → {cp.downstream}")
        lines.append(f"    {cp.description}")
        lines.append(f"    Level: {cp.level.value}")
        lines.append(f"    Required new fields: {len(cp.required_new_plan_fields)}")
        lines.append("")

    # Detailed results
    lines.append("-" * 80)
    lines.append("VALIDATION RESULTS")
    lines.append("-" * 80)
    for r in results:
        icon = {"pass": "✓", "fail": "✗", "warn": "⚠", "skip": "○"}[r.status.value]
        lines.append(f"  {icon} [{r.status.value.upper():4s}] {r.contact_name}")
        lines.append(f"    {r.message}")
        if r.missing_fields:
            lines.append(f"    Missing: {r.missing_fields}")
        if r.extra_fields:
            lines.append(f"    Extra: {r.extra_fields}")
        if r.schema_errors:
            for err in r.schema_errors[:3]:
                for line in err.strip().splitlines()[-3:]:
                    lines.append(f"      {line}")
        if r.auto_fix_applied:
            lines.append(f"    Auto-fix: {r.auto_fix_applied}")
        lines.append("")

    # Error matrix — cross-reference contact points with validator results
    lines.append("-" * 80)
    lines.append("ERROR MATRIX: CONTACT POINTS vs VALIDATION CHECKS")
    lines.append("-" * 80)
    result_map = {r.contact_name: r for r in results}

    for cp in CONTACT_REGISTRY:
        # Find validators that cover this contact point
        relevant = []
        for vname, _ in ALL_VALIDATORS:
            # Heuristic match: contact name keywords appear in validator name
            cp_words = set(cp.name.lower().split("_"))
            v_words = set(vname.lower().split("_"))
            if cp_words & v_words:
                r = result_map.get(vname)
                if r:
                    relevant.append(r)

        coverage = "COVERED" if relevant else "NOT DIRECTLY TESTED"
        lines.append(f"  {cp.name} ({cp.plan_section}): {coverage}")
        for r in relevant:
            icon = {"pass": "✓", "fail": "✗", "warn": "⚠", "skip": "○"}[r.status.value]
            lines.append(f"    {icon} {r.contact_name}: {r.message}")
        lines.append("")

    lines.append("=" * 80)
    lines.append("END OF REPORT")
    lines.append("=" * 80)
    return "\n".join(lines)


def generate_json_report(results: list[CheckResult], elapsed: float) -> dict[str, Any]:
    """Generate a structured JSON report."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(elapsed, 3),
        "summary": {
            "total": len(results),
            "passed": sum(1 for r in results if r.status == CheckStatus.PASS),
            "failed": sum(1 for r in results if r.status == CheckStatus.FAIL),
            "warned": sum(1 for r in results if r.status == CheckStatus.WARN),
            "skipped": sum(1 for r in results if r.status == CheckStatus.SKIP),
        },
        "contact_points": [
            {
                "name": cp.name,
                "plan_section": cp.plan_section,
                "level": cp.level.value,
                "upstream": cp.upstream,
                "downstream": cp.downstream,
                "description": cp.description,
                "required_new_plan_fields": cp.required_new_plan_fields,
            }
            for cp in CONTACT_REGISTRY
        ],
        "results": [asdict(r) for r in results],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Main runner
# ═══════════════════════════════════════════════════════════════════════════════


def run_all_checks(auto_fix: bool = False, verbose: bool = False) -> list[CheckResult]:
    """Execute all validators and return results."""
    results: list[CheckResult] = []
    for name, validator_fn in ALL_VALIDATORS:
        if verbose:
            print(f"  Running: {name} ...", end=" ", flush=True)
        try:
            result = validator_fn()
        except Exception as exc:
            logger.error("Validator %s raised unhandled exception: %s", name, exc)
            result = CheckResult(
                contact_name=name,
                status=CheckStatus.FAIL,
                message=f"Unhandled exception: {exc}",
            )

        if auto_fix and result.status == CheckStatus.FAIL:
            result = auto_troubleshoot(result)

        results.append(result)
        if verbose:
            print(result.status.value.upper())

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Morpheus Pipeline Observability Test Harness",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    parser.add_argument("--auto-fix", action="store_true", help="Attempt auto-troubleshoot on failures")
    parser.add_argument("--verbose", action="store_true", help="Print progress per validator")
    parser.add_argument("--output", type=str, default="", help="Write report to file")
    args = parser.parse_args()

    print("Morpheus Pipeline Observability Harness")
    print("=" * 40)

    start = time.time()
    results = run_all_checks(auto_fix=args.auto_fix, verbose=args.verbose)
    elapsed = time.time() - start

    if args.json:
        report = json.dumps(generate_json_report(results, elapsed), indent=2)
    else:
        report = generate_text_report(results, elapsed)

    if args.output:
        Path(args.output).write_text(report)
        print(f"\nReport written to: {args.output}")
    else:
        print(report)

    # Determine exit code
    has_fail = any(r.status == CheckStatus.FAIL for r in results)
    has_warn = any(r.status == CheckStatus.WARN for r in results)
    if has_fail:
        return 1
    if has_warn:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
