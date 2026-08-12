"""Deterministic cost estimation for Morpheus edit requests.

Morpheus does not price its own work. Before this module the approval form's
numbers came out of the model: ``_plan_preview`` passed ``estimated_cost_units``
straight through from whatever the LLM put in the operation payload, defaulted
``estimated_provider_calls`` to 1, and reported ``estimated_asset_count`` as the
length of the resolved-frame list. None of those touched the rate card, and the
resolved-frame list is not the downstream closure — so a cast edit that would
re-render forty frames could be quoted as one call at a price the model invented.

The flow here is: Morpheus declares an *intent* (which node, which state, how
far to propagate); this module expands that intent through the graph-v5 DAG,
buckets the downstream closure onto the render stages that will actually
execute, and prices each stage through :mod:`pipeline.ensemble.spend` — the same
planner the render gates authorize against. One rate card, one set of model
routes, one clip-duration rule.

Two credit numbers come back, because the system charges twice in two ways:

* ``credits_exact`` is continuous (:func:`core.financials.job_credits_exact`),
  matching :func:`core.economy.estimate_job_cost` and therefore the pre-flight
  hold. This is the honest "about this much" figure.
* ``credits_billed`` applies :func:`core.financials.job_credits_billed` once per
  render stage, matching settlement: a stage render is one ``pipeline_job``
  whose many usage rows are summed before a single conversion, so the ceiling
  and the one-credit floor land once for the stage rather than once per image.

Showing one and not the other is how a form ends up lying in the direction that
suits it, so the form carries both and labels which is which.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Sequence

from core.financials import job_credits_billed, job_credits_exact
from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.models import NarrativeGraphV5

# The render stages a Morpheus edit can put work on, in trickle-down order.
# Mirrors pipeline.ensemble.spend.MediaStage; kept as a local tuple so the
# ordering of the form's line items is this module's decision rather than an
# accident of how the spend planner happens to enumerate.
STAGE_ORDER: tuple[str, ...] = ("references", "frames", "clips", "pages")

STAGE_LABELS: dict[str, str] = {
    "references": "Reference images",
    "frames": "Frame re-renders",
    "clips": "Video clips",
    "pages": "Comic pages",
}

# Dirty kinds that map onto each priced stage. `entity` covers cast, props and
# locations alike — the reference lane renders all three from the same route.
STAGE_FOR_DIRTY_KIND: dict[str, str] = {
    "entity": "references",
    "frame": "frames",
    "clip": "clips",
    "page": "pages",
}


# How far an edit is allowed to spread, and therefore what gets priced.
#
# "cascade" is the graph's own invalidation closure: plan_dirty walks
# entity -> scene -> beat -> act -> frame, so marking a cast dirty reaches
# *every* frame in every beat that cast plays in, including frames the cast is
# not visible in. That width is correct for an invalidation ledger, where a
# redundant re-render is cheaper than a missed one, and it is what a later
# dirty-scoped render will actually execute — so it is the honest quote for
# "mark it dirty and re-render".
#
# "targeted" is the swap path: update_entity_reference_and_propagate refreshes
# the reference and edits only the frames that actually show the entity. On the
# six-frame fixture the difference is four frames against six, and on a real
# project it is the difference between re-rendering a scene and re-rendering a
# character. Quoting a cascade price for a targeted swap would overstate the
# bill by every frame the character does not appear in, so the mode is explicit
# and the form says which one it priced.
PropagationMode = Literal["targeted", "cascade"]


@dataclass(frozen=True, slots=True)
class EditScope:
    """The downstream closure of one edit, bucketed by render stage.

    ``narrowed_by_state`` records whether the frame set was filtered to a single
    state binding. It matters for reading the form: an un-narrowed cast edit
    touches every frame the cast appears in, which is usually the expensive
    reading and always the one worth showing the user before they approve.
    """

    kind: str
    target_id: str
    mode: PropagationMode = "targeted"
    state_tag: str = ""
    scene_id: str = ""
    entity_ids: tuple[str, ...] = ()
    frame_ids: tuple[str, ...] = ()
    clip_beat_ids: tuple[str, ...] = ()
    page_ids: tuple[str, ...] = ()
    deferred_frame_ids: tuple[str, ...] = ()
    narrowed_by_state: bool = False

    def ids_for_stage(self, stage: str) -> tuple[str, ...]:
        return {
            "references": self.entity_ids,
            "frames": self.frame_ids,
            "clips": self.clip_beat_ids,
            "pages": self.page_ids,
        }.get(stage, ())

    @property
    def total_nodes(self) -> int:
        return (
            len(self.entity_ids)
            + len(self.frame_ids)
            + len(self.clip_beat_ids)
            + len(self.page_ids)
        )


@dataclass(frozen=True, slots=True)
class CostLine:
    """One priced render stage."""

    stage: str
    label: str
    model: str
    provider: str
    count: int
    unit_usd: float
    subtotal_usd: float
    credits_exact: float
    credits_billed: int


@dataclass(frozen=True, slots=True)
class EditCostEstimate:
    """A costed edit request — the payload behind the approval form."""

    scope: EditScope
    lines: tuple[CostLine, ...] = ()
    total_usd: float = 0.0
    credits_exact: float = 0.0
    credits_billed: int = 0
    assumptions: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_form(self) -> dict[str, Any]:
        """The request form Morpheus shows before spending anything."""
        return {
            "kind": "morpheus_edit_cost",
            "target": {
                "kind": self.scope.kind,
                "id": self.scope.target_id,
                "mode": self.scope.mode,
                "state_tag": self.scope.state_tag,
                "scene_id": self.scope.scene_id,
                "narrowed_by_state": self.scope.narrowed_by_state,
            },
            "affected": {
                "entities": list(self.scope.entity_ids),
                "frames": list(self.scope.frame_ids),
                "clips": list(self.scope.clip_beat_ids),
                "pages": list(self.scope.page_ids),
                "deferred_frames": list(self.scope.deferred_frame_ids),
                "total_nodes": self.scope.total_nodes,
            },
            "lines": [
                {
                    "stage": line.stage,
                    "label": line.label,
                    "model": line.model,
                    "provider": line.provider,
                    "count": line.count,
                    "unit_usd": line.unit_usd,
                    "subtotal_usd": line.subtotal_usd,
                    "credits_exact": round(line.credits_exact, 2),
                    "credits_billed": line.credits_billed,
                }
                for line in self.lines
            ],
            "total_usd": round(self.total_usd, 6),
            "credits_exact": round(self.credits_exact, 2),
            "credits_billed": self.credits_billed,
            "assumptions": list(self.assumptions),
            "notes": list(self.notes),
        }


def _state_matches(graph_frame: Any, entity_id: str, wanted_state: str) -> bool:
    """Does this frame bind ``entity_id`` in the requested state variant?

    Substring match on a lowercased ``state_id``, mirroring the filter in
    ``project_tools._update_entity_reference_and_propagate`` exactly. The two
    must agree: if the preview narrows differently from the executor, the user
    approves one scope and pays for another. ``cast_blocking`` is consulted as
    well because Story Atom writes the age/state pair there while older graphs
    carry only the flat ``bound_states`` list.
    """
    for binding in getattr(graph_frame, "bound_states", ()) or ():
        if binding.entity_id == entity_id and wanted_state in str(binding.state_id).strip().lower():
            return True
    for blocking in getattr(graph_frame, "cast_blocking", ()) or ():
        if blocking.cast_id == entity_id and wanted_state in str(blocking.state_id).strip().lower():
            return True
    return False


def shows_entity(graph_frame: Any, entity_id: str) -> bool:
    """Is ``entity_id`` actually visible in this frame?

    Matches what ``find_frames_with_entity`` and the propagate sweep treat as a
    hit: the visibility list, plus either blocking table, since Story Atom
    writes cast onto ``cast_blocking`` and props onto ``prop_blocking`` while
    older graphs carry only ``visible_entity_ids``.
    """
    if entity_id in (getattr(graph_frame, "visible_entity_ids", ()) or ()):
        return True
    for binding in getattr(graph_frame, "bound_states", ()) or ():
        if binding.entity_id == entity_id:
            return True
    for blocking in getattr(graph_frame, "cast_blocking", ()) or ():
        if blocking.cast_id == entity_id:
            return True
    for blocking in getattr(graph_frame, "prop_blocking", ()) or ():
        if blocking.prop_id == entity_id:
            return True
    return False


def beat_ids_for_scope(graph: NarrativeGraphV5, scope_id: str) -> frozenset[str]:
    """The beat ids a caller's scope argument refers to.

    Callers pass one ``scene_id`` argument that has meant a beat id since the
    legacy sweep, while a v5 frame also carries a genuine, distinct scene id (a
    live project has 2 scenes across 7 beats). Resolving here — rather than
    letting consumers compare against a frame's scene field — keeps everything
    downstream keyed on beat ids, which is the invariant
    tests/test_scene_beat_compatibility_allowlist.py enforces for the legacy
    scene-as-beat surface.

    Returns the id itself plus every beat under it, so a beat id passes through
    unchanged and a real scene id expands to its beats.
    """
    wanted = str(scope_id or "").strip()
    if not wanted:
        return frozenset()
    return frozenset({wanted, *(beat.beat_id for beat in graph.beats if beat.scene_id == wanted)})


def resolve_edit_scope(
    graph: NarrativeGraphV5,
    *,
    kind: str,
    target_id: str,
    mode: PropagationMode = "targeted",
    state_tag: str = "",
    scene_id: str = "",
    max_frames: int | None = None,
) -> EditScope:
    """Expand an edit intent into the node set that will actually be re-rendered.

    Both modes start from :func:`pipeline.graph.v5.dirty.plan_dirty` — the same
    traversal ``mark_dirty`` writes the ledger from — so neither can quote work
    the render lane would not recognise.

    In ``cascade`` mode the closure is taken as-is. In ``targeted`` mode the
    frame set is then intersected with the frames that actually show the
    entity, because that is what the propagate sweep edits; the cascade's extra
    frames (same beat, character absent) are real invalidations but are not
    work a character swap performs, and billing for them would overstate the
    request.

    ``plan_dirty`` is state-blind by construction, so ``state_tag`` narrowing
    happens here. Clips and pages are re-derived from whichever frames survive
    rather than carried over from the wide closure — otherwise a two-frame edit
    could still be quoted a clip re-render whose hero frame it never touched.
    """
    records = plan_dirty(graph, kind=kind, target_id=target_id, reason="morpheus_edit_cost")

    by_stage: dict[str, list[str]] = {stage: [] for stage in STAGE_ORDER}
    for record in records:
        stage = STAGE_FOR_DIRTY_KIND.get(record.kind)
        if stage is not None:
            by_stage[stage].append(record.target_id)

    frames_by_id = {frame.frame_id: frame for frame in graph.frames}
    frame_ids = [fid for fid in by_stage["frames"] if fid in frames_by_id]

    targeted = mode == "targeted"
    if targeted and kind == "entity":
        frame_ids = [fid for fid in frame_ids if shows_entity(frames_by_id[fid], target_id)]

    wanted_state = str(state_tag or "").strip().lower()
    narrowed = False
    if wanted_state:
        narrowed_ids = [
            fid for fid in frame_ids if _state_matches(frames_by_id[fid], target_id, wanted_state)
        ]
        # A state tag that matches nothing is a caller error, not a licence to
        # silently price the whole entity. Keep the empty set so the form reads
        # "0 frames" and the user re-tags, rather than approving a full sweep
        # they thought they had scoped down.
        frame_ids = narrowed_ids
        narrowed = True

    scene_filter = str(scene_id or "").strip()
    if scene_filter:
        # Resolve the caller's scope to beat ids, then filter on beat_id alone.
        # Comparing against beat_id without resolving meant a caller passing an
        # actual scene id silently priced zero frames and read it as "nothing to
        # do" rather than "wrong key".
        allowed_beats = beat_ids_for_scope(graph, scene_filter)
        frame_ids = [fid for fid in frame_ids if frames_by_id[fid].beat_id in allowed_beats]

    deferred: tuple[str, ...] = ()
    if max_frames is not None and max_frames >= 0 and len(frame_ids) > max_frames:
        deferred = tuple(frame_ids[max_frames:])
        frame_ids = frame_ids[:max_frames]

    frame_id_set = set(frame_ids)

    # Clips and pages ride the frames they are built from. When the frame set was
    # narrowed (by state, scene, or max_frames), the wide closure's clip/page
    # rows would price work the run will not do, so re-derive both from the
    # frames that survived. Clip rows are keyed by beat id because that is the
    # unit `spend._expected` prices for the clips stage.
    clip_beat_ids: list[str] = []
    page_ids: list[str] = []
    if targeted or narrowed or scene_filter or deferred:
        for clip in graph.video_clips:
            if clip.hero_frame_id in frame_id_set:
                clip_beat_ids.append(clip.beat_id)
        for page in graph.pages:
            if any(fid in frame_id_set for fid in page.frame_ids):
                page_ids.append(page.page_id)
    else:
        clips_by_id = {clip.clip_id: clip for clip in graph.video_clips}
        clip_beat_ids = [
            clips_by_id[cid].beat_id for cid in by_stage["clips"] if cid in clips_by_id
        ]
        page_ids = list(by_stage["pages"])

    return EditScope(
        kind=kind,
        target_id=target_id,
        mode=mode,
        state_tag=state_tag,
        scene_id=scene_id,
        entity_ids=tuple(dict.fromkeys(by_stage["references"])),
        frame_ids=tuple(frame_ids),
        clip_beat_ids=tuple(dict.fromkeys(clip_beat_ids)),
        page_ids=tuple(dict.fromkeys(page_ids)),
        deferred_frame_ids=deferred,
        narrowed_by_state=narrowed,
    )


def estimate_edit_cost(
    graph: NarrativeGraphV5,
    scope: EditScope,
    *,
    project_dir: Path | str | None = None,
    scopes: Sequence[str] | None = None,
    multi_frame_r2v_verified: bool = False,
    stages: Sequence[str] | None = None,
) -> EditCostEstimate:
    """Price a resolved scope through the render gates' own spend planner.

    ``stages`` restricts which lanes are priced — a reference refresh with
    ``propagate=False`` prices ``references`` alone. Omitted, every lane the
    scope touches is priced.
    """
    from pipeline.ensemble.spend import (
        SpendAuthorizationError,
        build_spend_plan,
        stage_spend_required,
    )

    wanted_stages = tuple(stages) if stages is not None else STAGE_ORDER
    lines: list[CostLine] = []
    notes: list[str] = []
    assumptions: list[str] = []

    for stage in STAGE_ORDER:
        if stage not in wanted_stages:
            continue
        ids = scope.ids_for_stage(stage)
        if not ids:
            continue
        try:
            plan = build_spend_plan(
                graph,
                stage,  # type: ignore[arg-type]
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                scopes=scopes,
                project_dir=project_dir,
                only=list(ids),
            )
        except SpendAuthorizationError as exc:
            # Only an inactive scope lane is a legitimate zero. An active lane
            # that cannot be priced must remain an error; swallowing it here
            # produces an approval card whose total says "free" and therefore
            # cannot mint a safe spend grant.
            if stage_spend_required(
                graph,
                stage,  # type: ignore[arg-type]
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                scopes=scopes,
                project_dir=project_dir,
            ):
                raise exc
            notes.append(f"{stage}: not priced ({exc})")
            continue

        count = len(plan.expected_items)
        subtotal = float(plan.estimated_max_usd)
        # Convert ONCE off the stage subtotal, because that is how settlement
        # works: a stage render is one pipeline_job, `list_job_unit_costs`
        # resolves it to many usage-job rows, and `settle_credits_for_units`
        # sums their USD before a single `job_credits_billed` call — so there is
        # one ceiling and one 1-credit floor for the whole stage, not one per
        # image (core/economy_settlement.py, persistence/economy.py).
        #
        # Applying the floor per item instead is a large over-quote on any lane
        # whose unit price is well under a credit: 42 images at $0.005 is 6
        # credits settled but would read as 42. That is the same class of error
        # spend.py's own comments record as having quoted a 64-frame comic at
        # 22x its real cost.
        billed = job_credits_billed(subtotal)
        lines.append(
            CostLine(
                stage=stage,
                label=STAGE_LABELS.get(stage, stage),
                model=plan.model,
                provider=plan.provider,
                count=count,
                unit_usd=round(float(plan.unit_max_usd), 6),
                subtotal_usd=round(subtotal, 6),
                credits_exact=job_credits_exact(subtotal),
                credits_billed=billed,
            )
        )

    if any(line.stage == "clips" for line in lines):
        assumptions.append(
            "Clip cost prices each beat's own duration_target, falling back to "
            "the 10s render clamp where a beat carries none."
        )
    if any(line.stage in {"references", "frames", "pages"} for line in lines):
        assumptions.append(
            "Image lanes carry 2x retry headroom, so the quote is a ceiling "
            "rather than the expected settlement."
        )
    if scope.deferred_frame_ids:
        notes.append(
            f"{len(scope.deferred_frame_ids)} frame(s) beyond the requested cap are "
            "not in this quote; re-run scoped to them to finish the sweep."
        )
    if scope.narrowed_by_state and not scope.frame_ids:
        notes.append(
            f"No frame binds {scope.target_id} in state '{scope.state_tag}'. "
            "Check the state tag before approving."
        )

    total_usd = sum(line.subtotal_usd for line in lines)
    return EditCostEstimate(
        scope=scope,
        lines=tuple(lines),
        total_usd=round(total_usd, 6),
        # Converted once off the summed USD: the pre-flight hold is placed for
        # the request as a whole (core.economy.estimate_job_cost), not per item.
        credits_exact=job_credits_exact(total_usd),
        credits_billed=sum(line.credits_billed for line in lines),
        assumptions=tuple(assumptions),
        notes=tuple(notes),
    )


def quote_edit(
    graph: NarrativeGraphV5,
    *,
    kind: str,
    target_id: str,
    mode: PropagationMode = "targeted",
    state_tag: str = "",
    scene_id: str = "",
    max_frames: int | None = None,
    project_dir: Path | str | None = None,
    stages: Sequence[str] | None = None,
) -> EditCostEstimate:
    """Resolve + price in one call. The entry point tools should use."""
    scope = resolve_edit_scope(
        graph,
        kind=kind,
        target_id=target_id,
        mode=mode,
        state_tag=state_tag,
        scene_id=scene_id,
        max_frames=max_frames,
    )
    return estimate_edit_cost(graph, scope, project_dir=project_dir, stages=stages)


__all__ = [
    "STAGE_LABELS",
    "STAGE_ORDER",
    "CostLine",
    "EditCostEstimate",
    "EditScope",
    "estimate_edit_cost",
    "quote_edit",
    "resolve_edit_scope",
    "shows_entity",
]
