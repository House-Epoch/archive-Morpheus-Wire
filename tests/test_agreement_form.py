"""Agreement form: jobs charge as jobs, rewrites as LLM usage."""

from __future__ import annotations

import json

from pipeline.llm.agreement_form import build_agreement_form, build_job_total, quote_rewrite_credits
from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusResult
from tests.support.storyatom_project import make_project


def test_rewrite_quote_is_at_least_one_credit() -> None:
    quote = quote_rewrite_credits(rewrite_count=1)
    assert quote["kind"] == "llm_text"
    assert quote["credits_billed"] >= 1


def test_agreement_form_splits_jobs_and_rewrites() -> None:
    form = build_agreement_form(
        task="give Mei the indigo coat",
        cost={
            "available": True,
            "credits_billed": 12,
            "affected": {
                "entities": ["cast_mei"],
                "frames": ["panel_0001", "panel_0002"],
                "clips": [],
                "pages": [],
            },
            "lines": [{"stage": "frames", "label": "Frame re-renders", "count": 2, "credits_billed": 12}],
        },
    )
    assert form["kind"] == "morpheus_agreement_form"
    assert form["phase"] == "quote"
    assert form["charges"]["jobs"]["credits_billed"] == 12
    assert form["charges"]["jobs"]["counts"]["frame"] == 2
    assert form["charges"]["jobs"]["display"].startswith("~12 credits")
    assert "+ writing" in form["charges"]["display_total"]
    assert form["charges"]["rewrites"]["will_be_charged"] is True
    ids = {item["id"] for item in form["items"]}
    assert "cast_mei" in ids
    assert "panel_0001" in ids


def test_permission_request_attaches_the_agreement_form(tmp_path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=tmp_path,
        skills_dir=tmp_path,
        client=object(),  # type: ignore[arg-type]
    )
    response = agent._permission_request(
        "Mei should be in bridal red",
        type("Intent", (), {"execute_task": "Mei should be in bridal red", "task_steps": []})(),
    )
    assert isinstance(response, MorpheusResult)
    plan = response.approval_plan
    assert plan is not None
    assert plan["form"]["kind"] == "morpheus_agreement_form"
    assert plan["form"]["charges"]["rewrites"]["kind"] == "llm_text"
    assert plan["acceptLabel"] == "Yes, go ahead"
    assert plan["declineLabel"] == "No, not this"


def test_permission_request_uses_exact_tool_quote_for_references_and_pages(
    tmp_path,
) -> None:
    project = make_project(tmp_path, scope="comic", frames=0, pages=2)

    class PricingClient:
        api_key = "test"

        def __init__(self) -> None:
            self.estimate = None

        def generate_with_action_plan(self, *, tool_executor, **_kwargs):
            self.estimate = json.loads(
                tool_executor(
                    "estimate_edit_cost",
                    json.dumps({"node_id": "cast_ada"}),
                )
            )
            return "Ada's reference and comic pages are affected."

    client = PricingClient()
    agent = MorpheusAgent(
        project_root=project,
        repo_root=tmp_path,
        skills_dir=tmp_path,
        client=client,  # type: ignore[arg-type]
    )
    response = agent._permission_request(
        "change Ada's look",
        type(
            "Intent",
            (),
            {"execute_task": "change Ada's look", "task_steps": []},
        )(),
        system_prompt="",
    )

    assert client.estimate is not None
    form = response.approval_plan["form"]
    assert form["charges"]["jobs"]["credits_billed"] == client.estimate["credits_billed"]
    assert form["charges"]["jobs"]["credits_billed"] > 0
    assert form["charges"]["jobs"]["counts"]["reference"] == 1
    assert form["charges"]["jobs"]["counts"]["page"] == 2


def test_decline_asks_what_they_want_instead(tmp_path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=tmp_path,
        skills_dir=tmp_path,
        client=object(),  # type: ignore[arg-type]
    )
    response = agent.run("decline", system_prompt="", conversation_history=[])
    assert response.action == "declined"
    assert "what would you like" in response.text.lower()


def test_job_total_is_what_was_used() -> None:
    quote = build_agreement_form(
        task="30 frames",
        cost={
            "available": True,
            "credits_billed": 8,
            "affected": {"frames": [f"f_{i:03d}" for i in range(30)]},
            "lines": [{"stage": "frames", "label": "Frame re-renders", "count": 30, "credits_billed": 8}],
        },
    )
    assert "30 frames" in quote["charges"]["jobs"]["display"]
    total = build_job_total(quote=quote, media_credits=8, llm_credits=1)
    assert total["phase"] == "actual"
    assert total["job_total"] == 9
    assert total["display"].startswith("Job total: 9 credits used")
