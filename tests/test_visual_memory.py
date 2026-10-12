"""Local catalog, storyboard grid, continuity, and anchor-edit wording."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from mcp.morpheus_mcp_server import MorpheusMCPServer
from pipeline.directing.visual_memory import (
    compose_frame_anchor,
    read_shot_continuity,
    render_reference_catalog,
    render_storyboard_document,
)

MORPHEUS_CORE_PROMPT_PATH = Path(__file__).resolve().parents[1] / "pipeline" / "llm" / "prompts" / "m_core.md"


def _png(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 48), color).save(path)


def test_reference_catalog_is_a_labeled_six_up(tmp_path: Path) -> None:
    drop = tmp_path / "references" / "dropbox"
    _png(drop / "elena.png", (20, 40, 80))
    _png(drop / "bazaar.png", (80, 40, 20))
    result = render_reference_catalog(tmp_path)
    assert result["status"] == "rendered"
    assert result["layout"]["plates_per_page"] == 6
    assert result["plate_count"] == 2
    pdf = tmp_path / result["pdf_path"]
    assert pdf.read_bytes().startswith(b"%PDF-")
    assert (tmp_path / result["pages"][0]).is_file()


def test_storyboard_pdf_keeps_pending_slots(tmp_path: Path) -> None:
    _png(tmp_path / "frames" / "composed" / "frame_0001_chr_0001.png", (10, 10, 10))
    (tmp_path / "story_context.json").write_text(json.dumps({
        "project_id": "p", "name": "Neon", "scope": "film", "media_style": "live_clear", "aspect_ratio": "16:9",
        "events": [
            {"cid": "chr_0001", "seq": 1, "line": "Elena enters the rain.", "dialogue": [{"speaker_name": "Elena", "text": "The signal is live."}]},
            {"cid": "chr_0002", "seq": 2, "line": "Marcus draws the cannon.", "dialogue": []},
        ],
    }), encoding="utf-8")
    result = render_storyboard_document(tmp_path)
    assert result["status"] == "rendered"
    assert result["state"]["rendered_count"] == 1
    assert result["state"]["missing_count"] == 1
    assert (tmp_path / result["pdf_path"]).read_bytes().startswith(b"%PDF-")


def test_continuity_hands_the_previous_ending_forward(tmp_path: Path) -> None:
    log = tmp_path / "frames" / "inspections.json"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({
        "chr_0001": {"cid": "chr_0001", "observation": "Elena looks frame-left.", "continuity_guidance": "Elena looking frame-left, umbrella lowered."},
        "chr_0002": {"cid": "chr_0002", "observation": "Marcus enters.", "continuity_guidance": "Marcus at frame-right."},
    }), encoding="utf-8")
    result = read_shot_continuity(tmp_path, "chr_0002")
    assert "umbrella lowered" in result["opening_anchor"]
    assert result["prior"]["cid"] == "chr_0001"


def test_anchor_prompt_leads_with_style_and_does_not_spend(tmp_path: Path) -> None:
    (tmp_path / "project.json").write_text(json.dumps({"media_style": "live_clear"}), encoding="utf-8")
    _png(tmp_path / "frames" / "composed" / "chr_0002.png", (1, 2, 3))
    result = compose_frame_anchor(tmp_path, "chr_0002", "Change the coat to red.")
    assert result["status"] == "planned"
    assert result["spends_credits"] is False
    assert result["prompt"].startswith("live action,")
    assert result["prompt"].index("Change the coat to red.") < result["prompt"].index("Keep everything else identical")
    assert "chr_0002" in json.loads((tmp_path / "frames" / "anchor_plans.json").read_text(encoding="utf-8"))["plans"][0]["frame_id"]


def test_core_prompt_carries_the_directing_doctrines() -> None:
    text = MORPHEUS_CORE_PROMPT_PATH.read_text(encoding="utf-8")
    for heading in ("INTAKE", "MEDIA STYLE PREFIX LAW", "STORYBOARD AND CATALOG EVIDENCE", "ANCHOR-FIRST EDITING", "SEQUENTIAL CONTINUITY"):
        assert heading in text


def test_mcp_exposes_the_visual_memory_tools() -> None:
    names = set(MorpheusMCPServer().handler.tools)
    assert {
        "morpheus_render_catalog_pdf",
        "morpheus_render_storyboard_pdf",
        "morpheus_get_shot_continuity",
        "morpheus_tune_frame_anchor",
    } <= names


def test_mcp_runs_the_visual_memory_reads(tmp_path: Path) -> None:
    import asyncio
    server = MorpheusMCPServer()
    (tmp_path / "project.json").write_text(json.dumps({"name": "Test Project"}), encoding="utf-8")
    
    catalog_res = asyncio.run(server.handler.tools["morpheus_render_catalog_pdf"].handler({"project_path_or_id": str(tmp_path)}))
    board_res = asyncio.run(server.handler.tools["morpheus_render_storyboard_pdf"].handler({"project_path_or_id": str(tmp_path)}))
    continuity_res = asyncio.run(server.handler.tools["morpheus_get_shot_continuity"].handler({"project_path_or_id": str(tmp_path), "frame_id": "chr_0001"}))
    
    catalog = catalog_res
    board = board_res
    continuity = continuity_res
    
    assert catalog["status"] == "empty"
    assert board["status"] == "empty"
    assert continuity["opening_anchor"] == ""
