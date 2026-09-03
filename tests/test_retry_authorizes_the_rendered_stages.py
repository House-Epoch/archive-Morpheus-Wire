"""A retry authorizes the stages the job renders, which depend on the scope.

A pipeline job does not map to one paid stage. `video_generation` renders clips
for a film, PAGES for a comic, and both for a comic+trailer mix. `frame_generation`
renders nothing at all for a comic.

The retry endpoint kept a constant map that answered "clips" for every
`video_generation`, so retrying a comic authorized a lane it does not render:
`build_spend_plan` raised "clips plan has no payable items", the endpoint 409'd,
and the Studio showed "Could not retry project". Live 2026-08-05 on
`Interknotted ep 1`, which could not be restarted at all after its page render
failed.

`paid_stages_for_job` is now the single definition, shared with the spawn
handler (`job_spend_plans`) and matching what the timeline gate already did by
hand.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    job_spend_plans,
    paid_stages_for_job,
    paid_stages_for_project_job,
)


FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
)


# ── the stage set per scope ────────────────────────────────────────────────


def test_a_comic_with_no_scope_list_does_not_fail_open_to_film(tmp_path) -> None:
    # Live 2026-08-12: empty scopes used to append frames + clips, so a comic
    # was claimed as frame_generation and died on "no payable items".
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "comic"}),
        encoding="utf-8",
    )
    from pipeline.media.items import paid_stages_for_job as sa_paid_stages_for_job

    assert sa_paid_stages_for_job(tmp_path, "frame_generation") == ()
    assert sa_paid_stages_for_job(tmp_path, "video_generation") == ("pages",)


# ── the project-dir entry point the retry endpoint uses ────────────────────


def test_a_project_with_no_v5_graph_keeps_the_historical_answer(tmp_path) -> None:
    # No graph means no scope can be read. Answering () there would silently
    # authorize nothing for a legacy project that really does spend.
    assert paid_stages_for_project_job(tmp_path, "video_generation") == ("clips",)
    assert paid_stages_for_project_job(tmp_path, "frame_generation") == ("frames",)
    assert paid_stages_for_project_job(tmp_path, "atom_outline") == ()


# ── the spawn handler must agree with the retry path ───────────────────────


def test_job_ceiling_does_not_treat_a_later_unpriceable_stage_as_complete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.ensemble import spend
    from pipeline.media import items

    class StoryAtomStub:
        @staticmethod
        def pages() -> list[dict[str, str]]:
            return [{"cid": "page-complete"}]

    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("pages", None), ("clips", None)),
    )
    monkeypatch.setattr(items, "expected_items", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(
        spend,
        "build_spend_plan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            SpendAuthorizationError("no payable items")
        ),
    )

    assert items.job_ceiling_usd(
        StoryAtomStub(), tmp_path, "video_generation"
    ) is None


