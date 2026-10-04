"""atom_outline materializes Story Atom stages 1–4 into Studio outline surfaces."""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom.adapter import ATOM_OUTLINE_PHASES, STAGE1_PHASES
from pipeline.storyatom.outline_artifacts import (
    ATOM_OUTLINE_MD,
    ATOM_OUTLINE_PHASE_NAMES,
    materialize_atom_outline_artifacts,
    creative_output_markdown,
    materialize_creative_output,
)
from web.workspace_outline import _build_skeleton_plan
from workers.supabase_pipeline_worker import _publish_atom_outline_review_artifacts
from workers.supabase_pipeline_worker import ProjectFenceOwnershipLost


async def _owned() -> bool:
    return True


def test_atom_outline_phases_are_story_atom_stage1_waves() -> None:
    # v1.5: the outline is waves of reading, not v1 phase names.
    assert ATOM_OUTLINE_PHASES == STAGE1_PHASES
    assert ATOM_OUTLINE_PHASES[0] == "1"
    # Wave 4 is the first wave that cuts, and it belongs to stage 3 now.
    assert "4" not in ATOM_OUTLINE_PHASES
    assert ATOM_OUTLINE_PHASES[-1] == "3.5"
    # Outline markdown labels stay human-readable product names.
    # `scenes` is deliberately absent: the cut runs in stage 3, after the
    # reference images, so crediting the outline with it would misreport what
    # produced the bible files this tuple is stamped into.
    assert ATOM_OUTLINE_PHASE_NAMES == ("world", "story", "enrich")


def _packaged_project(tmp_path: Path) -> Path:
    tmp_path = tmp_path / "project-test"
    source = (
        Path(__file__).parent
        / "fixtures/storyatom_sandbox/v15_local_wizard/graph/project_graph.json"
    )
    graph_path = tmp_path / "story_atom/sw_test/graph/project_graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_bytes(source.read_bytes())
    return tmp_path


def test_packaged_story_atom_graph_materializes_authored_outline(tmp_path: Path) -> None:
    project = _packaged_project(tmp_path)
    graph = json.loads((project / "story_atom/sw_test/graph/project_graph.json").read_text())
    materialize_atom_outline_artifacts(project, graph)

    outline = (project / ATOM_OUTLINE_MD).read_text(encoding="utf-8")
    assert "chr_0001" in outline
    assert "the cartographer finds the blue door" in outline
    assert "cast_cartographer" in outline
    assert "loc_harbour_town" in outline
    assert (project / "creative_output/outline_skeleton.md").read_text(encoding="utf-8") == outline
    assert json.loads((project / "bible/bible_cast.json").read_text())["cast"][0]["cid"] == "cast_cartographer"


@pytest.mark.asyncio
async def test_outline_terminal_bind_publishes_matching_assets_before_receipt(tmp_path: Path) -> None:
    project = _packaged_project(tmp_path)

    class Persistence:
        settings = SimpleNamespace(asset_bucket="project-assets")
        def __init__(self) -> None:
            self.paths: list[str] = []

        async def ensure_asset_synced(self, root: Path, rel: str) -> dict:
            self.paths.append(rel)
            body = (root / rel).read_bytes()
            return {
                "id": rel, "project_id": "project-test", "logical_path": rel,
                "storage_bucket": "project-assets",
                "checksum_sha256": hashlib.sha256(body).hexdigest(),
                "byte_size": len(body),
                "storage_object_path": f"project-test/{rel}",
            }

    persistence = Persistence()
    receipt = await _publish_atom_outline_review_artifacts(
        persistence, project, project_id="project-test", owner_user_id="owner-test",
        input_authoring_revision="input-revision",
        heartbeat=_owned,
    )
    assert persistence.paths == list(receipt["artifacts"])
    assert receipt["ownerUserId"] == "owner-test"
    assert receipt["inputAuthoringRevision"] == "input-revision"
    assert receipt["artifacts"]["creative_output/atom_outline.md"]["sha256"] == receipt["artifacts"]["creative_output/outline_skeleton.md"]["sha256"]

    # A replay after a crash publishes the same derived bytes and receipt.
    again = await _publish_atom_outline_review_artifacts(
        persistence, project, project_id="project-test", owner_user_id="owner-test",
        input_authoring_revision="input-revision",
        heartbeat=_owned,
    )
    assert again == receipt


@pytest.mark.asyncio
async def test_outline_terminal_bind_rejects_unpublished_asset(tmp_path: Path) -> None:
    project = _packaged_project(tmp_path)

    class Persistence:
        settings = SimpleNamespace(asset_bucket="project-assets")
        async def ensure_asset_synced(self, root: Path, rel: str) -> dict:
            return {"checksum_sha256": "stale", "byte_size": 1,
                    "storage_object_path": f"project-test/{rel}"}

    with pytest.raises(ValueError, match="terminal_bind_outline_publication_mismatch"):
        await _publish_atom_outline_review_artifacts(
            Persistence(), project, project_id="project-test", owner_user_id="owner-test",
            input_authoring_revision="input-revision",
            heartbeat=_owned,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong_field", ["id", "project_id", "logical_path", "storage_bucket", "storage_object_path"])
async def test_outline_terminal_bind_rejects_wrong_asset_identity(tmp_path, wrong_field):
    project = _packaged_project(tmp_path)
    class Persistence:
        settings = SimpleNamespace(asset_bucket="project-assets")
        async def ensure_asset_synced(self, root, rel):
            body = (root / rel).read_bytes()
            row = {"id": rel, "project_id": "project-test", "logical_path": rel,
                   "storage_bucket": "project-assets", "storage_object_path": f"project-test/{rel}",
                   "checksum_sha256": hashlib.sha256(body).hexdigest(), "byte_size": len(body)}
            row[wrong_field] = "" if wrong_field == "id" else "other-project"
            return row
    with pytest.raises(ValueError, match="publication_mismatch"):
        await _publish_atom_outline_review_artifacts(Persistence(), project, project_id="project-test",
            owner_user_id="owner-test", input_authoring_revision="input", heartbeat=_owned)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["ownership", "partial_upload", "revision", "empty_revision"])
async def test_outline_terminal_bind_refuses_unconfirmed_completion(tmp_path, monkeypatch, failure):
    project = _packaged_project(tmp_path)
    published = []
    checks = []
    monkeypatch.setattr("pipeline.storyatom.adapter.current_authoring_revision",
        lambda _root: "" if failure == "empty_revision" else
        "changed" if failure == "revision" and published else "output-revision")
    async def heartbeat():
        checks.append(True)
        return not (failure == "ownership" and published)
    class Persistence:
        settings = SimpleNamespace(asset_bucket="project-assets")
        async def ensure_asset_synced(self, root, rel):
            if failure == "partial_upload" and published:
                raise RuntimeError("upload failed")
            published.append(rel)
            body = (root / rel).read_bytes()
            return {"id": rel, "project_id": "project-test", "logical_path": rel,
                    "storage_bucket": "project-assets", "storage_object_path": f"project-test/{rel}",
                    "checksum_sha256": hashlib.sha256(body).hexdigest(), "byte_size": len(body)}
    expected = ProjectFenceOwnershipLost if failure == "ownership" else RuntimeError if failure == "partial_upload" else ValueError
    with pytest.raises(expected):
        await _publish_atom_outline_review_artifacts(Persistence(), project, project_id="project-test",
            owner_user_id="owner-test", input_authoring_revision="input", heartbeat=heartbeat)
    if failure == "empty_revision":
        assert published == []
    if failure in {"ownership", "partial_upload"}:
        assert len(published) == 1


def test_legacy_graph_shape_materialization_remains_compatible(tmp_path):
    graph = {"project": {"title": "Legacy title"}, "story": {"synopsis": "Legacy premise"},
             "cast": [{"cast_id": "cast_mara", "name": "Mara"}],
             "scenes": [{"scene_id": "scene_1", "ordinal": 1, "title": "Delivery"}]}
    materialize_atom_outline_artifacts(tmp_path, graph)
    text = (tmp_path / ATOM_OUTLINE_MD).read_text(encoding="utf-8")
    assert "Legacy premise" in text and "Mara" in text and "Delivery" in text


def test_creative_output_is_a_deterministic_graph_projection(tmp_path):
    graph = {
        "project": {"title": "Projection test"},
        "nodes": [
            {"cid": "beat_2", "ordinal": 2, "fields": {"summary": "Second beat"}},
            {"cid": "scene_1", "ordinal": 1, "fields": {"title": "Opening", "description": "At dawn."}},
            {"cid": "beat_1", "ordinal": 1, "fields": {"summary": "First beat"}},
            {"cid": "evt_1", "fields": {"text": "The bell rings."}},
        ],
    }

    first, counts = creative_output_markdown(graph)
    second, _ = creative_output_markdown(graph)
    report = materialize_creative_output(tmp_path, graph)

    assert first == second
    assert first.index("Opening") < first.index("First beat") < first.index("Second beat")
    assert "The bell rings." in first
    assert counts == {"sceneCount": 1, "beatCount": 2, "eventCount": 1,
                      "pageCount": 0, "panelCount": 0, "cutCount": 0}
    assert (tmp_path / report["path"]).read_text(encoding="utf-8") == first
    assert report["bytes"] == len(first.encode("utf-8"))


@pytest.mark.asyncio
async def test_script_terminal_publisher_publishes_revision_bound_projection(tmp_path, monkeypatch):
    from workers.supabase_pipeline_worker import _publish_script_creative_output

    graph = {"nodes": [
        {"cid": "scene_1", "ordinal": 1, "title": "Arrival"},
        {"cid": "beat_1", "ordinal": 1, "summary": "The courier arrives."},
    ]}
    monkeypatch.setattr("pipeline.storyatom.adapter.current_authoring_revision", lambda _root: "out-rev")
    monkeypatch.setattr("pipeline.storyatom.adapter.project_scope", lambda _root: "feature-length")
    monkeypatch.setattr("pipeline.storyatom.authoring_checkpoint.stage3_authorship_complete", lambda _sandbox, scope: scope == "feature-length")
    monkeypatch.setattr("pipeline.storyatom.v15_graph.find_sandbox_dir", lambda _root: tmp_path / "story_atom" / "sandbox")
    monkeypatch.setattr("pipeline.storyatom.v15_graph.load_project_graph", lambda _sandbox: graph)

    class Persistence:
        settings = SimpleNamespace(asset_bucket="project-assets")
        async def ensure_asset_synced(self, root, rel):
            body = (root / rel).read_bytes()
            return {"id": rel, "project_id": "project-test", "logical_path": rel,
                    "storage_bucket": "project-assets", "storage_object_path": f"project-test/{rel}",
                    "checksum_sha256": hashlib.sha256(body).hexdigest(), "byte_size": len(body)}

    heartbeat_calls = []
    async def heartbeat():
        heartbeat_calls.append(True)
        return True

    receipt = await _publish_script_creative_output(
        Persistence(), tmp_path / "project-test", project_id="project-test",
        owner_user_id="owner-test", input_authoring_revision="input-rev", heartbeat=heartbeat,
    )

    assert receipt["operation"] == "script_generation"
    assert receipt["inputAuthoringRevision"] == "input-rev"
    assert receipt["outputAuthoringRevision"] == "out-rev"
    assert receipt["ownerUserId"] == "owner-test"
    asset = receipt["artifacts"]["creative_output/creative_output.md"]
    assert asset["objectPath"] == "project-test/creative_output/creative_output.md"
    assert len(heartbeat_calls) == 2


@pytest.mark.asyncio
async def test_script_terminal_publisher_refuses_incomplete_ledger(tmp_path, monkeypatch):
    from workers.supabase_pipeline_worker import _publish_script_creative_output

    monkeypatch.setattr("pipeline.storyatom.adapter.current_authoring_revision", lambda _root: "out-rev")
    monkeypatch.setattr("pipeline.storyatom.adapter.project_scope", lambda _root: "feature-length")
    monkeypatch.setattr("pipeline.storyatom.authoring_checkpoint.stage3_authorship_complete", lambda *_args: False)
    monkeypatch.setattr("pipeline.storyatom.v15_graph.find_sandbox_dir", lambda _root: tmp_path / "sandbox")
    with pytest.raises(ValueError, match="authorship_incomplete"):
        await _publish_script_creative_output(
            SimpleNamespace(settings=SimpleNamespace(asset_bucket="project-assets")),
            tmp_path / "project-test", project_id="project-test", owner_user_id="owner",
            input_authoring_revision="input", heartbeat=_owned,
        )


