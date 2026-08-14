from __future__ import annotations

import json
import subprocess
import asyncio
from pathlib import Path

from PIL import Image

from pipeline import project_cover as project_cover_module
from pipeline.project_cover import (
    MIN_VALID_SIZE,
    PROJECT_COVER_REFERENCE_QUOTA,
    ProjectCoverContext,
    build_project_cover_context,
    build_project_cover_summary,
    ensure_project_cover_art,
    entities_edged_to_narrative,
    generate_project_cover_art,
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


def test_injected_client_pipeline_run_uses_deterministic_cover_summary(tmp_path: Path, monkeypatch) -> None:
    """Injected-client runs must never dial the live LLM for the cover summary.

    The attempt is swallowed by the summary fallback, but each one feeds the
    process-wide xai.chat circuit breaker and (with real keys in the env)
    spends live tokens from unit tests. The runner must route injected-client
    runs through build_project_cover_summary(use_llm=False).
    """
    from pipeline.ensemble.runner import EnsemblePipeline
    from tests.test_ensemble_pipeline_v31 import FakeClient, _project

    constructed: list[bool] = []

    class _RecordingClient:
        def __init__(self, *args, **kwargs) -> None:
            constructed.append(True)

        def generate_text(self, **kwargs) -> str:
            return "LIVE SUMMARY\nTAGLINE: must never be used"

    monkeypatch.setattr(project_cover_module, "SyncXAIClient", _RecordingClient)

    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.run(through_phase=4, auto_approve=True, approval_actor="test")

    assert not constructed
    summary_path = pipeline.project_dir / "reports" / "project_cover_summary.md"
    assert summary_path.exists()
    assert "LIVE SUMMARY" not in summary_path.read_text(encoding="utf-8")


def test_lazily_constructed_live_client_still_runs_real_cover_subprocess(tmp_path: Path, monkeypatch) -> None:
    """A live run lazily sets pipeline.client on the first LLM call.

    That must not be mistaken for an injected test client: the injected-client
    guard fakes a failed subprocess, which forced every production cover to the
    local fallback poster.
    """
    from pipeline.ensemble import runner as runner_module
    from pipeline.ensemble.runner import EnsemblePipeline

    pipeline = EnsemblePipeline(tmp_path)
    pipeline.config = {"runId": "run-live"}
    # Simulate what EnsemblePipeline._client() does mid-run on a live run.
    pipeline.client = object()

    captured: dict = {}
    monkeypatch.setattr(
        runner_module,
        "ensure_project_cover_art",
        lambda project_dir, *, dry_run, reason, context: captured.update(context=context),
    )
    real_calls: list = []

    def fake_run(*args, **kwargs):
        real_calls.append((args, kwargs))
        return subprocess.CompletedProcess(list(args[0]) if args else [], 0, "", "")

    monkeypatch.setattr(runner_module, "run_project_cover_subprocess", fake_run)

    pipeline._ensure_project_cover_at_frame_generation_start()

    context = captured["context"]
    # Live runs keep the live LLM summary path.
    assert context.build_project_cover_summary is None
    result = context.stream_subprocess(["sw_fresh_generation", "--prompt", "x"])
    assert real_calls, "live run must reach the real cover subprocess"
    assert result.returncode == 0
    assert result.stderr != "injected client"


def test_media_runtime_lazy_client_still_runs_real_cover_subprocess(tmp_path: Path, monkeypatch) -> None:
    """Same guard in the post-references trigger: a lazily constructed live
    client must not fake a failed cover subprocess."""
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
    from pipeline.ensemble.runner import EnsemblePipeline

    pipeline = EnsemblePipeline(tmp_path)
    pipeline.config = {"runId": "run-live"}
    pipeline.client = object()  # lazily constructed mid-run
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **_kw: None)

    captured: dict = {}
    monkeypatch.setattr(
        project_cover_module,
        "generate_project_cover_art",
        lambda project_dir, *, dry_run, context, **kwargs: captured.update(context=context),
    )
    real_calls: list = []

    def fake_run(*args, **kwargs):
        real_calls.append((args, kwargs))
        return subprocess.CompletedProcess(list(args[0]) if args else [], 0, "", "")

    monkeypatch.setattr(project_cover_module, "run_project_cover_subprocess", fake_run)

    runtime._ensure_project_cover_after_references()

    context = captured["context"]
    result = context.stream_subprocess(["sw_fresh_generation", "--prompt", "x"])
    assert real_calls, "live run must reach the real cover subprocess"
    assert result.returncode == 0
    assert result.stderr != "injected client"


def test_media_runtime_injected_client_keeps_deterministic_cover_subprocess(tmp_path: Path, monkeypatch) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
    from pipeline.ensemble.runner import EnsemblePipeline

    pipeline = EnsemblePipeline(tmp_path, client=object())
    pipeline.config = {"runId": "run-test"}
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **_kw: None)

    captured: dict = {}
    monkeypatch.setattr(
        project_cover_module,
        "generate_project_cover_art",
        lambda project_dir, *, dry_run, context, **kwargs: captured.update(context=context),
    )
    monkeypatch.setattr(
        project_cover_module,
        "run_project_cover_subprocess",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("injected-client run must not shell out")),
    )

    runtime._ensure_project_cover_after_references()

    result = captured["context"].stream_subprocess(["sw_fresh_generation", "--prompt", "x"])
    assert result.returncode == 1
    assert result.stderr == "injected client"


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


def test_phase_four_cover_generation_refreshes_existing_generated_cover_with_cast_state_references(tmp_path: Path, monkeypatch) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"x" * (MIN_VALID_SIZE + 1))
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "fallback", "model": "local/fallback-poster"}),
        encoding="utf-8",
    )
    identity_path = tmp_path / "cast" / "composites" / "cast_mei_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    state_path = tmp_path / "cast" / "variants" / "cast_mei_ceremony.png"
    state_path.parent.mkdir(parents=True)
    state_path.write_bytes(b"state image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cast_visible": [
                            {
                                "cast_id": "cast_mei",
                                "frame_id": "f_001",
                                "active_state_tag": "ceremony",
                            }
                        ]
                    }
                },
                "cast": {
                    "cast_mei": {
                        "display_name": "Mei",
                        "state_variants": {
                            "ceremony": {
                                "state_tag": "ceremony",
                                "media_path": "cast/variants/cast_mei_ceremony.png",
                            }
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        assert "--ref-images" in cmd
        ref_arg = cmd[cmd.index("--ref-images") + 1]
        assert str(state_path) in ref_arg
        assert str(identity_path) not in ref_arg
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    payload = _cover_summary()
    payload["topEntities"][0]["entityId"] = "cast_mei"
    payload["topEntities"][0]["imagePath"] = "cast/composites/cast_mei_ref.png"

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fake_stream_subprocess, summary=payload),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert meta["generationStatus"] == "generated"
    assert meta["referenceImagePaths"] == ["cast/variants/cast_mei_ceremony.png"]
    assert meta["topEntities"][0]["imageKind"] == "cast_state"
    assert meta["topEntities"][0]["stateTag"] == "ceremony"
    assert cover_path.stat().st_size >= MIN_VALID_SIZE


def test_project_cover_entity_candidates_never_use_cast_identity_reference(tmp_path: Path) -> None:
    identity_path = tmp_path / "cast" / "composites" / "cast_nova_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    state_path = tmp_path / "cast" / "variants" / "cast_nova_base.png"
    state_path.parent.mkdir(parents=True)
    state_path.write_bytes(b"state image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cast_visible": [
                            {"cast_id": "cast_nova", "frame_id": "f_001", "active_state_tag": "base"}
                        ]
                    }
                },
                "cast": {
                    "cast_nova": {
                        "display_name": "Nova",
                        "identity": {"hair": "black bob", "eyes": "brown"},
                        "state_variants": {
                            "base": {
                                "state_tag": "base",
                                "media_path": "cast/variants/cast_nova_base.png",
                            }
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    candidates = project_cover_entity_candidates(tmp_path)

    assert candidates[0]["entityType"] == "cast"
    assert candidates[0]["imagePath"] == "cast/variants/cast_nova_base.png"
    assert candidates[0]["imageKind"] == "cast_state"


def test_project_cover_generation_rejects_stale_payload_state_from_other_cast(tmp_path: Path) -> None:
    state_path = tmp_path / "cast" / "variants" / "cast_mei_ceremony.png"
    state_path.parent.mkdir(parents=True)
    state_path.write_bytes(b"state image")
    other_state_path = tmp_path / "cast" / "variants" / "cast_other_base.png"
    other_state_path.write_bytes(b"other cast state image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cast_visible": [
                            {
                                "cast_id": "cast_mei",
                                "frame_id": "f_001",
                                "active_state_tag": "ceremony",
                            }
                        ]
                    }
                },
                "cast": {
                    "cast_mei": {
                        "display_name": "Mei",
                        "state_variants": {
                            "ceremony": {
                                "state_tag": "ceremony",
                                "media_path": "cast/variants/cast_mei_ceremony.png",
                            }
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        ref_arg = cmd[cmd.index("--ref-images") + 1]
        assert str(state_path) in ref_arg
        assert str(other_state_path) not in ref_arg
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    payload = {
        "projectName": "State Matched Cover",
        "summary": "Mei enters the ceremony.",
        "topEntities": [
            {
                "name": "Mei",
                "entityType": "cast",
                "entityId": "cast_mei",
                "frameCount": 1,
                "imagePath": "cast/variants/cast_other_base.png",
            }
        ],
    }

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fake_stream_subprocess, summary=payload),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert meta["referenceImagePaths"] == ["cast/variants/cast_mei_ceremony.png"]
    assert meta["topEntities"][0]["imageKind"] == "cast_state"
    assert meta["topEntities"][0]["stateTag"] == "ceremony"


def test_project_cover_generation_uses_cast_identity_when_no_state_reference_exists(tmp_path: Path) -> None:
    identity_path = tmp_path / "cast" / "composites" / "cast_mei_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cast_visible": [{"cast_id": "cast_mei", "frame_id": "f_001"}],
                    }
                },
                "cast": {"cast_mei": {"display_name": "Mei"}},
            }
        ),
        encoding="utf-8",
    )

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        assert "--ref-images" in cmd
        assert str(identity_path) in cmd[cmd.index("--ref-images") + 1]
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    payload = {
        "projectName": "Identity Only Cover",
        "summary": "Mei enters the ceremony.",
        "topEntities": [
            {
                "name": "Mei",
                "entityType": "cast",
                "entityId": "cast_mei",
                "frameCount": 1,
                "imagePath": "cast/composites/cast_mei_ref.png",
            }
        ],
    }

    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fake_stream_subprocess, summary=payload),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert meta["referenceImagePaths"] == ["cast/composites/cast_mei_ref.png"]
    assert meta["topEntities"][0]["imagePath"] == "cast/composites/cast_mei_ref.png"
    assert meta["topEntities"][0]["imageKind"] == "cast_identity"


def test_project_cover_v5_pre_frame_beats_select_generated_cast_reference(tmp_path: Path) -> None:
    identity_path = tmp_path / "cast" / "composites" / "cast_mara_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    (tmp_path / "graph").mkdir()
    # Current projects mirror schema-v5 into narrative_graph.json as well as
    # narrative_graph.v5.json; the cover loader must detect by schema, not name.
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "cast": [{"cast_id": "cast_mara", "name": "Mara"}],
                "locations": [{"location_id": "loc_pier", "name": "Pier"}],
                "props": [],
                "scenes": [{"scene_id": "scene_1"}],
                "beats": [
                    {
                        "beat_id": "beat_1",
                        "scene_id": "scene_1",
                        "location_id": "loc_pier",
                        "performance": [{"cast_id": "cast_mara", "note": "holds the line"}],
                        "cast_states": [{"entity_id": "cast_mara", "state_id": "base"}],
                    },
                    {
                        "beat_id": "beat_2",
                        "scene_id": "scene_1",
                        "location_id": "loc_pier",
                        "cast_states": [{"entity_id": "cast_mara", "state_id": "base"}],
                    },
                ],
                "frames": [],
            }
        ),
        encoding="utf-8",
    )

    candidates = project_cover_entity_candidates(tmp_path)
    mara = next(item for item in candidates if item["entityId"] == "cast_mara")

    assert mara["frameCount"] == 2
    assert mara["imagePath"] == "cast/composites/cast_mara_ref.png"
    assert mara["imageKind"] == "cast_identity"


def test_project_cover_v5_pre_beat_entity_rung_selects_generated_cast_reference(
    tmp_path: Path,
) -> None:
    identity_path = tmp_path / "cast" / "composites" / "cast_mara_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "cast": [{"cast_id": "cast_mara", "name": "Mara", "tier": "key"}],
                "locations": [],
                "props": [],
                "scenes": [],
                "beats": [],
                "frames": [],
            }
        ),
        encoding="utf-8",
    )

    candidates = project_cover_entity_candidates(tmp_path)

    assert candidates == [
        {
            "entityType": "cast",
            "entityId": "cast_mara",
            "name": "Mara",
            "description": "",
            "frameCount": 1,
            "imagePath": "cast/composites/cast_mara_ref.png",
            "imageKind": "cast_identity",
            "ageTag": "default",
        }
    ]


def test_project_cover_reference_paths_include_uploaded_v5_entity_images(
    tmp_path: Path,
) -> None:
    location_path = tmp_path / "uploads" / "location-pier.png"
    prop_path = tmp_path / "uploads" / "prop-locket.png"
    location_path.parent.mkdir(parents=True)
    location_path.write_bytes(b"location image")
    prop_path.write_bytes(b"prop image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "cast": [],
                "locations": [
                    {
                        "location_id": "loc_pier",
                        "name": "Pier",
                        "uploaded_base_identity": "uploads/location-pier.png",
                    }
                ],
                "props": [
                    {
                        "prop_id": "prop_locket",
                        "name": "Locket",
                        "uploaded_base_identity": "uploads/prop-locket.png",
                    }
                ],
                "frames": [],
            }
        ),
        encoding="utf-8",
    )

    paths = project_cover_reference_image_paths(
        tmp_path,
        [
            {
                "entityType": "location",
                "entityId": "loc_pier",
                "imagePath": "missing/location.png",
            },
            {
                "entityType": "prop",
                "entityId": "prop_locket",
                "imagePath": "missing/prop.png",
            },
        ],
    )

    assert paths == [str(location_path), str(prop_path)]


def test_generated_cover_refreshes_when_cast_reference_arrives(tmp_path: Path) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"old" * MIN_VALID_SIZE)
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps(
            {
                "generationStatus": "generated",
                "model": "google/nano-banana-2",
                "referenceImagePaths": [],
            }
        ),
        encoding="utf-8",
    )
    identity_path = tmp_path / "cast" / "composites" / "cast_mei_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {"cast_visible": [{"cast_id": "cast_mei"}]}
                },
                "cast": {
                    "cast_mei": {
                        "display_name": "Mei",
                        "composite_path": "cast/composites/cast_mei_ref.png",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    calls: list[list[str]] = []

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        calls.append(cmd)
        assert str(identity_path) in cmd[cmd.index("--ref-images") + 1]
        out_path = Path(cmd[cmd.index("--out") + 1])
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(out_path, format="PNG")
        with out_path.open("ab") as handle:
            handle.write(b"\0" * MIN_VALID_SIZE)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    payload = {
        "projectName": "Reference Refresh",
        "summary": "Mei holds the signal.",
        "topEntities": [
            {
                "name": "Mei",
                "entityType": "cast",
                "entityId": "cast_mei",
                "frameCount": 1,
                "imagePath": "cast/composites/cast_mei_ref.png",
            }
        ],
    }
    generate_project_cover_art(
        tmp_path,
        dry_run=False,
        force_reference_refresh=True,
        context=_cover_context(tmp_path, fake_stream_subprocess, summary=payload),
    )

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert len(calls) == 1
    assert meta["referenceImagePaths"] == ["cast/composites/cast_mei_ref.png"]


def test_generated_with_warning_cover_is_also_reference_refreshable(tmp_path: Path) -> None:
    cover_path = tmp_path / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True)
    cover_path.write_bytes(b"old" * MIN_VALID_SIZE)
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps(
            {
                "generationStatus": "generated_with_warning",
                "referenceImagePaths": [],
            }
        ),
        encoding="utf-8",
    )
    identity_path = tmp_path / "cast" / "composites" / "cast_mei_ref.png"
    identity_path.parent.mkdir(parents=True)
    identity_path.write_bytes(b"identity image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {"f_001": {"cast_visible": [{"cast_id": "cast_mei"}]}},
                "cast": {"cast_mei": {"display_name": "Mei"}},
            }
        ),
        encoding="utf-8",
    )

    assert project_cover_module.project_cover_needs_reference_refresh(tmp_path)


def test_project_cover_entity_candidates_read_frame_state_key_for_cast_variants(tmp_path: Path) -> None:
    state_path = tmp_path / "cast" / "variants" / "cast_nova_battle.png"
    state_path.parent.mkdir(parents=True)
    state_path.write_bytes(b"state image")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cast_visible": [
                            {"cast_id": "cast_nova", "frame_id": "f_001", "state": "battle"}
                        ]
                    }
                },
                "cast": {
                    "cast_nova": {
                        "display_name": "Nova",
                        "identity": {"hair": "black bob", "eyes": "brown"},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    candidates = project_cover_entity_candidates(tmp_path)

    assert candidates[0]["entityType"] == "cast"
    assert candidates[0]["imagePath"] == "cast/variants/cast_nova_battle.png"
    assert candidates[0]["imageKind"] == "cast_state"
    assert candidates[0]["stateTag"] == "battle"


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


def test_bridge_cover_heal_writes_valid_cover_after_reference_phase(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "owner" / "cover_heal_project"
    project_dir.mkdir(parents=True)
    (project_dir / "creative_output").mkdir()
    (project_dir / "creative_output" / "creative_output.md").write_text(
        "A neon city faces a coordinated attack while Mei keeps the last signal alive. " * 20,
        encoding="utf-8",
    )
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Cover Heal", "phases": {"phase_4": {"status": "complete"}}}),
        encoding="utf-8",
    )
    (project_dir / "graph").mkdir()
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frames": {
                    "f_001": {
                        "cinematic_tag": {"tag": "wide"},
                        "cast_visible": [{"cast_id": "cast_mei", "frame_id": "f_001"}],
                        "cast_ids": ["cast_mei"],
                    }
                },
                "cast": {"cast_mei": {"display_name": "Mei", "description": "poised lead"}},
            }
        ),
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

    cover_path = project_dir / "reports" / "project_cover.png"
    meta = json.loads((project_dir / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))

    assert healed is True
    assert meta["generationStatus"] == "healed_fallback"
    with Image.open(cover_path) as image:
        assert image.format == "PNG"
        assert image.size == (1536, 2048)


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


def test_bridge_project_summary_prefers_world_description(tmp_path: Path) -> None:
    project_dir = tmp_path / "bridge_world_summary"
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "reports").mkdir()
    (project_dir / "graph").mkdir()
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Bridge World Summary",
                "phases": {"phase_0": {"completedAt": "2026-05-05T00:00:00+00:00"}},
            }
        ),
        encoding="utf-8",
    )
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectName": "Bridge World Summary",
                "extraDetails": "Uploaded source text should not fill the project selection summary.",
            }
        ),
        encoding="utf-8",
    )
    (project_dir / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"summary": "Cover summary should be a fallback only."}),
        encoding="utf-8",
    )
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "world": {
                    "world_description": "A lantern city drama about freedom earned through wit and patience.",
                    "culture": "Courtesan houses, formal Go wagers, and flower tending shape the story.",
                    "era": "ancient china",
                }
            }
        ),
        encoding="utf-8",
    )

    summary = web_gateway._build_project_summary_from_dir(project_dir.name, project_dir)

    assert summary["description"].startswith("A lantern city drama")
    assert "Uploaded source text" not in summary["description"]
    assert "Cover summary" not in summary["description"]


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


def _cover_project(tmp_path: Path, graph: dict) -> Path:
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, **graph}), encoding="utf-8"
    )
    return tmp_path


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


def test_cover_candidates_skip_entities_with_no_artwork(tmp_path: Path) -> None:
    project = _cover_project(
        tmp_path,
        {
            "cast": [_cast_with_states("cast_ada", "storm")],
            # Two locations outrank the cast on frame count and neither has
            # rendered. They used to claim two of the three slots and then drop
            # out, shipping a one-reference cover.
            "locations": [{"location_id": "loc_dock"}, {"location_id": "loc_hall"}],
            "props": [{"prop_id": "prop_lantern"}],
            "frames": [
                {
                    "frame_id": f"f{index}",
                    "location_id": "loc_dock" if index <= 6 else "loc_hall",
                    "visible_entity_ids": ["cast_ada", "prop_lantern"],
                    "bound_states": [{"entity_id": "cast_ada", "state_id": "storm"}],
                }
                for index in range(1, 11)
            ],
        },
    )
    _touch(project, "cast/variants/cast_ada_storm.png")
    _touch(project, "props/generated/prop_lantern.png")

    candidates = project_cover_entity_candidates(project)

    assert [item["entityId"] for item in candidates] == ["cast_ada", "prop_lantern"]
    assert all(item["imagePath"] for item in candidates)


def test_cover_selection_honours_the_per_kind_quota(tmp_path: Path) -> None:
    cast = [_cast_with_states(f"cast_{n}", "storm") for n in range(7)]
    project = _cover_project(
        tmp_path,
        {
            "cast": cast,
            "locations": [{"location_id": f"loc_{n}"} for n in range(3)],
            "props": [{"prop_id": f"prop_{n}"} for n in range(3)],
            "frames": [
                {
                    "frame_id": f"f{n}",
                    "location_id": f"loc_{n % 3}",
                    "visible_entity_ids": [f"cast_{n % 7}", f"prop_{n % 3}"],
                    "bound_states": [
                        {"entity_id": f"cast_{n % 7}", "state_id": "storm"}
                    ],
                }
                for n in range(21)
            ],
        },
    )
    for n in range(7):
        _touch(project, f"cast/variants/cast_{n}_storm.png")
    for n in range(3):
        _touch(project, f"locations/primary/loc_{n}.png")
        _touch(project, f"props/generated/prop_{n}.png")

    selected = select_project_cover_entities(project_cover_entity_candidates(project))

    kinds = [item["entityType"] for item in selected]
    assert kinds.count("cast") == PROJECT_COVER_REFERENCE_QUOTA["cast"] == 5
    assert kinds.count("location") == PROJECT_COVER_REFERENCE_QUOTA["location"] == 2
    assert kinds.count("prop") == PROJECT_COVER_REFERENCE_QUOTA["prop"] == 2
    # One image per cast member — never two plates of the same character.
    cast_ids = [item["entityId"] for item in selected if item["entityType"] == "cast"]
    assert len(cast_ids) == len(set(cast_ids))
    assert len(project_cover_reference_image_paths(project, selected)) == 9


def _weighted_state_project(tmp_path: Path) -> Path:
    project = _cover_project(
        tmp_path,
        {
            "cast": [_cast_with_states("cast_ada", "calm", "storm", "ruined")],
            "locations": [],
            "props": [],
            "frames": [
                {
                    "frame_id": f"f{index}",
                    "visible_entity_ids": ["cast_ada"],
                    "bound_states": [
                        {
                            "entity_id": "cast_ada",
                            # storm 5 frames, calm 2, ruined 0.
                            "state_id": "calm" if index <= 2 else "storm",
                        }
                    ],
                }
                for index in range(1, 8)
            ],
        },
    )
    for state_id in ("calm", "storm", "ruined"):
        _touch(project, f"cast/variants/cast_ada_{state_id}.png")
    return project


def test_cover_picks_the_most_frame_appearing_cast_state(tmp_path: Path) -> None:
    # The poster prompt tells the model to "prefer most-frame-appearing cast
    # states". Selection was a uniform random draw, so it did not.
    project = _weighted_state_project(tmp_path)

    candidate = project_cover_entity_candidates(project)[0]

    assert candidate["stateTag"] == "storm"
    assert candidate["imagePath"] == "cast/variants/cast_ada_storm.png"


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


def test_cover_summary_uses_a_random_narrative_and_its_edged_plates(
    tmp_path: Path,
) -> None:
    project = _cover_project(
        tmp_path,
        {
            "cast": [
                _cast_with_states("cast_lana", "adult"),
                _cast_with_states("cast_extra", "idle"),
            ],
            "locations": [{"location_id": "loc_city_night_market"}],
            "props": [{"prop_id": "prop_clip"}],
        },
    )
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "nar_the_kept_city",
                "title": "the kept city",
                "spine": "A child loses the clip; the adult claims the city.",
                "principals": ["cast_lana"],
                "events": [[8, 12]],
            },
            {
                "cid": "cfl_the_clip",
                "between": ["cast_lana", "loc_city_night_market"],
                "over": "prop_clip",
                "edges": [{"to": "nar_the_kept_city", "type": "belongs_to"}],
            },
        ],
    )
    _touch(project, "cast/variants/cast_lana_adult.png")
    _touch(project, "cast/variants/cast_extra_idle.png")
    _touch(project, "locations/primary/loc_city_night_market.png")
    _touch(project, "props/generated/prop_clip.png")
    (project / "project_manifest.json").write_text(
        json.dumps({"projectName": "Lana Two Ages Crowd"}), encoding="utf-8"
    )
    (project / "source_files").mkdir(exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"mediaStyle": "new_digital_anime"}), encoding="utf-8"
    )

    loaded = load_storyatom_cover_narratives(project)
    assert loaded and loaded[0]["id"] == "nar_the_kept_city"
    summary = build_project_cover_summary(project, log_warn=lambda *_: None, use_llm=False)

    assert summary["narrativeId"] == "nar_the_kept_city"
    assert summary["narrativeTitle"] == "the kept city"
    assert summary["summary"] == "A child loses the clip; the adult claims the city."
    shipped = {item["entityId"] for item in summary["topEntities"]}
    assert "cast_lana" in shipped
    assert "loc_city_night_market" in shipped
    assert "prop_clip" in shipped
    assert "cast_extra" not in shipped


def test_cover_generation_prompt_is_sa_spine_plus_preset(tmp_path: Path) -> None:
    spine = "The book exists from the first page and is not opened until the last quarter."
    project = _cover_project(
        tmp_path,
        {"cast": [_cast_with_states("cast_lana", "adult")], "locations": [], "props": []},
    )
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "nar_the_ledger",
                "title": "the ledger",
                "spine": spine,
                "principals": ["cast_lana"],
            }
        ],
    )
    _touch(project, "cast/variants/cast_lana_adult.png")
    (project / "project_manifest.json").write_text(
        json.dumps({"projectName": "The Ledger"}), encoding="utf-8"
    )
    (project / "source_files").mkdir(exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"mediaStyle": "new_digital_anime"}), encoding="utf-8"
    )
    seen: list[str] = []

    def fake_stream(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        seen.append(cmd[cmd.index("--prompt") + 1])
        out = Path(cmd[cmd.index("--out") + 1])
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 48), (10, 10, 10)).save(out)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    generate_project_cover_art(
        project,
        dry_run=False,
        context=_cover_context(
            project,
            fake_stream,
            summary_builder=lambda path: build_project_cover_summary(
                path, log_warn=lambda *_: None, use_llm=False
            ),
        ),
        force_regenerate=True,
    )

    assert seen, "cover did not send a prompt"
    prompt = seen[0]
    assert spine in prompt
    assert "Narrative thread: the ledger" in prompt
    assert "movie poster like composition" in prompt
    assert "cast_lana" in prompt or "Lana" in prompt


def test_cover_records_the_reference_it_actually_sends(tmp_path: Path) -> None:
    # Two independent random draws — one while ranking, one while collecting
    # paths — meant project_cover_summary.md named a plate the model never saw.
    project = _weighted_state_project(tmp_path)

    for _ in range(5):
        selected = select_project_cover_entities(
            project_cover_entity_candidates(project)
        )
        recorded = [item["imagePath"] for item in selected]
        sent = [
            Path(path).relative_to(project).as_posix()
            for path in project_cover_reference_image_paths(project, selected)
        ]
        assert recorded == sent == ["cast/variants/cast_ada_storm.png"]
