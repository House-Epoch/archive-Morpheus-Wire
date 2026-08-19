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
            # image_ is the package leaf for its frame_, not a second frame.
            _node_cids(graph, "frame_"),
            _package_values(packages, "frame", "frame_id"),
        ),
        "clips": (
            _authored_clip_ids(graph),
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


def _contract_audit(packages: list[dict[str, Any]]) -> dict[str, Any]:
    """Mechanically prove relationships already authored in the handoff.

    This does not score prose or repair a package.  It compares duplicated
    contract fields, exact parent ids, and exhaustive frame ownership so a
    transport smoke cannot hide a dropped relationship behind a green process
    exit.
    """
    issues: list[dict[str, Any]] = []
    by_id = {
        str(package.get("package_id") or ""): package
        for package in packages
        if str(package.get("package_id") or "")
    }
    frame_ids = {
        str(package.get("frame_id") or "")
        for package in packages
        if package.get("package_kind") == "frame" and package.get("frame_id")
    }
    clip_frame_ids: list[str] = []

    for package in packages:
        kind = str(package.get("package_kind") or "")
        package_id = str(package.get("package_id") or package.get("frame_id") or "")
        if kind in {"cast_base", "prop_base", "location_base"}:
            contract = package.get("reference_contract")
            if not isinstance(contract, dict):
                issues.append({"code": "reference_contract_missing", "packageId": package_id})
                continue
            for branch in ("supplied_reference", "gen_reference"):
                if not isinstance(contract.get(branch), dict):
                    issues.append({
                        "code": "reference_contract_branch_missing",
                        "packageId": package_id,
                        "branch": branch,
                    })
            generated = contract.get("gen_reference")
            generation = generated.get("generation") if isinstance(generated, dict) else None
            authored = generation.get("description") if isinstance(generation, dict) else None
            if authored != package.get("description"):
                issues.append({
                    "code": "generated_description_not_exact",
                    "packageId": package_id,
                })
        parent_id = str(package.get("parent_package_id") or "")
        if parent_id and parent_id not in by_id:
            issues.append({
                "code": "parent_package_not_declared",
                "packageId": package_id,
                "parentPackageId": parent_id,
            })
        if kind == "cast_variant" and package.get("variant_kind") == "state":
            cast_id = str(package.get("cast_id") or "")
            age_id = str(package.get("target_age_id") or "")
            expected = f"pkg_{cast_id}_{age_id}" if cast_id and age_id else ""
            if parent_id != expected:
                issues.append({
                    "code": "state_parent_not_exact_age",
                    "packageId": package_id,
                    "expectedParentPackageId": expected,
                    "actualParentPackageId": parent_id,
                })
        if kind == "frame":
            if not isinstance(package.get("reference_bindings"), dict):
                issues.append({"code": "frame_reference_bindings_missing", "packageId": package_id})
            if not isinstance(package.get("prompt"), str) or not package["prompt"].strip():
                issues.append({"code": "frame_prompt_missing", "packageId": package_id})
        if kind == "clip":
            consumed = package.get("frames_consumed") or package.get("frame_ids")
            if not isinstance(consumed, list) or not consumed:
                issues.append({"code": "clip_frame_ownership_missing", "packageId": package_id})
            else:
                clip_frame_ids.extend(str(value) for value in consumed if str(value or ""))

    if frame_ids or clip_frame_ids:
        counts = Counter(clip_frame_ids)
        for frame_id in sorted(frame_ids):
            if counts[frame_id] != 1:
                issues.append({
                    "code": "frame_clip_ownership_not_exactly_once",
                    "frameId": frame_id,
                    "ownershipCount": counts[frame_id],
                })
        for frame_id in sorted(set(clip_frame_ids) - frame_ids):
            issues.append({"code": "clip_owns_unknown_frame", "frameId": frame_id})

    return {
        "complete": not issues,
        "issueCount": len(issues),
        "issues": issues,
    }


def _authored_clip_ids(graph: dict[str, Any]) -> set[str]:
    """Read clip IDs from the exact Story Atom video-plan fields."""
    values: set[str] = set()
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        fields = node.get("fields")
        if not isinstance(fields, dict):
            continue
        plan = fields.get("video_clip_plan_v2")
        clips = plan.get("clips") if isinstance(plan, dict) else None
        if not isinstance(clips, list):
            continue
        for clip in clips:
            if not isinstance(clip, dict):
                continue
            clip_id = str(clip.get("clip_id") or "").strip()
            if clip_id:
                values.add(clip_id)
    return values


def _graph_handoff_observation(graph: dict[str, Any]) -> dict[str, Any]:
    """Inventory exact agent-authored handoffs without changing graph data.

    This is smoke observability, not production validation. It neither rejects nor
    repairs a node. The report makes missing/duplicate mappings visible while the
    graph and packages continue to carry exactly what the agents authored.
    """
    nodes = [node for node in graph.get("nodes") or [] if isinstance(node, dict)]
    by_prefix: dict[str, list[dict[str, Any]]] = {}
    for node in nodes:
        cid = str(node.get("cid") or "")
        prefix = cid.split("_", 1)[0] + "_" if "_" in cid else ""
        by_prefix.setdefault(prefix, []).append(node)

    def fields(node: dict[str, Any]) -> dict[str, Any]:
        value = node.get("fields")
        return value if isinstance(value, dict) else node

    def strings(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if isinstance(item, str) and item]

    dialogue_ids = [str(node.get("cid") or "") for node in by_prefix.get("dlg_", [])]
    dialogue_nodes = Counter(dialogue_ids)
    dialogue_claims = Counter(
        cid
        for node in by_prefix.get("chr_", [])
        for cid in strings(fields(node).get("dialogue"))
    )
    authored_dialogue = set(dialogue_nodes)

    chrono_ids = [str(node.get("cid") or "") for node in by_prefix.get("chr_", [])]
    chrono_nodes = Counter(chrono_ids)
    scene_claims = Counter(
        cid
        for node in by_prefix.get("scene_", [])
        for cid in strings(fields(node).get("events"))
    )
    authored_chrono = set(chrono_nodes)

    identity_prefixes = (
        "cast_", "xtr_", "crd_", "loc_", "subloc_", "prop_", "mode_",
    )
    authored_identities = {
        str(node.get("cid") or "")
        for prefix in identity_prefixes
        for node in by_prefix.get(prefix, [])
    }
    participant_ids = {
        cid
        for node in by_prefix.get("chr_", [])
        for cid in strings(fields(node).get("participants"))
        if cid.startswith(identity_prefixes)
    }

    observation = {
        "dialogue": {
            "authoredCount": len(dialogue_ids),
            "uniqueAuthoredCount": len(authored_dialogue),
            "unclaimed": sorted(authored_dialogue - set(dialogue_claims)),
            "claimedMoreThanOnce": sorted(
                cid for cid, count in dialogue_claims.items() if count > 1
            ),
            "claimsWithoutNode": sorted(set(dialogue_claims) - authored_dialogue),
            "duplicateNodeIds": sorted(
                cid for cid, count in dialogue_nodes.items() if count > 1
            ),
        },
        "scenePartition": {
            "authoredChronoCount": len(chrono_ids),
            "uniqueAuthoredChronoCount": len(authored_chrono),
            "unclaimed": sorted(authored_chrono - set(scene_claims)),
            "claimedMoreThanOnce": sorted(
                cid for cid, count in scene_claims.items() if count > 1
            ),
            "claimsWithoutNode": sorted(set(scene_claims) - authored_chrono),
            "duplicateNodeIds": sorted(
                cid for cid, count in chrono_nodes.items() if count > 1
            ),
        },
        "chronoIdentityVocabulary": {
            "referencedCount": len(participant_ids),
            "undeclared": sorted(participant_ids - authored_identities),
        },
    }
    issue_count = sum(
        len(value)
        for section in observation.values()
        for key, value in section.items()
        if key not in {
            "authoredCount", "uniqueAuthoredCount", "authoredChronoCount",
            "uniqueAuthoredChronoCount", "referencedCount",
        }
        and isinstance(value, list)
    )
    return {"complete": issue_count == 0, "issueCount": issue_count, **observation}


def _expectation_audit(
    report: dict[str, Any],
    expectations: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare explicit smoke expectations without changing production truth."""
    expected = dict(expectations or {})
    failures: list[dict[str, Any]] = []

    def compare(code: str, actual: Any, wanted: Any) -> None:
        if wanted is not None and actual != wanted:
            failures.append({"code": code, "expected": wanted, "actual": actual})

    compare("scope_mismatch", report["authority"]["scope"], expected.get("scope"))
    counts = {
        "frame_count": report["coverage"]["frames"]["authoredCount"],
        "clip_count": report["coverage"]["clips"]["authoredCount"],
        "gap_count": report["gaps"]["count"],
        "drop_count": sum(len(values) for values in report["drops"].values()),
    }
    for key, actual in counts.items():
        compare(f"{key}_mismatch", actual, expected.get(key))
    frame_guide = expected.get("frame_budget_guide")
    frame_guide_observation = None
    if isinstance(frame_guide, int):
        frame_guide_observation = {
            "guide": frame_guide,
            "actual": counts["frame_count"],
            "delta": counts["frame_count"] - frame_guide,
        }
    minimum = expected.get("min_clip_count")
    if isinstance(minimum, int) and counts["clip_count"] < minimum:
        failures.append({
            "code": "clip_count_below_minimum",
            "expected": minimum,
            "actual": counts["clip_count"],
        })
    required_supplied = expected.get("required_supplied_entity_kinds")
    if isinstance(required_supplied, list):
        actual = set(report.get("suppliedEntityKinds") or [])
        for kind in required_supplied:
            if str(kind) not in actual:
                failures.append({
                    "code": "supplied_entity_kind_missing",
                    "expected": str(kind),
                    "actual": sorted(actual),
                })
    if expected.get("contract_audit_complete") is True and not report["contractAudit"]["complete"]:
        failures.append({
            "code": "contract_audit_incomplete",
            "expected": True,
            "actual": False,
        })
    if expected.get("graph_handoff_complete") is True and not report[
        "graphHandoffObservation"
    ]["complete"]:
        failures.append({
            "code": "graph_handoff_incomplete",
            "expected": True,
            "actual": False,
        })
    return {
        "declared": bool(expected),
        "complete": not failures,
        "expected": expected,
        "frameGuideObservation": frame_guide_observation,
        "failureCount": len(failures),
        "failures": failures,
    }


def build_package_smoke_trace(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    state: dict[str, Any] | None = None,
    expectations: dict[str, Any] | None = None,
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
    contract_audit = _contract_audit(packages)
    graph_handoff = _graph_handoff_observation(graph)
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
        "contractAudit": contract_audit,
        "graphHandoffObservation": graph_handoff,
        "suppliedEntityKinds": sorted({
            str(row["authoredPackage"].get("entity_kind") or "")
            for row in package_rows
            if row["effectiveSelectedBranch"] == "supplied_reference"
            and str(row["authoredPackage"].get("entity_kind") or "")
        }),
        "drops": {
            family: details["missingFromPackages"]
            for family, details in coverage.items()
            if details["missingFromPackages"]
        },
    }
    report["expectations"] = _expectation_audit(report, expectations)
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
            "graph handoff: "
            + (
                "complete"
                if report["graphHandoffObservation"]["complete"]
                else f"{report['graphHandoffObservation']['issueCount']} observed issue(s)"
            ),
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
    expectations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write a deterministic text-only trace and return its in-memory form."""
    trace = build_package_smoke_trace(
        project_dir, scope=scope, state=state, expectations=expectations
    )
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
    parser.add_argument(
        "--expectations",
        type=Path,
        help="optional JSON expectations; mismatches are reported and return non-zero",
    )
    parser.add_argument("--verify-repeat", action="store_true")
    args = parser.parse_args(argv)

    state = None
    if args.state is not None:
        state = json.loads(args.state.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise SystemExit("package smoke state must be a JSON object")
    expectations = None
    if args.expectations is not None:
        expectations = json.loads(args.expectations.read_text(encoding="utf-8"))
        if not isinstance(expectations, dict):
            raise SystemExit("package smoke expectations must be a JSON object")
    trace = write_package_smoke_trace(
        args.project_dir,
        args.output_dir,
        scope=args.scope,
        state=state,
        expectations=expectations,
    )
    trace_hash = str(trace["report"]["traceHash"])
    if args.verify_repeat:
        repeated = build_package_smoke_trace(
            args.project_dir,
            scope=args.scope,
            state=state,
            expectations=expectations,
        )
        if canonical_dumps(trace) != canonical_dumps(repeated):
            raise SystemExit("package smoke trace changed between identical reads")
    if args.expect_trace_hash and trace_hash != args.expect_trace_hash:
        raise SystemExit(
            f"package smoke trace mismatch: expected {args.expect_trace_hash}, got {trace_hash}"
        )
    print(_summary(trace["report"]), end="")
    return 0 if trace["report"]["expectations"]["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["TRACE_SCHEMA", "build_package_smoke_trace", "write_package_smoke_trace"]
