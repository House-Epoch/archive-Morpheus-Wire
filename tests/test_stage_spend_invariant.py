"""One derivation of stage spend, enforced as an invariant.

``stage_spend_required`` answers "is there work to pay for?" and
``build_spend_plan`` answers "what does it cost?". They used to derive that
independently, and the two derivations drifted apart three times in five weeks.
Every time, the symptom was a gate the user could not get past:

* references, 2026-08-11 -- Story Atom had 13 authored units and the translated
  v5 copy had none, so the entity gate 409'd.
* clips, 2026-08-16 -- wave 9 writes clip packages *inside* video_generation,
  so timeline approval priced an empty package set (`orchids gambit short`).
* frames, 2026-08-17 -- same shape one lane over. Wave 8 writes frame packages
  inside frame_generation, so script approval 409'd with "frames plan has no
  payable items" while the graph held 30 authored `evt_` frames (`Brandon`).

Each was fixed by special-casing one lane, which is why there were three. The
invariant below is lane-agnostic, so a fourth cannot ship quietly:

    stage_spend_required is True  => build_spend_plan returns a non-empty plan
    stage_spend_required is False => build_spend_plan refuses (never prices)
    neither may disagree about whether work exists

The money half matters as much as the gate half. An empty payable package list
means either "nothing authored yet" (price the graph) or "everything already
rendered" (price nothing) -- and answering the second like the first re-charges
the user for finished media.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spend import (
    PRICE,
    SKIP,
    SpendAuthorizationError,
    build_spend_plan,
    classify_stage_spend,
    stage_spend_required,
)
from pipeline.storyatom.packages.reader import HANDOFF_FORMAT
from pipeline.storyatom.production_state import (
    empty_state,
    save_production_state,
    stamp_artifact,
)


# ── fixture construction ───────────────────────────────────────────────────


def _cast_nodes() -> list[dict]:
    return [{"cid": "cast_bowen", "fields": {"name": "Bowen", "role": "lead"}}]


def _evt_frame_nodes(count: int) -> list[dict]:
    """Brandon's live shape: authored `evt_` events, zero `frame_` rows."""
    return [
        {
            "cid": f"evt_beat_scene_0001_{index:04d}_0001",
            "fields": {
                "composition": f"shot {index}",
                "delivery_order": index,
                "beat_id": f"beat_scene_0001_{index:04d}",
            },
        }
        for index in range(1, count + 1)
    ]


def _beat_nodes(count: int) -> list[dict]:
    return [
        {"cid": f"beat_scene_0001_{index:04d}", "fields": {"summary": f"beat {index}"}}
        for index in range(1, count + 1)
    ]


def _page_nodes() -> list[dict]:
    return [
        {"cid": "page_0001", "fields": {"number": 1}},
        {"cid": "panel_0001", "fields": {"page_id": "page_0001", "delivery_order": 1}},
    ]


def _frame_package(frame_id: str, *, sequence: int) -> dict:
    return {
        "package_kind": "frame",
        "package_id": f"pkg_{frame_id}",
        "sequence": sequence,
        "frame_id": frame_id,
        "prompt": f"render {frame_id}",
        "provider_ready": True,
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        },
    }


def _cast_package(cast_id: str) -> dict:
    return {
        "package_kind": "cast_base",
        "package_id": f"pkg_{cast_id}",
        "cast_id": cast_id,
        "source_mode": "generated",
        "primary_age_id": "",
        "construction": {"label": cast_id},
        "provider_ready": True,
        "reference_assets": [],
    }


def _clip_package(clip_id: str, *, sequence: int) -> dict:
    return {
        "package_kind": "clip",
        "package_id": f"pkg_{clip_id}",
        "sequence": sequence,
        "clip_id": clip_id,
        "duration_s": 4,
        "frames_consumed": [],
        "provider_ready": True,
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        },
    }


def _project(
    tmp_path: Path,
    *,
    scope: str,
    nodes: list[dict],
    packages: list[dict] | None = None,
    completed: tuple[str, ...] = (),
) -> Path:
    """A Story Atom project on disk: graph, optional handoff, production state."""
    project_dir = tmp_path / "project"
    sandbox = project_dir / "story_atom" / "sw_test"
    graph_dir = sandbox / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}), encoding="utf-8"
    )
    (project_dir / "source_files").mkdir(parents=True, exist_ok=True)
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope]}), encoding="utf-8"
    )
    if packages is not None:
        (graph_dir / "generation_packages.json").write_text(
            json.dumps(
                {
                    "format": HANDOFF_FORMAT,
                    "families": sorted(
                        {str(p.get("package_kind") or "").split("_")[0] for p in packages}
                    ),
                    "package_count": len(packages),
                    "packages": packages,
                    "gaps": [],
                }
            ),
            encoding="utf-8",
        )
    if completed:
        state = empty_state()
        for identity in completed:
            # No input_package_hash / reference_binding_hash: the planner reads a
            # durable artifact with none of those as COMPLETE, which is the
            # "rendered before the package cutover" path and the simplest way to
            # model finished work.
            stamp_artifact(
                state,
                identity,
                status="complete",
                image_artifact_id=f"artifacts/{identity}.png",
            )
        save_production_state(project_dir, state)
    return project_dir


# ── the invariant ──────────────────────────────────────────────────────────


def _observe(project_dir: Path, stage: str) -> tuple[str, int]:
    """(outcome, item_count) for the two functions, as one comparable pair."""
    try:
        required = stage_spend_required(None, stage, project_dir=project_dir)
    except SpendAuthorizationError:
        required = "raised"
    try:
        plan = build_spend_plan(None, stage, project_dir=project_dir)
        built: tuple[str, int] = ("plan", len(plan.expected_items))
    except SpendAuthorizationError:
        built = ("raised", 0)
    return required, built  # type: ignore[return-value]


def _assert_invariant(project_dir: Path, stage: str) -> tuple[str, int]:
    required, built = _observe(project_dir, stage)
    outcome, count = built
    if required is True:
        assert outcome == "plan", (
            f"{stage}: stage_spend_required said work exists, but build_spend_plan "
            f"refused. This is the exact split that 409'd references, clips and frames."
        )
        assert count > 0, f"{stage}: priced a plan with no items"
    elif required is False:
        assert outcome == "raised", (
            f"{stage}: stage_spend_required said skip, but build_spend_plan priced "
            f"{count} items anyway"
        )
    else:  # both must refuse together
        assert outcome == "raised", f"{stage}: required raised but build priced {count}"
    return built


_GRAPH_STATES = {
    "populated": {
        "film": lambda: _cast_nodes() + _beat_nodes(3) + _evt_frame_nodes(3),
        "comic": lambda: _cast_nodes() + _beat_nodes(2) + _page_nodes(),
    },
    "empty": {"film": lambda: [], "comic": lambda: []},
}

_SCOPE_FOR_STAGE = {
    "references": "film",
    "frames": "film",
    "clips": "film",
    "pages": "comic",
}


@pytest.mark.parametrize("stage", ["references", "frames", "clips", "pages"])
@pytest.mark.parametrize("graph_state", ["populated", "empty"])
@pytest.mark.parametrize("package_state", ["absent", "payable", "all_complete"])
def test_required_and_built_never_disagree(
    tmp_path: Path, stage: str, graph_state: str, package_state: str
) -> None:
    """The whole matrix. No lane may answer these two questions differently."""
    scope = _SCOPE_FOR_STAGE[stage]
    nodes = _GRAPH_STATES[graph_state][scope]()

    packages: list[dict] | None = None
    completed: tuple[str, ...] = ()
    if package_state != "absent":
        kind_packages = {
                # The common base below is already the reference package.
                "references": [],
            "frames": [
                _frame_package(f"frame_scene_0001_{i:04d}", sequence=i) for i in (1, 2)
            ],
            "clips": [_clip_package("clip_scene_0001_0001", sequence=1)],
            "pages": [],
        }[stage]
        # Cast packages always exist by the time any later lane is priced: they
        # are written by reference_build. This is why `packages_available` is
        # already true at the script gate even with zero frame packages.
        packages = [_cast_package("cast_bowen"), *kind_packages]
        if package_state == "all_complete":
            completed = tuple(
                str(item.get("package_id")) for item in packages
            )

    project_dir = _project(
        tmp_path, scope=scope, nodes=nodes, packages=packages, completed=completed
    )
    _assert_invariant(project_dir, stage)


# ── the three live regressions, named ──────────────────────────────────────


def test_frames_price_the_graph_when_wave8_has_not_packaged_them_yet(
    tmp_path: Path,
) -> None:
    """Brandon, 2026-08-17: script approve 409'd on 30 authored `evt_` frames.

    reference_build has written cast packages, so `packages_available` is true
    and the frame lane priced from packages -- but wave 8 writes frame packages
    inside frame_generation, the very job this gate authorizes. The graph is the
    correct floor here, not an error.
    """
    project_dir = _project(
        tmp_path,
        scope="film",
        nodes=_cast_nodes() + _beat_nodes(30) + _evt_frame_nodes(30),
        packages=[_cast_package("cast_bowen")],  # cast only: no frame packages yet
    )

    verdict = classify_stage_spend(None, "frames", project_dir=project_dir)
    assert verdict.verdict == PRICE
    assert verdict.source == "storyatom.graph"
    assert len(verdict.items) == 30, "must price the frames the beats agent declared"

    assert stage_spend_required(None, "frames", project_dir=project_dir) is True
    plan = build_spend_plan(None, "frames", project_dir=project_dir)
    assert len(plan.expected_items) == 30
    assert str(plan.authoring_revision or "").startswith("sha256:")


def test_finished_packages_price_zero_instead_of_recharging(tmp_path: Path) -> None:
    """The money half. An all-complete lane must not fall back to the graph.

    `_package_clip_ids` returns every clip record with no completion filter, so
    the old `elif stage == "clips" and not package_ids` fallback re-priced work
    that had already rendered and been paid for. Holds in this system do not
    settle, so an over-large authorization is not harmless.
    """
    packages = [
        _cast_package("cast_bowen"),
        _clip_package("clip_scene_0001_0001", sequence=1),
        _clip_package("clip_scene_0001_0002", sequence=2),
    ]
    project_dir = _project(
        tmp_path,
        scope="film",
        nodes=_cast_nodes() + _beat_nodes(2) + _evt_frame_nodes(2),
        packages=packages,
        completed=tuple(str(item["package_id"]) for item in packages),
    )

    verdict = classify_stage_spend(None, "clips", project_dir=project_dir)
    assert verdict.verdict == SKIP, "every clip is rendered; there is nothing to buy"
    assert verdict.items == ()
    assert stage_spend_required(None, "clips", project_dir=project_dir) is False


def test_references_keep_unpackaged_location_and_prop_items(tmp_path: Path) -> None:
    """Location/prop families are not packaged, so the graph still supplies them.

    Regression guard for the references lane while the census rule replaced its
    branch: package ids and graph extras must still merge, not replace.
    """
    nodes = _cast_nodes() + [
        {"cid": "loc_studio", "fields": {"name": "United Western"}},
        {"cid": "prop_jacket", "fields": {"name": "leather jacket"}},
    ]
    project_dir = _project(
        tmp_path,
        scope="film",
        nodes=nodes,
        packages=[_cast_package("cast_bowen")],
    )
    verdict = classify_stage_spend(None, "references", project_dir=project_dir)
    assert verdict.verdict == PRICE
    assert verdict.source == "storyatom.reference_calls"
    joined = " ".join(verdict.items)
    assert "cast_base:" in joined
    assert "loc" in joined and "prop" in joined, verdict.items


def test_unpackaged_locations_survive_a_fully_rendered_cast(tmp_path: Path) -> None:
    """Locations and props have no package kind — only the graph knows them.

    So "every cast package is complete" must not be read as "the references
    lane owes nothing". Skipping here would strand a project with finished cast
    plates and unrendered locations, unable to spend its way out.
    """
    project_dir = _project(
        tmp_path,
        scope="film",
        nodes=_cast_nodes()
        + [
            {"cid": "loc_studio", "fields": {"name": "United Western"}},
            {"cid": "prop_jacket", "fields": {"name": "leather jacket"}},
        ],
        packages=[_cast_package("cast_bowen")],
        completed=("pkg_cast_bowen",),
    )

    verdict = classify_stage_spend(None, "references", project_dir=project_dir)
    assert verdict.verdict == PRICE, "locations still owe a render"
    assert verdict.source == "storyatom.reference_calls"
    joined = " ".join(verdict.items)
    assert "loc" in joined and "prop" in joined
    assert "cast_base:" not in joined, "a finished cast plate must not be re-priced"


def test_storyatom_owned_project_does_not_price_from_v5_debris(tmp_path: Path) -> None:
    from pipeline.ensemble.spend import UNPRICEABLE

    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "storyatom", "projectScope": "film"}),
        encoding="utf-8",
    )
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "ghost",
                    "pipeline_engine": "ensemble_v0_2_1",
                    "scope": "film",
                },
                "cast": [{"cast_id": "ghost", "name": "Ghost"}],
            }
        ),
        encoding="utf-8",
    )
    from pipeline.graph.v5.models import NarrativeGraphV5

    debris = NarrativeGraphV5.model_validate_json(
        (graph_dir / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    verdict = classify_stage_spend(debris, "references", project_dir=tmp_path)
    assert verdict.verdict == UNPRICEABLE
    assert verdict.source == "storyatom.graph"
    assert "authored graph is not readable" in verdict.reason
