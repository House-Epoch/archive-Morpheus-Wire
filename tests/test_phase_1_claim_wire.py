"""Phase 1 claim-mode wire (opt-in flag) + gate-ops route smoke."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from pipeline.phases.phase_1_claim import maybe_run_claim_mode_phase1, run_claim_mode_phase1
from pipeline.phases.stage1_flags import stage1_claim_mode_enabled


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def _seed_project(tmp_path: Path) -> Path:
    proj = tmp_path / "claim_proj"
    (proj / "source_files").mkdir(parents=True)
    (proj / "source_files" / "story.txt").write_text(
        "LIN\nThey will ask for the books.\n\nBRANT\nOpen the books, clerk.\n",
        encoding="utf-8",
    )
    claims = proj / "creative_output" / "claims"
    claims.mkdir(parents=True)
    shutil.copy(FIXTURES / "canned_bible.json", claims / "bible_claim.json")
    shutil.copy(FIXTURES / "canned_story.json", claims / "story_claim.json")
    return proj


def test_claim_mode_on_by_default_s6(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_MODE", raising=False)
    assert stage1_claim_mode_enabled() is True
    # Without project sources claim path raises / soft-fails — dry_run still True
    # when enabled; empty project returns handled=False only when mode off
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "manifest")
    assert stage1_claim_mode_enabled() is False
    assert maybe_run_claim_mode_phase1(Path("."), dry_run=True) is False


def test_call_claim_llm_uses_sync_client(monkeypatch) -> None:
    """Regression: async XAIClient would return a coroutine → non-object JSON."""
    from pipeline.phases import phase_1_claim as m

    class FakeSync:
        def generate_json(self, **kwargs):
            return {"entities": [], "ok": True, "schema": kwargs.get("schema_name")}

    monkeypatch.setattr(
        "pipeline.llm.xai_client.SyncXAIClient",
        lambda *a, **k: FakeSync(),
    )
    out = m._call_claim_llm(
        system_prompt="sys",
        user_prompt="user",
        schema={"type": "object"},
        schema_name="bible_claim",
        model="grok-latest",
    )
    assert isinstance(out, dict)
    assert out["schema"] == "bible_claim"


def test_run_claim_mode_from_disk_fixtures(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK", "1")
    proj = _seed_project(tmp_path)
    result = run_claim_mode_phase1(
        proj,
        dry_run=False,
        allow_llm=False,
        run_enrichment=True,
        project_id="claim_proj",
    )
    assert result["ok"] is True
    assert result["claimsSource"] == "disk"
    graph_path = proj / result["graphPath"]
    assert graph_path.is_file()
    raw = json.loads(graph_path.read_text(encoding="utf-8"))
    assert raw.get("story_spine", {}).get("logline")
    assert raw.get("beats")
    assert (proj / "creative_output" / "outline_skeleton.md").is_file()


def test_claim_outline_and_manifest_honor_frame_budget(tmp_path: Path, monkeypatch) -> None:
    """Worker contract: manifest.md //:Frame count must equal onboarding frameBudget."""
    import re

    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK", "1")
    proj = _seed_project(tmp_path)
    (proj / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": 3, "mediaStyle": "live_clear"}),
        encoding="utf-8",
    )
    result = run_claim_mode_phase1(
        proj,
        dry_run=False,
        allow_llm=False,
        run_enrichment=False,
        project_id="claim_proj",
    )
    assert result["ok"] is True
    outline = (proj / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8")
    manifest = (proj / "creative_output" / "manifest.md").read_text(encoding="utf-8")
    outline_frames = len(re.findall(r"^///FRAME:\s*", outline, flags=re.MULTILINE))
    manifest_frames = len(re.findall(r"^//:Frames?\b", manifest, flags=re.MULTILINE))
    assert outline_frames == 3, outline
    assert manifest_frames == 3, manifest
    for label in ("///World", "///Cast", "///Locations", "///Props", "///Beats"):
        assert label in manifest
    # Phase 2 single-manifest gate rejects docs under 1000 bytes.
    assert len(manifest.encode("utf-8")) >= 1000, len(manifest)
    from pipeline.manifest_language import _manifest_document_issues

    blocking = _manifest_document_issues(proj)
    assert blocking == [], blocking


def test_maybe_run_handles_when_flag_on(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK", "1")
    proj = _seed_project(tmp_path)
    advanced: list[tuple] = []

    def advance(a, b, dry):
        advanced.append((a, b, dry))

    ok = maybe_run_claim_mode_phase1(
        proj,
        dry_run=False,
        advance_phase=advance,
    )
    assert ok is True
    assert advanced == [(1, 2, False)]
    assert (proj / "graph" / "narrative_graph.json").is_file()


def test_gate_ops_router_list() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from web.routes.gate_ops import GateOpsRouteDependencies, create_gate_ops_router

    app = FastAPI()
    app.include_router(
        create_gate_ops_router(
            GateOpsRouteDependencies(assert_project=lambda pid: Path("."))
        )
    )
    client = TestClient(app)
    resp = client.get("/api/projects/x/gate-ops")
    assert resp.status_code == 200
    assert "edit_beat_field" in resp.json()["ops"]


def test_gate_ops_apply_on_graph(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK", "1")
    proj = _seed_project(tmp_path)
    run_claim_mode_phase1(proj, allow_llm=False, project_id="claim_proj")

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from web.routes.gate_ops import GateOpsRouteDependencies, create_gate_ops_router

    app = FastAPI()
    app.include_router(
        create_gate_ops_router(
            GateOpsRouteDependencies(assert_project=lambda pid: proj)
        )
    )
    client = TestClient(app)
    resp = client.post(
        "/api/projects/claim_proj/gate-ops/apply",
        json={
            "op": "edit_beat_field",
            "args": {"beat_id": "beat_001", "field": "title", "value": "API title"},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    raw = json.loads((proj / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    assert raw["beats"]["beat_001"]["title"] == "API title"
