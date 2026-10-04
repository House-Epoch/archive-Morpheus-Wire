from __future__ import annotations

import asyncio
import hashlib
import json
import zipfile
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from pipeline.media.export import NativeExportReport
from pipeline.production.artifacts import Artifact
from pipeline.storyatom import operation_contracts
from pipeline.storyatom.live_terminal_bind import (
    TerminalBindError,
    director_terminal_scope_issues,
    required_output_facts,
    validate_live_operation_bindings,
    verify_current_director_terminal,
    verify_native_export_terminal,
)
from scripts.live_operation_contract_lint import check_live_operation_routes


def _project(tmp_path: Path, scopes: list[str]) -> Path:
    root = tmp_path / "project_terminal_bind"
    source = root / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScopes": scopes}), encoding="utf-8")
    return root


def test_live_registry_checks_actual_dispatch_and_terminal_edges(monkeypatch) -> None:
    check_live_operation_routes()
    assert required_output_facts("frame_generation", ["film", "comic"]) == ("frames_rendered",)
    assert required_output_facts("frame_generation", ["comic"]) == ()
    assert required_output_facts("video_generation", ["comic"]) == ("pages_rendered",)
    assert required_output_facts("video_generation", ["film", "comic"]) == (
        "clips_complete", "pages_rendered")

    # A declared semantic output without its checker must fail, even when the
    # operation name and producer function still exist.
    original = operation_contracts.OPERATION_CONTRACTS["video_generation"]
    monkeypatch.setitem(operation_contracts.OPERATION_CONTRACTS, "video_generation",
                        replace(original, production_produces=("clips_complete",)))
    with pytest.raises(TerminalBindError, match="semantic outputs"):
        validate_live_operation_bindings()


def test_live_dispatch_lint_rejects_missing_actual_producer(monkeypatch) -> None:
    from pipeline.ensemble import worker_bridge

    monkeypatch.setitem(worker_bridge.RENDER_BY_OPERATION, "export", None)
    with pytest.raises(TerminalBindError, match="export active bridge producer"):
        check_live_operation_routes()


def _fake_director_service(project: Path, *, bad_fingerprint: bool = False):
    projection = {
        "run_id": "run-current", "revision_stamp": "rev-current", "fingerprint": "fp-current",
        "frames": [{"id": "frame-1", "generated_media_id": "media-frame-1",
                    "artifact": {"artifact_id": "frame-asset"}}],
        "clips": [{"id": "clip-1", "generated_media_id": "media-clip-1",
                   "artifact": {"artifact_id": "clip-asset"}}],
    }
    kinds = ("images", "storyboard", "clips", "film")
    indexed: dict[str, tuple[Artifact, bytes]] = {}
    publications = []
    for kind in kinds:
        artifact = Artifact(str(uuid4()), project.name, "exports", f"{project.name}/export/{kind}",
                            hashlib.sha256(kind.encode()).hexdigest(), "application/zip" if kind != "film" else "video/mp4",
                            100, "export")
        inputs = [{key: row[key] for key in ("id", "generated_media_id", "artifact")}
                  for row in projection["frames" if kind in {"images", "storyboard"} else "clips"]]
        manifest_body = {"format": "ms.production_export/v1", "kind": kind, "scope": None,
                         "run_id": projection["run_id"], "revision_stamp": projection["revision_stamp"],
                         "input_fingerprint": "forged" if bad_fingerprint and kind == "film" else projection["fingerprint"],
                         "artifact": artifact.reference(), "inputs": inputs}
        raw = json.dumps(manifest_body).encode()
        manifest = Artifact(str(uuid4()), project.name, "assets", f"{project.name}/manifest/{kind}",
                            hashlib.sha256(raw).hexdigest(), "application/json", len(raw), "manifest")
        indexed[artifact.artifact_id] = (artifact, b"")
        indexed[manifest.artifact_id] = (manifest, raw)
        publications.append({"kind": kind, "artifact": artifact.reference(),
                             "manifest": manifest.reference()})

    class Cloud:
        async def describe(self, *, artifact_id, **_kwargs):
            return indexed[artifact_id][0]

        async def read(self, *, artifact_id, **_kwargs):
            return indexed[artifact_id]

    class Service:
        cloud = Cloud()
        current_calls = 0
        require_calls = 0

        async def current(self, **kwargs):
            self.current_calls += 1
            assert kwargs["authoring_revision"] == "sha256:current"
            return projection

        async def require_current(self, **kwargs):
            self.require_calls += 1
            assert kwargs["projection"] is projection

    return Service(), publications


def _director_patches(monkeypatch, service) -> None:
    from persistence import runtime
    from pipeline.production import output, runs
    from pipeline.storyatom import adapter

    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setattr(runtime, "get_persistence_client", lambda: SimpleNamespace(enabled=True))
    monkeypatch.setattr(output, "ProductionOutput", lambda _client: service)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", str(uuid4()))


def test_director_terminal_binds_all_four_indexed_exports_to_current_input(
    tmp_path, monkeypatch,
) -> None:
    project = _project(tmp_path, ["film"])
    service, publications = _fake_director_service(project)
    _director_patches(monkeypatch, service)
    expected = ["export:" + kind for kind in ("images", "storyboard", "clips", "film")]
    report = NativeExportReport(expected=expected, completed=list(expected), cloud_exports=publications)

    asyncio.run(verify_native_export_terminal(project, report,
                                               expected_authoring_revision="sha256:current"))
    assert service.current_calls == 1 and service.require_calls == 2


def test_configured_trailer_director_export_requires_authored_cut_lane(
    tmp_path, monkeypatch,
) -> None:
    from pipeline.media import export
    from pipeline.production.output import ProductionOutputError

    project = _project(tmp_path, ["trailer"])
    service, publications = _fake_director_service(project)
    _director_patches(monkeypatch, service)
    expected = ["export:" + kind for kind in ("images", "storyboard", "clips", "film")]
    report = NativeExportReport(expected=expected, completed=list(expected), cloud_exports=publications)

    with pytest.raises(TerminalBindError, match="cut-to-clip lane binding"):
        asyncio.run(verify_native_export_terminal(project, report))
    assert service.current_calls == 0
    with pytest.raises(ProductionOutputError, match="cut-to-clip lane binding"):
        asyncio.run(export.run_native_export(project, expected_authoring_revision="sha256:current"))
    assert service.current_calls == 1


@pytest.mark.parametrize("failure", ["empty", "missing_kind", "forged_fingerprint", "stale_revision"])
def test_director_terminal_refuses_incomplete_or_unbound_output(
    tmp_path, monkeypatch, failure,
) -> None:
    project = _project(tmp_path, ["film"])
    service, publications = _fake_director_service(project,
        bad_fingerprint=failure == "forged_fingerprint")
    _director_patches(monkeypatch, service)
    expected = ["export:" + kind for kind in ("images", "storyboard", "clips", "film")]
    report = NativeExportReport(expected=expected, completed=list(expected), cloud_exports=publications)
    if failure == "empty":
        report.expected = report.completed = []
    elif failure == "missing_kind":
        report.completed.pop()
    with pytest.raises(TerminalBindError):
        asyncio.run(verify_native_export_terminal(project, report,
            expected_authoring_revision="sha256:old" if failure == "stale_revision" else "sha256:current"))


def test_mixed_scope_requires_comic_as_well_as_four_director_publications(
    tmp_path, monkeypatch,
) -> None:
    project = _project(tmp_path, ["film", "comic"])
    service, publications = _fake_director_service(project)
    _director_patches(monkeypatch, service)
    report = NativeExportReport(
        expected=["export:" + kind for kind in ("images", "storyboard", "clips", "film", "comic")],
        completed=["export:" + kind for kind in ("images", "storyboard", "clips", "film")],
        cloud_exports=publications)
    with pytest.raises(TerminalBindError, match="every configured output"):
        asyncio.run(verify_native_export_terminal(project, report))


def test_mixed_scope_producer_runs_current_comic_export_after_director_kinds(
    tmp_path, monkeypatch,
) -> None:
    from pipeline.media import export
    from persistence import runtime
    from pipeline.production import output, runs
    from pipeline.storyatom import adapter

    project = _project(tmp_path, ["film", "comic"])
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", str(uuid4()))
    monkeypatch.setattr(runtime, "get_persistence_client", lambda: SimpleNamespace(enabled=True))
    class Service:
        async def current(self, **kwargs):
            assert kwargs["authoring_revision"] == "sha256:current"
            return {"clips": [{"id": "clip-1"}]}

        async def export(self, **kwargs):
            return {"artifact": {"artifact_id": kwargs["kind"]},
                    "manifest": {"artifact_id": kwargs["kind"] + "-manifest"}}

    monkeypatch.setattr(output, "ProductionOutput", lambda _client: Service())
    saved = []
    graph = SimpleNamespace(ready=True, save_production=lambda: saved.append(True))
    monkeypatch.setattr(export, "open_story_atom_graph", lambda _root: graph)
    comic_calls = []
    async def comic_export(sa, report, **kwargs):
        comic_calls.append((sa, kwargs))
        report.completed.append("export:comic")
    monkeypatch.setattr(export, "_export_comic", comic_export)

    report = asyncio.run(export.run_native_export(project,
        expected_authoring_revision="sha256:current"))
    assert report.expected == report.completed == [
        "export:images", "export:storyboard", "export:clips", "export:film", "export:comic"]
    assert comic_calls[0][0] is graph
    assert comic_calls[0][1]["expected_authoring_revision"] == "sha256:current"
    assert saved == [True]


def test_comic_terminal_checks_exact_page_stamp_pdf_hash_and_archive(
    tmp_path, monkeypatch,
) -> None:
    from pipeline.production import runs
    from pipeline.storyatom import adapter, graph_handle
    from pipeline.media import export
    from pipeline.export_archives import assemble_comic_pages_zip

    project = _project(tmp_path, ["comic"])
    out = project / "comic" / "export"
    out.mkdir(parents=True)
    pdf = out / "book.pdf"
    pdf.write_bytes(b"%PDF-1.7\n" + b"comic-pages" * 10)
    archive = out / "pages.zip"
    rendered = project / "comic" / "rendered" / "page-1.png"
    rendered.parent.mkdir(parents=True)
    Image.new("RGB", (16, 16), (220, 50, 35)).save(rendered)
    page = export.ComicPageRecord("page-1", "scene-1", 1, (), (), "comic/rendered/page-1.png")
    asyncio.run(assemble_comic_pages_zip(project, [page], archive, project_id=project.name))
    row = {"status": "complete", "scope": "comic", "page_ids": ["page-1"],
           "artifact_id": "comic/export/book.pdf", "archive_artifact_id": "comic/export/pages.zip",
           "size_bytes": pdf.stat().st_size,
           "content_hash": hashlib.sha256(pdf.read_bytes()).hexdigest(),
           "archive_size_bytes": archive.stat().st_size,
           "archive_content_hash": hashlib.sha256(archive.read_bytes()).hexdigest()}
    graph = SimpleNamespace(ready=True, production={"artifacts": {"export_comic": row}})
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:comic")
    monkeypatch.setattr(graph_handle, "open_story_atom_graph", lambda _root: graph)
    monkeypatch.setattr(export, "_comic_pages", lambda _graph, **_kwargs: [page])
    report = NativeExportReport(expected=["export:comic"], completed=["export:comic"],
                                rendered=["comic/export/pages.zip", "comic/export/book.pdf"])
    asyncio.run(verify_native_export_terminal(project, report,
                                               expected_authoring_revision="sha256:comic"))
    row["content_hash"] = "0" * 64
    with pytest.raises(TerminalBindError, match="PDF hash"):
        asyncio.run(verify_native_export_terminal(project, report))
    row["content_hash"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    row["archive_content_hash"] = "0" * 64
    with pytest.raises(TerminalBindError, match="archive is invalid"):
        asyncio.run(verify_native_export_terminal(project, report))
    with zipfile.ZipFile(archive) as stream:
        index = stream.read("page_index.json")
    forged = BytesIO()
    with zipfile.ZipFile(forged, "w") as stream:
        stream.writestr("pages/001_page-1.jpg", b"different page bytes")
        stream.writestr("page_index.json", index)
    archive.write_bytes(forged.getvalue())
    row["archive_size_bytes"] = archive.stat().st_size
    row["archive_content_hash"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    with pytest.raises(TerminalBindError, match="page bytes differ"):
        asyncio.run(verify_native_export_terminal(project, report))


def test_cli_export_refuses_empty_success_report(tmp_path, monkeypatch) -> None:
    from pipeline.media import cli, export
    from pipeline.production import runs
    from pipeline.storyatom import adapter

    project = _project(tmp_path, ["film"])
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    async def empty_export(*_args, **_kwargs):
        return NativeExportReport()
    monkeypatch.setattr(export, "run_native_export", empty_export)
    args = SimpleNamespace(render="export", project_dir=project,
                           expected_authoring_revision="", only=[])
    result = asyncio.run(cli._run(args))
    assert result["failed"][0]["id"] == "export:terminal_bind"
    assert "export producer did not complete every configured output" in result["failed"][0]["error"]


def test_director_terminal_evidence_reuses_observer_and_assembly_verifier(
    tmp_path, monkeypatch,
) -> None:
    from pipeline.storyatom import adapter
    from workers import director_result

    project = _project(tmp_path, ["film"])
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    verified = []
    async def real_verifier_seam(_persistence, **kwargs):
        verified.append(kwargs)
        return {"done": 2, "expected": 2}
    monkeypatch.setattr(director_result, "verify_director_result", real_verifier_seam)
    job = {"id": "job-1", "project_id": project.name,
           "project_fence_token": "fence-1", "project_fence_version": 3}
    binding = {"operation": "clips", "run_id": "run-1", "authoring_revision": "sha256:current",
               "job_id": "job-1", "fence_token": "fence-1", "fence_version": 3}
    value = {"status": "complete", "assembly_reference": {"artifact_id": "assembly-1"}}

    proof = asyncio.run(verify_current_director_terminal(
        object(), project_dir=project, project_id=project.name,
        owner_user_id="owner-1", job=job, binding=binding, value=value,
        expected_authoring_revision="sha256:current"))
    assert verified[0]["binding"] is binding and verified[0]["job"] is job
    assert verified[0]["value"] is value
    assert proof.required_facts == proof.verified_facts == ("clips_complete",)
    assert proof.checker_payload()["observed_generated"] == {"total": 2, "accepted": 2}
    assert proof.checker_payload()["assembly_reference"] == value["assembly_reference"]

    binding["fence_version"] = 2
    with pytest.raises(TerminalBindError, match="held project claim"):
        asyncio.run(verify_current_director_terminal(
            object(), project_dir=project, project_id=project.name,
            owner_user_id="owner-1", job=job, binding=binding, value=value,
            expected_authoring_revision="sha256:current"))
    assert len(verified) == 1


def test_mixed_director_terminal_classifies_missing_current_comic_packages(
    tmp_path, monkeypatch,
) -> None:
    from pipeline.storyatom import adapter, graph_handle

    project = _project(tmp_path, ["film", "comic"])
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setattr(graph_handle, "open_story_atom_graph",
                        lambda _root: SimpleNamespace(ready=True, production={}))
    issues = director_terminal_scope_issues(project, operation="video_generation",
        expected_authoring_revision="sha256:current")
    assert len(issues) == 1
    assert issues[0].startswith("mixed_comic_pages_incomplete:")
    assert "package authority" in issues[0]
