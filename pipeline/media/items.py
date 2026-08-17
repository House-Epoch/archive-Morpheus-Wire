"""What a paid media stage will render, enumerated from the Story Atom graph.

One list, one place. Pricing, authorization and execution all read this, so the
plan cannot describe different work than the renderer performs — which is how
the entire cast once rendered outside the authorized plan: the priced set walked
`cast.states` while the renderer walked `ages[].states`, and nothing compared
them.

The item id format is kept byte-identical to the graph-v5 planner it replaces
(``cast:…:base``, ``prop:…``, ``frame:…``, ``page:…``, ``clip:…``) so a plan
built here is directly comparable to one built there while both exist.

Why this had to move off graph-v5, concretely: on 2026-08-11 the comic branch
could not approve its entity gate at all. Story Atom had authored 2 cast, 5
locations and 3 props; the translated v5 copy carried **none** of them, so
`build_spend_plan` raised "references plan has no payable items" and the gate
returned 409. The story was there; only the copy being priced was empty.
"""

from __future__ import annotations

import logging
from typing import Any, Sequence

from media.paths import age_plate_is_base_alias
from pipeline.storyatom.graph_handle import StoryAtomGraph

LOGGER = logging.getLogger(__name__)

#: Provisional frame slots get a small buffer so stage-4 multi-frame authoring
#: cannot exceed the ceiling the gate approved. Mirrors the v5 planner: ~10%,
#: floor 2 (live 2026-07-23: 50 beats authored 52 frames and blew a $37.50 cap).
_FRAME_BUFFER_FLOOR = 2


def _text(value: Any) -> str:
    return str(value or "").strip()


def _belongs_to(row: dict[str, Any]) -> list[str]:
    """Ids this node declares a ``belongs_to`` edge to.

    Story Atom hangs structure on edges rather than on foreign-key fields for
    some node types (an ``age_`` belongs_to its ``cast_``), so a reader that
    only looks at fields sees an orphan.
    """
    out: list[str] = []
    for edge in row.get("edges") or []:
        if isinstance(edge, dict) and _text(edge.get("type")) == "belongs_to":
            target = _text(edge.get("to"))
            if target:
                out.append(target)
    return out


def _reference_items(sa: StoryAtomGraph, wanted: set[str] | None) -> tuple[str, ...]:
    def keep(item_id: str) -> bool:
        return wanted is None or item_id in wanted

    ages_by_cast: dict[str, list[dict[str, Any]]] = {}
    for row in sa.nodes("age_"):
        age_id = _text(row.get("cid"))
        if not age_id:
            continue
        for parent in _belongs_to(row) or [_text(row.get("cast_id"))]:
            if parent.startswith(("cast_", "xtr_")):
                ages_by_cast.setdefault(parent, []).append(row)

    states_by_cast: dict[str, list[dict[str, Any]]] = {}
    for row in sa.nodes("state_"):
        if not _text(row.get("cid")):
            continue
        cast_id = _text(row.get("cast_id"))
        if not cast_id:
            for parent in _belongs_to(row):
                if parent.startswith(("cast_", "xtr_")):
                    cast_id = parent
                    break
        if not cast_id:
            # An unattached state is still real work if it is ever rendered.
            # Say so rather than dropping it silently from the priced set.
            LOGGER.info("spend_state_unattached state=%s", _text(row.get("cid")))
            continue
        states_by_cast.setdefault(cast_id, []).append(row)

    priced: list[str] = []
    # Featured cast and extras share the same cascade (base → ages → states).
    # Crowds are one group plate — never invent a per-age tree for them.
    for cast_row in [*sa.cast(), *sa.extras(), *sa.crowds()]:
        cast_id = _text(cast_row.get("cid")) or _text(cast_row.get("id"))
        if not cast_id or not keep(cast_id):
            continue
        priced.append(f"cast:{cast_id}:base")
        if cast_id.startswith("crd_"):
            continue
        age_rows = ages_by_cast.get(cast_id, [])
        for age_row in age_rows:
            age_id = _text(age_row.get("cid"))
            if age_plate_is_base_alias(cast_id, age_id, ages=age_rows):
                continue
            priced.append(f"cast:{cast_id}:{age_id}:age")
        for state in states_by_cast.get(cast_id, []):
            state_id = _text(state.get("cid"))
            age_id = _text(state.get("age_id"))
            priced.append(
                f"cast:{cast_id}:{age_id}:{state_id}" if age_id else f"cast:{cast_id}:{state_id}"
            )

    props = [
        f"prop:{_text(row.get('cid'))}"
        for row in sa.props()
        if _text(row.get("cid")) and keep(_text(row.get("cid")))
    ]
    locations = [
        f"location:{_text(row.get('cid'))}"
        for row in [*sa.locations(), *sa.sublocations()]
        if _text(row.get("cid")) and keep(_text(row.get("cid")))
    ]
    # Order-stable and duplicate-free: a state reachable both by field and by
    # edge must be priced once, not twice.
    return tuple(dict.fromkeys([*priced, *props, *locations]))


def _package_clip_ids(sa: StoryAtomGraph, wanted: set[str] | None) -> tuple[str, ...] | None:
    """Clip package identities when a generation handoff exists."""
    try:
        from pipeline.storyatom.packages import PackageRegistry, packages_available
        from pipeline.storyatom.packages.planner import package_scope_aliases

        if not packages_available(sa.project_dir):
            return None
        records = PackageRegistry.load(sa.project_dir).of_kind("clip")
    except Exception:
        LOGGER.warning("package_clip_ids_unavailable", exc_info=True)
        return None
    if not records:
        return None
    ids: list[str] = []
    for record in records:
        aliases = package_scope_aliases(record)
        if wanted is None or aliases & wanted:
            ids.append(record.identity)
    return tuple(ids)


def expected_items(
    sa: StoryAtomGraph,
    stage: str,
    *,
    only: Sequence[str] | None = None,
) -> tuple[str, ...]:
    """The payable units ``stage`` will render for this project.

    ``only`` narrows to a scoped re-render's execution set, keyed per stage on
    its natural unit — entities for references, pictures for frames and clips,
    pages for pages — so a scoped run is charged for its own work and no more.
    """
    wanted = None if only is None else {_text(item) for item in only if _text(item)}

    def keep(item_id: str) -> bool:
        return wanted is None or item_id in wanted

    if stage == "references":
        return _reference_items(sa, wanted)

    if stage == "frames":
        frames = [unit for unit in sa.frames() if keep(unit.cid)]
        if frames:
            return tuple(f"frame:{unit.cid}" for unit in frames)
        # Frames are authored inside the render job, so at the script gate they
        # do not exist yet. Price one provisional slot per authored beat plus a
        # buffer, exactly as the v5 planner did, or the gate cannot authorize
        # the job that will create them.
        beats = [_text(row.get("cid")) for row in sa.beats()]
        beat_items = [f"beat_frame:{bid}" for bid in beats if bid and keep(bid)]
        if not beat_items:
            return ()
        buffer_n = max(_FRAME_BUFFER_FLOOR, (len(beat_items) + 9) // 10)
        return tuple([*beat_items, *(f"beat_frame_buffer:{i}" for i in range(buffer_n))])

    if stage == "pages":
        pages = [_text(row.get("cid")) for row in sa.pages()]
        if pages:
            # With no explicit scope, price what the normal page renderer will
            # actually call next. A retry after a crash must not reserve or
            # authorize already-durable pages again. An explicit ``only`` is
            # the renderer's planned set (including an intentional force
            # re-render), so preserve it byte-for-byte.
            pending = [
                pid
                for pid in pages
                if pid
                and keep(pid)
                and (
                    wanted is not None
                    or not (sa.page_available(pid) and sa.page_is_current(pid))
                )
            ]
            return tuple(f"page:{pid}" for pid in pending)
        # A comic that has authored panels but not yet assembled pages still
        # owes a page render; price the panels so the gate can authorize it.
        return tuple(f"page:{unit.cid}" for unit in sa.panels() if keep(unit.cid))

    if stage == "clips":
        packaged = _package_clip_ids(sa, wanted)
        if packaged is not None:
            return tuple(f"clip:{cid}" for cid in packaged)
        prompted = [
            unit.cid
            for unit in sa.pictures()
            if unit.video_prompt and keep(unit.cid)
        ]
        if prompted:
            return tuple(f"clip:{cid}" for cid in prompted)
        # Wave 9 has not authored video leaves yet, so the clip set does not
        # exist. These ids are a SOLVENCY CEILING for the timeline gate, not the
        # cut: they let the gate authorize the job that will author the real
        # clips. They are deliberately prefixed so nothing downstream can mistake
        # them for `clip_id`s -- reading them as the cut is what reported "30
        # clips" for 30 frames on live `Brandon` and sized an 823-credit hold
        # against a job that settled at 14.
        #
        # A clip consumes several frames, so this OVER-counts by the packing
        # ratio and is only ever safe as an upper bound. The execution and
        # reporting paths refuse to invent a cut at all (see
        # media_runtime._clip_packages_expected_but_absent and
        # storyatom.recovery._clips); this one survives solely because the gate
        # must price something before the thing being priced exists, and it
        # retires with the hold itself (core/spend_guard.py).
        return tuple(f"clip_ceiling:{unit.cid}" for unit in sa.frames() if keep(unit.cid))

    return ()


def paid_stages_for_job(project_dir: Any, job_name: str) -> tuple[str, ...]:
    """The paid stages one pipeline job renders, for this project's scope mix.

    Same answer as the graph-v5 helper it replaces, reached without the graph:
    the scope mix comes from onboarding, which is where the operator chose it.
    A job does not map to a fixed stage — ``video_generation`` renders clips for
    a film, pages for a comic, and both for a mix, and a comic's
    ``frame_generation`` renders nothing at all. An empty result means the job
    spends nothing, which is a valid answer, not "nothing to run".
    """
    from pipeline.ensemble.media_plan import FRAME_RENDER_SCOPES, VIDEO_RENDER_SCOPES
    from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

    normalized = _text(job_name).lower()
    config = read_onboarding_config(project_dir) or {}
    # Onboarding is where the operator chose the scope, and the only record of
    # it that cannot be stale: the graph scalar is a copy stamped at phase 0.
    primary = _text(config.get("projectScope")) or "film"
    scopes = {
        str(s).strip().lower()
        for s in (active_project_scopes(config, primary) or [])
        if s
    }
    # An unreadable scope list used to fail *open* to the film lanes, so a
    # comic whose onboarding had not hydrated yet was priced and claimed as
    # frame_generation + video_generation (live 2026-08-12 comic_test).
    if not scopes:
        scopes = {primary}
    stages: list[str] = []
    if normalized == "reference_build":
        stages.append("references")
    elif normalized == "frame_generation":
        if set(FRAME_RENDER_SCOPES) & scopes:
            stages.append("frames")
    elif normalized == "video_generation":
        if set(VIDEO_RENDER_SCOPES) & scopes:
            stages.append("clips")
        if "comic" in scopes:
            stages.append("pages")
    return tuple(stages)


def paid_stage_scopes_for_job(
    project_dir: Any,
    job_name: str,
    *,
    only: Sequence[str] | None = None,
) -> tuple[tuple[str, tuple[str, ...] | None], ...]:
    """Paid stages plus exact recovery scopes for one job attempt.

    A media retry can have missing reference prerequisites even though its queue
    key is ``frame_generation``. Package bindings are the execution truth: add a
    narrowly scoped references plan before the job's own stage, then retain the
    caller's failed-item scope for the primary media plan.
    """
    stages = list(paid_stages_for_job(project_dir, job_name))
    scopes: list[tuple[str, tuple[str, ...] | None]] = []
    package_kinds = {
        "frames": {"frame"},
        "pages": {"comic_page"},
        "clips": {"clip"},
    }
    missing_references: list[str] = []
    missing_frames: list[str] = []
    try:
        from pipeline.storyatom.packages import packages_available
        from pipeline.storyatom.packages.planner import (
            package_missing_frame_ids,
            package_missing_reference_ids,
        )

        if packages_available(project_dir):
            for stage in stages:
                kinds = package_kinds.get(stage)
                if not kinds:
                    continue
                for target in package_missing_reference_ids(
                    project_dir,
                    kinds=kinds,
                    only=only,
                ):
                    if target not in missing_references:
                        missing_references.append(target)
                if stage == "clips":
                    for target in package_missing_frame_ids(
                        project_dir,
                        kinds=kinds,
                        only=only,
                    ):
                        if target not in missing_frames:
                            missing_frames.append(target)
            if missing_frames:
                for target in package_missing_reference_ids(
                    project_dir,
                    kinds={"frame"},
                    only=missing_frames,
                ):
                    if target not in missing_references:
                        missing_references.append(target)
    except Exception:
        # Package discovery is an optimization over the established job-stage
        # mapping. Pricing still fails closed later if the primary plan cannot
        # be built.
        LOGGER.warning(
            "paid_stage_dependency_scope_failed job=%s",
            job_name,
            exc_info=True,
        )
        missing_references = []
        missing_frames = []
    if missing_references:
        scopes.append(("references", tuple(missing_references)))
    if missing_frames and "frames" not in stages:
        scopes.append(("frames", tuple(missing_frames)))
    primary_scope = None if only is None else tuple(
        dict.fromkeys(str(item).strip() for item in only if str(item).strip())
    )
    if primary_scope is None or len(stages) <= 1:
        scopes.extend((stage, primary_scope) for stage in stages)
    else:
        # A legacy film+comic job can render clips and pages together. Failed
        # item IDs belong to one of those lanes; applying every ID to every
        # lane makes the unrelated spend plan answer "no payable items" and
        # rejects an otherwise valid one-item retry.
        package_kinds_by_stage = {
            "frames": {"frame"},
            "clips": {"clip"},
            "pages": {"comic_page"},
        }
        registry = None
        package_plan = None
        try:
            from pipeline.storyatom.packages import packages_available
            from pipeline.storyatom.packages.planner import plan_packages
            from pipeline.storyatom.packages.registry import PackageRegistry

            if packages_available(project_dir):
                registry = PackageRegistry.load(project_dir)
                package_plan = plan_packages
        except Exception:
            LOGGER.warning(
                "paid_stage_primary_scope_package_match_failed job=%s",
                job_name,
                exc_info=True,
            )
        try:
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            story_atom = open_story_atom_graph(project_dir)
        except Exception:
            story_atom = None
        for stage in stages:
            stage_targets: list[str] = []
            for target in primary_scope:
                matched = False
                if registry is not None and package_plan is not None:
                    matched = bool(
                        package_plan(
                            project_dir,
                            registry,
                            kinds=package_kinds_by_stage.get(stage),
                            only=(target,),
                        )
                    )
                if not matched and story_atom is not None and story_atom.ready:
                    matched = bool(expected_items(story_atom, stage, only=(target,)))
                if matched:
                    stage_targets.append(target)
            if stage_targets:
                scopes.append((stage, tuple(stage_targets)))
    return tuple(scopes)


def job_ceiling_usd(
    sa: StoryAtomGraph,
    project_dir: Any,
    job_name: str,
    *,
    only: Sequence[str] | None = None,
) -> float | None:
    """Worst-case spend for one job, priced off Story Atom.

    ``None`` means "cannot price from Story Atom" — the caller should fall back
    rather than treat it as free. A stage that legitimately renders nothing for
    this scope contributes 0 and does not make the whole job unpriceable; that
    distinction is what let a comic be refused for having no frames to draw.
    """
    from pipeline.ensemble.spend import SpendAuthorizationError, build_spend_plan

    stage_scopes = paid_stage_scopes_for_job(project_dir, job_name, only=only)
    if not stage_scopes:
        return 0.0
    total = 0.0
    priced_any = False
    complete_stages = 0
    for stage, stage_only in stage_scopes:
        try:
            plan = build_spend_plan(
                None,
                stage,
                project_dir=project_dir,
                only=stage_only,
            )
        except SpendAuthorizationError:
            # An unscoped comic page plan legitimately becomes empty after all
            # authored pages are durable/current. Keep that completion local to
            # this stage: carrying one shared boolean into a later failed stage
            # could incorrectly price an unreadable/incomplete lane as free.
            #
            # The same is true of a scoped recovery prerequisite: a one-frame
            # retry may list already-rendered cast/prop/place bindings. Those
            # stages have nothing left to pay and must not reject the frame.
            stage_complete = not expected_items(sa, stage, only=stage_only) and (
                stage_only is not None
                or (
                    stage == "pages"
                    and stage_only is None
                    and bool(sa.pages())
                )
            )
            if stage_complete:
                complete_stages += 1
                continue
            return None
        total += float(plan.estimated_max_usd or 0.0)
        priced_any = True
    if priced_any:
        return round(total, 6)
    return 0.0 if complete_stages == len(stage_scopes) else None


__all__ = [
    "expected_items",
    "job_ceiling_usd",
    "paid_stage_scopes_for_job",
    "paid_stages_for_job",
]
