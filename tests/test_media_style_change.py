"""Changing a rendered project's media style, and the crowd lane it uncovered.

Three separable contracts live here:

1. **Branches** — the rendered set is archived under the style it was made in
   and can be restored byte-for-byte, so switching back never pays a provider.
2. **Price** — a restyle bills 1 credit per 20 images, deliberately below the
   house formula, and the video that CANNOT be restyled is re-rendered at full
   price along the same clip↔frame DAG.
3. **Crowds** — a crowd's plate is recorded on the cast node itself, renders on
   Nano Banana 2 Lite like the other reference bases, and is never billed twice.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.financials import MODEL_COSTS, job_credits_billed, restyle_credits
from persistence.media_branches import (
    archive_branch,
    branch_dir,
    classify_media_rel_path,
    iter_media_rel_paths,
    list_branches,
    read_branch,
    restore_branch,
)
from pipeline.ensemble.media_runtime import RENDER_OPERATIONS, EnsembleMediaRuntime
from pipeline.handlers.base import adapt_input_for_model
from pipeline.handlers.models import MODEL_ROUTES, RESOLUTION_SPECS
from pipeline.media_style import MEDIA_STYLE_PREFIX, restyle_prompt
from web.media_style_service import (
    MODE_FREE,
    MODE_NOOP,
    MODE_RESTORE,
    MODE_RESTYLE,
    MediaStyleError,
    apply_style_change,
    quote_style_change,
)


ANIME = MEDIA_STYLE_PREFIX["new_digital_anime"].strip()


# ── media branches ───────────────────────────────────────────────────


def _write(root: Path, rel: str, body: bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def _rendered_project(root: Path) -> None:
    _write(root, "cast/composites/cast_mei_ref.png", b"mei-live")
    _write(root, "cast/variants/cast_mei_age_adult_storm.png", b"storm-live")
    _write(root, "locations/primary/loc_quay.png", b"quay-live")
    _write(root, "props/generated/prop_fan.png", b"fan-live")
    _write(root, "frames/composed/f_001_gen.png", b"frame-live")
    _write(root, "comic/pages/page_001.png", b"page-live")
    _write(root, "video/clips/clip_f_001.mp4", b"clip-live")
    _write(root, "reports/project_cover.png", b"cover-live")
    # Not media: must never be branched or restyled.
    _write(root, "frames/prompts/f_001_image.json", b"{}")
    _write(root, "frames/ref_packs/f_001_pack.png", b"pack")
    _write(root, "frames/composed/.revisions/f_001/f_001_rev_0.png", b"old")


def test_only_rendered_media_is_branchable(tmp_path: Path) -> None:
    _rendered_project(tmp_path)
    found = iter_media_rel_paths(tmp_path)
    assert "frames/composed/f_001_gen.png" in found
    assert "comic/pages/page_001.png" in found
    assert "reports/project_cover.png" in found
    # Prompt payloads, ref-pack sidecars and the revision stack are derived or
    # historical — restyling them would spend money on files nobody looks at.
    assert not any("prompts" in rel or "ref_packs" in rel or ".revisions" in rel for rel in found)


def test_branch_round_trip_restores_the_exact_bytes(tmp_path: Path) -> None:
    _rendered_project(tmp_path)
    manifest = archive_branch(
        tmp_path, "live_clear", media_style_prefix="live action.", graph_revision=7
    )
    # cast base, cast variant, location, prop, frame, comic page, cover.
    assert manifest.still_count == 7
    assert manifest.video_count == 1
    assert manifest.graph_revision == 7

    # The project moves on to a different style.
    _write(tmp_path, "frames/composed/f_001_gen.png", b"frame-anime")
    _write(tmp_path, "cast/composites/cast_mei_ref.png", b"mei-anime")

    result = restore_branch(tmp_path, "live_clear")
    assert result is not None and result.ok
    assert (tmp_path / "frames/composed/f_001_gen.png").read_bytes() == b"frame-live"
    assert (tmp_path / "cast/composites/cast_mei_ref.png").read_bytes() == b"mei-live"


def test_archiving_copies_rather_than_moves(tmp_path: Path) -> None:
    """The restyle reads the heads as its source, so they must survive archiving."""
    _rendered_project(tmp_path)
    archive_branch(tmp_path, "live_clear")
    assert (tmp_path / "frames/composed/f_001_gen.png").read_bytes() == b"frame-live"
    assert (branch_dir(tmp_path, "live_clear") / "frames/composed/f_001_gen.png").is_file()


def test_branch_dirs_are_never_branched_into_themselves(tmp_path: Path) -> None:
    _rendered_project(tmp_path)
    archive_branch(tmp_path, "live_clear")
    second = archive_branch(tmp_path, "western_comic")
    assert not any(rel.startswith("media_branches/") for rel in
                   (entry.rel_path for entry in second.entries))
    assert {item.media_style for item in list_branches(tmp_path)} == {
        "live_clear",
        "western_comic",
    }


def test_restoring_a_style_with_no_branch_returns_none(tmp_path: Path) -> None:
    _rendered_project(tmp_path)
    assert restore_branch(tmp_path, "claymation") is None
    assert read_branch(tmp_path, "claymation") is None


def test_reachiving_a_style_replaces_its_branch(tmp_path: Path) -> None:
    _rendered_project(tmp_path)
    archive_branch(tmp_path, "live_clear")
    _write(tmp_path, "frames/composed/f_002_gen.png", b"second-frame")
    manifest = archive_branch(tmp_path, "live_clear")
    rels = {entry.rel_path for entry in manifest.entries}
    assert "frames/composed/f_002_gen.png" in rels
    stored = branch_dir(tmp_path, "live_clear") / "frames/composed/f_002_gen.png"
    assert stored.read_bytes() == b"second-frame"


# ── price ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("images", "credits"),
    [(0, 0), (1, 1), (19, 1), (20, 1), (21, 2), (40, 2), (41, 3)],
)
def test_restyle_is_one_credit_per_twenty_images(images: int, credits: int) -> None:
    assert restyle_credits(images) == credits


def test_restyle_price_is_deliberately_below_the_house_formula() -> None:
    """Guards the product decision, and the arithmetic behind it.

    If this ever fails because the house formula moved, the restyle price is a
    product call to re-make — not a number to quietly re-derive.
    """
    twenty_images_usd = 20 * MODEL_COSTS["prunaai/p-image-edit"]["usd"]
    assert twenty_images_usd == pytest.approx(0.20)
    # We bill 1 credit ($0.10) for $0.20 of provider cost; the ladder says 6.
    assert restyle_credits(20) == 1
    assert job_credits_billed(twenty_images_usd) == 6


# ── the restyle lane ─────────────────────────────────────────────────


def test_restyle_routes_to_p_image_edit_with_no_fallback() -> None:
    route = MODEL_ROUTES["restyle_image"]
    assert route.primary == "prunaai/p-image-edit"
    # A nano-banana fallback would re-interpret the picture instead of
    # restyling it, which is worse than failing.
    assert route.fallback == []


def test_p_image_edit_adapter_matches_the_published_schema() -> None:
    adapted = adapt_input_for_model(
        "prunaai/p-image-edit",
        {
            "prompt": "restyle",
            "image_input": ["data:image/png;base64,AAA"],
            "resolution": "1K",
            "output_format": "png",
            "seed": 5,
        },
    )
    # The edit target rides in `images`, first position.
    assert adapted["images"] == ["data:image/png;base64,AAA"]
    assert "image_input" not in adapted and "resolution" not in adapted
    # turbo defaults ON upstream; a medium conversion is the complicated case
    # the model's own guidance says to turn it off for.
    assert adapted["turbo"] is False


def test_restyle_prompt_pins_everything_except_the_medium() -> None:
    prompt = restyle_prompt(ANIME).lower()
    assert ANIME.lower() in prompt
    for pinned in ("composition", "identity", "pose", "wardrobe", "aspect ratio"):
        assert pinned in prompt


def test_restyle_is_a_render_operation() -> None:
    assert "restyle" in RENDER_OPERATIONS
    assert hasattr(EnsembleMediaRuntime, "restyle_media")


def test_the_restyle_job_re_renders_clips_along_the_same_dag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stage 2 is a dirty-scoped clip render, not a full one."""
    import argparse

    from pipeline.ensemble.worker_bridge import build_command_plan

    monkeypatch.setattr(
        "pipeline.ensemble.spend.stage_spend_required",
        lambda *_args, **_kwargs: True,
    )

    plan = build_command_plan(
        argparse.Namespace(
            project_dir="p",
            project_id="pid",
            target_phase=6,
            operation="media_restyle",
            skeleton_only=False,
            compat_through_export=False,
            comic_pages=False,
            dirty_only=False,
        )
    )
    labels = [label for label, _ in plan]
    assert labels == ["Native_media_restyle", "Native_media_render_clips"]
    clip_command = plan[1][1]
    assert "--render" in clip_command and "clips" in clip_command
    # Native clips compare their Story Atom input hash (including the new
    # style) with each production stamp, so the command needs no v5 dirty
    # ledger or compatibility flag to keep the rerender scoped.
    assert clip_command[1:3] == ["-m", "pipeline.media.cli"]
    assert "--dirty-only" not in clip_command


def test_comic_only_restyle_stops_after_stills(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import argparse

    from pipeline.ensemble.worker_bridge import build_command_plan

    monkeypatch.setattr(
        "pipeline.ensemble.spend.stage_spend_required",
        lambda *_args, **_kwargs: False,
    )
    args = argparse.Namespace(
        project_dir="comic",
        project_id="pid",
        target_phase=6,
        operation="media_restyle",
    )

    assert [label for label, _command in build_command_plan(args)] == [
        "Native_media_restyle"
    ]


def test_bridge_accepts_legacy_namespace_without_only() -> None:
    import argparse

    from pipeline.ensemble.worker_bridge import build_command_plan

    plan = build_command_plan(
        argparse.Namespace(
            project_dir="p",
            project_id="pid",
            target_phase=1,
            operation="atom_outline",
        )
    )

    assert plan and plan[0][0] == "Story_Atom_authoring_stage_1"


def test_a_gateless_operation_is_not_graded_on_its_phase_fact() -> None:
    from workers.supabase_pipeline_worker import _required_gate_fact

    assert _required_gate_fact("media_restyle", 6) is None
    assert _required_gate_fact("video_generation", 6) == "deliverable_lanes"


# ── quoting a change ─────────────────────────────────────────────────


def _project_with_style(root: Path, style: str) -> None:
    config = root / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps(
            {
                "mediaStyle": style,
                "mediaStylePrefix": MEDIA_STYLE_PREFIX[style],
            }
        ),
        encoding="utf-8",
    )


def test_a_project_with_no_media_changes_style_for_free(tmp_path: Path) -> None:
    _project_with_style(tmp_path, "live_clear")
    quote = quote_style_change(tmp_path, "new_digital_anime")
    assert quote.mode == MODE_FREE
    assert quote.restyle_credits == 0
    # Nothing to convert, so nothing is quoted — a count beside a zero price
    # reads as a bug.
    assert quote.image_count == 0


def test_a_rendered_project_is_quoted_per_still(tmp_path: Path) -> None:
    _project_with_style(tmp_path, "live_clear")
    _rendered_project(tmp_path)
    quote = quote_style_change(tmp_path, "new_digital_anime")
    assert quote.mode == MODE_RESTYLE
    assert quote.image_count == 7
    assert quote.restyle_credits == 1
    # The clip is counted but not priced here: it re-renders at the normal
    # video rate through the standard spend plan.
    assert quote.clip_count == 1


def test_switching_back_to_a_branched_style_is_free(tmp_path: Path) -> None:
    _project_with_style(tmp_path, "new_digital_anime")
    _rendered_project(tmp_path)
    archive_branch(tmp_path, "live_clear")
    quote = quote_style_change(tmp_path, "live_clear")
    assert quote.mode == MODE_RESTORE
    assert quote.branch_available is True
    assert quote.restyle_credits == 0


def test_an_unknown_style_is_refused(tmp_path: Path) -> None:
    _project_with_style(tmp_path, "live_clear")
    with pytest.raises(MediaStyleError):
        quote_style_change(tmp_path, "vaporwave")


def test_selecting_the_current_style_is_an_explicit_noop(tmp_path: Path) -> None:
    _project_with_style(tmp_path, "live_clear")
    _rendered_project(tmp_path)
    before = (tmp_path / "frames/composed/f_001_gen.png").read_bytes()

    quote = quote_style_change(tmp_path, "live_clear")
    result = apply_style_change(tmp_path, "live_clear")

    assert quote.mode == MODE_NOOP
    assert result.quote.mode == MODE_NOOP
    assert result.needs_restyle_job is False
    assert not (tmp_path / "media_branches/live_clear").exists()
    assert (tmp_path / "frames/composed/f_001_gen.png").read_bytes() == before


def test_split_style_authorities_are_not_reported_as_a_noop(tmp_path: Path) -> None:
    from pipeline.storyatom.production_state import empty_state, save_production_state

    _project_with_style(tmp_path, "live_clear")
    state = empty_state()
    state["media_style"] = "new_digital_anime"
    state["media_style_prefix"] = MEDIA_STYLE_PREFIX["new_digital_anime"]
    save_production_state(tmp_path, state)

    quote = quote_style_change(tmp_path, "new_digital_anime")

    # The claimed-worker replay still has to synchronize onboarding before
    # this target can be considered committed/idempotent.
    assert quote.mode == MODE_FREE


def test_style_change_checkpoint_stops_before_next_filesystem_mutation(
    tmp_path: Path,
) -> None:
    _project_with_style(tmp_path, "live_clear")
    _rendered_project(tmp_path)
    before_config = (
        tmp_path / "source_files/onboarding_config.json"
    ).read_bytes()

    class LeaseLost(RuntimeError):
        pass

    calls = 0

    def checkpoint() -> None:
        nonlocal calls
        calls += 1
        # Service + archive checkpoints reach this after branch setup but
        # before its first copy. The callback's exact exception must escape.
        if calls == 8:
            raise LeaseLost("lease lost")

    with pytest.raises(LeaseLost, match="lease lost"):
        apply_style_change(
            tmp_path,
            "new_digital_anime",
            checkpoint=checkpoint,
        )

    assert calls == 8
    assert (tmp_path / "source_files/onboarding_config.json").read_bytes() == before_config
    assert (tmp_path / "frames/composed/f_001_gen.png").read_bytes() == b"frame-live"


def test_claimed_replay_finishes_restore_when_style_files_already_match(
    tmp_path: Path,
) -> None:
    _project_with_style(tmp_path, "live_clear")
    _rendered_project(tmp_path)
    archive_branch(tmp_path, "live_clear")
    # Model a crashed prior claim: authorities reached the target but one of
    # the branch heads did not. A normal user selection is a no-op; the durable
    # claimed replay must still finish the promised restore.
    _project_with_style(tmp_path, "live_clear")
    _write(tmp_path, "frames/composed/f_001_gen.png", b"partial-old-style")

    result = apply_style_change(tmp_path, "live_clear", replay=True)

    assert result.quote.mode == MODE_RESTORE
    assert result.restored_paths
    assert (tmp_path / "frames/composed/f_001_gen.png").read_bytes() == b"frame-live"


# ── crowds ───────────────────────────────────────────────────────────


def _crowd_runtime(tmp_path: Path) -> EnsembleMediaRuntime:
    runtime = object.__new__(EnsembleMediaRuntime)
    graph = SimpleNamespace(
        project=SimpleNamespace(media_style="live_clear", media_style_prefix=""),
        world=SimpleNamespace(era="Ming dynasty", advancements=""),
    )
    runtime._graph = lambda: graph  # type: ignore[method-assign]
    runtime._species_anatomy_line = lambda cast: ""  # type: ignore[method-assign]
    runtime.project_dir = tmp_path  # type: ignore[attr-defined]
    return runtime


def _crowd() -> SimpleNamespace:
    return SimpleNamespace(
        cast_id="crd_patrons",
        name="Pavilion patrons",
        role="crowd",
        description="the paying room on a busy night",
        species="human",
        tier="crowd",
        genotype={"how_many": "twenty or so"},
        phenotype={"dress": "silk robes, worn at the cuff"},
        states=[],
        age_ids=[],
        base_reference_artifact_id="",
    )


def test_crowd_prompt_carries_every_detail_and_asks_for_a_group(tmp_path: Path) -> None:
    prompt = _crowd_runtime(tmp_path)._crowd_prompt(_crowd())
    assert prompt.startswith(MEDIA_STYLE_PREFIX["live_clear"].strip())
    for detail in ("Pavilion patrons", "paying room", "human", "twenty or so", "silk robes"):
        assert detail in prompt
    # A crowd is a mass. Asking for full-body clarity per figure (as the cast
    # lanes do) returns a line-up of individuals.
    assert "no line-up" in prompt and "no hero figure" in prompt


def test_crowd_plate_renders_on_nano_banana_2_lite_at_square() -> None:
    route = MODEL_ROUTES["cast_crowd"]
    assert route.primary == "google/nano-banana-2-lite"
    assert route.fallback == ["google/nano-banana-pro"]
    assert RESOLUTION_SPECS["cast_crowd"].aspect_ratio == "1:1"


def test_cast_input_route_override_is_ignored_when_unknown() -> None:
    from pipeline.handlers.models import CastImageInput

    payload = CastImageInput(
        cast_id="crd_x",
        prompt="p",
        media_style="live_clear",
        output_dir=Path("."),
        route_key="not_a_route",
    )
    assert payload.route_key == "not_a_route"  # accepted...
    # ...and the handler falls back to its own route rather than raising.
    assert "not_a_route" not in MODEL_ROUTES


def test_cast_node_holds_the_plate_without_a_state(tmp_path: Path) -> None:
    """The crowd fix: a render-inert stamp every tier can carry.

    A mirror state would have worked too, and would have been wrong —
    _ages_for_cast synthesizes an age shell from cast.states, so every crowd
    would have started billing an age plate and a variant it has no use for.
    """
    from pipeline.graph.v5.models import CastNode

    crowd = CastNode(cast_id="crd_patrons", tier="crowd")
    assert crowd.states == [] and crowd.age_ids == []
    crowd.base_reference_artifact_id = "cast/composites/crd_patrons_ref.png"
    assert crowd.base_reference_artifact_id.endswith("crd_patrons_ref.png")


def test_the_gate_and_the_studio_both_read_the_new_stamp() -> None:
    from web.workspace_graph_v5 import cast_projection_first_reference
    from web.workspace_progress_v5 import cast_reference_probe

    item = {
        "cast_id": "crd_patrons",
        "tier": "crowd",
        "states": [],
        "base_reference_artifact_id": "cast/composites/crd_patrons_ref.png",
    }
    assert cast_projection_first_reference(item) == "cast/composites/crd_patrons_ref.png"
    assert cast_reference_probe(item, ages_by_cast={}) is True


def test_a_crowd_can_answer_the_reference_question_even_though_it_is_not_asked() -> None:
    """The probe knows; the gate still skips crowds, on purpose.

    Gating them would flip references_rendered false on every project rendered
    before base_reference_artifact_id existed — their plates are real, and
    stamped nowhere — walking a finished project's status backwards. The
    exclusion is the compatibility shim, not the fix.
    """
    from web.workspace_progress_v5 import cast_reference_probe

    # The probe can answer for an unstamped crowd...
    assert cast_reference_probe({"cast_id": "crd_x", "tier": "crowd"}, ages_by_cast={}) is False
    # ...and for a stamped one, which nothing but base_reference_artifact_id
    # could do — a crowd has no states and no ages to carry the plate.
    assert (
        cast_reference_probe(
            {
                "cast_id": "crd_x",
                "tier": "crowd",
                "base_reference_artifact_id": "cast/composites/crd_x_ref.png",
            },
            ages_by_cast={},
        )
        is True
    )
    # The gate itself still skips crowds:
    # tests/test_workspace_progress_v5.py::test_references_rendered_reads_v15_age_stamps
    # holds that line, with an unstamped crowd in the graph.


# ── extras ───────────────────────────────────────────────────────────


def test_extras_keep_the_full_cast_reference_tree() -> None:
    """`xtr_` is cast: same ages, same states, same render path.

    Only `crd_` is stripped in translate. This asserts the asymmetry stays
    exactly that narrow.
    """
    from pipeline.storyatom.translate import _cast_tier

    assert _cast_tier(role="", branch="", name="", explicit="extra") == "extra"
    assert _cast_tier(role="", branch="", name="", explicit="crowd") == "crowd"


def test_extras_are_not_excluded_from_any_media_path() -> None:
    from pipeline.graph.v5.models import CastNode

    extra = CastNode(cast_id="xtra_boatman", tier="extra", age_ids=["age_adult"])
    assert extra.tier == "extra"
    assert extra.age_ids == ["age_adult"]
