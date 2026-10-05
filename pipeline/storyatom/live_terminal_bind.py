"""Terminal checks for current Story Atom/Morpheus operation outputs.

Operation contracts name semantic facts.  The active producers and their
authority-specific checkers are registered here; retired stage-registry files
are deliberately not alternate sources of completion.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from core.windows_path import path_for_io, path_is_file, path_stat
from pipeline.storyatom.operation_contracts import OPERATION_CONTRACTS


class TerminalBindError(ValueError):
    """A producer exited without its exact current output contract."""


@dataclass(frozen=True, slots=True)
class LiveOperationBinding:
    producer: str
    terminal_checker: str
    produced_facts: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CurrentTerminalEvidence:
    """Read-only checker output for a fenced publication transaction.

    The database must independently validate the claim, source revision and
    canonical artifact IDs.  This value records what the real checkers read;
    it is not a new lifecycle authority or a self-approving receipt.
    """

    operation: str
    project_id: str
    owner_user_id: str
    run_id: str
    job_id: str
    fence_token: str
    fence_version: int
    authoring_revision: str
    scopes: tuple[str, ...]
    verified_prerequisites: tuple[str, ...]
    required_facts: tuple[str, ...]
    verified_facts: tuple[str, ...]
    generated_count: int
    observed_accepted_count: int
    comic_page_count: int
    assembly_reference: dict[str, Any] | None

    def checker_payload(self) -> dict[str, Any]:
        return {
            "format": "morpheuswire.live_terminal_checker/v1",
            "passed": True,
            "operation": self.operation,
            "project_id": self.project_id,
            "owner_user_id": self.owner_user_id,
            "run_id": self.run_id,
            "job_id": self.job_id,
            "fence_token": self.fence_token,
            "fence_version": self.fence_version,
            "authoring_revision": self.authoring_revision,
            "scopes": list(self.scopes),
            "verified_prerequisites": list(self.verified_prerequisites),
            "required_facts": list(self.required_facts),
            "verified_facts": list(self.verified_facts),
            "observed_generated": {
                "total": self.generated_count,
                "accepted": self.observed_accepted_count,
            },
            "comic_page_count": self.comic_page_count,
            "assembly_reference": self.assembly_reference,
        }


LIVE_OPERATION_BINDINGS: dict[str, LiveOperationBinding] = {
    "atom_outline": LiveOperationBinding(
        "story_atom_stage_1_and_indexed_outline_publication",
        "claimed_outline_publication_and_stage1_contract", ("outline_authored",)),
    "preproduction_build": LiveOperationBinding(
        "entity_review_park", "no_output_declared", ()),
    "reference_build": LiveOperationBinding(
        "native_reference_renderer", "current_references_gate_fact", ("references_complete",)),
    "script_generation": LiveOperationBinding(
        "story_atom_stage_3_and_indexed_script_publication",
        "claimed_script_publication_and_beats_gate_fact", ("script_authored",)),
    "frame_generation": LiveOperationBinding(
        "claimed_frame_director_for_film_scopes_comic_only_skips",
        "observed_frame_director_result_for_film_scopes",
        ("frames_rendered",)),
    "video_generation": LiveOperationBinding(
        "claimed_clip_director_or_comic_page_renderer",
        "observed_director_result_or_current_deliverable_gate_fact", ("clips_complete", "pages_rendered")),
    "export": LiveOperationBinding(
        "native_export_renderer", "verified_current_export_publication", ("exports_done",)),
}


def validate_live_operation_bindings() -> None:
    """Fail on a semantic-output or gate-continuation registration drift."""
    from pipeline.ensemble.spec import GATE_CONTRACTS

    if LIVE_OPERATION_BINDINGS.keys() != OPERATION_CONTRACTS.keys():
        raise TerminalBindError("active operation binding set differs from operation contracts")
    for name, contract in OPERATION_CONTRACTS.items():
        binding = LIVE_OPERATION_BINDINGS[name]
        if binding.produced_facts != contract.story_atom_produces + contract.production_produces:
            raise TerminalBindError(f"{name} semantic outputs lack an exact terminal binding")
    for gate in GATE_CONTRACTS:
        contract = OPERATION_CONTRACTS.get(gate.continue_operation)
        if contract is None or contract.approval_gate != gate.gate:
            raise TerminalBindError(f"{gate.gate} continuation differs from live operation contract")


def required_output_facts(operation: str, scopes: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """The active facts owed for configured scopes, not the contract's union."""
    validate_live_operation_bindings()
    selected = set(scopes)
    if not selected or selected - {"film", "short_story", "trailer", "comic"}:
        raise TerminalBindError("unsupported or missing production scope")
    film = bool(selected & {"film", "short_story", "trailer"})
    comic = "comic" in selected
    if operation == "frame_generation":
        return ("frames_rendered",) if film else ()
    if operation == "video_generation":
        return (("clips_complete",) if film else ()) + (("pages_rendered",) if comic else ())
    binding = LIVE_OPERATION_BINDINGS.get(operation)
    if binding is None:
        raise TerminalBindError(f"unknown active operation {operation}")
    return binding.produced_facts


def _current_comic_page_count(project_dir: Path | str, expected_authoring_revision: str) -> int:
    """Verify every current Stage-3 comic page package and return its count."""
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.packages.authority import resolve_package_authority
    from pipeline.storyatom.packages.planner import COMPLETE, plan_packages
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    root = Path(project_dir)
    expected = str(expected_authoring_revision or "").strip()
    if not expected:
        raise TerminalBindError("claimed job has no authored revision; reconcile before retry")
    with story_atom_graph_read_scope():
        current = str(
            current_authoring_revision(
                root,
                expected_authoring_revision=expected,
            ) or ""
        ).strip()
    if current != expected:
        raise TerminalBindError("authored revision changed; replan comic pages at the current revision")
    graph = open_story_atom_graph(root)
    if not graph.ready:
        raise TerminalBindError("current Story Atom graph is unavailable")
    try:
        authority = resolve_package_authority(
            root, scope="comic", expected_authoring_revision=expected,
            current_authoring_revision=current)
        if authority.registry is None:
            raise TerminalBindError("current comic package handoff is unavailable")
        planned = plan_packages(root, authority.registry, kinds=["comic_page"], state=graph.production)
    except TerminalBindError:
        raise
    except Exception as exc:  # noqa: BLE001 - package authority is fail-closed
        raise TerminalBindError(f"comic package authority failed ({type(exc).__name__})") from exc
    if not planned:
        raise TerminalBindError("current comic package has no pages")
    missing = [item.identity for item in planned if item.readiness != COMPLETE]
    if missing:
        raise TerminalBindError("current comic pages are unrendered: " + ", ".join(missing[:8]))
    if not graph.gate_facts().get("pages_rendered"):
        raise TerminalBindError("current page artifacts did not reach the graph")
    return len(planned)


def director_terminal_scope_issues(
    project_dir: Path | str, *, operation: str, expected_authoring_revision: str,
) -> list[str]:
    """Classify the comic half of a mixed claimed Director result without spend."""
    from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config

    scopes = project_scopes_from_config(read_onboarding_config(Path(project_dir)))
    if "pages_rendered" not in required_output_facts(operation, scopes):
        return []
    try:
        _current_comic_page_count(project_dir, expected_authoring_revision)
    except TerminalBindError as exc:
        return ["mixed_comic_pages_incomplete: " + str(exc)]
    return []


async def verify_current_director_terminal(
    persistence: Any, *, project_dir: Path | str, project_id: str,
    owner_user_id: str, job: dict[str, Any], binding: dict[str, Any],
    value: dict[str, Any], expected_authoring_revision: str,
) -> CurrentTerminalEvidence:
    """Recheck actual Director/observer/assembly authority and current scope.

    The returned structure can be passed to a publication CAS.  It is built
    only after the existing durable Director verifier accepts the same run,
    owner, current generated facts, observer proof and final assembly.
    """
    from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
    from workers.director_result import verify_director_result

    if value.get("status") != "complete" or binding.get("operation") not in {"frames", "clips"}:
        raise TerminalBindError("only a complete frame or clip Director result can publish")
    operation = "frame_generation" if binding["operation"] == "frames" else "video_generation"
    root = Path(project_dir)
    scopes = tuple(project_scopes_from_config(read_onboarding_config(root)))
    required = required_output_facts(operation, scopes)
    if not any(scope in {"film", "short_story", "trailer"} for scope in scopes):
        raise TerminalBindError("claimed Director media lane has no configured film scope")
    revision = str(expected_authoring_revision or "").strip()
    with story_atom_graph_read_scope():
        current = str(
            current_authoring_revision(
                root,
                expected_authoring_revision=revision or None,
            ) or ""
        ).strip()
    if not revision or current != revision or binding.get("authoring_revision") != revision:
        raise TerminalBindError("Director terminal output differs from current authored revision")
    job_id = str(job.get("id") or "")
    fence_token = str(job.get("project_fence_token") or "")
    fence_version = job.get("project_fence_version")
    if (not job_id or not fence_token or type(fence_version) is not int or fence_version < 1
            or binding.get("job_id") != job_id or binding.get("fence_token") != fence_token
            or binding.get("fence_version") != fence_version
            or job.get("project_id") != project_id):
        raise TerminalBindError("Director terminal output differs from the held project claim")
    counts = await verify_director_result(
        persistence, project_id=project_id, user_id=owner_user_id,
        binding=binding, value=value, job=job)
    count = counts.get("done")
    if (type(count) is not int or count < 1 or type(counts.get("expected")) is not int
            or counts["expected"] != count):
        raise TerminalBindError("Director completion lacks a nonempty exact observed lane")
    prerequisites: tuple[str, ...] = ()
    if operation == "frame_generation" and "comic" in scopes:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        graph = open_story_atom_graph(root)
        if not graph.ready or not graph.gate_facts().get("has_pages"):
            raise TerminalBindError("mixed frame terminal lacks current authored comic pages")
        prerequisites = ("comic_pages_authored",)
    comic_pages = 0
    if "pages_rendered" in required:
        comic_pages = _current_comic_page_count(root, revision)
    assembly = value.get("assembly_reference") if binding["operation"] == "clips" else None
    return CurrentTerminalEvidence(
        operation=operation, project_id=project_id, owner_user_id=owner_user_id,
        run_id=str(binding["run_id"]), job_id=job_id, fence_token=fence_token,
        fence_version=fence_version, authoring_revision=revision,
        scopes=scopes, verified_prerequisites=prerequisites,
        required_facts=required, verified_facts=required,
        generated_count=count, observed_accepted_count=count,
        comic_page_count=comic_pages, assembly_reference=assembly,
    )


def _relative_file(root: Path, value: Any) -> Path:
    raw = str(value or "").strip()
    rel = PurePosixPath(raw.replace("\\", "/"))
    if not raw or rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
        raise TerminalBindError("export artifact path is not project-relative")
    if len(rel.parts) < 2 or ":" in rel.parts[0]:
        raise TerminalBindError("export artifact path is not project-relative")
    return root.joinpath(*rel.parts)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path_for_io(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _complete_report(report: Any, expected: list[str]) -> None:
    if not expected or report.expected != expected or report.completed != expected or report.failed:
        raise TerminalBindError("export producer did not complete every configured output")
    if len(set(report.completed)) != len(report.completed):
        raise TerminalBindError("export producer repeated an output identity")


def _check_comic(root: Path, report: Any, *, expected_revision: str | None) -> None:
    from pipeline.export_archives import _comic_archive_page_jpeg, comic_page_entries
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.media.export import _comic_pages

    graph = open_story_atom_graph(root)
    if not graph.ready:
        raise TerminalBindError("current comic authoring graph is unavailable")
    pages = _comic_pages(graph, expected_authoring_revision=expected_revision)
    expected_ids = [page.page_id for page in pages]
    if not expected_ids or len(set(expected_ids)) != len(expected_ids):
        raise TerminalBindError("current comic pages are missing or duplicated")
    row = (graph.production.get("artifacts") or {}).get("export_comic")
    if not isinstance(row, dict) or row.get("status") != "complete" or row.get("scope") != "comic":
        raise TerminalBindError("current comic export stamp is missing")
    if row.get("page_ids") != expected_ids:
        raise TerminalBindError("comic export does not cover the current authored pages")
    pdf = _relative_file(root, row.get("artifact_id"))
    archive = _relative_file(root, row.get("archive_artifact_id"))
    if not path_is_file(pdf) or not path_is_file(archive):
        raise TerminalBindError("comic PDF or page archive is missing")
    if path_stat(pdf).st_size != row.get("size_bytes") or path_stat(pdf).st_size < 16:
        raise TerminalBindError("comic PDF size differs from its output stamp")
    if _sha256(pdf) != row.get("content_hash"):
        raise TerminalBindError("comic PDF hash differs from its output stamp")
    with path_for_io(pdf).open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise TerminalBindError("comic PDF has no PDF header")
    if (path_stat(archive).st_size < 22
            or path_stat(archive).st_size != row.get("archive_size_bytes")
            or _sha256(archive) != row.get("archive_content_hash")
            or not zipfile.is_zipfile(path_for_io(archive))):
        raise TerminalBindError("comic page archive is invalid")
    try:
        with zipfile.ZipFile(path_for_io(archive)) as stream:
            index = json.loads(stream.read("page_index.json"))
            pages_in_zip = index.get("pages") if isinstance(index, dict) else None
            if not isinstance(pages_in_zip, list) or any(not isinstance(item, dict) for item in pages_in_zip):
                raise TerminalBindError("comic page archive index has no page rows")
            entries = comic_page_entries(pages)
            expected_rows = [{**entry.row, entry.path_key: entry.entry_name} for entry in entries]
            if (pages_in_zip != expected_rows or index.get("pageCount") != len(expected_ids)
                    or index.get("missingCount") != 0 or index.get("missing") != []
                    or stream.namelist() != [entry.entry_name for entry in entries] + ["page_index.json"]):
                raise TerminalBindError("comic page archive index differs from current pages")
            for entry in entries:
                source = _relative_file(root, entry.source_rel)
                if not path_is_file(source):
                    raise TerminalBindError("current rendered comic page is unavailable")
                with path_for_io(source).open("rb") as rendered_page:
                    expected_jpeg = _comic_archive_page_jpeg(rendered_page.read(), entry.source_rel)
                if stream.read(entry.entry_name) != expected_jpeg:
                    raise TerminalBindError("comic archive page bytes differ from current rendered page")
    except TerminalBindError:
        raise
    except (KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
        raise TerminalBindError("comic page archive index is invalid") from exc
    rendered = set(report.rendered)
    if rendered != {str(row["artifact_id"]), str(row["archive_artifact_id"])}:
        raise TerminalBindError("comic report differs from the current output stamp")


async def _check_director_exports(root: Path, report: Any, *, revision: str) -> None:
    from persistence.runtime import get_persistence_client
    from pipeline.production.output import ProductionOutput

    user_id = os.environ.get("MORPHEUSWIRE_CURRENT_USER_ID", "").strip()
    if not user_id:
        raise TerminalBindError("authenticated export owner is required")
    service = ProductionOutput(get_persistence_client())
    identity = {"project_id": root.name, "user_id": user_id}
    projection = await service.current(**identity, authoring_revision=revision, previews=False)
    if projection is None:
        raise TerminalBindError("current Director projection is unavailable")
    await service.require_current(**identity, projection=projection)
    expected_kinds = ("images", "storyboard", "clips", "film")
    rows_by_kind = {"images": "frames", "storyboard": "frames", "clips": "clips", "film": "clips"}
    if [row.get("kind") for row in report.cloud_exports if isinstance(row, dict)] != list(expected_kinds):
        raise TerminalBindError("Director export publications do not cover all four kinds")
    for kind, published in zip(expected_kinds, report.cloud_exports, strict=True):
        artifact_ref = published.get("artifact")
        manifest_ref = published.get("manifest")
        if not isinstance(artifact_ref, dict) or not isinstance(manifest_ref, dict):
            raise TerminalBindError(f"{kind} publication lacks immutable references")
        artifact = await service.cloud.describe(**identity, artifact_id=artifact_ref.get("artifact_id"))
        manifest, raw = await service.cloud.read(
            **identity, artifact_id=manifest_ref.get("artifact_id"), maximum_bytes=1_000_000)
        if (artifact.role != "export" or artifact.reference() != artifact_ref
                or manifest.role != "manifest" or manifest.media_type != "application/json"
                or manifest.reference() != manifest_ref):
            raise TerminalBindError(f"{kind} publication identity is not indexed")
        try:
            body = json.loads(raw)
        except (UnicodeError, ValueError) as exc:
            raise TerminalBindError(f"{kind} manifest is not JSON") from exc
        rows = projection[rows_by_kind[kind]]
        inputs = [{key: row[key] for key in ("id", "generated_media_id", "artifact")} for row in rows]
        if (not isinstance(body, dict) or body.get("format") != "ms.production_export/v1"
                or body.get("kind") != kind or body.get("scope") is not None
                or body.get("run_id") != projection["run_id"]
                or body.get("revision_stamp") != projection["revision_stamp"]
                or body.get("input_fingerprint") != projection["fingerprint"]
                or body.get("artifact") != artifact_ref or body.get("inputs") != inputs):
            raise TerminalBindError(f"{kind} manifest does not bind current Director inputs")
    await service.require_current(**identity, projection=projection)


def _check_native_video(root: Path, report: Any, scopes: list[str], *, expected_revision: str | None) -> None:
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.media.export import _plan_video_export

    graph = open_story_atom_graph(root)
    if not graph.ready:
        raise TerminalBindError("current native export graph is unavailable")
    artifacts = graph.production.get("artifacts") or {}
    for scope in scopes:
        if scope == "comic":
            continue
        plan = _plan_video_export(graph, scope, expected_authoring_revision=expected_revision)
        row = artifacts.get("export_" + scope)
        if (plan.error or plan.partial or not plan.logical_ids or not isinstance(row, dict)
                or row.get("status") != "complete" or row.get("scope") != scope
                or row.get("ordered_clip_ids") != plan.logical_ids
                or row.get("ordered_clip_artifacts") != plan.rels):
            raise TerminalBindError(f"{scope} export does not cover its current clip lane")


async def verify_native_export_terminal(
    project_dir: Path | str, report: Any, *, expected_authoring_revision: str | None = None,
) -> None:
    """Require every configured scope's real current export before CLI success.

    Director manifests are reread through their indexed cloud identities and
    compared to the current run/fingerprint. Comic and legacy native exports
    are checked against authored package/stamp/bytes, never loose file counts.
    """
    from pipeline.production.runs import production_director_enabled
    from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    root = Path(project_dir)
    scopes = list(dict.fromkeys(project_scopes_from_config(read_onboarding_config(root))))
    if not scopes or any(scope not in {"film", "short_story", "trailer", "comic"} for scope in scopes):
        raise TerminalBindError("no supported configured export scope")
    with story_atom_graph_read_scope():
        revision = current_authoring_revision(
            root,
            expected_authoring_revision=expected_authoring_revision or None,
        )
    if not revision or (expected_authoring_revision and revision != expected_authoring_revision):
        raise TerminalBindError("export authoring revision is missing or stale")
    director = production_director_enabled() and any(scope != "comic" for scope in scopes)
    if director and "trailer" in scopes:
        raise TerminalBindError(
            "configured trailer export lacks a current authored cut-to-clip lane binding"
        )
    expected = (["export:images", "export:storyboard", "export:clips", "export:film"]
                if director else ["export:" + scope for scope in scopes])
    if director and "comic" in scopes:
        expected.append("export:comic")
    _complete_report(report, expected)
    if director:
        await _check_director_exports(root, report, revision=revision)
    else:
        if report.cloud_exports:
            raise TerminalBindError("native export report has unrelated Director publications")
        _check_native_video(root, report, scopes, expected_revision=revision)
    if "comic" in scopes:
        _check_comic(root, report, expected_revision=revision)


__all__ = [
    "CurrentTerminalEvidence", "LIVE_OPERATION_BINDINGS", "LiveOperationBinding", "TerminalBindError",
    "director_terminal_scope_issues", "required_output_facts",
    "validate_live_operation_bindings", "verify_current_director_terminal",
    "verify_native_export_terminal",
]
