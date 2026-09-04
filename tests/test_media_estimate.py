"""One credit quote for every surface (WP-11 D4).

The approval card, ``plan_preview`` and the upload commit form used to price
through three flat USD constants in ``project_tools``; the ledger prices
through ``core.financials``. The quote now reads the same list prices and the
same conversion, and converts once, the way ``route_incremental`` settles.
"""

from __future__ import annotations

import json
from pathlib import Path

from core.financials import MODEL_COSTS, job_credits_billed
from pipeline.llm.project_tools import make_project_tool_executor
from pipeline.media.estimate import DEFAULT_CLIP_SECONDS, STAGE_PRICING, quote_impact, quote_units
from pipeline.storyatom.agent_edit import EditImpact
from tests.support.storyatom_project import make_project


def test_units_are_priced_from_the_financials_list_and_converted_once() -> None:
    quote = quote_units(references=2, frames=3, clips=1, clip_seconds=8)

    image = MODEL_COSTS["google/nano-banana-2-lite"]["usd"]
    clip = MODEL_COSTS["grok-imagine-video-1.5"]["usd"]
    expected_usd = 2 * image + 3 * image + 8 * clip
    assert round(quote.total_usd, 6) == round(expected_usd, 6)
    assert quote.credits_billed == job_credits_billed(expected_usd)
    assert [line.stage for line in quote.lines] == ["references", "frames", "clips"]
    assert quote.lines[2].units == 8 and quote.lines[2].unit == "second"
    assert quote.display == f"~{quote.credits_billed} credits"


def test_a_clip_with_no_known_length_is_priced_at_the_default_seconds() -> None:
    quote = quote_units(clips=2)
    assert quote.lines[0].units == 2 * DEFAULT_CLIP_SECONDS


def test_nothing_to_redraw_is_free() -> None:
    quote = quote_units()
    assert quote.credits_billed == 0
    assert quote.lines == []
    assert quote.display == "no media charge"


def test_every_stage_names_a_model_the_financials_know() -> None:
    for stage, pricing in STAGE_PRICING.items():
        assert pricing["model"] in MODEL_COSTS, stage


def test_impact_quote_uses_pages_over_panels_when_given() -> None:
    impact = EditImpact(frames=["frame_0001"], panels=["panel_a", "panel_b", "panel_c"])
    by_panels = quote_impact(impact)
    by_pages = quote_impact(impact, page_ids=["page_1"])
    assert next(line for line in by_panels.lines if line.stage == "pages").count == 3
    assert next(line for line in by_pages.lines if line.stage == "pages").count == 1


def test_estimate_edit_cost_reports_the_shared_quote(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=2, rendered={"frame_0001", "cast_ada"})
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    payload = json.loads(execute("estimate_edit_cost", json.dumps({"node_id": "cast_ada"})))

    assert payload["available"] is True
    assert payload["credits_billed"] == payload["credits"]
    assert "display" in payload
    for line in payload["lines"]:
        assert set(line) >= {"stage", "label", "count", "credits_billed", "slot", "unit"}
        assert line["stage"] in STAGE_PRICING
