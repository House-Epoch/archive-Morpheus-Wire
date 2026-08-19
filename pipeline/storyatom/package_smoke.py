"""Deterministic, media-free trace of the Story Atom package handoff.

This is a transport smoke test, not a renderer.  It reads the same canonical
consumption authority used by production, mechanically plans every package
against empty or explicitly supplied test state, and writes exact authored
packages plus their resolved/missing bindings as text. It never imports or
invokes a provider.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.consumption import consume_handoff, consume_package_authority
from pipeline.storyatom.packages.hashes import canonical_dumps, digest_text
from pipeline.storyatom.packages.planner import plan_packages
from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

TRACE_SCHEMA = "morpheus.storyatom.package_smoke.v1"


def _sha256_file(path: Path) -> str:
    import hashlib

    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _counts(values: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(value for value in values if value).items()))


def _node_cids(graph: dict[str, Any], *prefixes: str) -> set[str]:
    return {
        str(node.get("cid") or "").strip()
        for node in graph.get("nodes") or []
        if isinstance(node, dict)
        and str(node.get("cid") or "").startswith(prefixes)
    }


def _package_values(packages: Iterable[dict[str, Any]], kind: str, key: str) -> set[str]:
    return {
        str(package.get(key) or "").strip()
        for package in packages
        if str(package.get("package_kind") or "") == kind
        and str(package.get(key) or "").strip()
    }


def _coverage(graph: dict[str, Any], packages: list[dict[str, Any]]) -> dict[str, Any]:
    families = {
        "castBases": (
            _node_cids(graph, "cast_"),
            _package_values(packages, "cast_base", "cast_id"),
        ),
        "castStates": (
            _node_cids(graph, "state_"),
            {
                str(package.get("variant_id") or package.get("target_state_id") or "").strip()
                for package in packages
                if str(package.get("package_kind") or "") == "cast_variant"
                and str(package.get("variant_kind") or "") == "state"
            },
        ),
        "propBases": (
            _node_cids(graph, "prop_"),
            _package_values(packages, "prop_base", "prop_id"),
        ),
        "propModes": (
            _node_cids(graph, "mode_"),
            _package_values(packages, "prop_variant", "variant_id"),
        ),
        "locationBases": (
            _node_cids(graph, "loc_", "subloc_"),
            _package_values(packages, "location_base", "location_id"),
        ),
        "frames": (
            _node_cids(graph, "frame_", "image_"),
            _package_values(packages, "frame", "frame_id"),
        ),
        "clips": (
            _node_cids(graph, "clip_"),
            _package_values(packages, "clip", "clip_id"),
        ),
    }
    report: dict[str, Any] = {}
    for family, (authored, packaged) in families.items():
        missing = sorted(authored - packaged)
        extra = sorted(packaged - authored)
        report[family] = {
            "authoredCount": len(authored),
            "packagedCount": len(packaged),
            "missingFromPackages": missing,
            "notInGraph": extra,
            "complete": not missing and not extra,
        }
    return report


def build_package_smoke_trace(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return stable report/package/gap text without executing media work."""
    root = Path(project_dir).resolve()
    # Inspection is the one caller allowed to open an incomplete package-native
    # handoff. Production authority uses the default fail-closed path.
    authority = consume_package_authority(root, scope=scope, allow_incomplete=True)
    registry = authority.registry
    if registry is None:
        raise RuntimeError(
            f"package smoke requires a package-native handoff, got {authority.lane}"
        )
    consumed = consume_handoff(root, scope=scope)
    production = state if state is not None else {"artifacts": {}}
    planned = plan_packages(root, registry, state=production)
    graph = load_project_graph(find_sandbox_dir(root) or root) or {"nodes": []}
    packages = [dict(record.package) for record in registry.iter_records()]

    package_rows: list[dict[str, Any]] = []
    for sequence, item in enumerate(planned, start=1):
        supplied = next(
            (
                binding
                for binding in item.bindings.items
                if binding.get("role") == "supplied_root"
                and binding.get("exists")
            ),
            None,
        )
        authored_branch = str(
            item.package.get("selected_branch")
            or item.package.get("reference_contract_type")
            or ""
        ) or None
        package_rows.append(
            {
                "sequence": sequence,
                "packageId": item.identity,
                "packageKind": item.kind,
                "packageHash": item.package_hash,
                "parentPackageId": str(item.package.get("parent_package_id") or "") or None,
                "providerReady": item.provider_ready,
                "readiness": item.readiness,
                "reason": item.reason,
                "authoredSelectedBranch": authored_branch,
                "effectiveSelectedBranch": (
                    "supplied_reference" if supplied is not None else authored_branch
                ),
                "suppliedAsset": (
                    str(supplied.get("path") or supplied.get("asset") or "")
                    if supplied is not None
                    else None
                ),
                "bindingDigest": item.bindings.digest or None,
                "resolvedBindings": list(item.bindings.items),
                "missingBindings": list(item.bindings.missing),
                "authoredPackage": item.package,
            }
        )

    graph_path = registry.manifest.path.parent / "project_graph.json"
    source_files = [registry.manifest.path]
    if graph_path.is_file():
        source_files.append(graph_path)
    source_rows = [
        {
            "name": path.name,
            "bytes": path.stat().st_size,
            "sha256": _sha256_file(path),
        }
        for path in source_files
    ]
    coverage = _coverage(graph, packages)
    gaps = [dict(gap) for gap in registry.gaps()]
    report: dict[str, Any] = {
        "schema": TRACE_SCHEMA,
        "mediaExecution": "disabled",
        "providerCalls": 0,
        "operatorStateHash": digest_text(canonical_dumps(production)),
        "sourceFiles": source_rows,
        "authority": {
            "lane": authority.lane,
            "packageNative": authority.package_native,
            "authoringRevision": authority.authoring_revision,
            "scope": registry.manifest.scope or None,
            "handoffAvailable": consumed.available,
        },
        "packages": {
            "declaredCount": registry.manifest.package_count,
            "consumedCount": len(package_rows),
            "byKind": _counts(row["packageKind"] for row in package_rows),
            "byReadiness": _counts(row["readiness"] for row in package_rows),
            "byReason": _counts(row["reason"] for row in package_rows),
            "byEffectiveBranch": _counts(
                str(row["effectiveSelectedBranch"] or "") for row in package_rows
            ),
            "orderedIds": [row["packageId"] for row in package_rows],
        },
        "bindings": {
            "resolvedCount": sum(len(row["resolvedBindings"]) for row in package_rows),
            "missingCount": sum(len(row["missingBindings"]) for row in package_rows),
            "missingByRole": _counts(
                str(binding.get("role") or "")
                for row in package_rows
                for binding in row["missingBindings"]
            ),
        },
        "gaps": {
            "count": len(gaps),
            "byKind": _counts(str(gap.get("kind") or "") for gap in gaps),
        },
        "coverage": coverage,
        "drops": {
            family: details["missingFromPackages"]
            for family, details in coverage.items()
            if details["missingFromPackages"]
        },
    }
    trace_hash = digest_text(
        canonical_dumps(
            {
                "report": report,
                "packages": package_rows,
                "gaps": gaps,
            }
        )
    )
    report["traceHash"] = trace_hash
    return {"report": report, "packages": package_rows, "gaps": gaps}


def _jsonl(rows: Iterable[dict[str, Any]]) -> str:
    return "".join(canonical_dumps(row) + "\n" for row in rows)


def _summary(report: dict[str, Any]) -> str:
    package_counts = ", ".join(
        f"{kind}={count}" for kind, count in report["packages"]["byKind"].items()
    )
    readiness = ", ".join(
        f"{state}={count}" for state, count in report["packages"]["byReadiness"].items()
    )
    branches = ", ".join(
        f"{branch}={count}"
        for branch, count in report["packages"]["byEffectiveBranch"].items()
    )
    drops = ", ".join(
        f"{family}={len(ids)}" for family, ids in report["drops"].items()
    ) or "none"
    return "\n".join(
        (
            "STORY ATOM PACKAGE SMOKE TRACE",
            f"schema: {report['schema']}",
            f"revision: {report['authority']['authoringRevision']}",
            f"lane: {report['authority']['lane']}",
            f"provider calls: {report['providerCalls']}",
            f"packages: {report['packages']['consumedCount']} ({package_counts})",
            f"reference branches: {branches}",
            f"readiness: {readiness}",
            f"gaps: {report['gaps']['count']}",
            f"drops: {drops}",
            f"trace hash: {report['traceHash']}",
            "",
        )
    )


def write_package_smoke_trace(
    project_dir: Path | str,
    output_dir: Path | str,
    *,
    scope: str | None = None,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write a deterministic text-only trace and return its in-memory form."""
    trace = build_package_smoke_trace(project_dir, scope=scope, state=state)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "report.json").write_text(
        json.dumps(trace["report"], ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (target / "packages.jsonl").write_text(_jsonl(trace["packages"]), encoding="utf-8")
    (target / "gaps.jsonl").write_text(_jsonl(trace["gaps"]), encoding="utf-8")
    (target / "summary.txt").write_text(_summary(trace["report"]), encoding="utf-8")
    return trace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--scope", default=None)
    parser.add_argument(
        "--state",
        type=Path,
        help="optional production-state JSON containing operator-supplied asset bindings",
    )
    parser.add_argument("--expect-trace-hash", default="")
    parser.add_argument("--verify-repeat", action="store_true")
    args = parser.parse_args(argv)

    state = None
    if args.state is not None:
        state = json.loads(args.state.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise SystemExit("package smoke state must be a JSON object")
    trace = write_package_smoke_trace(
        args.project_dir,
        args.output_dir,
        scope=args.scope,
        state=state,
    )
    trace_hash = str(trace["report"]["traceHash"])
    if args.verify_repeat:
        repeated = build_package_smoke_trace(
            args.project_dir,
            scope=args.scope,
            state=state,
        )
        if canonical_dumps(trace) != canonical_dumps(repeated):
            raise SystemExit("package smoke trace changed between identical reads")
    if args.expect_trace_hash and trace_hash != args.expect_trace_hash:
        raise SystemExit(
            f"package smoke trace mismatch: expected {args.expect_trace_hash}, got {trace_hash}"
        )
    print(_summary(trace["report"]), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["TRACE_SCHEMA", "build_package_smoke_trace", "write_package_smoke_trace"]
