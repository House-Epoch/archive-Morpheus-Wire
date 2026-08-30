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
from pipeline.graph.v5.models import NarrativeGraphV5


FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
)


def _graph(scope: str) -> NarrativeGraphV5:
    graph = NarrativeGraphV5.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    return graph.model_copy(
        update={"project": graph.project.model_copy(update={"scope": scope})}
    )


def _project(tmp_path: Path, scope: str, *, extra: list[str] | None = None) -> Path:
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        _graph(scope).model_dump_json(), encoding="utf-8"
    )
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope, *(extra or [])]}),
        encoding="utf-8",
    )
    return tmp_path


# ── the stage set per scope ────────────────────────────────────────────────


def test_a_comic_video_job_renders_pages_not_clips(tmp_path) -> None:
    # The live refusal: this used to be hardcoded to ("clips",).
    project_dir = _project(tmp_path, "comic")
    assert paid_stages_for_job(
        _graph("comic"), "video_generation", project_dir=project_dir
    ) == ("pages",)


def test_a_film_video_job_still_renders_clips(tmp_path) -> None:
    project_dir = _project(tmp_path, "film")
    assert paid_stages_for_job(
        _graph("film"), "video_generation", project_dir=project_dir
    ) == ("clips",)


def test_a_comic_trailer_mix_owes_both_lanes(tmp_path) -> None:
    project_dir = _project(tmp_path, "trailer", extra=["comic"])
    assert paid_stages_for_job(
        _graph("trailer"), "video_generation", project_dir=project_dir
    ) == ("clips", "pages")


def test_a_comic_frame_job_renders_nothing(tmp_path) -> None:
    project_dir = _project(tmp_path, "comic")
    assert paid_stages_for_job(
        _graph("comic"), "frame_generation", project_dir=project_dir
    ) == ()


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


def test_reference_build_is_scope_independent(tmp_path) -> None:
    for scope in ("film", "comic", "trailer"):
        project_dir = _project(tmp_path / scope, scope)
        assert paid_stages_for_job(
            _graph(scope), "reference_build", project_dir=project_dir
        ) == ("references",)


def test_an_unknown_job_spends_nothing(tmp_path) -> None:
    project_dir = _project(tmp_path, "film")
    assert paid_stages_for_job(_graph("film"), "atom_outline", project_dir=project_dir) == ()


# ── the project-dir entry point the retry endpoint uses ────────────────────


@pytest.mark.parametrize(
    ("scope", "expected"),
    [("comic", ("pages",)), ("film", ("clips",)), ("trailer", ("clips",))],
)
def test_the_retry_helper_reads_the_scope_off_the_project(
    tmp_path, scope: str, expected: tuple[str, ...]
) -> None:
    project_dir = _project(tmp_path, scope)
    assert paid_stages_for_project_job(project_dir, "video_generation") == expected


def test_a_project_with_no_v5_graph_keeps_the_historical_answer(tmp_path) -> None:
    # No graph means no scope can be read. Answering () there would silently
    # authorize nothing for a legacy project that really does spend.
    assert paid_stages_for_project_job(tmp_path, "video_generation") == ("clips",)
    assert paid_stages_for_project_job(tmp_path, "frame_generation") == ("frames",)
    assert paid_stages_for_project_job(tmp_path, "atom_outline") == ()


def test_an_unreadable_graph_does_not_raise(tmp_path) -> None:
    # The retry path must not 500 on a malformed graph; it falls back rather
    # than turning a bad file into an unretryable project.
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text("{not json", encoding="utf-8")
    assert paid_stages_for_project_job(tmp_path, "video_generation") == ("clips",)


# ── the spawn handler must agree with the retry path ───────────────────────


@pytest.mark.parametrize("scope", ["comic", "film", "trailer"])
def test_the_spawn_plans_cover_exactly_those_stages(tmp_path, scope: str) -> None:
    # job_spend_plans is now derived from the same definition, so a retry can
    # never authorize a different set than the spawn prices.
    project_dir = _project(tmp_path, scope)
    graph = _graph(scope)
    stages = paid_stages_for_job(graph, "video_generation", project_dir=project_dir)
    plans = job_spend_plans(graph, "video_generation", project_dir=project_dir)
    assert tuple(plan.stage for plan in plans) == stages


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


def test_job_ceiling_skips_already_complete_scoped_prerequisites(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from pipeline.ensemble import spend
    from pipeline.media import items

    def expected(_sa, stage: str, only=None, **_kwargs):
        if stage == "references":
            return ()
        return ("frame:frame_x",)

    def plan(_graph, stage: str, **kwargs):
        if stage == "references":
            raise SpendAuthorizationError("no payable items")
        return SimpleNamespace(estimated_max_usd=0.8)

    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (
            ("references", ("cast_mei",)),
            ("frames", ("frame_scene_0004_0011",)),
        ),
    )
    monkeypatch.setattr(items, "expected_items", expected)
    monkeypatch.setattr(spend, "build_spend_plan", plan)

    assert items.job_ceiling_usd(object(), tmp_path, "frame_generation") == 0.8
