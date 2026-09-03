from __future__ import annotations

import json
import subprocess
import asyncio
from dataclasses import replace
from pathlib import Path

from PIL import Image

from pipeline import project_cover as project_cover_module
from pipeline.project_cover import (
    MIN_VALID_SIZE,
    PROJECT_COVER_REFERENCE_QUOTA,
    ProjectCoverContext,
    _project_cover_graph,
    build_project_cover_context,
    build_project_cover_summary,
    ensure_project_cover_art,
    entities_edged_to_narrative,
    generate_project_cover_art,
    load_storyatom_cast_roles,
    load_storyatom_cover_narratives,
    pick_cover_narrative,
    project_cover_entity_candidates,
    project_cover_reference_image_paths,
    project_cover_generation_lock_path,
    select_project_cover_entities,
)
import web.sidecar_app as server
import web.gateway_app as web_gateway
import web.workspace_api as workspace_api


def _cover_summary() -> dict:
    return {
        "projectName": "Power Rangers Rise Of",
        "tagline": "A city under pressure answers the signal.",
        "summary": (
            "Teen heroes discover a threat moving through their city and have "
            "to align their identities before the first battle breaks open."
        ),
        "topEntities": [
            {"name": "Zane", "entityType": "cast", "frameCount": 8, "description": "red ranger lead"},
            {"name": "Reporter 1", "entityType": "cast", "frameCount": 2, "description": "newsroom witness"},
        ],
    }


def _cover_context(
    tmp_path: Path,
    stream_subprocess,
    *,
    summary: dict | None = None,
    summary_builder=None,
) -> ProjectCoverContext:
    if summary_builder is None:
        summary_builder = lambda _project_dir: summary if summary is not None else _cover_summary()
    return ProjectCoverContext(
        skills_dir=tmp_path / "skills",
        pipeline_run_id="test_run",
        phase="test_phase",
        stream_subprocess=stream_subprocess,
        log=lambda *_args, **_kwargs: None,
        log_ok=lambda *_args, **_kwargs: None,
        log_warn=lambda *_args, **_kwargs: None,
        build_project_cover_summary=summary_builder,
        sync_outputs=lambda _project_dir, _status: None,
    )


def test_build_project_cover_context_wires_sync_outputs(tmp_path: Path, monkeypatch) -> None:
    calls: list[tuple[Path, str]] = []

    def fake_sync_outputs(project_dir: Path, *, status: str, log_warn) -> None:
        calls.append((project_dir, status))

    monkeypatch.setattr(project_cover_module, "sync_project_cover_outputs", fake_sync_outputs)

    context = build_project_cover_context(
        skills_dir=tmp_path / "skills",
        pipeline_run_id="run_1",
        phase="phase_4",
        stream_subprocess=lambda *_args, **_kwargs: subprocess.CompletedProcess([], 0),
        log=lambda *_args, **_kwargs: None,
        log_ok=lambda *_args, **_kwargs: None,
        log_warn=lambda *_args, **_kwargs: None,
        yellow="yellow",
    )

    assert context.pipeline_run_id == "run_1"
    assert context.phase == "phase_4"
    assert context.yellow == "yellow"
    assert context.sync_outputs is not None
    context.sync_outputs(tmp_path, "generated")
    assert calls == [(tmp_path, "generated")]


def test_project_cover_summary_use_llm_false_matches_fallback_shape(tmp_path: Path, monkeypatch) -> None:
    constructed: list[bool] = []

    class _RecordingClient:
        def __init__(self, *args, **kwargs) -> None:
            constructed.append(True)

    monkeypatch.setattr(project_cover_module, "SyncXAIClient", _RecordingClient)

    payload = project_cover_module.build_project_cover_summary(
        tmp_path, log_warn=lambda _message: None, use_llm=False
    )

    assert not constructed
    assert payload["projectName"] == tmp_path.name
    assert payload["tagline"] == ""
    assert payload["summary"]  # deterministic fallback prose is still present
    assert set(payload) == {
        "projectName",
        "mediaStyle",
        "mediaStylePrefix",
        "summary",
        "tagline",
        "topEntities",
    }


def test_project_cover_failure_writes_fallback_png_and_meta(tmp_path: Path, monkeypatch) -> None:
    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        assert "--size" in cmd
        assert cmd[cmd.index("--size") + 1] == "portrait_3_4"
        assert timeout == 900
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="server unavailable", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, fake_stream_subprocess),
    )

    cover_path = tmp_path / "reports" / "project_cover.png"
    meta_path = tmp_path / "reports" / "project_cover_meta.json"

    assert cover_path.exists()
    assert cover_path.stat().st_size >= MIN_VALID_SIZE
    with Image.open(cover_path) as image:
        assert image.format == "PNG"
        assert image.size == (1536, 2048)

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["imagePath"] == "reports/project_cover.png"
    assert meta["generationStatus"] == "fallback"
    assert meta["model"] == "local/fallback-poster"
    assert "server unavailable" in meta["generationError"]


def test_project_cover_timeout_writes_fallback_instead_of_bubbling(tmp_path: Path, monkeypatch) -> None:
    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        raise subprocess.TimeoutExpired(cmd, timeout)

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, fake_stream_subprocess),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert (tmp_path / meta["imagePath"]).exists()
    assert meta["generationStatus"] == "fallback"
    assert "timed out" in meta["generationError"]


def test_project_cover_meta_stamps_manifest_for_cloud_scaffold(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "project_manifest.json").write_text(json.dumps({"projectName": "Cloud Cover"}), encoding="utf-8")

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="server unavailable", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, fake_stream_subprocess),
    )

    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    cover = manifest["project"]["cover"]
    assert cover["imagePath"] == "reports/project_cover.png"
    assert cover["summaryPath"] == "reports/project_cover_summary.md"
    assert cover["metaPath"] == "reports/project_cover_meta.json"
    assert manifest["project"]["coverImagePath"] == "reports/project_cover.png"


def test_phase_three_cover_heal_skips_existing_cover(tmp_path: Path, monkeypatch) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"x" * (MIN_VALID_SIZE + 1))

    def fail_generate(*args, **kwargs):
        raise AssertionError("existing cover should not be regenerated")

    ensure_project_cover_art(
        tmp_path,
        dry_run=False,
        reason="test",
        context=_cover_context(tmp_path, fail_generate, summary_builder=fail_generate),
    )

    assert cover_path.read_bytes() == b"x" * (MIN_VALID_SIZE + 1)


def test_phase_four_cover_generation_skips_existing_generated_cover(tmp_path: Path, monkeypatch) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    original = b"g" * (MIN_VALID_SIZE + 1)
    cover_path.write_bytes(original)
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "generated", "model": "google/nano-banana-2"}),
        encoding="utf-8",
    )

    def fail_generate(*args, **kwargs):
        raise AssertionError("existing generated cover should not be regenerated")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fail_generate, summary_builder=fail_generate),
    )

    assert cover_path.read_bytes() == original


def test_project_cover_generation_skips_when_generation_lock_exists(tmp_path: Path, monkeypatch) -> None:
    lock_path = project_cover_generation_lock_path(tmp_path)
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text("busy\n", encoding="utf-8")

    def fail_generate(*args, **kwargs):
        raise AssertionError("parallel cover generation should not start while lock is held")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, fail_generate, summary_builder=fail_generate),
    )

    assert lock_path.exists()


def test_project_cover_force_regenerate_replaces_generation_lock_and_starts_subprocess(
    tmp_path: Path,
    monkeypatch,
) -> None:
    lock_path = project_cover_generation_lock_path(tmp_path)
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text("busy\n", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        calls.append(cmd)
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        force_regenerate=True,
        context=_cover_context(tmp_path, fake_stream_subprocess),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert len(calls) == 1
    assert "sw_fresh_generation" in calls[0][1]
    assert meta["generationStatus"] == "generated"
    assert not lock_path.exists()


def test_project_cover_generation_preserves_user_uploaded_cover(tmp_path: Path, monkeypatch) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    original = b"u" * (MIN_VALID_SIZE + 1)
    cover_path.write_bytes(original)
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "uploaded", "model": "user-upload"}),
        encoding="utf-8",
    )

    def fail_generate(*args, **kwargs):
        raise AssertionError("uploaded cover should not be regenerated")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fail_generate, summary_builder=fail_generate),
    )

    assert cover_path.read_bytes() == original


def test_project_cover_force_regenerate_replaces_user_uploaded_cover(tmp_path: Path, monkeypatch) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"u" * (MIN_VALID_SIZE + 1))
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "uploaded", "model": "user-upload"}),
        encoding="utf-8",
    )

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        force_regenerate=True,
        context=_cover_context(tmp_path, fake_stream_subprocess),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert meta["generationStatus"] == "generated"
    assert meta["model"] == "google/nano-banana-2-lite -> google/nano-banana-pro"
    assert cover_path.read_bytes() != b"u" * (MIN_VALID_SIZE + 1)


def test_bridge_cover_heal_waits_for_reference_phase(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "owner" / "cover_heal_project"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Cover Heal", "phases": {"phase_3": {"status": "complete"}}}),
        encoding="utf-8",
    )

    async def noop_touch(*args, **kwargs):
        return None

    monkeypatch.setattr(web_gateway, "get_assets_persistence", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(web_gateway, "touch_user_project_row", noop_touch)

    healed = asyncio.run(
        web_gateway._ensure_bridge_project_cover(
            "cover_heal_project",
            "owner",
            project_dir,
        )
    )

    assert healed is False
    assert not (project_dir / "reports" / "project_cover.png").exists()


def test_cover_upload_records_uploaded_meta_and_manifest(tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(json.dumps({"projectName": "Uploaded Cover"}), encoding="utf-8")

    server._record_cover_upload_meta(tmp_path)

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))

    assert meta["generationStatus"] == "uploaded"
    assert meta["imagePath"] == "reports/project_cover.png"
    assert manifest["project"]["cover"]["generationStatus"] == "uploaded"
    assert manifest["project"]["coverImagePath"] == "reports/project_cover.png"


def test_workspace_exposes_cloud_cover_url_after_reference_phase(tmp_path: Path) -> None:
    project_dir = tmp_path / "cloud_cover_project"
    project_dir.mkdir()
    manifest = {
        "projectName": "Cloud Cover Project",
        "phases": {
            "phase_0": {"completedAt": "2026-05-05T00:00:00+00:00"},
            "phase_4": {"status": "complete"},
        },
    }

    summary = workspace_api._build_project_summary(
        project_dir.name,
        project_dir,
        manifest,
        {},
        completion_state={4: True},
    )
    stats = workspace_api._artifact_stats(project_dir, {}, manifest)

    assert summary["coverImageUrl"] == f"/api/projects/{project_dir.name}/file/reports/project_cover.png"
    assert stats["projectCoverPresent"] is True


def test_workspace_counts_cloud_prompt_artifacts_after_phase_three(tmp_path: Path) -> None:
    project_dir = tmp_path / "cloud_prompt_project"
    project_dir.mkdir()
    manifest = {
        "phases": {"phase_3": {"status": "complete"}},
        "frames": [{"frameId": "f_001"}, {"frameId": "f_002"}],
    }

    stats = workspace_api._artifact_stats(project_dir, {}, manifest)

    assert stats["frameCount"] == 2
    assert stats["imagePromptCount"] == 2
    assert stats["videoPromptCount"] == 2


# ── reference-image selection ────────────────────────────────────────
#
# The poster used to take `candidates[:3]` BEFORE checking whether any of
# those three had artwork on disk, and picked cast plates with an unseeded
# `random.choice` that ran twice per cover. Three failures fell out of that:
# slots went to entities that could never fill them, the plate recorded in the
# summary was not the plate sent to the model, and "prefer most-frame-appearing
# cast states" — which the prompt promises in so many words — was untrue.


def _touch(project_dir: Path, rel: str) -> None:
    path = project_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"reference image bytes")


def _cast_with_states(cast_id: str, *state_ids: str) -> dict:
    return {
        "cast_id": cast_id,
        "name": cast_id.replace("cast_", "").title(),
        "identity": {},
        "states": [
            {
                "state_id": state_id,
                "reference_artifact_ids": [f"cast/variants/{cast_id}_{state_id}.png"],
            }
            for state_id in state_ids
        ],
    }


def _write_sa_sandbox(project: Path, nodes: list[dict]) -> None:
    graph_dir = project / "story_atom" / "run1" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"nodes": nodes}), encoding="utf-8"
    )


def test_cover_edges_use_principals_and_belongs_to_not_coord_ranges() -> None:
    sa = {
        "nodes": [
            {
                "cid": "nar_the_kept_city",
                "title": "the kept city",
                "spine": "The book exists from the first page and is not opened until the last quarter.",
                "events": [[8, 12], [14, 20]],
                "principals": ["cast_lana"],
            },
            {
                "cid": "ke_clip_taken",
                "narratives": ["nar_the_kept_city"],
                "edges": [{"to": "nar_the_kept_city", "type": "belongs_to"}],
            },
            {
                "cid": "cfl_the_clip",
                "between": ["cast_lana", "cast_greycoat"],
                "over": "prop_clip",
                "edges": [{"to": "nar_the_kept_city", "type": "belongs_to"}],
            },
            {
                "cid": "chr_unrelated",
                "participants": ["cast_extra", "loc_elsewhere"],
            },
        ]
    }

    edged = entities_edged_to_narrative(sa, "nar_the_kept_city")

    assert "cast_lana" in edged
    assert "cast_greycoat" in edged
    assert "prop_clip" in edged
    assert "cast_extra" not in edged
    assert "loc_elsewhere" not in edged


def test_cover_pick_skips_narratives_with_no_edges() -> None:
    chosen = pick_cover_narrative(
        [
            {"id": "nar_empty", "entity_ids": []},
            {"id": "nar_kept", "entity_ids": ["cast_lana"]},
        ],
        rng=__import__("random").Random(0),
    )
    assert chosen is not None
    assert chosen["id"] == "nar_kept"


def test_cover_generation_sends_state_refs_with_media_prefix_and_narrative(
    tmp_path: Path,
) -> None:
    state_path = "cast/variants/cast_mei_age_mei_adult_state_mei_everyday_training.png"
    project = tmp_path / "production_cover"
    project.mkdir()
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True)
    _touch(project, state_path)
    (graph_dir / "production_state.json").write_text(
        json.dumps(
            {
                "schema": "morpheus.production_state/v1",
                "revision": 1,
                "artifacts": {
                    "state_mei_everyday_training": {
                        "kind": "cast_variant",
                        "cast_id": "cast_mei",
                        "state_id": "state_mei_everyday_training",
                        "age_id": "age_mei_adult",
                        "image_artifact_id": state_path,
                        "visible_label": "Mei",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "nar_attention_vs_desire",
                "title": "attention versus desire",
                "spine": "Mei watches Lin tend orchids for their own sake.",
                "principals": ["cast_mei"],
            }
        ],
    )
    (project / "project_manifest.json").write_text(
        json.dumps({"projectName": "Orchid Cover"}), encoding="utf-8"
    )
    (project / "source_files").mkdir(exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "mediaStyle": "live_clear",
                "mediaStylePrefix": "live action cinematic prefix.",
            }
        ),
        encoding="utf-8",
    )

    seen: dict[str, Any] = {}

    def fake_stream(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        seen["prompt"] = cmd[cmd.index("--prompt") + 1]
        seen["refs"] = cmd[cmd.index("--ref-images") + 1] if "--ref-images" in cmd else ""
        out = Path(cmd[cmd.index("--out") + 1])
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 48), (10, 10, 10)).save(out)
        with out.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    generate_project_cover_art(
        project,
        dry_run=False,
        force_regenerate=True,
        context=_cover_context(
            project,
            fake_stream,
            summary_builder=lambda path: build_project_cover_summary(
                path, log_warn=lambda *_: None, use_llm=False
            ),
        ),
    )

    assert seen["refs"]
    ref_paths = [Path(part.strip()) for part in str(seen["refs"]).split(",") if part.strip()]
    assert any(path.name == Path(state_path).name for path in ref_paths)
    assert "live action cinematic prefix." in seen["prompt"]
    assert "Narrative thread: attention versus desire" in seen["prompt"]
    assert "Mei watches Lin tend orchids" in seen["prompt"]
    assert "Use the provided reference images" in seen["prompt"]


def _write_consume_only_production_state(
    project: Path,
    *,
    state_path: str,
    location_path: str = "",
) -> None:
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, dict] = {
        "pkg_cast_mei_base": {
            "kind": "cast_base",
            "package_kind": "cast_base",
            "package_id": "pkg_cast_mei_base",
            "entity_id": "cast_mei",
            "image_artifact_id": "cast/composites/cast_mei_ref.png",
            "visible_label": "Mei",
            "story_atom_package": {"cast_id": "cast_mei", "package_kind": "cast_base"},
        },
        "pkg_cast_mei_state_training": {
            "kind": "cast_variant",
            "package_kind": "cast_variant",
            "package_id": "pkg_cast_mei_state_training",
            "entity_id": "cast_mei",
            "state_id": "state_mei_everyday_training",
            "age_id": "age_mei_adult",
            "image_artifact_id": state_path,
            "visible_label": "Mei Everyday",
            "story_atom_package": {
                "cast_id": "cast_mei",
                "target_state_id": "state_mei_everyday_training",
                "target_age_id": "age_mei_adult",
            },
        },
    }
    if location_path:
        artifacts["pkg_loc_shop_base"] = {
            "kind": "location_base",
            "package_kind": "location_base",
            "package_id": "pkg_loc_shop_base",
            "entity_id": "loc_shop",
            "image_artifact_id": location_path,
            "visible_label": "The Shop",
            "story_atom_package": {"location_id": "loc_shop"},
        }
    (graph_dir / "production_state.json").write_text(
        json.dumps(
            {
                "schema": "morpheus.production_state/v1",
                "revision": 1,
                "media_style": "live_clear",
                "artifacts": artifacts,
            }
        ),
        encoding="utf-8",
    )


def test_cover_hydrates_pkg_stamps_without_cast_id_column(tmp_path: Path) -> None:
    project = tmp_path / "pkg_stamps"
    project.mkdir()
    state_path = "cast/variants/cast_mei_age_mei_adult_state_mei_everyday_training.png"
    location_path = "locations/primary/loc_shop.png"
    _touch(project, state_path)
    _touch(project, location_path)
    _write_consume_only_production_state(
        project, state_path=state_path, location_path=location_path
    )
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "nar_attention_vs_desire",
                "title": "attention versus desire",
                "spine": "Mei watches Lin tend orchids for their own sake.",
                "principals": ["cast_mei"],
            },
            {"cid": "cast_mei", "role": "protagonist", "name": "Mei"},
            {"cid": "loc_shop", "name": "The Shop"},
        ],
    )

    selected = {
        item["entityId"]: item for item in project_cover_entity_candidates(project)
    }
    assert selected["cast_mei"]["imagePath"] == state_path
    assert selected["cast_mei"]["imageKind"] == "cast_state"
    assert selected["loc_shop"]["imagePath"] == location_path


def test_project_cover_skills_dir_points_at_nano_banana_skill() -> None:
    skills = project_cover_module.project_cover_skills_dir()
    assert skills.name == "skills"
    assert skills.parent.name == "agent"
    assert (skills / "sw_fresh_generation").is_file()


def test_project_cover_retries_then_keeps_a_valid_png(tmp_path: Path) -> None:
    attempts = {"n": 0}

    def flaky_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        attempts["n"] += 1
        if attempts["n"] < 2:
            return subprocess.CompletedProcess(cmd, returncode=1, stdout="", stderr="provider 503")
        out_path = Path(cmd[cmd.index("--out") + 1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (768, 1024), (10, 20, 30)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, flaky_stream_subprocess),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert attempts["n"] == 2
    assert meta["generationStatus"] == "generated"
    assert (tmp_path / "reports" / "project_cover.png").stat().st_size >= MIN_VALID_SIZE


def test_project_cover_normalizes_provider_jpeg_bytes_to_png(tmp_path: Path) -> None:
    def jpeg_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        out_path = Path(cmd[cmd.index("--out") + 1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (768, 1024), (70, 40, 20)).save(out_path, format="JPEG", quality=95)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        context=_cover_context(tmp_path, jpeg_stream_subprocess),
    )

    cover_path = tmp_path / "reports" / "project_cover.png"
    with Image.open(cover_path) as image:
        assert image.format == "PNG"
        assert image.size == (768, 1024)
    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert meta["generationStatus"] == "generated"


def test_sync_project_cover_outputs_stamps_listing_url(tmp_path: Path, monkeypatch) -> None:
    cover = tmp_path / "reports" / "project_cover.png"
    cover.parent.mkdir(parents=True)
    cover.write_bytes(b"x" * (MIN_VALID_SIZE + 1))
    stamped: list[tuple[str, dict]] = []

    class _Projects:
        async def update_user_project_listing_fields(self, project_id, fields):
            stamped.append((project_id, dict(fields)))

    import persistence as persistence_module

    monkeypatch.setattr(persistence_module, "get_assets_persistence", lambda: None)
    monkeypatch.setattr(persistence_module, "get_projects_persistence", lambda: _Projects())

    project_cover_module.sync_project_cover_outputs(
        tmp_path, status="generated", log_warn=lambda _msg: None
    )

    assert stamped
    assert stamped[0][0] == tmp_path.name
    assert stamped[0][1]["cover_image_url"] == f"/bridge/projects/{tmp_path.name}/cover"


def test_sync_project_cover_outputs_from_running_event_loop(tmp_path: Path, monkeypatch) -> None:
    """Worker reference/frame renders are already inside an event loop.

    asyncio.run from that stack used to raise and swallow the listing stamp.
    """
    cover = tmp_path / "reports" / "project_cover.png"
    cover.parent.mkdir(parents=True)
    cover.write_bytes(b"x" * (MIN_VALID_SIZE + 1))
    stamped: list[tuple[str, dict]] = []

    class _Projects:
        async def update_user_project_listing_fields(self, project_id, fields):
            stamped.append((project_id, dict(fields)))

    import persistence as persistence_module

    monkeypatch.setattr(persistence_module, "get_assets_persistence", lambda: None)
    monkeypatch.setattr(persistence_module, "get_projects_persistence", lambda: _Projects())

    async def _inside_worker_loop() -> None:
        project_cover_module.sync_project_cover_outputs(
            tmp_path, status="generated", log_warn=lambda _msg: None
        )

    asyncio.run(_inside_worker_loop())

    assert stamped
    assert stamped[0][1]["cover_image_url"] == f"/bridge/projects/{tmp_path.name}/cover"


def test_existing_cover_still_stamps_listing_url(tmp_path: Path) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"x" * (MIN_VALID_SIZE + 1))
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "generated"}),
        encoding="utf-8",
    )
    published: list[tuple[Path, str]] = []

    def fail_generate(*args, **kwargs):
        raise AssertionError("existing cover should not be regenerated")

    context = replace(
        _cover_context(tmp_path, fail_generate),
        sync_outputs=lambda project_dir, status: published.append((project_dir, status)),
    )

    generate_project_cover_art(tmp_path, dry_run=False, context=context)

    assert published == [(tmp_path, "generated")]
